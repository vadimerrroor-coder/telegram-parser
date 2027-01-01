import tempfile
import unittest
from pathlib import Path
from storage import Store
from filters import Profile
from worker import Engine, Wait
from test_filters import sample


class Fake:
    def __init__(self):
        self.counter = 0
        self.flood = True

    async def lookup(self,name):
        return 45, 'sample_blog'

    async def search(self,q):
        return [(45,'sample_blog'),(45,'sample_blog')]

    async def fetch(self,name,expected):
        self.counter += 1
        return sample(), []

    async def related(self,name,expected):
        if self.flood:
            self.flood = False
            raise Wait(2)
        return [(45,'sample_blog')]


class Jobs(unittest.IsolatedAsyncioTestCase):
    async def test_flood_restart_and_dedup(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)/'test.sqlite'
            db = Store(path)
            api = Fake()
            now = [9000]
            eng = Engine(db,lambda: api, interval=0,clock=lambda: now[0])
            job = eng.start(Profile(seeds=['sample_blog'],keywords=['музей']))
            await eng.task
            self.assertEqual(eng.status()['state'],'waiting')
            self.assertEqual(db.counts()['cards'],1)
            db.close()
            db = Store(path)
            eng = Engine(db,lambda: api,interval=0,clock=lambda:now[0])
            with self.assertRaises(ValueError):
                eng.resume(job)
            now[0] += 3
            eng.resume(job)
            await eng.task
            self.assertEqual(eng.status()['state'],'done')
            self.assertEqual(eng.status()['checked'],1)
            self.assertEqual(api.counter,1)
            self.assertEqual(db.counts()['cards'],1)
            db.close()

    async def test_pause_resume_and_refresh_by_id(self):
        import asyncio
        from unittest.mock import AsyncMock
        with tempfile.TemporaryDirectory() as tmp:
            db=Store(Path(tmp)/'test.sqlite')
            try:
                fake=Fake()
                fake.flood=False
                gate=asyncio.Event()
                ready=asyncio.Event()
                async def fetch(name, expected):
                    ready.set()
                    await gate.wait()
                    return sample(),[]
                fake.fetch=fetch
                eng=Engine(db,lambda:fake,interval=0)
                job=eng.start(Profile(seeds=['sample_blog']))
                await asyncio.wait_for(ready.wait(),3)
                await eng.halt()
                self.assertEqual(eng.status()['state'],'paused')
                self.assertEqual(eng.status()['pending'],1)
                gate.set()
                eng.resume(job)
                await eng.task
                db.annotate(45,status='избранное',proof='Временная проверка')
                fake.fetch=AsyncMock(return_value=(sample(username='renamed'),[]))
                eng.start(Profile(),refresh=[45,'sample_blog'])
                await eng.task
                self.assertEqual(db.counts()['cards'],1)
                self.assertEqual(db.cards()[0]['status'],'избранное')
                self.assertEqual(db.cards()[0]['proof'],'')
                self.assertEqual(db.cards()[0]['username'],'renamed')
            finally:
                db.close()

    async def test_search_from_cached_matches(self):
        from unittest.mock import AsyncMock
        with tempfile.TemporaryDirectory() as tmp:
            db=Store(Path(tmp)/'test.sqlite')
            try:
                fake=Fake()
                fake.search=AsyncMock(return_value=[])
                fake.related=AsyncMock(return_value=[])
                eng=Engine(db,lambda:fake,interval=0)
                eng.start(Profile(phrases=['музей']),suggestions=[(45,'sample_blog')])
                await eng.task
                fake.related.assert_awaited_once_with('sample_blog',45)
                self.assertEqual(eng.status()['state'],'done')
            finally:
                db.close()
