/* SPDX-License-Identifier: LGPL-2.1-or-later
 * KiwiSDR receive-only client. Dial state is private: never tunes or keys the local RF VFO.
 * Helper: WebSocket and resampling; worker: PCM through the existing listener audio path.
 * GUI objects are touched only by the GUI thread. TX cuts the listener and ends the session.
 */
#define _GNU_SOURCE
#include "dialog_kiwi.h"
#include "app_frame.h"
#include "audio.h"
#include "board.h"
#include "events.h"
#include "dsp.h"
#include "keyboard.h"
#include "key_input.h"
#include "radio.h"
#include "qth/qth.h"
#include "styles.h"
#include "station.h"
#include "params/params.h"
#include "theme.h"
#include "text_popup.h"
#include <errno.h>
#include <limits.h>
#include <math.h>
#include <fcntl.h>
#include <poll.h>
#include <pthread.h>
#include <signal.h>
#include <spawn.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#ifndef X6100_SBIN
#define X6100_SBIN "/usr/sbin"
#endif
#ifdef BOARD_X6200
#define KIWI_BUILD_ID "Kiwi4.1.2 x6200"
#else
#define KIWI_BUILD_ID "Kiwi4.1.2 x6100"
#endif
#define HELPER X6100_SBIN "/x6100-kiwi"
#define USER_FILE BOARD_DATA "/kiwi_user"
#define SERVER_FILE BOARD_DATA "/kiwi_server"
#define WF_FILE "/tmp/x6100-kiwi-waterfall.bin"
#define WF_W (DIALOG_W-40)
#define WF_H_MAX (DIALOG_H_MAX-182)
static const char *modes[] = {"usb", "lsb", "am", "cw"};
static const int steps[] = {10, 100, 1000, 10000};
static atomic_int frequency = 7100000, mode = 1, bandwidth = 2700;
static atomic_int agc_mode=0, agc_gain=50, agc_threshold=-100, wf_zoom=10, meter_tenths=INT_MIN;
static atomic_int wf_actual_zoom=-1, wf_max_zoom=14;
static atomic_bool waterfall_bad;
static const char *agc_names[]={"slow","fast","off"};
static lv_obj_t *wf_canvas,*wf_scale,*wf_wait,*wf_cursor;
static lv_color_t wf_pixels[WF_W*WF_H_MAX];
static int wf_height;
static uint32_t wf_sequence=UINT32_MAX,wf_start,wf_span;
static bool controls;
static void controls_cb(button_data_t *b);
static void frequency_cb(button_data_t *b);
static void waterfall_update(void);
static int step_id = 1;
static char server[256];
static char kiwi_user[33], kiwi_password[65];
static bool access_page;
static void access_cb(button_data_t *b);
static atomic_bool running;
static pthread_t worker;
static bool joinable;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static char status[256] = "Enter a KiwiSDR URL, then Connect";
static lv_obj_t *freq_label, *server_label, *hint_label;
static app_frame_t frame;
static lv_timer_t *timer;
#define DIR_CACHE BOARD_DATA "/kiwi_directory.json"
#define DIR_OUT "/tmp/x6100-kiwi-servers.tsv"
#define DIR_LOG "/tmp/x6100-kiwi-directory.log"
#define DIR_MAX 1500
#define DIR_PAGE_ROWS 64
static struct { int km, users, capacity, snr; char name[128], location[128], url[256]; } receivers[DIR_MAX];
static int receiver_count, receiver_sel,receiver_page;
static bool picking, picker_order_menu;
typedef enum { ORDER_NEAR, ORDER_SNR, ORDER_LOCATOR } picker_order_t;
static picker_order_t picker_order;
static char picker_locator[9];
static pid_t directory_pid = -1;
static lv_obj_t *receiver_table;
static char directory_origin[100], directory_state[100];
static void picker_open(void);
static void picker_hide(void);
static void picker_move(int32_t n);
static void picker_poll(void);
static void picker_fill(void);

static void construct(lv_obj_t *parent);
static void destruct(void);
static void rotary(int32_t n);
static void keys(lv_event_t *e);
static void connect_cb(button_data_t *b);
static void server_cb(button_data_t *b);
static void manual_cb(button_data_t *b);
static void mode_cb(button_data_t *b);
static void step_cb(button_data_t *b);
static void width_cb(button_data_t *b);
static button_data_t b_connect = {.type=BTN_TEXT, .label="Connect/Stop", .press=connect_cb, .hold=access_cb};
static button_data_t b_server = {.type=BTN_TEXT, .label="Servers", .press=server_cb, .hold=manual_cb};
static button_data_t b_mode = {.type=BTN_TEXT, .label="Mode", .press=mode_cb};
static button_data_t b_step = {.type=BTN_TEXT, .label="Controls", .press=controls_cb, .hold=step_cb};
static button_data_t b_width = {.type=BTN_TEXT, .label="Filter", .press=width_cb};
static buttons_page_t page = {.items={&b_connect, &b_server, &b_mode, &b_step, &b_width}};
static dialog_t dialog = {.construct_cb=construct, .destruct_cb=destruct,
    .rotary_cb=rotary, .key_cb=keys, .btn_page=&page};
dialog_t *dialog_kiwi = &dialog;
extern char **environ;

