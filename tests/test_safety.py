import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock
from datetime import datetime, timezone
from telethon import types, functions, errors
from telegram_api import Channels, protect
from worker import Wait, Unavailable
from storage import Store
from filters import Profile,evaluate


class Persistence(unittest.TestCase):
    @unittest.skipUnless(os.name=='nt','Windows only')
    def test_dpapi(self):
        ciphertext=protect(b'test string')
        self.assertNotIn(b'test string',ciphertext)
        self.assertEqual(protect(ciphertext,True),b'test string')

    def test_failed_migration_rolls_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            db=Store(p/'local.sqlite')
            try:
                path=p/'memory.json'
                path.write_text(json.dumps(dict(done=[1],pool={'a':dict(id=1,posts='bad',username='one')})))
                with self.assertRaises(ValueError):
                    db.import_legacy(p)
                self.assertEqual(db.counts()['total'],0)
                self.assertIsNone(db.get('migration'))
                path.write_text('{')
                with self.assertRaises(ValueError):
                    db.import_legacy(p)
                self.assertEqual(path.read_text(),'{')
            finally:
                db.close()


class Adapter(unittest.IsolatedAsyncioTestCase):
    async def test_public_only_full_posts_and_rate_limit(self):
        now=datetime.now(timezone.utc)
        pub=types.Channel(id=5,title='Публикации',username='public_example',
                          date=now,photo=types.ChatPhotoEmpty(),broadcast=True)
        other=types.Channel(id=6,title='Частный',date=now,photo=types.ChatPhotoEmpty(),broadcast=True)
        client=AsyncMock()
        from types import SimpleNamespace as Record
        client.return_value=Record(chats=[pub,other],full_chat=Record(linked_chat_id=None,
                                   pinned_msg_id=None,about='',participants_count=400))
        adapter=Channels(client)
        self.assertEqual(await adapter.search('слово'),[(5,'public_example')])
        self.assertIsInstance(client.await_args.args[0],functions.contacts.SearchRequest)
        client.get_messages.return_value=[types.Message(id=i,peer_id=types.PeerChannel(5),
            message='Я пишу о том, что увидел. '*22+'Керамика',date=now,views=200) for i in range(8)]
        raw,_=await adapter.fetch('public_example',5)
        self.assertEqual(evaluate(raw,Profile(keywords=['керамика']))['matched'],['керамика'])
        with self.assertRaises(Unavailable):
            await adapter.fetch('public_example',10)
        client.side_effect=errors.FloodWaitError(request=None,capture=450)
        with self.assertRaises(Wait) as err:
            await adapter.related('public_example',5)
        self.assertEqual(err.exception.seconds,450)
