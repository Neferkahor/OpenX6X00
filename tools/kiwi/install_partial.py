#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""On the X6100 or X6200: preflight only by default; --install applies a personal Kiwi bundle.
Uses the original updater. Does not replace its key, updater, init scripts or settings.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tarfile
import tempfile

GUI='/usr/sbin/x6100_gui'
VERSION='/usr/share/x6100/app-version'
EXPECTED={GUI,'/usr/sbin/x6100-kiwi',VERSION}
UPDATER='/usr/sbin/x6100-update'
MARKER=Path('/mnt/update/allow-unsigned')


def validate_bundle(bundle):
    with tarfile.open(bundle,'r:') as tar:
        members=tar.getmembers()
        names=[m.name for m in members]
        if len(set(names)) != len(names) or set(names) != {'manifest.json'} | {'files'+p for p in EXPECTED}:
            raise ValueError('Bundle must contain only the GUI, Kiwi helper, version and manifest')
        if any(not m.isfile() for m in members):
            raise ValueError('Links and special files are not allowed')
        if sum(m.size for m in members)>128*1024*1024:
            raise ValueError('Oversized update')
        m=json.loads(tar.extractfile('manifest.json').read())
        if m.get('product')!='OpenX6X00' or m.get('model') not in ('x6100','x6200') or m.get('version')!='0.3.14-kiwi4.1.2':
            raise ValueError('Unexpected update product/model/version')
        entries=m.get('files',[])
        if len(entries)!=3 or {e['path'] for e in entries}!=EXPECTED:
            raise ValueError('Unexpected file set')
        if m.get('requires',{}).get('version')!='0.3.14' or set(m['requires'].get('sha256',{}))!={GUI,VERSION}:
            raise ValueError('Missing exact baseline requirements')
        if m['model']=='x6200' and any(b.get('version') not in ('0.3.14-kiwi4.1','0.3.14-kiwi4.1.1') for b in m['requires'].get('alternatives', [])):
            raise ValueError('Unexpected alternate X6200 baseline')
        for base in m['requires'].get('alternatives',[]):
            if base.get('version') not in ('0.3.14-kiwi','0.3.14-kiwi2','0.3.14-kiwi3','0.3.14-kiwi4','0.3.14-kiwi4.1','0.3.14-kiwi4.1.1') or set(base.get('sha256',{}))!={GUI,VERSION}:
                raise ValueError('Invalid alternate baseline')
        for e in entries:
            info=tar.getmember('files'+e['path'])
            body=tar.extractfile(info).read()
            if len(body)!=e['size'] or hashlib.sha256(body).hexdigest()!=e['sha256']:
                raise ValueError('Payload checksum mismatch')
            expected=0o644 if e['path']==VERSION else 0o755
            if int(e['mode'],8)!=expected:
                raise ValueError('Unexpected permissions')
        return m


def preflight(m, root=Path('/')):
    def path(p): return root / p.lstrip('/')
    # Match the hardware before considering installed versions or touching files.
    compatible=path('/proc/device-tree/compatible').read_bytes().split(b'\0')
    found={name for name in ('x6100','x6200') if ('xiegu,'+name).encode() in compatible}
    if not found:
        name=path('/proc/device-tree/model').read_text().strip('\0\n ').lower()
        found={x for x in ('x6100','x6200') if x in name}
    if len(found)!=1:
        raise ValueError('Device tree does not identify a single supported radio')
    actual=found.pop()
    if actual!=m['model']:
        raise ValueError(f"This package is not for {actual.upper()}; target is {m['model'].upper()}")
    # The original updater detects X6200 from this exact compatible token.
    if actual=='x6200' and b'xiegu,x6200' not in compatible:
        raise ValueError('Original updater cannot identify this X6200 device tree')
    current=path(VERSION).read_text().strip()
    bases=[m['requires']]+m['requires'].get('alternatives',[])
    base=next((x for x in bases if x['version']==current),None)
    if base is None:
        raise ValueError(f'Installed {current}; this package requires exact 0.3.14 or the previous Kiwi build')
    for p,want in base['sha256'].items():
        if hashlib.sha256(path(p).read_bytes()).hexdigest()!=want:
            raise ValueError(f'Installed {p} differs from the selected known baseline')
    if path('/var/lib/x6100-update/pending.json').exists():
        raise ValueError('Another update is pending confirmation')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('bundle')
    ap.add_argument('--install',action='store_true')
    a=ap.parse_args()
    # Buildroot Python can lack zlib: use gzip, as the original updater does.
    work_parent='/mnt/update' if os.path.isdir('/mnt/update') and os.access('/mnt/update',os.W_OK) else None
    with tempfile.TemporaryDirectory(prefix='kiwi-check-',dir=work_parent) as d:
        plain=Path(d)/'update.tar'
        with plain.open('wb') as out:
            subprocess.run(['gzip','-dc',a.bundle],stdout=out,check=True)
        m=validate_bundle(plain)
        preflight(m)
        if not os.access(UPDATER,os.X_OK):
            raise ValueError('Original updater unavailable')
        # Importing ssl ensures the helper can start; CA roots are used for HTTPS.
        ssl.create_default_context()
        candidate=Path(d)/'x6100_gui'
        with tarfile.open(plain,'r:') as tar, candidate.open('wb') as out:
            shutil.copyfileobj(tar.extractfile('files'+GUI),out)
        # The radio's own loader checks the candidate's library/version requirements
        # without executing the GUI or accessing RF hardware.
        clean_env={k:v for k,v in os.environ.items() if k not in ('LD_PRELOAD','LD_LIBRARY_PATH','LD_AUDIT')}
        check=subprocess.run(['/lib/ld-linux-armhf.so.3','--list',str(candidate)],
                             env=clean_env,capture_output=True,text=True,timeout=30)
        if check.returncode:
            raise ValueError('Candidate cannot load against installed libraries: '+check.stderr.strip()[:200])
        # Space for staging and previous GUI, with margin; no changes yet.
        total=sum(e['size'] for e in m['files'])
        backup_size=Path(GUI).stat().st_size + Path(VERSION).stat().st_size
        if shutil.disk_usage('/usr').free < total+backup_size+16*1024*1024 or shutil.disk_usage('/mnt').free < 4*total+32*1024*1024:
            raise ValueError('Insufficient free space for staging and recovery')
        print(f"Preflight OK: {m['model'].upper()} compatible baseline; three validated files")
        if not a.install:
            print('No changes made. --install applies this personal unsigned update.')
            return
        if os.geteuid()!=0:
            raise ValueError('Installation requires root on the radio')
        # Repack the validated private snapshot: updater cannot see a different
        # file if the original ZIP/tar.gz is replaced between validation and install.
        snapshot=Path(d)/'validated-update.tar.gz'
        with snapshot.open('wb') as out:
            subprocess.run(['gzip','-c',str(plain)],stdout=out,check=True)
        MARKER.parent.mkdir(parents=True,exist_ok=True)
        created=False
        try:
            try:
                fd=os.open(MARKER,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
                os.close(fd); created=True
            except FileExistsError:
                pass  # An existing user setting belongs to the user; preserve it.
            subprocess.run([UPDATER,'install',str(snapshot)],check=True)
        finally:
            if created:
                MARKER.unlink(missing_ok=True)
        print('Installed through the original updater. GUI restart scheduled.')
        print('Recovery if needed: /usr/sbin/x6100-update rollback')


if __name__=='__main__':
    try:
        main()
    except (OSError,ValueError,KeyError,tarfile.TarError,subprocess.CalledProcessError) as e:
        sys.exit('Refused: '+str(e))
