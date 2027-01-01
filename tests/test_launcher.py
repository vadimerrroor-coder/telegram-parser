import json
import os
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit
from http.client import HTTPConnection

import launch


class Launcher(unittest.TestCase):
    def test_ready_before_browser_opens(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, ATLAS_DATA=tmp,ATLAS_LEGACY=tmp):
            response=[]
            reopened = threading.Event()
            pages = []
            original = launch.uvicorn.Server
            state = {}
            def create(config):
                state['server'] = original(config)
                return state['server']
            def open_browser(url,**kwargs):
                try:
                    pages.append(url)
                    if len(pages)>1:
                        reopened.set()
                        return
                    parsed=urlsplit(url)
                    conn=HTTPConnection(parsed.hostname,parsed.port,timeout=4)
                    conn.request('GET','/')
                    r=conn.getresponse()
                    response.append((parsed.hostname, r.status, b'atlas.js' in r.read()))
                    conn.request('GET','/api/bootstrap',headers={'X-Atlas':parsed.fragment})
                    r=conn.getresponse()
                    response.append((r.status,json.loads(r.read())['counts']['cards']))
                    conn.close()
                    # A second launch should notify the active local server, not start another one.
                    if launch.acquire() is None:
                        return
                finally:
                    if reopened.is_set() or not response or len(response)<2:
                        state['server'].should_exit=True
            with patch.object(launch.webbrowser,'open',open_browser),patch.object(launch.uvicorn,'Server',create):
                timer=threading.Timer(6,lambda:setattr(state['server'],'should_exit',True))
                timer.start()
                try:
                    launch.main()
                finally:
                    timer.cancel()
            self.assertEqual(response,[('127.0.0.1',200,True),(200,0)])
            self.assertTrue(reopened.is_set())
            self.assertEqual(len(pages),2)
            self.assertTrue(pages[0]==pages[1])
