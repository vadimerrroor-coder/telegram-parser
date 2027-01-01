import json
import tempfile
import unittest
from pathlib import Path

from storage import Store


class ImportTests(unittest.TestCase):
    def test_import_survives_restart_without_credentials(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            memory = dict(done=[11, 12], expanded=[11], tried=['first'], pool={
                'first': dict(id=11, username='first', title='Канал', posts=[], subs=120)})
            (root/'memory.json').write_text(json.dumps(memory))
            (root/'settings.json').write_text(json.dumps(dict(
                statuses={'@FIRST': 'ответил'}, fields={'api_hash': 'dummy', 'subs_min': '25'})))
            for _ in range(2):
                db = Store(root/'test.sqlite')
                db.import_legacy(root)
                self.assertEqual(db.counts(), dict(total=2, cards=1, statuses=1))
                self.assertEqual(db.cards()[0]['status'], 'ответил')
                self.assertNotIn('dummy', str(db.get('legacy')))
                db.close()
