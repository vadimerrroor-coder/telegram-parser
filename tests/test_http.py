import http.client
import io
import json
import os
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import openpyxl
import uvicorn
from test_filters import sample
from main import app, KEY


class Web(unittest.TestCase):
    def test_api_security_selection_and_xlsx(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ,ATLAS_DATA=tmp,ATLAS_LEGACY=tmp):
            items = [sample(id=i,username='sample'+str(i),title='=2+2' if i==1 else 'Вторая') for i in [1,2]]
            Path(tmp,'memory.json').write_text(json.dumps({'done':[1,2],'pool':{x['username']:x for x in items}}))
            with socket.socket() as sock:
                sock.bind(('127.0.0.1',0))
                port = sock.getsockname()[1]
                srv = uvicorn.Server(uvicorn.Config(app,log_level='error',access_log=False))
                th = threading.Thread(target=srv.run,kwargs={'sockets':[sock]},daemon=True)
                th.start()
                try:
                    for _ in range(150):
                        if srv.started:
                            break
                        time.sleep(.04)
                    self.assertTrue(srv.started)
                    def call(path,body=None,key=KEY,origin=None):
                        c = http.client.HTTPConnection('127.0.0.1',port,timeout=5)
                        h = {'X-Atlas':key,'Content-Type':'application/json'}
                        if origin:
                            h['Origin']=origin
                        c.request('GET' if body is None else 'POST','/api/'+path,json.dumps(body) if body is not None else None,h)
                        r=c.getresponse()
                        data = r.read()
                        c.close()
                        return r.status,data
                    self.assertEqual(call('state',key='wrong')[0],403)
                    self.assertEqual(call('state',origin='http://elsewhere.test')[0],403)
                    self.assertEqual(call('profile',{'subs_min':500,'subs_max':3})[0],422)
                    bad={'keywords':['demo'+str(x) for x in range(201)],'min_week':31}
                    for route,payload in [('profile',bad),('list',{'profile':bad}),
                                          ('job',{'action':'start','profile':bad})]:
                        code,body=call(route,payload)
                        self.assertEqual(code,422)
                        result=json.loads(body)
                        self.assertEqual(set(result['fields']),{'keywords','min_week'})
                        self.assertIn('201',result['fields']['keywords'])
                        self.assertIn('200',result['fields']['keywords'])
                        self.assertIn('30',result['fields']['min_week'])
                        self.assertNotIn(b'demo12',body)
                    self.assertEqual(json.loads(call('state')[1])['job']['state'],'idle')
                    boot=json.loads(call('bootstrap')[1])
                    self.assertEqual(boot['profile']['keywords'],[])
                    self.assertEqual(boot['limits']['keywords'],{'maxItems':200})
                    self.assertEqual(boot['limits']['min_week'],{'minimum':0,'maximum':30})
                    self.assertEqual(boot['entry_length'],120)
                    code,body=call('profile',{'phrases':['example','pri*vate']})
                    self.assertEqual(code,422)
                    self.assertIn('№2',json.loads(body)['fields']['phrases'])
                    self.assertNotIn(b'pri*vate',body)
                    topics=['Тема '+str(i) for i in range(200)]
                    code,body=call('profile',{'keywords':topics+[' тема  2 ','ТЕМА 17']})
                    self.assertEqual(code,200)
                    self.assertEqual(call('profile',{'keywords':topics+['ещё одна']})[0],422)
                    self.assertEqual(json.loads(call('bootstrap')[1])['profile']['keywords'],topics)
                    code,body=call('account',{'action':'connect','api_id':'secret_input'})
                    self.assertEqual(code,422)
                    self.assertNotIn(b'secret_input',body)
                    self.assertNotIn(b'api_hash',call('bootstrap')[1])
                    query={'profile':{}}
                    self.assertEqual(call('export',query)[0],400)
                    for i in [1,2]:
                        self.assertEqual(call('channel',dict(id=i,proof='Проверено на тестовом примере',status='ответил'))[0],200)
                    query['q']='sample1'
                    listing=json.loads(call('list',query)[1])
                    self.assertEqual((listing['total'],listing['eligible']),(1,1))
                    code,content=call('export',query)
                    self.assertEqual(code,200)
                    book=openpyxl.load_workbook(io.BytesIO(content))
                    ws=book.active
                    self.assertEqual(ws.max_row,2)
                    self.assertEqual(ws['A2'].data_type,'s')
                    self.assertEqual(ws['J2'].value,'ответил')
                    book.close()
                finally:
                    srv.should_exit=True
                    th.join(timeout=8)