static void note(const char *text) {
    pthread_mutex_lock(&lock);
    snprintf(status, sizeof(status), "%s", text);
    pthread_mutex_unlock(&lock);
}
static bool go_on(void) {
    return atomic_load(&running) && radio_get_state() == RADIO_RX && !radio_get_ptt() && !radio_get_modem();
}
/* Three close-on-exec pipes. Spawn, never a shell; child signal dispositions reset. */
static pid_t start(int *control, int *pcm, int *err) {
    int p[3][2];
    for (int i=0; i<3; i++) {
        if (pipe2(p[i], O_CLOEXEC)) {
            for (int j=0; j<i; j++) { close(p[j][0]); close(p[j][1]); }
            return -1;
        }
    }
    char f[24], w[24];
    snprintf(f, sizeof(f), "%d", atomic_load(&frequency));
    snprintf(w, sizeof(w), "%d", atomic_load(&bandwidth));
    char *args[] = {HELPER, server, f, (char *)modes[atomic_load(&mode)], w, "--waterfall", WF_FILE, "--credentials-stdin", NULL};
    posix_spawn_file_actions_t fa;
    posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_adddup2(&fa, p[0][0], STDIN_FILENO);
    posix_spawn_file_actions_adddup2(&fa, p[1][1], STDOUT_FILENO);
    posix_spawn_file_actions_adddup2(&fa, p[2][1], STDERR_FILENO);
    for (int i=0; i<3; i++) for (int j=0; j<2; j++) posix_spawn_file_actions_addclose(&fa, p[i][j]);
    posix_spawnattr_t attr;
    posix_spawnattr_init(&attr);
    sigset_t empty, defaults;
    sigemptyset(&empty); sigemptyset(&defaults);
    sigaddset(&defaults, SIGPIPE); sigaddset(&defaults, SIGTERM);
    posix_spawnattr_setsigmask(&attr, &empty);
    posix_spawnattr_setsigdefault(&attr, &defaults);
    posix_spawnattr_setflags(&attr, POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF);
    pid_t pid;
    int rc = posix_spawn(&pid, HELPER, &fa, &attr, args, environ);
    posix_spawnattr_destroy(&attr);
    posix_spawn_file_actions_destroy(&fa);
    close(p[0][0]); close(p[1][1]); close(p[2][1]);
    if (rc) { close(p[0][1]); close(p[1][0]); close(p[2][0]); return -1; }
    *control=p[0][1]; *pcm=p[1][0]; *err=p[2][0];
    /* Credentials travel only through the inherited control pipe, never argv/env/files. */
    char auth[204], *at=auth;
    at += sprintf(at,"AUTH ");
    const char *fields[]={kiwi_user,kiwi_password};
    for (int i=0;i<2;i++) {
        if (!fields[i][0]) *at++='-';
        for (const unsigned char *c=(const unsigned char *)fields[i];*c;c++) {
            static const char hex[]="0123456789abcdef";
            *at++=hex[*c>>4];*at++=hex[*c&15];
        }
        *at++=i ? '\n' : ' ';
    }
    ssize_t sent;
    do { sent=write(*control,auth,(size_t)(at-auth)); } while (sent<0 && errno==EINTR);
    explicit_bzero(auth,sizeof(auth));
    if (sent!=at-auth) {
        close(*control);close(*pcm);close(*err);kill(pid,SIGTERM);
        while (waitpid(pid,NULL,0)<0 && errno==EINTR) {}
        return -1;
    }
    fcntl(*control, F_SETFL, O_NONBLOCK);
    return pid;
}
static void *play(void *unused) {
    (void)unused;
    sigset_t blocked;
    sigemptyset(&blocked); sigaddset(&blocked, SIGPIPE);
    pthread_sigmask(SIG_BLOCK, &blocked, NULL);
    int control, pcm, err;
    pid_t pid = start(&control, &pcm, &err);
    if (pid < 0) { note("Cannot start x6100-kiwi helper"); atomic_store(&running, false); return NULL; }
    audio_listen_begin(AUDIO_USER_KIWI);
    bool opened=false, failed=false;
    int old_f=-1, old_m=-1, old_w=-1,old_agc=-1,old_gain=-1,old_threshold=1,old_zoom=-1;
    unsigned char bytes[2049];
    size_t carry=0, msg_len=0;
    char msg[256];
    struct pollfd fds[]={{pcm,POLLIN,0}, {err,POLLIN,0}};
    while (go_on()) {
        int f=atomic_load(&frequency), m=atomic_load(&mode), w=atomic_load(&bandwidth);
        if (f != old_f || m != old_m || w != old_w) {
            char line[80];
            int n=snprintf(line, sizeof(line), "%d %s %d\n", f, modes[m], w);
            ssize_t sent=write(control, line, (size_t)n);
            if (sent == n) { old_f=f; old_m=m; old_w=w; }
            else if (sent >= 0 || (errno != EAGAIN && errno != EINTR)) { failed=true; break; }
        }
        int a=atomic_load(&agc_mode),g=atomic_load(&agc_gain),th=atomic_load(&agc_threshold),z=atomic_load(&wf_zoom);
        if (a!=old_agc || g!=old_gain || th!=old_threshold) {
            char line[80];int n=snprintf(line,sizeof(line),"AGC %s %d %d\n",agc_names[a],th,g);
            if (write(control,line,n)==n) { old_agc=a;old_gain=g;old_threshold=th; }
        }
        if (z!=old_zoom) {
            char line[32];int n=snprintf(line,sizeof(line),"ZOOM %d\n",z);
            if (write(control,line,n)==n) old_zoom=z;
        }
        int ready=poll(fds, 2, 100);
        if (ready < 0) { if (errno == EINTR) continue; failed=true; break; }
        if (fds[1].revents & POLLIN) {
            char chunk[256]; ssize_t n=read(err,chunk,sizeof(chunk));
            for (ssize_t i=0; i<n; i++) {
                if (chunk[i]=='\n') {
                    msg[msg_len]=0;
                    if (!strncmp(msg,"@M ",3)) atomic_store(&meter_tenths,(int)lroundf(strtof(msg+3,NULL)*10));
                    else if (!strncmp(msg,"@W ",3)) atomic_store(&waterfall_bad,true);
                    else note(msg);
                    msg_len=0;
                }
                else if (msg_len<sizeof(msg)-1) msg[msg_len++]=chunk[i];
            }
        }
        if (fds[0].revents & POLLIN) {
            ssize_t n=read(pcm, bytes+carry, sizeof(bytes)-carry);
            if (n <= 0) break;
            size_t total=carry+(size_t)n, count=total/2;
            int16_t samples[1024];
            for (size_t i=0; i<count; i++) samples[i]=(int16_t)((unsigned)bytes[2*i] | (unsigned)bytes[2*i+1]<<8);
            carry=total%2;
            if (carry) bytes[0]=bytes[total-1];
            if (!opened) {
                if (audio_listen_open(AUDIO_USER_KIWI)<0) { note("Audio output unavailable"); failed=true; break; }
                opened=true;
            }
            if (audio_listen_play(AUDIO_USER_KIWI, samples, count, go_on, 1000)<0) break;
        } else if (fds[0].revents & (POLLHUP|POLLERR|POLLNVAL)) break;
    }
    if (!atomic_load(&running)) note("Disconnected");
    else if (!go_on()) note("Stopped: local radio transmitted");
    else if (failed) note("KiwiSDR connection failed");
    else { pthread_mutex_lock(&lock); if (!strncmp(status,"Playing",7) || !strncmp(status,"Connecting",10)) snprintf(status,sizeof(status),"Receiver disconnected"); pthread_mutex_unlock(&lock); }
    close(control); close(pcm); close(err);
    kill(pid,SIGTERM);
    int result=0;
    for (int i=0; i<20; i++) {
        if (waitpid(pid,&result,WNOHANG)==pid) { pid=-1; break; }
        usleep(10000);
    }
    if (pid>0) { kill(pid,SIGKILL); while (waitpid(pid,&result,0)<0 && errno==EINTR) {} }
    audio_listen_end(AUDIO_USER_KIWI);
    atomic_store(&running,false);
    return NULL;
}
static void stop(void) {
    atomic_store(&running,false);
    if (joinable) { pthread_join(worker,NULL); joinable=false; }
}
static void refresh(lv_timer_t *t) {
    (void)t;
    picker_poll();
    if (picking) return;
    int f=atomic_load(&frequency);
    lv_label_set_text_fmt(freq_label,"%d.%06d MHz   %s\nFilter %d Hz   Step %d Hz", f/1000000,f%1000000,
        modes[atomic_load(&mode)],atomic_load(&bandwidth),steps[step_id]);
    lv_label_set_text(server_label, server[0] ? server : "Server not set");
    int meter=atomic_load(&meter_tenths);
    if (atomic_load(&running) && meter!=INT_MIN) {
        if (meter>-730) lv_label_set_text_fmt(frame.head_right,"S9+%d  %.1f dBm",(meter+730)/10,meter/10.0);
        else lv_label_set_text_fmt(frame.head_right,"S%d  %.1f dBm",LV_CLAMP(0,(meter+1270+30)/60,9),meter/10.0);
    } else lv_label_set_text(frame.head_right,KIWI_BUILD_ID);
    waterfall_update();
    pthread_mutex_lock(&lock);
    lv_label_set_text(frame.status,status);
    pthread_mutex_unlock(&lock);
    if (controls) {
        char zoom[48]; int actual=atomic_load(&wf_actual_zoom), requested=atomic_load(&wf_zoom);
        if (actual<0) snprintf(zoom,sizeof(zoom),"Zoom requested %d",requested);
        else if (actual!=requested) snprintf(zoom,sizeof(zoom),"Zoom %d/%d -> %d",actual,atomic_load(&wf_max_zoom),requested);
        else snprintf(zoom,sizeof(zoom),"Zoom %d/%d",actual,atomic_load(&wf_max_zoom));
        if (atomic_load(&agc_mode)==2)
            lv_label_set_text_fmt(frame.status,"AGC OFF | Manual gain %d | %s",atomic_load(&agc_gain),zoom);
        else lv_label_set_text_fmt(frame.status,"AGC %s | Threshold %d dB | Gain AUTO | %s",agc_names[atomic_load(&agc_mode)],atomic_load(&agc_threshold),zoom);
    }
}
static void rotary(int32_t n) {
    if (textarea_window_is_open()) return;
    if (picking) { picker_move(n); return; }
    int64_t next=(int64_t)atomic_load(&frequency)+(int64_t)n*steps[step_id];
    atomic_store(&frequency,(int)(next<0 ? 0 : next>32000000 ? 32000000 : next));
}
static void connect_cb(button_data_t *b) {
    (void)b;
    if (atomic_load(&running)) { stop(); note("Disconnected"); return; }
    stop();
    if (!server[0]) { note("Set a KiwiSDR URL first"); return; }
    if (radio_get_state()!=RADIO_RX || radio_get_ptt() || radio_get_modem()) { note("Return to RX first"); return; }
    note("Connecting...");
    unlink(WF_FILE);wf_sequence=UINT32_MAX;wf_span=0;
    atomic_store(&wf_actual_zoom,-1);atomic_store(&wf_max_zoom,14);
    atomic_store(&waterfall_bad,false);atomic_store(&meter_tenths,INT_MIN);
    memset(wf_pixels,0,sizeof(wf_pixels));lv_obj_invalidate(wf_canvas);
    lv_obj_clear_flag(wf_wait,LV_OBJ_FLAG_HIDDEN);lv_label_set_text(wf_wait,"Waterfall waiting...");
    atomic_store(&running,true);
    if (pthread_create(&worker,NULL,play,NULL)) { atomic_store(&running,false); note("Cannot start audio worker"); }
    else joinable=true;
}
static bool server_ok(void) {
    const char *s=textarea_window_get();
    if (!s || !*s || strlen(s)>=sizeof(server)) return false;
    for (const unsigned char *p=(const unsigned char *)s; *p; p++) if (*p<=32 || *p>126) return false;
    stop();
    if (picking) picker_hide();
    explicit_bzero(kiwi_password,sizeof(kiwi_password));
    snprintf(server,sizeof(server),"%s",s);
    FILE *f=fopen(SERVER_FILE,"w");
    if (f) { fprintf(f,"%s\n",server); fclose(f); }
    note("Server selected; press Connect");
    return true;
}
static void manual_cb(button_data_t *b) {
    (void)b;
    if (textarea_window_is_open()) return;
    /* Leave the whole row to the URL. The example disappears as soon as there is text. */
    textarea_window_open(server_ok,NULL);
    lv_obj_t *field=textarea_window_text();
    lv_obj_set_width(field,0); /* The popup's flex layout supplies the available width. */
    lv_obj_set_style_text_font(field,&sony_28,LV_PART_MAIN);
    lv_textarea_set_placeholder_text(field,"http://host:8073");
    lv_textarea_set_max_length(field,sizeof(server)-1);
    textarea_window_set(server);
    lv_textarea_set_cursor_pos(field,LV_TEXTAREA_CURSOR_LAST);
}
/* Hold Connect/Stop for access; changing settings joins the worker first. */
static bool access_user_ok(void) {
    const char *value=textarea_window_get();
    if (!value || strlen(value)>=sizeof(kiwi_user)) return false;
    for (const unsigned char *c=(const unsigned char *)value;*c;c++)
        if (!( (*c>='A' && *c<='Z') || (*c>='a' && *c<='z') ||
               (*c>='0' && *c<='9') || *c=='/' || *c=='-')) return false;
    FILE *f=fopen(USER_FILE,"w");
    if (!f) { note("Cannot save Kiwi callsign");return false; }
    bool saved=fprintf(f,"%s\n",value)>=0;
    if (fclose(f)) saved=false;
    if (!saved) { note("Cannot save Kiwi callsign");return false; }
    snprintf(kiwi_user,sizeof(kiwi_user),"%s",value);
    note("Kiwi callsign saved; press Connect");return true;
}
static void access_user_cb(button_data_t *b) {
    (void)b;if (textarea_window_is_open()) return;
    stop();
    textarea_window_open_w_label(access_user_ok,NULL,"Call:");
    lv_textarea_set_max_length(textarea_window_text(),sizeof(kiwi_user)-1);
    textarea_window_set(kiwi_user);
}
static bool access_password_ok(void) {
    const char *value=textarea_window_get();
    if (!value || strlen(value)>=sizeof(kiwi_password)) return false;
    for (const unsigned char *c=(const unsigned char *)value;*c;c++)
        if (*c<32 || *c>126) return false;
    explicit_bzero(kiwi_password,sizeof(kiwi_password));
    snprintf(kiwi_password,sizeof(kiwi_password),"%s",value);
    lv_textarea_set_text(textarea_window_text(),"");
    note("Password set for this receiver; press Connect");return true;
}
static bool access_password_cancel(void) {
    lv_textarea_set_text(textarea_window_text(),"");return true;
}
static void access_password_open(bool show) {
    if (textarea_window_is_open()) return;
    stop();
    textarea_window_open_w_label(access_password_ok,access_password_cancel,
                                show ? "Key (show):" : "Key:");
    lv_textarea_set_max_length(textarea_window_text(),sizeof(kiwi_password)-1);
    lv_textarea_set_password_mode(textarea_window_text(),!show);
    lv_textarea_set_password_show_time(textarea_window_text(),0);
    textarea_window_set(kiwi_password);
}
static void access_password_cb(button_data_t *b) { (void)b;access_password_open(false); }
static void access_password_show(button_data_t *b) { (void)b;access_password_open(true); }
static void access_clear_cb(button_data_t *b) {
    (void)b;stop();explicit_bzero(kiwi_password,sizeof(kiwi_password));note("Password cleared");
}
static void access_back_cb(button_data_t *b) {
    (void)b;access_page=false;buttons_load_page(&page);
}
static button_data_t b_access_user={.type=BTN_TEXT,.label="Callsign",.press=access_user_cb};
static button_data_t b_access_password={.type=BTN_TEXT,.label="Password",.press=access_password_cb,.hold=access_password_show};
static button_data_t b_access_clear={.type=BTN_TEXT,.label="Clear key",.press=access_clear_cb};
static button_data_t b_access_back={.type=BTN_TEXT,.label="Back",.press=access_back_cb};
static buttons_page_t access_buttons={.items={&b_access_user,&b_access_password,&b_access_clear,&b_access_back,NULL}};
static void access_cb(button_data_t *b) {
    (void)b;if (textarea_window_is_open()) return;
    controls=false;access_page=true;buttons_load_page(&access_buttons);
    note("Access: Callsign / Password; hold Password to show");
}

