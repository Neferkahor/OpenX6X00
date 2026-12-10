# KiwiSDR receiver app

APP > KiwiSDR receives a remote KiwiSDR's audio and waterfall through the radio's
speaker or headphones. The remote dial is independent of the local RF VFO.
It uses the same board abstraction for X6100 and X6200. It never requests local
transmission; local TX/PTT or a local modem stops the remote listening session.

## Controls

| Control | Action | Hold |
| --- | --- | --- |
| Connect/Stop | Start or stop the selected receiver | Callsign/password menu |
| Servers | Cached public receiver directory | Manual receiver URL |
| Mode | USB, LSB, AM, CW | |
| Controls | AGC, gain, waterfall zoom and step/frequency menu | Cycle tuning step |
| Filter | Cycle the current mode's filter width | |
| Main dial | Tune the remote receiver, or move through the directory | |
| Waterfall | Touch to tune the remote receiver | |
| VOL | Existing local audio volume control | |
| Exit | Stop the helper and release listener audio | |

In Controls, hold AGC to edit its threshold; hold Zoom to zoom out; hold Step/Freq
to enter a remote frequency. In Servers, hold Page -/+ for the next page. Hold Refresh/Sort to choose
**Near me**, **SNR** (highest first), or **Locator** (nearest to the centre of a
Maidenhead locator of 2, 4, 6 or 8 characters). The active order is in the list
heading. SNR mode uses the directory's broadband SNR snapshot, not a live
measurement or a score for the tuned frequency. Unknown scores are last;
ties use distance when available. Tap Refresh/Sort to refresh the directory.
Frequency, gain and threshold editors suppress dial changes while open.

The URL and callsign are saved separately in BOARD_DATA (`/mnt` on the radios),
as `kiwi_server` and `kiwi_user`. The callsign initially comes from the radio's
configuration. The password stays in memory and travels to the helper through
an inherited pipe, not argv, the environment or a file. Changing receiver,
Clear key, or leaving the app clears it. Stop retains it for retrying the same
receiver. Use the receiver's listener password, not its administration password.
Hold Password to edit with visible text; otherwise input is masked.

## Connections

`http://host:8073`, DDNS names, `https://host`, `ws://host` and `wss://host` are
accepted. Default ports are 80 for HTTP/WS and 443 for HTTPS/WSS; explicit ports
are preserved. IPv6 literals need brackets. Use a receiver's base URL, optionally
with a reverse proxy path prefix. URL credentials, query parameters and fragments
are rejected; enter a listener password through the app instead. The manual
editor gives the URL the full row, shows an example only when empty, and accepts
up to 255 ASCII characters. A saved address opens with the cursor at the end so
you can immediately edit its port or path.

Both audio (SND) and waterfall (W/F) follow up to five HTTP redirects, including
port and hostname changes used by the Kiwi proxy service. Redirect loops and
missing Location headers produce errors. A target ending in `/`, or with no
path, is treated as a new receiver base and retains the stream/session suffix;
other Location paths are requested as given. HTTP 400/404 on the legacy route
allows one retry using `/ws/kiwi/` under the same prefix. Host and Origin are
updated to match each target. TLS verifies certificates and hostnames against
the system CA store; an HTTPS-to-HTTP downgrade is rejected. HTTP status errors
are reported separately from malformed HTTP 101 upgrade headers.

This is direct TCP/TLS to the receiver or its reverse proxy. It does not implement
HTTP CONNECT/SOCKS outbound proxies, web login/cookies, or HTTP Basic authentication.
The server/proxy must permit WebSocket upgrades and expose a Kiwi-compatible route.
There is no automatic reconnect loop. A failed waterfall can leave audio running.

## Directory and data

The optional directory is downloaded from `https://cdn.aethersdr.com/kiwi.json`
and cached in `BOARD_DATA/kiwi_directory.json`. Refresh fetches it explicitly;
manual URL entry remains available without it. Distances are calculated locally
from the station position or entered locator; neither is sent to the directory.
Changing sort reuses the on-radio cache and does not connect to any receiver.
The directory provider and selected receiver receive normal network connection
metadata. Availability/user counts are directory snapshots, not reservations.

## Implementation

- `src/dialog_kiwi.c`: LVGL UI, private tuning state, helper lifecycle and PCM
  playback through `AUDIO_USER_KIWI` and the existing audio listener ownership rules.
- `rootfs/usr/sbin/x6100-kiwi`: Python 3 standard library only. WebSocket masking,
  fragmentation, ping/pong, Kiwi keepalive, access negotiation, uncompressed PCM,
  resampling to mono 44100 Hz and waterfall snapshots. It does not access RF/CAT/PTT.
- The image's rootfs overlay installs the executable helper; the host build uses
  it directly from the source tree. No personal updater or precompiled GUI is needed.

## Validation

From the repository root:

```sh
make -C tools/kiwi
make -C tools/audio_owner
make -C tools/apps_hide
```

Python tests use loopback receivers, including HTTP/TLS redirects, access control,
audio and waterfall. TLS tests require the `openssl` command. The model tests
compile production RX-gate/dial functions with both board configurations and
require a host C compiler. They do not build the complete GUI or run ARM code.
No public receivers are occupied by this test suite.

Earlier experimental audio/tuning was reported working on a physical X6100 in
issue #459. The complete feature and latest proxy fix still need physical testing
on both models, including audio/cascade with the actual proxy endpoints. Offline
transport tests do not establish live receiver availability or hardware operation.
