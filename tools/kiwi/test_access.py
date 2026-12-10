"""Access handshake and credential transport regression tests."""
import os
import unittest
from test_client import k

class AccessTests(unittest.TestCase):
    def read(self, data):
        r,w=os.pipe()
        os.write(w,data);os.close(w)
        with os.fdopen(r,'rb',buffering=0) as stream:
            return k.credentials_read(stream),stream.read()

    def test_pipe_keeps_following_tune(self):
        got,remaining=self.read(b'AUTH 454131494846 612062252b\n7100000 lsb 2700\n')
        self.assertEqual(got,('EA1IHF','a b%+'))
        self.assertEqual(remaining,b'7100000 lsb 2700\n')

    def test_empty_public_credentials(self):
        self.assertEqual(self.read(b'AUTH - -\n')[0],('',''))

    def test_reject_malformed_without_echoing_secret(self):
        for data in [b'AUTH x secret\n',b'AUTH - 0a\n',b'AUTH - '+b'61'*65+b'\n',b'OTHER - -\n',b'AUTH - -']:
            with self.assertRaises(ValueError) as error:self.read(data)
            self.assertNotIn('secret',str(error.exception))

    def test_specific_access_errors(self):
        self.assertIn('required',k.access_error('badp','1',''))
        self.assertIn('incorrect',k.access_error('badp','1','secret'))
        self.assertEqual(k.access_error('too_busy','1',''),'Receiver full')
        self.assertIsNone(k.access_error('badp','0','secret'))