static void mode_cb(button_data_t *b) {
    (void)b;
    int m=(atomic_load(&mode)+1)%4;
    atomic_store(&mode,m);
    atomic_store(&bandwidth,m==3 ? 500 : m==2 ? 6000 : 2700);
}
static void step_cb(button_data_t *b) { (void)b; step_id=(step_id+1)%4; }
static void width_cb(button_data_t *b) {
    (void)b;
    int m=atomic_load(&mode), w=atomic_load(&bandwidth);
    atomic_store(&bandwidth,m==3 ? (w==500 ? 1000 : 500) : m==2 ? (w==6000 ? 4000 : 6000) : (w==2700 ? 2400 : w==2400 ? 3000 : 2700));
}
static void server_cb(button_data_t *b) { (void)b; picker_open(); }


static void picker_select(button_data_t *b);
static void picker_fetch(bool force, bool cache_only);
static void picker_order_open(button_data_t *b);
static void picker_refresh(button_data_t *b) { (void)b; picker_fetch(true,false); }
static void picker_page_turn(int direction) {
    if (!receiver_count) return;
    int pages=(receiver_count+DIR_PAGE_ROWS-1)/DIR_PAGE_ROWS;
    int target=((receiver_page+direction+pages)%pages)*DIR_PAGE_ROWS;
    picker_move(target-receiver_sel);
}
static void picker_previous(button_data_t *b) { (void)b; picker_page_turn(-1); }
static void picker_next(button_data_t *b) { (void)b; picker_page_turn(1); }
static void picker_back(button_data_t *b) { (void)b; picker_hide(); }
static button_data_t b_select = {.type=BTN_TEXT, .label="Select", .press=picker_select};
static button_data_t b_refresh = {.type=BTN_TEXT, .label="Refresh/Sort", .press=picker_refresh, .hold=picker_order_open};
static button_data_t b_manual = {.type=BTN_TEXT, .label="Manual URL", .press=manual_cb};
static button_data_t b_previous = {.type=BTN_TEXT, .label="Page -/+", .press=picker_previous, .hold=picker_next};
static button_data_t b_back = {.type=BTN_TEXT, .label="Back", .press=picker_back};
static buttons_page_t picker_page = {.items={&b_select,&b_refresh,&b_manual,&b_previous,&b_back}};

