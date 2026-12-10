# Current manual release: KiwiSDR 4.1.2

See [instructions for both models](LEEME-KIWI4.1.2.md) and [release notes](RELEASE-NOTES-4.1.2.md). The previous release is documented below.

# KiwiSDR 4.1.1 — manual experimental release

Based on official OpenX6X00 0.3.14 (8b190f0). Separate packages for X6100 and X6200.
This release reuses the already built, model-specific Kiwi4.1 ARM GUI byte for byte,
with the corrected Python connection helper and app-version 0.3.14-kiwi4.1.1.
The GUI label remains Kiwi4.1; its compile-time banner is retained in these sources.
The branch feature/kiwisdr-client is separate development rebased on upstream main;
its newer base is not the source of these downloadable binaries.

## Install
Use only the ZIP for your radio. Extract it and follow its LEEME.md, using the
included NEW install_partial.py. Preflight first, then --install. Supported exact
bases and checksums are in each package manifest. Official 0.3.14 and the original
Kiwi4.1 build of the same model are accepted; X6100 also accepts listed older
personal Kiwi builds. Unknown or modified bases and the other model are rejected.
Do not use the official GUI update button to install this personal package.

These are unsigned personal packages. The installer uses the original updater,
creates /mnt/update/allow-unsigned temporarily only if needed and removes that
exception after the install. It does not change the official update repository,
public signing key, bootloader, kernel or control libraries. A power cut can
interrupt cleanup; keep a backup of the card. The next official GUI update may
replace KiwiSDR. This is a manual distribution, not an automatic update channel.

## Recovery
/usr/sbin/x6100-update rollback

The updater keeps only the immediately previous installation. The name is also
x6100-update on X6200. Use a card backup for complete recovery if needed.

## Checks and limitations
53 host tests passed, including HTTP/TLS loopback redirects, authentication,
audio/cascade and model gates. Each delivered ZIP has SHA256SUMS and test notes.
Package hashes and payloads were validated, the real previous Kiwi4.1 payload
passed preflight, and the other model was rejected. No physical radio or live
Joan proxy test of this exact fix was performed. Earlier X6100 audio/tuning was
reported in issue #459. Do not equate offline tests with hardware validation.

## Reproduction
The tools/kiwi/build_partial.sh script builds a GUI with a matching SDK and a
signed official baseline. For byte-identical GUI reuse from the original Kiwi4.1
package, build_connection_hotfix.py validates and repackages the original GUI
with this helper. The downloaded ZIPs contain that latter result.
