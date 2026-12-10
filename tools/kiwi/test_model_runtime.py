"""Compile the production Kiwi RX gate, geometry and dial handler for both board configurations."""
from pathlib import Path
import subprocess,tempfile,unittest
ROOT=Path(__file__).resolve().parents[2]

def function(source,signature):
 start=source.index(signature);pos=source.index('{',start);depth=1;end=pos+1
 while depth:
  depth+=(source[end]=='{')-(source[end]=='}');end+=1
 return source[start:end]

class ModelRuntimeTests(unittest.TestCase):
 def test_model_rx_gates_and_private_dial(self):
  source=(ROOT/'src/dialog_kiwi.c').read_text()
  gate=function(source,'static bool go_on(void) {')
  dial=function(source,'static void rotary(int32_t n) {')
  harness='''#include <assert.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdatomic.h>
#include "board.h"
static atomic_bool running;
static int state,ptt,modem;
#define RADIO_RX 0
static int radio_get_state(void){return state;}
static int radio_get_ptt(void){return ptt;}
static int radio_get_modem(void){return modem;}
static bool editing,picking;
static bool textarea_window_is_open(void){return editing;}
static int picked;
static void picker_move(int32_t n){picked+=n;}
static atomic_int frequency=7100000;
static int steps[]={10,100,1000,10000},step_id=1;
'''+gate+'\n'+dial+'''
int main(void){
 assert(BOARD_DISP_W==800 && BOARD_DISP_H==480);
 running=true;assert(go_on());
 state=1;assert(!go_on());state=0;
 ptt=1;assert(!go_on());ptt=0;
 modem=1;assert(!go_on());modem=0;
 running=false;assert(!go_on());
 rotary(3);assert(frequency==7100300);
 editing=true;rotary(4);assert(frequency==7100300);editing=false;
 picking=true;rotary(2);assert(picked==2 && frequency==7100300);picking=false;
 rotary(INT32_MAX);assert(frequency==32000000);
 rotary(INT32_MIN);assert(frequency==0);
 return 0;
}'''
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'gate.c').write_text(harness)
   for model in ('x6100','x6200'):
    args=['cc','-std=c11','-Wall','-Wextra','-Werror','-I',str(ROOT/'src')]
    if model=='x6200':args+=['-DBOARD_X6200=1']
    subprocess.run(args+[str(p/'gate.c'),'-o',str(p/model)],check=True)
    subprocess.run([str(p/model)],check=True)