static void picker_order_close(button_data_t *b) {
    (void)b;
    picker_order_menu=false;
    buttons_load_page(&picker_page);
    if (receiver_count) lv_label_set_text_fmt(frame.status,"%s | %s",directory_origin,directory_state);
    else lv_label_set_text(frame.status,"Directory unavailable. Refresh or Manual URL.");
}
static void picker_apply_order(picker_order_t order) {
    picker_order=order;
    picker_order_close(NULL);
    picker_fetch(false,true);
}
static void picker_order_near(button_data_t *b) { (void)b; picker_apply_order(ORDER_NEAR); }
static void picker_order_snr(button_data_t *b) { (void)b; picker_apply_order(ORDER_SNR); }
static bool picker_locator_ok(void) {
    const char *grid=textarea_window_get();
    if (!grid || !qth_grid_check(grid)) {
        lv_label_set_text(frame.status,"Invalid locator. Example: IO91 or IO91wm");
        return false;
    }
    snprintf(picker_locator,sizeof(picker_locator),"%s",grid);
    picker_apply_order(ORDER_LOCATOR);
    return true;
}
static void picker_order_locator(button_data_t *b) {
    (void)b;
    if (textarea_window_is_open()) return;
    textarea_window_open_w_label(picker_locator_ok,NULL,"Locator:");
    lv_textarea_set_placeholder_text(textarea_window_text(),"IO91wm");
    lv_textarea_set_accepted_chars(textarea_window_text(),"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789");
    lv_textarea_set_max_length(textarea_window_text(),sizeof(picker_locator)-1);
    textarea_window_set(picker_locator);
}
static button_data_t b_order_near={.type=BTN_TEXT,.label="Near me",.press=picker_order_near};
static button_data_t b_order_snr={.type=BTN_TEXT,.label="SNR",.press=picker_order_snr};
static button_data_t b_order_locator={.type=BTN_TEXT,.label="Locator",.press=picker_order_locator};
static button_data_t b_order_back={.type=BTN_TEXT,.label="Back",.press=picker_order_close};
static buttons_page_t picker_order_page={.items={&b_order_near,&b_order_snr,&b_order_locator,NULL,&b_order_back}};
static void picker_order_open(button_data_t *b) {
    (void)b;
    if (directory_pid>0 || textarea_window_is_open()) return;
    picker_order_menu=true;
    buttons_load_page(&picker_order_page);
    lv_label_set_text(frame.status,"Sort: near me, highest SNR, or distance to a locator");
}

