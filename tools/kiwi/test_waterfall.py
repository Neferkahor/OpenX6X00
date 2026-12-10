#!/usr/bin/env python3
import importlib.machinery,importlib.util
from pathlib import Path
import socket,threading,struct,subprocess,tempfile,time,unittest
from unittest import mock
ROOT=Path(__file__).resolve().parents[2]
l=importlib.machinery.SourceFileLoader('wfkiwi',str(ROOT/'rootfs/usr/sbin/x6100-kiwi'))
spec=importlib.util.spec_from_loader(l.name,l);k=importlib.util.module_from_spec(spec);l.exec_module(k)
from test_client import frame,client_message

class WaterfallTests(unittest.TestCase):
 def packet(self,zoom=10,flags=0):
  # The server's start is measured in bins at its maximum zoom, not current zoom.
  return b'W/F\0'+struct.pack('<III',4000000,zoom|flags,123)+bytes([150])*1024
 def test_frame_coordinates_and_intensity(self):
  data=k.waterfall_snapshot(self.packet(),30000000,14,100,-13)
  magic,seq,start,span,zoom,maximum=struct.unpack_from('<4sIIIII',data)
  self.assertEqual(zoom,10);self.assertEqual(maximum,14)
  self.assertEqual(magic,b'KWF3');self.assertEqual(seq,123)
  self.assertEqual(start,round(4000000*30000000/(1024*2**14)+100000))
  self.assertEqual(span,round(30000000/1024));self.assertEqual(len(data),1048)
  self.assertTrue(all(v==round((150-255-13+130)*2.55) for v in data[24:]))
 def test_server_limited_zoom_is_exported_with_effective_span(self):
  # A GUI request of 14 must not label a server frame at 11 as zoom 14.
  data=k.waterfall_snapshot(self.packet(zoom=11),30000000,11,0,-13)
  _,_,_,span,actual,maximum=struct.unpack_from('<4sIIIII',data)
  self.assertEqual((actual,maximum),(11,11))
  self.assertEqual(span,round(30000000/2**actual))
 def test_reject_compression_bad_length_and_zoom(self):
  for packet in [self.packet(flags=0x10000),self.packet()[:-1],self.packet(zoom=15)]:
   self.assertIsNone(k.waterfall_snapshot(packet,30000000,14,0,-13))
 def test_agc_modes_and_bounds(self):
  self.assertIn('agc=1',k.agc_command('slow',-100,50))
  self.assertIn('decay=100 ',k.agc_command('fast',-90,60))
  self.assertIn('agc=0',k.agc_command('off',-100,80))
  for args in [('unknown',-100,50),('off',-121,50),('off',-100,101)]:
   with self.assertRaises(ValueError):k.agc_command(*args)
 def test_thread_requests_uncompressed_and_keeps_real_view(self):
  class Sock:
   def recv(self,n):return b''
   def close(self):pass
  class FakeWS:
   def __init__(self,url,stream,stamp):
    self.sock=Sock();self.buf=b'';self.sent=[];self.calls=0
    self.stream=stream;self.stamp=stamp;self.__class__.last=self
   def send(self,s):self.sent.append(s)
   def messages(self):
    self.calls+=1
    if self.calls==1:yield b'MSG wf_setup=1 zoom_max=14 wf_cal=-13'
    else:
     yield WaterfallTests().packet()
     done.set()
  state={'zoom':10,'frequency':7100000,'offset':0,'bandwidth':30000000,'max_zoom':14}
  done=threading.Event()
  with tempfile.TemporaryDirectory() as d, mock.patch.object(k,'WebSocket',FakeWS),mock.patch.object(k.select,'select',return_value=([],[],[])):
   out=Path(d)/'wf'
   k.waterfall_loop('http://example.test',1234,state,threading.Lock(),done,out)
   self.assertTrue(out.exists());self.assertEqual(out.stat().st_size,1048)
   self.assertEqual(FakeWS.last.stream,'W/F');self.assertEqual(FakeWS.last.stamp,1234)
   self.assertIn('SET wf_comp=0',FakeWS.last.sent)
   self.assertIn('SET zoom=10 cf=7100.000000',FakeWS.last.sent)

 def test_two_websocket_session_audio_agc_and_waterfall(self):
  self.session(False)

 def test_private_session_audio_and_waterfall(self):
  self.session(True)

 def session(self,private):
  import os,json,base64,hashlib,re
  listener=socket.socket();listener.bind(('127.0.0.1',0));listener.listen()
  port=listener.getsockname()[1];done=threading.Event();logs=[];paths=[];errors=[];threads=[]
  def connection(sock):
   try:
    with sock:
     sock.settimeout(.1);request=b''
     deadline=time.monotonic()+3
     while b'\r\n\r\n' not in request:
      if time.monotonic()>deadline:raise TimeoutError()
      try:request+=sock.recv(4096)
      except socket.timeout:continue
     first=request.split(b'\r\n')[0].decode();paths.append(first)
     wf='/W/F ' in first
     key=next(x.split(b': ',1)[1] for x in request.split(b'\r\n') if x.startswith(b'Sec-WebSocket-Key:'))
     accept=base64.b64encode(hashlib.sha1(key+b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').digest())
     sock.sendall(b'HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: '+accept+b'\r\n\r\n')
     setup=frame(b'MSG wf_setup=1 zoom_max=14 wf_cal=-13' if wf else b'MSG audio_rate=12000 sample_rate=12000 bandwidth=30000000')
     if not private:sock.sendall(setup)
     authenticated=identified=not private;setup_sent=not private
     zoom=10;next_frame=0;seq=0
     while not done.is_set():
      try:
       op,msg=client_message(sock);logs.append(msg)
       if private and msg.startswith(b'SET auth '):
        self.assertEqual(msg,b'SET auth t=prot p=key%20with%20%25%26%3D%2B%23');authenticated=True
       if private and msg.startswith(b'SET ident_user='):
        self.assertEqual(msg,b'SET ident_user=EA1IHF%2FP');identified=True
       if wf and msg.startswith(b'SET zoom='):zoom=int(msg.split()[1].split(b'=')[1])
      except socket.timeout:pass
      except (EOFError,ConnectionError):break
      if not (authenticated and identified):continue
      if not setup_sent:sock.sendall(setup);setup_sent=True
      if time.monotonic()>=next_frame:
       seq+=1;next_frame=time.monotonic()+.15
       payload=(b'W/F\0'+struct.pack('<III',4000000,zoom,seq)+bytes([150])*1024) if wf else (b'SND'+struct.pack('<BIH',0,seq,0)[:5]+struct.pack('>H',700)+struct.pack('>hhhh',1000,-1000,1000,-1000))
       sock.sendall(frame(payload))
   except (ConnectionError,OSError):pass
   except BaseException as e:errors.append(e)
  def acceptor():
   try:
    listener.settimeout(4)
    for _ in range(2):
     sock,_=listener.accept();t=threading.Thread(target=connection,args=(sock,),daemon=True);threads.append(t);t.start()
   except BaseException as e:errors.append(e)
  t=threading.Thread(target=acceptor,daemon=True);t.start()
  with tempfile.TemporaryDirectory() as d:
   output=Path(d)/'wf.bin'
   prefix=json.loads(os.environ.get('KIWI_HELPER_PREFIX','[]'))
   proc=subprocess.Popen(prefix+[str(ROOT/'rootfs/usr/sbin/x6100-kiwi'),f'http://127.0.0.1:{port}','7100000','lsb','2700','--waterfall',str(output)]+(['--credentials-stdin'] if private else []),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
   try:
    if private:
     proc.stdin.write(b'AUTH '+b'EA1IHF/P'.hex().encode()+b' '+b'key with %&=+#'.hex().encode()+b'\n');proc.stdin.flush()
    deadline=time.monotonic()+5
    while not output.exists() and time.monotonic()<deadline:time.sleep(.02)
    self.assertTrue(output.exists())
    proc.stdin.write(b'AGC fast -90 70\nZOOM 11\n14200000 usb 2400\n');proc.stdin.flush()
    deadline=time.monotonic()+3
    while time.monotonic()<deadline:
     if any(b'zoom=11 cf=14200.' in x for x in logs) and any(b'decay=100 manGain=70' in x for x in logs):break
     time.sleep(.02)
    audio,status=proc.communicate(timeout=3)
    self.assertEqual(proc.returncode,0,status.decode())
    self.assertTrue(audio);self.assertIn(b'Playing',status)
    self.assertTrue(any(b'decay=100 manGain=70' in x for x in logs))
    self.assertTrue(any(b'zoom=11 cf=14200.' in x for x in logs))
    stamps=[re.search(r'GET /(\d+)/',x).group(1) for x in paths]
    self.assertEqual(len(stamps),2);self.assertEqual(stamps[0],stamps[1])
    self.assertFalse(errors,errors)
    if private:
     self.assertEqual(logs.count(b'SET auth t=prot p=key%20with%20%25%26%3D%2B%23'),2)
     self.assertEqual(logs.count(b'SET ident_user=EA1IHF%2FP'),2)
     self.assertNotIn(b'key with',status)
   finally:
    done.set();listener.close()
    if proc.poll() is None:proc.kill();proc.communicate()
    t.join(1)
    for th in threads:th.join(1)

if __name__=='__main__':unittest.main()
