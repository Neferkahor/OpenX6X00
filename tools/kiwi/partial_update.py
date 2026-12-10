#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""Build a minimal Kiwi update from a real ARM GUI and a signed official baseline.
No dummy/fallback binary, no image generation. Also imported by offline tests.
"""
import argparse
import hashlib
import io
import json
from pathlib import Path
import struct
import subprocess
import tarfile
import tempfile
import time

GUI = '/usr/sbin/x6100_gui'
HELPER = '/usr/sbin/x6100-kiwi'
VERSION = '/usr/share/x6100/app-version'
BASE_VERSION = '0.3.14'
BASE_COMMIT = '8b190f0'  # full git SHA is included in build receipt
TARGET_VERSION = '0.3.14-kiwi4.1.2'
GUI_MARKER = 'Kiwi4.1.2 '


def digest(data):
    return hashlib.sha256(data).hexdigest()


def arm_elf(data):
    if len(data) < 52 or data[:7] != b'\x7fELF\x01\x01\x01':
        raise ValueError('GUI must be an ARM ELF32 little-endian executable')
    kind, machine = struct.unpack_from('<HH', data, 16)
    flags = struct.unpack_from('<I', data, 36)[0]
    if kind not in (2, 3) or machine != 40 or not flags & 0x400:
        raise ValueError('GUI must be ARM EABI hard-float, not a PC binary')
    if len(data) < 1024 * 1024:
        raise ValueError('GUI is implausibly small; refusing an incomplete executable')


def read_baseline(bundle, pubkey, model='x6100'):
    with tarfile.open(bundle, 'r:gz') as tar:
        manifest = tar.extractfile('manifest.json').read()
        signature = tar.extractfile('manifest.sig').read()
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)
            (path/'manifest').write_bytes(manifest)
            (path/'sig').write_bytes(signature)
            result = subprocess.run(['openssl','dgst','-sha256','-verify',str(pubkey),'-signature',str(path/'sig'),str(path/'manifest')], capture_output=True)
            if result.returncode:
                raise ValueError('Official baseline signature is invalid')
        m = json.loads(manifest)
        if m.get('product') != 'OpenX6X00' or m.get('model') != model or m.get('version') != BASE_VERSION:
            raise ValueError(f'Official baseline must be OpenX6X00 {model.upper()} v0.3.14')
        entries = {e['path']: e for e in m['files']}
        hashes = {}
        for p in (GUI, VERSION):
            body = tar.extractfile('files'+p).read()
            if digest(body) != entries[p]['sha256']:
                raise ValueError('Official baseline content does not match signed manifest')
            hashes[p] = digest(body)
        return hashes


def package(gui, helper, baseline_hashes, out, model='x6100'):
    if model not in ('x6100', 'x6200'):
        raise ValueError('Unknown model')
    binary = Path(gui).read_bytes()
    arm_elf(binary)
    if b'KiwiSDR - remote receiver' not in binary or b'x6100-kiwi' not in binary or b'Refresh/Sort' not in binary:
        raise ValueError('Executable does not contain the Kiwi integration')
    if (GUI_MARKER + model).encode() not in binary:
        raise ValueError('GUI model marker does not match package model')
    controller=('libaether_' + model + '_control.so').encode()
    other=('libaether_' + ('x6200' if model=='x6100' else 'x6100') + '_control.so').encode()
    if controller not in binary or other in binary:
        raise ValueError('GUI control library does not match package model')
    helper_data = Path(helper).read_bytes()
    if not helper_data.startswith(b'#!/usr/bin/env python3\n'):
        raise ValueError('Unexpected helper format')
    # The version file MUST be listed: otherwise upstream apply() changes it outside
    # the rollback journal and the original version cannot be restored reliably.
    content = {GUI: (binary,0o755), HELPER: (helper_data,0o755), VERSION: ((TARGET_VERSION+'\n').encode(),0o644)}
    manifest = {'product':'OpenX6X00','model':model,'version':TARGET_VERSION,
                'built':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
                'notes':'Personal KiwiSDR integration; GUI and helper only; not an official release',
                'requires':{'version':BASE_VERSION,'sha256':baseline_hashes,
                            'alternatives':json.loads(Path(__file__).with_name('supported-bases-4.1.2.json').read_text())[model]},
                'files':[{'path':p,'sha256':digest(body),'size':len(body),'mode':f'{mode:o}'} for p,(body,mode) in content.items()]}
    target = Path(out)
    if target.exists():
        raise ValueError('Output exists; choose a fresh filename')
    with tarfile.open(target,'w:gz') as tar:
        members = {'manifest.json':(json.dumps(manifest,indent=2,sort_keys=True).encode(),0o644)}
        members.update({'files'+p:pair for p,pair in content.items()})
        for name,(body,mode) in members.items():
            ti=tarfile.TarInfo(name); ti.size=len(body); ti.mode=mode
            tar.addfile(ti,io.BytesIO(body))
    return manifest


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--model',choices=['x6100','x6200'],required=True)
    ap.add_argument('--gui',required=True)
    ap.add_argument('--helper',default=str(Path(__file__).resolve().parents[2]/'rootfs/usr/sbin/x6100-kiwi'))
    ap.add_argument('--official-bundle',required=True)
    ap.add_argument('--pubkey',default=str(Path(__file__).resolve().parents[2]/'rootfs/usr/share/x6100/update.pub'))
    ap.add_argument('--out',required=True)
    a=ap.parse_args()
    hashes=read_baseline(a.official_bundle,a.pubkey,a.model)
    m=package(a.gui,a.helper,hashes,a.out,a.model)
    print(f'{a.out}: {len(m["files"])} files; unsigned personal update, base {BASE_VERSION}')


if __name__ == '__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,tarfile.TarError) as e:
        raise SystemExit(str(e))