static void picker_cancel(void) {
    if (directory_pid <= 0) return;
    kill(directory_pid,SIGTERM);
    for (int i=0;i<20;i++) {
        if (waitpid(directory_pid,NULL,WNOHANG)==directory_pid) { directory_pid=-1; return; }
        usleep(10000);
    }
    kill(directory_pid,SIGKILL);
    while (waitpid(directory_pid,NULL,0)<0 && errno==EINTR) {}
    directory_pid=-1;
}
static void picker_move(int32_t n) {
    if (!receiver_count || !receiver_table) return;
    receiver_sel=(int)(((int64_t)receiver_sel+n)%receiver_count);
    if (receiver_sel<0) receiver_sel+=receiver_count;
    int new_page=receiver_sel/DIR_PAGE_ROWS;
    if (new_page!=receiver_page) { receiver_page=new_page;picker_fill();return; }
    int local_row=receiver_sel%DIR_PAGE_ROWS;
    lv_table_t *t=(lv_table_t *)receiver_table;
    lv_coord_t y=0;
    for (int i=0;i<local_row;i++) y+=t->row_h[i];
    lv_coord_t top=y-lv_obj_get_scroll_y(receiver_table);
    if (top<0) lv_obj_scroll_to_y(receiver_table,y,LV_ANIM_OFF);
    else if (top+t->row_h[local_row]>lv_obj_get_height(receiver_table))
        lv_obj_scroll_to_y(receiver_table,y+t->row_h[local_row]-lv_obj_get_height(receiver_table),LV_ANIM_OFF);
    lv_obj_invalidate(receiver_table);
}
static void picker_draw(lv_event_t *e) {
    lv_obj_draw_part_dsc_t *d=lv_event_get_draw_part_dsc(e);
    if (d->part!=LV_PART_ITEMS || !receiver_count || (int)(d->id/2)!=receiver_sel%DIR_PAGE_ROWS) return;
    d->rect_dsc->bg_opa=LV_OPA_COVER;
    d->rect_dsc->bg_color=TC(sel_bg);
    d->label_dsc->color=TC(sel_text);
}
static void picker_fill(void) {
    int visible=LV_MIN(DIR_PAGE_ROWS,receiver_count-receiver_page*DIR_PAGE_ROWS);
    lv_table_set_row_cnt(receiver_table,visible>0 ? visible : 1);
    if (visible<=0) {
        lv_table_set_cell_value(receiver_table,0,0,directory_pid>0 ? "Loading public receivers..." : "No directory; use Manual URL or Refresh");
        lv_table_set_cell_value(receiver_table,0,1,"");
    }
    for (int row=0;row<visible;row++) {
        int i=receiver_page*DIR_PAGE_ROWS+row;
        lv_table_set_cell_value_fmt(receiver_table,row,0,"%s\n%s",receivers[i].name,receivers[i].location);
        if (picker_order==ORDER_SNR && receivers[i].snr>=0)
            lv_table_set_cell_value_fmt(receiver_table,row,1,"%d dB\n%d/%d",receivers[i].snr,receivers[i].users,receivers[i].capacity);
        else if (picker_order==ORDER_SNR)
            lv_table_set_cell_value_fmt(receiver_table,row,1,"? dB\n%d/%d",receivers[i].users,receivers[i].capacity);
        else if (receivers[i].km>=0)
            lv_table_set_cell_value_fmt(receiver_table,row,1,"%d km\n%d/%d",receivers[i].km,receivers[i].users,receivers[i].capacity);
        else lv_table_set_cell_value_fmt(receiver_table,row,1,"? km\n%d/%d",receivers[i].users,receivers[i].capacity);
    }
    lv_label_set_text_fmt(frame.head_right,"%d | %d/%d",receiver_count,receiver_page+1,LV_MAX(1,(receiver_count+DIR_PAGE_ROWS-1)/DIR_PAGE_ROWS));
    lv_obj_scroll_to_y(receiver_table,0,LV_ANIM_OFF);
    picker_move(0);
}
static void picker_poll(void) {
    if (!picking || directory_pid<=0) return;
    int status_code;
    pid_t pid=waitpid(directory_pid,&status_code,WNOHANG);
    if (pid==0) return;
    directory_pid=-1;
    receiver_count=0;receiver_sel=0;receiver_page=0;
    if (pid>0 && WIFEXITED(status_code) && WEXITSTATUS(status_code)==0) {
        FILE *f=fopen(DIR_OUT,"r");char line[1024];
        if (f) {
            while (receiver_count<DIR_MAX && fgets(line,sizeof(line),f)) {
                line[strcspn(line,"\r\n")]=0;
                if (line[0]=='#') { snprintf(directory_state,sizeof(directory_state),"%.90s",line+2);continue; }
                char *save,*parts[7];int n=0;
                for (char *p=strtok_r(line,"\t",&save);p && n<7;p=strtok_r(NULL,"\t",&save)) parts[n++]=p;
                if (n<6) continue;
                int i=receiver_count++;
                receivers[i].km=atoi(parts[0]);receivers[i].users=atoi(parts[1]);receivers[i].capacity=atoi(parts[2]);
                receivers[i].snr=n==7 && strcmp(parts[6],"-") ? atoi(parts[6]) : -1;
                snprintf(receivers[i].name,sizeof(receivers[i].name),"%s",parts[3]);
                snprintf(receivers[i].location,sizeof(receivers[i].location),"%s",parts[4]);
                snprintf(receivers[i].url,sizeof(receivers[i].url),"%s",parts[5]);
            }
            fclose(f);
        }
    }
    picker_fill();
    if (receiver_count) lv_label_set_text_fmt(frame.status,"%s | %s",directory_origin,directory_state);
    else lv_label_set_text(frame.status,"Directory unavailable. Refresh or Manual URL.");
}
static void picker_fetch(bool force, bool cache_only) {
    if (directory_pid>0) return;
    char lat_s[32]="-",lon_s[32]="-";double lat,lon;const char *source;
    if (picker_order==ORDER_LOCATOR) {
        qth_str_to_pos(picker_locator,&lat,&lon);
        snprintf(lat_s,sizeof(lat_s),"%.6f",lat);snprintf(lon_s,sizeof(lon_s),"%.6f",lon);
        snprintf(directory_origin,sizeof(directory_origin),"Distance to %s",picker_locator);
    } else {
        bool have_position=station_position(&lat,&lon,&source);
        if (have_position) {
            snprintf(lat_s,sizeof(lat_s),"%.6f",lat);snprintf(lon_s,sizeof(lon_s),"%.6f",lon);
        }
        if (picker_order==ORDER_SNR) snprintf(directory_origin,sizeof(directory_origin),"Directory SNR (broadband)");
        else if (have_position) snprintf(directory_origin,sizeof(directory_origin),"From %.3f, %.3f (%s)",lat,lon,source);
        else snprintf(directory_origin,sizeof(directory_origin),"No QTH/GPS: distances unknown");
    }
    const char *title=picker_order==ORDER_LOCATOR ? "KiwiSDR - distance to locator" :
                      picker_order==ORDER_SNR ? "KiwiSDR - highest SNR" : "KiwiSDR - nearby receivers";
    lv_label_set_text(frame.head_left,title);
    char *args[]={HELPER,"--servers",lat_s,lon_s,DIR_CACHE,DIR_OUT,"--order",
                  picker_order==ORDER_SNR ? "snr" : "distance",
                  force ? "--refresh" : cache_only ? "--cache-only" : NULL,NULL};
    posix_spawn_file_actions_t fa;posix_spawn_file_actions_init(&fa);
    posix_spawn_file_actions_addopen(&fa,STDIN_FILENO,"/dev/null",O_RDONLY,0);
    posix_spawn_file_actions_addopen(&fa,STDERR_FILENO,DIR_LOG,O_WRONLY|O_CREAT|O_TRUNC,0600);
    posix_spawn_file_actions_adddup2(&fa,STDERR_FILENO,STDOUT_FILENO);
    posix_spawnattr_t attr;posix_spawnattr_init(&attr);
    sigset_t empty,dfl;sigemptyset(&empty);sigemptyset(&dfl);sigaddset(&dfl,SIGTERM);
    posix_spawnattr_setsigmask(&attr,&empty);posix_spawnattr_setsigdefault(&attr,&dfl);
    posix_spawnattr_setflags(&attr,POSIX_SPAWN_SETSIGMASK|POSIX_SPAWN_SETSIGDEF);
    int rc=posix_spawn(&directory_pid,HELPER,&fa,&attr,args,environ);
    posix_spawn_file_actions_destroy(&fa);posix_spawnattr_destroy(&attr);
    if (rc) directory_pid=-1;
    receiver_count=0;receiver_sel=0;receiver_page=0;directory_state[0]=0;
    picker_fill();
    lv_label_set_text(frame.status,rc ? "Cannot start directory helper; use Manual URL" : "Loading directory; position stays on this radio");
}
static void picker_select(button_data_t *b) {
    (void)b;
    if (!receiver_count || picker_order_menu) return;
    stop();
    explicit_bzero(kiwi_password,sizeof(kiwi_password));
    snprintf(server,sizeof(server),"%s",receivers[receiver_sel].url);
    FILE *f=fopen(SERVER_FILE,"w");if (f) { fprintf(f,"%s\n",server);fclose(f); }
    picker_hide();note("Server selected; press Connect");
}
static void picker_click(lv_event_t *e) {
    (void)e;uint16_t row,col;
    lv_table_get_selected_cell(receiver_table,&row,&col);
    if (row==LV_TABLE_CELL_NONE || row>=receiver_count) return;
    receiver_sel=receiver_page*DIR_PAGE_ROWS+row;
    if (receiver_sel<receiver_count) picker_select(NULL);
}
static void picker_open(void) {
    if (picking || textarea_window_is_open()) return;
    controls=false;
    picking=true;
    lv_obj_add_flag(wf_canvas,LV_OBJ_FLAG_HIDDEN);lv_obj_add_flag(wf_scale,LV_OBJ_FLAG_HIDDEN);
    lv_obj_add_flag(server_label,LV_OBJ_FLAG_HIDDEN);lv_obj_add_flag(freq_label,LV_OBJ_FLAG_HIDDEN);lv_obj_add_flag(hint_label,LV_OBJ_FLAG_HIDDEN);
    lv_label_set_text(frame.head_left,"KiwiSDR - nearby receivers");
    receiver_table=lv_table_create(dialog.obj);
    lv_obj_set_pos(receiver_table,12,60);lv_obj_set_size(receiver_table,DIALOG_W-24,DIALOG_H-104);
    lv_obj_set_style_text_font(receiver_table,&sony_20,LV_PART_ITEMS);
    lv_obj_set_style_pad_ver(receiver_table,3,LV_PART_ITEMS);
    lv_obj_set_scroll_dir(receiver_table,LV_DIR_VER);
    lv_obj_set_style_bg_color(receiver_table,TC(chip),LV_PART_MAIN);
    lv_obj_set_style_bg_color(receiver_table,TC(chip),LV_PART_ITEMS);
    lv_obj_set_style_text_color(receiver_table,TC(text),LV_PART_ITEMS);
    lv_table_set_col_cnt(receiver_table,2);
    lv_table_set_col_width(receiver_table,0,DIALOG_W-154);lv_table_set_col_width(receiver_table,1,110);
    lv_obj_add_event_cb(receiver_table,picker_draw,LV_EVENT_DRAW_PART_BEGIN,NULL);
    lv_obj_add_event_cb(receiver_table,picker_click,LV_EVENT_CLICKED,NULL);
    buttons_load_page(&picker_page);
    picker_fetch(false,false);
}
static void picker_hide(void) {
    picker_cancel();
    if (receiver_table) { lv_obj_del(receiver_table);receiver_table=NULL; }
    picking=false;picker_order_menu=false;
    lv_obj_clear_flag(wf_canvas,LV_OBJ_FLAG_HIDDEN);lv_obj_clear_flag(wf_scale,LV_OBJ_FLAG_HIDDEN);
    lv_obj_clear_flag(server_label,LV_OBJ_FLAG_HIDDEN);lv_obj_clear_flag(freq_label,LV_OBJ_FLAG_HIDDEN);lv_obj_clear_flag(hint_label,LV_OBJ_FLAG_HIDDEN);
    lv_label_set_text(frame.head_left,"KiwiSDR - remote receiver");lv_label_set_text(frame.head_right,KIWI_BUILD_ID);
    buttons_load_page(&page);
}


