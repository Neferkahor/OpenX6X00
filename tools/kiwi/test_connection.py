"""Loopback HTTP/TLS regression tests for proxy redirects and DDNS-style names."""
import base64
import contextlib
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import ssl
import subprocess
import tempfile
import threading
import unittest
from unittest import mock
from test_client import k

@contextlib.contextmanager
def server(respond, tls=None):
    seen=[]
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_GET(self):
            seen.append((self.path,dict(self.headers)))
            code,headers=respond(self.path,self.headers)
            self.send_response(code)
            if code==101:
                accept=base64.b64encode(hashlib.sha1((self.headers['Sec-WebSocket-Key']+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()).decode()
                for name,value in {'Upgrade':'WebSocket','Connection':'keep-alive, Upgrade','Sec-WebSocket-Accept':accept}.items():
                    self.send_header(name,headers.pop(name,value))
            for name,value in headers.items():self.send_header(name,value)
            self.send_header('Content-Length','0');self.end_headers()
    http=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    if tls:http.socket=tls.wrap_socket(http.socket,server_side=True)
    thread=threading.Thread(target=http.serve_forever,daemon=True);thread.start()
    try:yield f'{"https" if tls else "http"}://localhost:{http.server_port}',seen
    finally:http.shutdown();http.server_close();thread.join()

class ConnectionTests(unittest.TestCase):
    def connect(self,url,stream='SND'):
        ws=k.WebSocket(url,stream=stream,stamp=123);ws.sock.close()
    def test_direct_and_prefix(self):
        with server(lambda p,h:(101,{})) as (url,seen):
            self.connect(url+'/radio/')
            self.assertEqual(seen[0][0],'/radio/123/SND')
            self.assertEqual(seen[0][1]['Origin'],url)
    def test_redirect_codes(self):
        for code in (301,302,303,307,308):
            with self.subTest(code=code),server(lambda p,h:(code,{'Location':'/target/'}) if p=='/123/SND' else (101,{})) as (url,seen):
                self.connect(url)
                self.assertEqual([x[0] for x in seen],['/123/SND','/target/123/SND'])
    def test_redirect_full_stream_path_not_duplicated(self):
        with server(lambda p,h:(307,{'Location':'/new/123/SND'}) if p=='/123/SND' else (101,{})) as (url,seen):
            self.connect(url);self.assertEqual(seen[-1][0],'/new/123/SND')
    def test_redirect_port_and_hostname_and_waterfall(self):
        with server(lambda p,h:(101,{})) as (target,dest):
            target=target.replace('localhost','127.0.0.1')
            with server(lambda p,h:(307,{'Location':target+'/'})) as (url,seen):
                self.connect(url,'W/F');self.assertEqual(dest[0][0],'/123/W/F')
                self.assertEqual(dest[0][1]['Origin'],target)
                self.assertNotIn('Authorization',dest[0][1])
    def test_chain_like_joan(self):
        with server(lambda p,h:(101,{})) as (third,seen3):
            with server(lambda p,h:(307,{'Location':third})) as (second,seen2):
                with server(lambda p,h:(307,{'Location':second+'/'})) as (first,seen1):
                    self.connect(first);self.assertEqual(seen3[0][0],'/123/SND')
    def test_loop(self):
        with server(lambda p,h:(307,{'Location':p})) as (url,seen):
            with self.assertRaisesRegex(ValueError,'loop'):self.connect(url)
            self.assertEqual(len(seen),1)
    def test_limit(self):
        with server(lambda p,h:(307,{'Location':'/x'+p})) as (url,seen):
            with self.assertRaisesRegex(ValueError,'maximum 5'):self.connect(url)
            self.assertEqual(len(seen),6)
    def test_missing_location(self):
        with server(lambda p,h:(307,{})) as (url,seen):
            with self.assertRaisesRegex(ValueError,'without Location'):self.connect(url)
    def test_http_errors(self):
        for code in (401,403,429,502,503):
            with self.subTest(code=code),server(lambda p,h:(code,{})) as (url,seen):
                with self.assertRaisesRegex(ValueError,'HTTP '+str(code)):self.connect(url)
                self.assertEqual(len(seen),1)
    def test_modern_route_fallback(self):
        for code in (400,404):
            with server(lambda p,h:(101,{}) if p=='/base/ws/kiwi/123/SND' else (code,{})) as (url,seen):
                self.connect(url+'/base');self.assertEqual(len(seen),2)
    def test_bad_upgrade(self):
        with server(lambda p,h:(101,{'Sec-WebSocket-Accept':'bad'})) as (url,seen):
            with self.assertRaisesRegex(ValueError,'Invalid WebSocket upgrade'):self.connect(url)
    def test_defaults_ipv6_and_ddns(self):
        for url,port,tls in [('http://radio.ddns.example',80,False),('https://radio.ddns.example',443,True),('wss://radio.ddns.example:8443',8443,True),('http://[2001:db8::1]:8073',8073,False)]:
            self.assertEqual(k.endpoint(url)[1:],(tls,port))
    def test_tls_upgrade_and_downgrade(self):
        with tempfile.TemporaryDirectory() as d:
            cert,key=Path(d)/'cert.pem',Path(d)/'key.pem'
            subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-days','1','-subj','/CN=localhost','-addext','subjectAltName=DNS:localhost','-keyout',str(key),'-out',str(cert)],check=True,capture_output=True)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(cert,key)
            trusted=ssl.create_default_context(cafile=str(cert))
            with server(lambda p,h:(101,{}),ctx) as (secure,seen):
                # Production validation rejects the self-signed certificate.
                with self.assertRaises(ssl.SSLCertVerificationError):self.connect(secure)
                with mock.patch.object(k.ssl,'create_default_context',return_value=trusted):
                    with server(lambda p,h:(307,{'Location':secure+'/'})) as (plain,_):self.connect(plain)
                self.assertEqual(seen[-1][1]['Origin'],secure)
            with server(lambda p,h:(307,{'Location':'http://localhost:8073/'}),ctx) as (secure,seen):
                with mock.patch.object(k.ssl,'create_default_context',return_value=trusted):
                    with self.assertRaisesRegex(ValueError,'HTTPS to HTTP'):self.connect(secure)

if __name__=='__main__':unittest.main()
