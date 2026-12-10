#!/usr/bin/env python3
import importlib.machinery
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[2]
l=importlib.machinery.SourceFileLoader('kiwi_dir',str(ROOT/'rootfs/usr/sbin/x6100-kiwi'))
spec=importlib.util.spec_from_loader(l.name,l);k=importlib.util.module_from_spec(spec);l.exec_module(k)

def sample():
 return {'schema':1,'receivers':[
  {'name':'Far','loc':'Two degrees east','url':'http://far.test:8073','gps':[0,2],'users':1,'users_max':4},
  {'name':'Near <b>station</b>','loc':'One\tdegree\neast','url':'http://near.test:8073','gps':[0,1]},
  {'name':'Unknown','url':'http://unknown.test:8073'},
  {'name':'Offline','url':'http://offline.test','offline':True},
  {'name':'Invalid','url':'file:///etc/passwd'},
  {'name':'Duplicate','url':'http://far.test:8073/'},
 ]}

class DirectoryTests(unittest.TestCase):
 def test_sort_distance_location_and_cleaning(self):
  rows=k.directory_rows(sample(),(0,0))
  self.assertEqual([x['name'] for x in rows],['Near station','Far','Unknown'])
  self.assertAlmostEqual(rows[0]['km'],111.195,places=2)
  self.assertEqual(rows[0]['location'],'One degree east')
  self.assertIsNone(rows[-1]['km'])
 def test_missing_position_does_not_invent_distances(self):
  rows=k.directory_rows(sample(),None)
  self.assertTrue(all(x['km'] is None for x in rows))
 def test_bad_coordinates_and_counts(self):
  d=sample();d['receivers'][0]['gps']=[999,0];d['receivers'][0]['users']='NaN'
  row=next(x for x in k.directory_rows(d,(0,0)) if x['name']=='Far')
  self.assertIsNone(row['km']);self.assertEqual(row['users'],0)
 def test_fresh_cache_avoids_network(self):
  with tempfile.TemporaryDirectory() as d:
   cache=Path(d)/'cache.json';cache.write_text(json.dumps(sample()))
   with mock.patch.object(k.urllib.request,'urlopen',side_effect=AssertionError('network')):
    data,state=k.directory_load(cache)
   self.assertEqual(state,'cached');self.assertEqual(len(data['receivers']),6)
 def test_offline_fallback_and_atomic_output(self):
  with tempfile.TemporaryDirectory() as d:
   cache=Path(d)/'cache.json';out=Path(d)/'out.tsv';cache.write_text(json.dumps(sample()))
   with mock.patch.object(k.urllib.request,'urlopen',side_effect=OSError('offline')):
    self.assertEqual(k.directory_main(['0','0',str(cache),str(out),'--refresh']),0)
   rows=out.read_text().splitlines();self.assertIn('stale cache',rows[0])
   self.assertTrue(all(len(x.split('\t'))==7 for x in rows[1:]));self.assertFalse(out.with_suffix('.tmp').exists())
 def test_origin_not_sent_to_directory(self):
  with tempfile.TemporaryDirectory() as d:
   cache=Path(d)/'cache.json'
   response=mock.MagicMock();response.__enter__.return_value.read.return_value=json.dumps(sample()).encode()
   with mock.patch.object(k.urllib.request,'urlopen',return_value=response) as call:
    k.directory_main(['43.35','-8.4',str(cache),str(Path(d)/'out')])
   request=call.call_args.args[0]
   self.assertEqual(request.full_url,k.DIRECTORY_URL)
 def test_snr_sort_ignores_invalid_and_breaks_ties_by_distance(self):
  d=sample()
  for i,snr in enumerate((28,9,-97,99,True,28)):
   d['receivers'][i]['snr_all']=snr
  self.assertEqual([(x['name'],x['snr']) for x in k.directory_rows(d,(0,0),'snr')],
                   [('Far',28),('Near station',9),('Unknown',None)])
  d['receivers'][1]['snr_all']=28
  self.assertEqual([x['name'] for x in k.directory_rows(d,(0,0),'snr')],
                   ['Near station','Far','Unknown'])
  d['receivers'][0]['snr_all']=0
  self.assertEqual([x['snr'] for x in k.directory_rows(d,None,'snr')],[28,0,None])
 def test_arbitrary_origin_changes_order(self):
  self.assertEqual([x['name'] for x in k.directory_rows(sample(),(0,2))],
                   ['Far','Near station','Unknown'])
 def test_cli_snr_with_stale_cache_does_not_connect(self):
  with tempfile.TemporaryDirectory() as d:
   cache=Path(d)/'cache.json';out=Path(d)/'out.tsv'
   doc=sample();doc['receivers'][0]['snr_all']=29
   cache.write_text(json.dumps(doc));k.os.utime(cache,(0,0))
   with mock.patch.object(k.urllib.request,'urlopen',side_effect=AssertionError('network')):
    self.assertEqual(k.directory_main(['0','0',str(cache),str(out),'--order','snr','--cache-only']),0)
   rows=out.read_text().splitlines()
   self.assertIn('stale cache',rows[0])
   self.assertEqual(rows[1].split('\t')[-2:],['http://far.test:8073','29'])
   self.assertEqual(rows[-1].split('\t')[-1],'-')
 def test_cache_only_without_cache_never_connects(self):
  with tempfile.TemporaryDirectory() as d:
   with mock.patch.object(k.urllib.request,'urlopen',side_effect=AssertionError('network')):
    with self.assertRaisesRegex(ValueError,'No cached directory'):
     k.directory_load(Path(d)/'missing.json',cache_only=True)
 def test_radio_knob_does_not_tune_local_vfo(self):
  # Compile the actual production handler with observable local/remote VFO stubs.
  source=(ROOT/'src/screen_main.c').read_text();start=source.index('static void knob_turn(int16_t diff, uint16_t dt) {')
  pos=source.index('{',start);depth=1;end=pos+1
  while depth:
   depth+=(source[end]=='{')-(source[end]=='}');end+=1
  body=source[start:end]
  harness='''#include <assert.h>\n#include <stdbool.h>\n#include <stdint.h>\nstatic int marker;\nstatic int *dialog_kiwi=&marker;\nstatic bool active;\nstatic int local=7000000, remote=7100000, callbacks;\nstatic bool dialog_type_is_run(int *p) { assert(p==dialog_kiwi); return active; }\nstatic void freq_shift(int16_t n,uint16_t dt) { (void)dt;local+=n*10; }\nstatic void dialog_rotary(int32_t n) {callbacks++;if(active)remote+=n*100;}\n'''+body+'''\nint main(void) {active=true;knob_turn(4,1);knob_turn(-2,200);assert(local==7000000);assert(remote==7100200);assert(callbacks==2);active=false;knob_turn(3,10);assert(local==7000030);assert(remote==7100200);assert(callbacks==3);return 0;}\n'''
  with tempfile.TemporaryDirectory() as d:
   p=Path(d);(p/'knob.c').write_text(harness)
   subprocess.run(['cc','-std=c11','-Wall','-Wextra','-Werror',str(p/'knob.c'),'-o',str(p/'knob')],check=True)
   subprocess.run([str(p/'knob')],check=True)

if __name__=='__main__':unittest.main()