static int edit_kind;
static bool control_ok(void) {
    const char *text=textarea_window_get();char *end;
    double n=strtod(text,&end);
    if (!text[0] || *end || !isfinite(n)) return false;
    if (edit_kind==0) {
        if (n<0 || n>32) return false;
        atomic_store(&frequency,(int)llround(n*1000000));
    } else if (edit_kind==1) {
        if (n<0 || n>100) return false;
        atomic_store(&agc_gain,(int)n);
    } else {
        if (n<-120 || n>0) return false;
        atomic_store(&agc_threshold,(int)n);
    }
    return true;
}
static void control_edit(int kind) {
    if (textarea_window_is_open()) return;
    edit_kind=kind;char text[48];
    if (kind==0) snprintf(text,sizeof(text),"%.6f",atomic_load(&frequency)/1000000.0);
    else snprintf(text,sizeof(text),"%d",kind==1 ? atomic_load(&agc_gain) : atomic_load(&agc_threshold));
    textarea_window_open_w_label(control_ok,NULL,kind==0 ? "Remote frequency MHz" : kind==1 ? "Manual gain 0..100 (AGC off)" : "AGC threshold -120..0 dB");
    textarea_window_set(text);
}
static void frequency_cb(button_data_t *b) { (void)b;control_edit(0); }
static void frequency_click(lv_event_t *e) { (void)e;frequency_cb(NULL); }
static void gain_cb(button_data_t *b) { (void)b;control_edit(1); }
static void threshold_cb(button_data_t *b) { (void)b;control_edit(2); }
static void agc_cb(button_data_t *b) { (void)b;atomic_store(&agc_mode,(atomic_load(&agc_mode)+1)%3); }
static void zoom_cb(button_data_t *b) { (void)b;atomic_store(&wf_zoom,(atomic_load(&wf_zoom)+1)%(atomic_load(&wf_max_zoom)+1)); }
static void zoom_out_cb(button_data_t *b) { (void)b;atomic_store(&wf_zoom,(atomic_load(&wf_zoom)+atomic_load(&wf_max_zoom))%(atomic_load(&wf_max_zoom)+1)); }
static void controls_back(button_data_t *b) { (void)b;controls=false;buttons_load_page(&page); }
static button_data_t b_agc={.type=BTN_TEXT,.label="AGC",.press=agc_cb,.hold=threshold_cb};
static button_data_t b_gain={.type=BTN_TEXT,.label="Gain",.press=gain_cb};
static button_data_t b_zoom={.type=BTN_TEXT,.label="Zoom",.press=zoom_cb,.hold=zoom_out_cb};
static button_data_t b_tune={.type=BTN_TEXT,.label="Step/Freq",.press=step_cb,.hold=frequency_cb};
static button_data_t b_controls_back={.type=BTN_TEXT,.label="Back",.press=controls_back};
static buttons_page_t controls_page={.items={&b_agc,&b_gain,&b_zoom,&b_tune,&b_controls_back}};
static void controls_cb(button_data_t *b) { (void)b;controls=true;buttons_load_page(&controls_page); }
static uint32_t read_le32(const unsigned char *p) {
    return (uint32_t)p[0] | (uint32_t)p[1]<<8 | (uint32_t)p[2]<<16 | (uint32_t)p[3]<<24;
}
static void waterfall_update(void) {
    if (!wf_canvas || !atomic_load(&running)) return;
    if (atomic_load(&waterfall_bad)) {
        lv_label_set_text(wf_wait,"Waterfall unavailable; audio continues");lv_obj_clear_flag(wf_wait,LV_OBJ_FLAG_HIDDEN);
    }
    FILE *f=fopen(WF_FILE,"rb");unsigned char data[1048];
    if (!f) return;
    size_t n=fread(data,1,sizeof(data),f);fclose(f);
    if (n!=sizeof(data) || memcmp(data,"KWF3",4)) return;
    uint32_t seq=read_le32(data+4),start=read_le32(data+8),span=read_le32(data+12);
    uint32_t actual=read_le32(data+16), maximum=read_le32(data+20);
    if (!span || actual>maximum || maximum>14) return;
    atomic_store(&wf_actual_zoom,actual);atomic_store(&wf_max_zoom,maximum);
    if (atomic_load(&wf_zoom)>(int)maximum) atomic_store(&wf_zoom,maximum);
    if (seq!=wf_sequence) {
        if (start!=wf_start || span!=wf_span) memset(wf_pixels,0,sizeof(wf_pixels));
        wf_sequence=seq;wf_start=start;wf_span=span;
        memmove(wf_pixels+WF_W,wf_pixels,(wf_height-1)*WF_W*sizeof(lv_color_t));
        for (int x=0;x<WF_W;x++) {
            int v=data[24+x*1024/WF_W],red,green,blue;
            if (v<85) { red=0;green=v*2;blue=30+v*2; }
            else if (v<170) { red=(v-85)*3;green=170+(v-85);blue=200-(v-85)*2; }
            else { red=255;green=255-(v-170)*3;blue=0; }
            wf_pixels[x]=lv_color_make(LV_CLAMP(0,red,255),LV_CLAMP(0,green,255),LV_CLAMP(0,blue,255));
        }
        lv_obj_add_flag(wf_wait,LV_OBJ_FLAG_HIDDEN);lv_obj_invalidate(wf_canvas);
        lv_label_set_text_fmt(wf_scale,"%.4f     %.4f     %.4f MHz",start/1e6,(start+span/2)/1e6,(start+span)/1e6);
    }
    int64_t delta=(int64_t)atomic_load(&frequency)-wf_start;
    if (delta>=0 && delta<=(int64_t)wf_span) {
        lv_obj_clear_flag(wf_cursor,LV_OBJ_FLAG_HIDDEN);lv_obj_set_pos(wf_cursor,(int)(delta*(WF_W-1)/wf_span),0);
    } else lv_obj_add_flag(wf_cursor,LV_OBJ_FLAG_HIDDEN);
}
static void waterfall_click(lv_event_t *e) {
    (void)e;
    if (!wf_span || !lv_indev_get_act()) return;
    lv_point_t p;lv_area_t a;lv_indev_get_point(lv_indev_get_act(),&p);lv_obj_get_coords(wf_canvas,&a);
    int x=LV_CLAMP(0,p.x-a.x1,WF_W-1);
    uint64_t hz=(uint64_t)wf_start+(uint64_t)x*wf_span/(WF_W-1);
    if (hz<=32000000) atomic_store(&frequency,(int)hz);
}

