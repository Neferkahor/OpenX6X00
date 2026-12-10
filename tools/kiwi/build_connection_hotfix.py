#!/usr/bin/env python3
"""Repackage the exact model-specific Kiwi4.1 GUI with the connection-only fix.
Usage: build_connection_hotfix.py original-update.tar.gz output-update.tar.gz
The existing model-specific GUI is preserved byte for byte; no cross compilation.
"""
import copy
import hashlib
import io
import json
from pathlib import Path
import sys
import tarfile
import time
from partial_update import arm_elf, GUI, HELPER, VERSION

TARGET_VERSION = "0.3.14-kiwi4.1.1"  # Historical connection-only repackager.


def build(original, output):
    with tarfile.open(original,'r:gz') as tar:
        m=json.loads(tar.extractfile('manifest.json').read())
        if m['product']!='OpenX6X00' or m['version']!='0.3.14-kiwi4.1' or m['model'] not in ('x6100','x6200'):
            raise ValueError('Expected the original model-specific Kiwi4.1 package')
        if {e['path'] for e in m['files']}!={GUI,HELPER,VERSION}:
            raise ValueError('Unexpected original file set')
        bodies={e['path']:tar.extractfile('files'+e['path']).read() for e in m['files']}
        for e in m['files']:
            if len(bodies[e['path']])!=e['size'] or hashlib.sha256(bodies[e['path']]).hexdigest()!=e['sha256']:
                raise ValueError('Original payload checksum mismatch')
    arm_elf(bodies[GUI])
    model=m['model']; other='x6200' if model=='x6100' else 'x6100'
    if ('Kiwi4.1 '+model).encode() not in bodies[GUI] or ('libaether_'+model+'_control.so').encode() not in bodies[GUI] or ('libaether_'+other+'_control.so').encode() in bodies[GUI]:
        raise ValueError('Original GUI model mismatch')
    previous={'version':m['version'],'sha256':{p:hashlib.sha256(bodies[p]).hexdigest() for p in (GUI,VERSION)}}
    m=copy.deepcopy(m)
    m['requires'].setdefault('alternatives',[]).append(previous)
    m['version']=TARGET_VERSION
    m['built']=time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime())
    m['notes']='Personal Kiwi4.1.1 connection fix; original Kiwi4.1 GUI preserved; not an official release'
    bodies[HELPER]=(Path(__file__).resolve().parents[2]/'rootfs/usr/sbin/x6100-kiwi').read_bytes()
    bodies[VERSION]=(TARGET_VERSION+'\n').encode()
    for e in m['files']:
        e['size']=len(bodies[e['path']]);e['sha256']=hashlib.sha256(bodies[e['path']]).hexdigest()
    if Path(output).exists():raise ValueError('Output already exists')
    with tarfile.open(output,'w:gz') as tar:
        content={'manifest.json':(json.dumps(m,indent=2,sort_keys=True).encode(),0o644)}
        content.update({'files'+e['path']:(bodies[e['path']],int(e['mode'],8)) for e in m['files']})
        for name,(body,mode) in content.items():
            info=tarfile.TarInfo(name);info.size=len(body);info.mode=mode;tar.addfile(info,io.BytesIO(body))
    return m

if __name__=='__main__':build(*sys.argv[1:])
