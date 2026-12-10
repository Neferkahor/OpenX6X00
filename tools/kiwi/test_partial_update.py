#!/usr/bin/env python3
# SPDX-License-Identifier: LGPL-2.1-or-later
"""Synthetic binary fixtures only, in temporary folders; never deliver these as updates."""
import gzip
import hashlib
import io
import json
from pathlib import Path
import struct
import tarfile
import tempfile
import unittest
import partial_update as p
import install_partial as installer


class PartialTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        # Explicit test fixture, NOT an executable and NEVER shipped.
        self.elf=bytearray(1024*1024)
        self.elf[:7]=b'\x7fELF\x01\x01\x01'
        struct.pack_into('<HH',self.elf,16,2,40)
        struct.pack_into('<I',self.elf,36,0x5000400)
        marker=b'KiwiSDR - remote receiver\0Refresh/Sort\0x6100-kiwi\0Kiwi4.1.2 x6100\0libaether_x6100_control.so\0TEST FIXTURE - NOT EXECUTABLE'
        self.elf[100:100+len(marker)]=marker
        self.gui=self.root/'fixture'
        self.gui.write_bytes(self.elf)
        self.helper=self.root/'helper'
        self.helper.write_bytes(b'#!/usr/bin/env python3\n# fixture only\n')
        self.old={p.GUI: b'original GUI fixture',p.VERSION:b'0.3.14\n'}
        self.hashes={k:hashlib.sha256(v).hexdigest() for k,v in self.old.items()}
        self.bundle=self.root/'test-only.tar.gz'

    def make(self):
        m=p.package(self.gui,self.helper,self.hashes,self.bundle)
        plain=self.root/'plain.tar'
        plain.write_bytes(gzip.decompress(self.bundle.read_bytes()))
        return m,plain

    def radio(self):
        root=self.root/'radio'
        for path,body in self.old.items():
            target=root/path.lstrip('/'); target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(body)
        dev=root/'proc/device-tree';dev.mkdir(parents=True)
        (dev/'compatible').write_bytes(b'xiegu,x6100\0allwinner,sun8i-r16\0')
        return root

    def make_x6200(self):
        data=bytes(self.elf).replace(b'Kiwi4.1.2 x6100',b'Kiwi4.1.2 x6200').replace(b'libaether_x6100_control.so',b'libaether_x6200_control.so')
        self.gui.write_bytes(data)
        m=p.package(self.gui,self.helper,self.hashes,self.bundle,model='x6200')
        plain=self.root/'plain.tar';plain.write_bytes(gzip.decompress(self.bundle.read_bytes()))
        return m,plain

    def x6200_radio(self):
        root=self.radio()
        (root/'proc/device-tree/compatible').write_bytes(b'xiegu,x6200\0allwinner,sun8i-a33\0')
        return root

    def test_x6200_package_and_preflight(self):
        m,plain=self.make_x6200()
        self.assertEqual(installer.validate_bundle(plain)['model'],'x6200')
        self.assertEqual([x['version'] for x in m['requires']['alternatives']],
                         ['0.3.14-kiwi4.1','0.3.14-kiwi4.1.1'])
        installer.preflight(m,self.x6200_radio())

    def test_x6200_package_rejected_on_x6100(self):
        m,_=self.make_x6200()
        with self.assertRaisesRegex(ValueError,'not for X6100'):
            installer.preflight(m,self.radio())

    def test_x6100_binary_cannot_be_packaged_as_x6200(self):
        with self.assertRaisesRegex(ValueError,'model marker'):
            p.package(self.gui,self.helper,self.hashes,self.bundle,model='x6200')
        self.assertFalse(self.bundle.exists())

    def test_mixed_controller_refused(self):
        self.gui.write_bytes(bytes(self.elf).replace(b'libaether_x6100_control.so',b'libaether_x6200_control.so'))
        with self.assertRaisesRegex(ValueError,'control library'):
            p.package(self.gui,self.helper,self.hashes,self.bundle)

    def test_unknown_and_ambiguous_hardware_refused(self):
        m,_=self.make();root=self.radio()
        (root/'proc/device-tree/model').write_text('Unknown board')
        for value in (b'allwinner,sun8i-a33\0',b'xiegu,x6100\0xiegu,x6200\0'):
            (root/'proc/device-tree/compatible').write_bytes(value)
            with self.assertRaisesRegex(ValueError,'single supported'):
                installer.preflight(m,root)

    def test_x6200_modified_baseline_refused(self):
        m,_=self.make_x6200();root=self.x6200_radio()
        (root/p.GUI.lstrip('/')).write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'differs'):
            installer.preflight(m,root)

    def test_x6200_model_fallback_incompatible_with_updater_refused(self):
        m,_=self.make_x6200();root=self.x6200_radio()
        (root/'proc/device-tree/compatible').write_bytes(b'allwinner,sun8i-a33\0')
        (root/'proc/device-tree/model').write_text('Xiegu X6200')
        with self.assertRaisesRegex(ValueError,'Original updater'):
            installer.preflight(m,root)

    def test_exact_three_files_and_journalled_version(self):
        m,plain=self.make()
        got=installer.validate_bundle(plain)
        self.assertEqual(got,m)
        self.assertEqual({e['path'] for e in m['files']},installer.EXPECTED)
        installer.preflight(m,self.radio())

    def test_wrong_version_refused(self):
        m,_=self.make(); root=self.radio()
        (root/p.VERSION.lstrip('/')).write_text('0.3.13\n')
        with self.assertRaisesRegex(ValueError,'exact 0.3.14'):
            installer.preflight(m,root)

    def test_changed_gui_refused(self):
        m,_=self.make();root=self.radio()
        (root/p.GUI.lstrip('/')).write_bytes(b'locally modified')
        with self.assertRaisesRegex(ValueError,'differs'):
            installer.preflight(m,root)

    def test_wrong_radio_refused(self):
        m,_=self.make();root=self.radio()
        (root/'proc/device-tree/compatible').write_bytes(b'xiegu,x6200\0')
        (root/'proc/device-tree/model').write_text('Xiegu X6200')
        with self.assertRaisesRegex(ValueError,'not for X6200'):
            installer.preflight(m,root)

    def test_pending_update_refused(self):
        m,_=self.make();root=self.radio()
        pending=root/'var/lib/x6100-update/pending.json';pending.parent.mkdir(parents=True);pending.write_text('{}')
        with self.assertRaisesRegex(ValueError,'pending'):
            installer.preflight(m,root)

    def test_non_arm_and_missing_kiwi_refused(self):
        for value in (b'not ELF',bytes(1024*1024)):
            self.gui.write_bytes(value)
            with self.assertRaises(ValueError):
                p.package(self.gui,self.helper,self.hashes,self.bundle)
        value=self.elf.copy();value[100:300]=bytes(200);self.gui.write_bytes(value)
        with self.assertRaisesRegex(ValueError,'Kiwi integration'):
            p.package(self.gui,self.helper,self.hashes,self.bundle)
        self.assertFalse(self.bundle.exists())

    def test_payload_tampering_refused(self):
        _,plain=self.make()
        replacement=self.root/'bad.tar'
        with tarfile.open(plain) as source,tarfile.open(replacement,'w') as dest:
            for member in source:
                body=source.extractfile(member).read()
                if member.name.endswith('x6100-kiwi'):
                    body+=b'tampered'
                member.size=len(body)
                dest.addfile(member,io.BytesIO(body))
        with self.assertRaisesRegex(ValueError,'checksum'):
            installer.validate_bundle(replacement)

    def test_extra_file_refused(self):
        _,plain=self.make()
        with tarfile.open(plain,'a') as t:
            entry=tarfile.TarInfo('files/etc/ssh/sshd_config');entry.size=1
            t.addfile(entry,io.BytesIO(b'x'))
        with self.assertRaisesRegex(ValueError,'only the GUI'):
            installer.validate_bundle(plain)

    def test_upstream_rollback_restores_version_and_removes_helper(self):
        import importlib.util
        spec=importlib.util.spec_from_file_location('upstream_rollback',Path(__file__).resolve().parents[1]/'update/rollback_test.py')
        mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(mod)
        folder=self.root/'updater';folder.mkdir()
        u=mod.Updater(str(folder))
        helper=folder/'new-helper'
        u.version_path=Path(u.version)
        u.version_path.write_text('0.3.14\n')
        Path(u.target).write_bytes(b'old GUI')
        payload={u.target:b'new GUI',str(helper):b'new helper',u.version:b'0.3.14-kiwi\n'}
        entries=[]
        for path,body in payload.items():
            target=Path(u.up['WORK'])/'stage'/path.lstrip('/')
            target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(body)
            entries.append({'path':path,'mode':'755' if path!=u.version else '644'})
        u.up['apply']({'version':'0.3.14-kiwi','files':entries})
        self.assertTrue(helper.exists())
        self.assertEqual(u.version_path.read_text(),'0.3.14-kiwi\n')
        journal=json.loads(Path(u.up['JOURNAL']).read_text())
        u.up['undo'](journal)
        self.assertFalse(helper.exists())
        self.assertEqual(Path(u.target).read_bytes(),b'old GUI')
        self.assertEqual(u.version_path.read_text(),'0.3.14\n')


if __name__=='__main__':
    unittest.main()
