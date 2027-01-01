"""Profile input tests use fabricated topics, no accounts or network."""
import unittest
from pydantic import ValidationError

from filters import Profile


class FormValidation(unittest.TestCase):
    def test_duplicates_do_not_consume_limit_or_change_order(self):
        profile = Profile(keywords=[' Театр  ', 'Кино','театр','кино']*20,
                          phrases=['Всё    рядом','все рядом'],
                          seeds=['@example','https://t.me/EXAMPLE/']*20)
        self.assertEqual(profile.keywords,['Театр','Кино'])
        self.assertEqual(profile.phrases,['Всё рядом'])
        self.assertEqual(profile.seeds,['example'])

    def test_keywords_keep_first_200_distinct_topics(self):
        topics=['Тема '+str(i) for i in range(200)]
        pasted=topics[:185]+['  тЕма   7 ']+topics[185:]+[topics[0]]
        self.assertEqual(Profile(keywords=pasted).keywords,topics)
        with self.assertRaises(ValidationError) as err:
            Profile(keywords=pasted+['Лишняя тема'])
        self.assertEqual(err.exception.errors()[0]['loc'],('keywords',))

    def test_limits_apply_to_distinct_entries(self):
        for name,prop in Profile.model_json_schema()['properties'].items():
            if 'maxItems' not in prop:
                continue
            with self.subTest(field=name):
                entries=['demo_'+str(i) for i in range(prop['maxItems'])]
                self.assertEqual(getattr(Profile(**{name:entries}),name),entries)
                with self.assertRaises(ValidationError) as ex:
                    Profile(**{name:entries+['extra_value']})
                self.assertEqual(ex.exception.errors()[0]['loc'],(name,))

    def test_ranges_identify_the_affected_field(self):
        for values,name in [({'subs_min':5000},'subs_max'),
                            ({'subs_min':25,'subs_max':11},'subs_max'),
                            ({'min_er':45,'max_er':12},'max_er')]:
            with self.subTest(name=name):
                with self.assertRaises(ValidationError) as ex:
                    Profile(**values)
                self.assertEqual(ex.exception.errors()[0]['loc'],(name,))
        self.assertEqual(Profile(min_er=30,max_er=0).max_er,0)

    def test_bad_item_names_the_position_without_echoing_input(self):
        for key,item in [('phrases','long'*31),('keywords','*'),('seeds','not a channel')]:
            with self.subTest(name=key):
                with self.assertRaises(ValidationError) as ex:
                    Profile(**{key:['valid_example',item]})
                message=ex.exception.errors()[0]['msg']
                self.assertIn('№2',message)
                if item!='*':
                    self.assertNotIn(item,message)