static void keys(lv_event_t *e) {
    if (lv_event_get_code(e)!=LV_EVENT_KEY) return;
    uint32_t key=lv_event_get_key(e);
    if (picking) {
        switch (key) {
        case LV_KEY_ESC: if (picker_order_menu) picker_order_close(NULL); else picker_hide(); return;
        case LV_KEY_UP: case LV_KEY_LEFT: picker_move(-1); return;
        case LV_KEY_DOWN: case LV_KEY_RIGHT: picker_move(1); return;
        case LV_KEY_ENTER: picker_select(NULL); return;
        default: break;
        }
    }
    switch (key) {
    case LV_KEY_ESC: if (access_page) { access_back_cb(NULL); } else if (controls) { controls=false;buttons_load_page(&page); } else dialog_destruct(); break;
    case KEY_VOL_LEFT_EDIT: case KEY_VOL_LEFT_SELECT: radio_change_vol(-1); break;
    case KEY_VOL_RIGHT_EDIT: case KEY_VOL_RIGHT_SELECT: radio_change_vol(1); break;
    default: break;
    }
}
static void construct(lv_obj_t *parent) {
    controls=false;access_page=false;picker_order=ORDER_NEAR;picker_locator[0]=0;wf_span=0;wf_sequence=UINT32_MAX;
    atomic_store(&wf_actual_zoom,-1);atomic_store(&wf_max_zoom,14);
    FILE *f=fopen(SERVER_FILE,"r");
    if (f) { if (fgets(server,sizeof(server),f)) server[strcspn(server,"\r\n")]=0; fclose(f); }
    snprintf(kiwi_user,sizeof(kiwi_user),"%.32s",params.callsign.x);
    f=fopen(USER_FILE,"r");
    if (f) { if (fgets(kiwi_user,sizeof(kiwi_user),f)) kiwi_user[strcspn(kiwi_user,"\r\n")]=0;fclose(f); }
    explicit_bzero(kiwi_password,sizeof(kiwi_password));
    dialog.obj=dialog_init(parent);
    dsp_set_waterfall_enabled(false);dsp_set_spectrum_enabled(false);
    lv_obj_set_style_bg_color(dialog.obj,TC(panel),0);
    lv_obj_set_style_bg_opa(dialog.obj,LV_OPA_COVER,0);
    app_frame_create(&frame,dialog.obj);
    lv_label_set_text(frame.head_left,"KiwiSDR - remote receiver");
    lv_label_set_text(frame.head_right,KIWI_BUILD_ID);
    server_label=lv_label_create(dialog.obj);
    lv_obj_set_pos(server_label,20,46); lv_obj_set_width(server_label,DIALOG_W-40);
    lv_obj_set_style_text_font(server_label,&sony_18,0);
    lv_obj_set_height(server_label,22);lv_label_set_long_mode(server_label,LV_LABEL_LONG_SCROLL_CIRCULAR);
    freq_label=lv_label_create(dialog.obj);
    lv_obj_set_pos(freq_label,20,72); lv_obj_set_width(freq_label,DIALOG_W-40);
    lv_obj_set_style_text_font(freq_label,&sony_22,0);
    lv_obj_add_flag(freq_label,LV_OBJ_FLAG_CLICKABLE);lv_obj_add_event_cb(freq_label,frequency_click,LV_EVENT_CLICKED,NULL);
    hint_label=lv_label_create(dialog.obj);
    lv_label_set_text(hint_label,"");
    lv_obj_set_pos(hint_label,20,220); lv_obj_set_style_text_font(hint_label,&sony_22,0);
    lv_group_add_obj(keyboard_group,dialog.obj);
    lv_obj_add_event_cb(dialog.obj,keys,LV_EVENT_KEY,NULL);
    lv_group_focus_obj(dialog.obj); lv_group_set_editing(keyboard_group,true);
    wf_scale=lv_label_create(dialog.obj);lv_obj_set_pos(wf_scale,20,121);
    lv_obj_set_style_text_font(wf_scale,&sony_14,0);lv_label_set_text(wf_scale,"Touch waterfall to tune | Controls: AGC / zoom");
    wf_height=LV_CLAMP(32,DIALOG_H-182,WF_H_MAX);
    wf_canvas=lv_canvas_create(dialog.obj);lv_obj_set_pos(wf_canvas,20,142);
    lv_canvas_set_buffer(wf_canvas,wf_pixels,WF_W,wf_height,LV_IMG_CF_TRUE_COLOR);
    memset(wf_pixels,0,sizeof(wf_pixels));
    lv_obj_add_flag(wf_canvas,LV_OBJ_FLAG_CLICKABLE);lv_obj_clear_flag(wf_canvas,LV_OBJ_FLAG_SCROLLABLE);
    lv_obj_add_event_cb(wf_canvas,waterfall_click,LV_EVENT_CLICKED,NULL);
    wf_cursor=lv_obj_create(wf_canvas);lv_obj_set_size(wf_cursor,1,wf_height);
    lv_obj_set_style_bg_color(wf_cursor,lv_color_white(),0);lv_obj_set_style_bg_opa(wf_cursor,120,0);
    lv_obj_set_style_border_width(wf_cursor,0,0);lv_obj_clear_flag(wf_cursor,LV_OBJ_FLAG_CLICKABLE);
    wf_wait=lv_label_create(wf_canvas);lv_label_set_text(wf_wait,"Waterfall: connect to a receiver");
    lv_obj_set_pos(wf_wait,8,8);lv_obj_set_style_text_font(wf_wait,&sony_18,0);
    timer=lv_timer_create(refresh,150,NULL);
    refresh(NULL);
}
static void destruct(void) {
    if (textarea_window_is_open()) textarea_window_cancel();
    if (picking) picker_hide();
    stop();
    explicit_bzero(kiwi_password,sizeof(kiwi_password));
    lv_timer_del(timer); timer=NULL;
    lv_group_remove_obj(dialog.obj);
    dsp_set_waterfall_enabled(true);dsp_set_spectrum_enabled(true);
}
