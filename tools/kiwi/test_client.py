#!/usr/bin/env python3
"""Offline wire-protocol tests; no public receivers occupied."""
import array
import base64
import hashlib
import importlib.machinery
import importlib.util
import math
import os
import json
from pathlib import Path
import socket
import struct
import subprocess
import threading
import unittest

HELPER = Path(__file__).resolve().parents[2] / 'rootfs/usr/sbin/x6100-kiwi'
loader = importlib.machinery.SourceFileLoader('kiwi_helper', str(HELPER))
spec = importlib.util.spec_from_loader(loader.name, loader)
k = importlib.util.module_from_spec(spec)
loader.exec_module(k)


def frame(data, op=2, fin=True):
    return bytes([(128 if fin else 0) | op, len(data)]) + data if len(data) < 126 else bytes([(128 if fin else 0) | op, 126]) + struct.pack('>H', len(data)) + data


def exact(s, n):
    b = b''
    while len(b) < n:
        x = s.recv(n - len(b))
        if not x:
            raise EOFError()
        b += x
    return b


def client_message(s):
    a, b = exact(s, 2)
    assert b & 128, 'client must mask'
    n = b & 127
    if n == 126:
        n = struct.unpack('>H', exact(s, 2))[0]
    mask = exact(s, 4)
    return a & 15, bytes(x ^ mask[i % 4] for i, x in enumerate(exact(s, n)))


class ProtocolTests(unittest.TestCase):
    def test_tuning_filters_and_offset(self):
        self.assertIn('low_cut=-2700 high_cut=-300 freq=7100.000', k.tune_command((7100000, 'lsb', 2700)))
        self.assertIn('low_cut=300 high_cut=2700 freq=14100.000', k.tune_command((14200000, 'usb', 2700), 100))
        for bad in ['0 iq 2700', '33000000 am 6000', '7100000 usb -2', 'nan cw 500']:
            with self.assertRaises(ValueError):
                k.tuning(bad)

    def test_url_validation(self):
        self.assertEqual(k.endpoint('kiwi.local:8073')[2], 8073)
        self.assertTrue(k.endpoint('https://kiwi.local')[1])
        for url in ['file:///tmp/x', 'http://x\r\nInjected:yes', 'http://user:pass@x', 'http://x/?foo=1']:
            with self.assertRaises(ValueError):
                k.endpoint(url)

    def test_resampler_packet_boundaries(self):
        values = [round(16000 * math.sin(i / 12)) for i in range(12000)]
        whole = k.Resampler(12000).process(values)
        r = k.Resampler(12000)
        pieces = b''.join(r.process(values[i:i+511]) for i in range(0, len(values), 511))
        a, b = array.array('h'), array.array('h')
        a.frombytes(whole); b.frombytes(pieces)
        self.assertEqual(len(a), len(b))
        self.assertLessEqual(max(abs(x-y) for x, y in zip(a, b)), 1)
        self.assertLess(abs(len(a) - 44100), 5)

    def test_fragmentation_ping_and_limits(self):
        ws = k.WebSocket.__new__(k.WebSocket)
        ws.buf = frame(b'MSG', fin=False) + frame(b'ping', 9) + frame(b' hello', 0)
        ws.fragments, ws.fragment_op = bytearray(), None
        sent = []
        ws.send = lambda data, op: sent.append((op, data))
        self.assertEqual(list(ws.messages()), [b'MSG hello'])
        self.assertEqual(sent, [(10, b'ping')])
        ws.buf = b'\x82\x7f' + struct.pack('>Q', k.MAX_FRAME + 1)
        with self.assertRaises(ValueError):
            list(ws.messages())

    def test_end_to_end_audio_retune_and_close(self):
        listener = socket.socket()
        listener.bind(('127.0.0.1', 0)); listener.listen()
        port = listener.getsockname()[1]
        got, errors = [], []
        def receiver():
            try:
                with listener.accept()[0] as s:
                    s.settimeout(4)
                    request = b''
                    while b'\r\n\r\n' not in request:
                        request += s.recv(4096)
                    self.assertRegex(request.decode(), r'GET /\d+/SND HTTP/1.1')
                    key = next(x.split(b': ', 1)[1] for x in request.split(b'\r\n') if x.startswith(b'Sec-WebSocket-Key:'))
                    accept = base64.b64encode(hashlib.sha1(key + b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
                    s.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ' + accept + b'\r\n\r\n' + frame(b'MSG audio_rate=12000 sample_rate=12000'))
                    while True:
                        op, msg = client_message(s)
                        got.append(msg)
                        if b'mod=lsb' in msg:
                            break
                    # Explicit BE PCM with header: tag, flags, sequence LE, meter BE.
                    packet = b'SND' + struct.pack('<BI', 0, 1) + struct.pack('>H', 500) + struct.pack('>hhhh', 1000, -1000, 1000, -1000)
                    s.sendall(frame(packet))
                    while True:
                        op, msg = client_message(s)
                        got.append(msg)
                        if b'mod=usb' in msg:
                            break
                    s.sendall(frame(b'\x03\xe8', 8))
            except BaseException as e:
                errors.append(e)
            finally:
                listener.close()
        t = threading.Thread(target=receiver, daemon=True); t.start()
        proc = subprocess.Popen(json.loads(os.environ.get('KIWI_HELPER_PREFIX', '[]')) + [str(HELPER), f'http://127.0.0.1:{port}', '7100000', 'lsb', '2700'], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            # Waiting for PCM proves both auth/setup and packet parsing before live retune.
            self.assertTrue(proc.stdout.read(4))
            proc.stdin.write(b'14200000 usb 2400\n'); proc.stdin.flush()
            out, err = proc.communicate(timeout=6)
            t.join(5)
            self.assertFalse(t.is_alive())
            self.assertFalse(errors, errors)
            self.assertIn(b'SET compression=0', got)
            self.assertIn(b'SET auth t=kiwi p=', got)
            self.assertTrue(any(b'mod=usb low_cut=300 high_cut=2400 freq=14200.000' in x for x in got))
            self.assertIn(b'Playing', err)
        finally:
            if proc.poll() is None:
                proc.kill(); proc.communicate()


if __name__ == '__main__':
    unittest.main()
