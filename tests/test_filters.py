import time
import unittest
from datetime import datetime, timezone, timedelta
from filters import Profile, evaluate, relax


def sample(text='Сегодня я ходил в музей и расскажу о выставке', **kw):
    now = datetime.now(timezone.utc)
    x = dict(id=45, username='sample_blog', title='Записки', about='Личный блог', subs=250,
             posts=[dict(d=(now-timedelta(hours=26*i)).isoformat(),t=text,v=100+i,fw=False)
                    for i in range(10)], verified=int(time.time()), proof='Подтверждение режима 18+')
    return dict(x, **kw)


class Rules(unittest.TestCase):
    def test_change_topic_and_immutable_exclusions(self):
        raw = sample()
        f = Profile(keywords=['музе*'])
        self.assertEqual(evaluate(raw,f)['group'], 'ok')
        self.assertEqual(evaluate(raw,Profile(keywords=['футбол']))['group'], 'reject')
        self.assertEqual(evaluate(sample(proof=''),relax(f))['group'], 'review')
        self.assertEqual(evaluate(sample(about='Я в 9 классе'),relax(f))['group'],'reject')
        self.assertEqual(evaluate(sample(about='Без рекламы'),relax(f))['group'],'reject')
        self.assertEqual(evaluate(raw,Profile(stopwords=['выставк*']))['group'],'reject')

    def test_near_miss_still_requires_verification(self):
        raw=sample(subs=2000,proof='')
        self.assertEqual(evaluate(raw,Profile())['group'],'near')
        self.assertEqual(evaluate(raw,relax(Profile()))['group'],'review')
        self.assertNotEqual(evaluate(sample(verified=10),Profile())['group'],'ok')

    def test_topic_and_archive_filters(self):
        from results import Index, Query
        from types import SimpleNamespace
        index=Index(SimpleNamespace(revision=1,cards=lambda:[sample(),sample('Сегодня я с друзьями',id=92)]))
        q=Query(profile=Profile(keywords=['музей']),group='candidates')
        self.assertEqual(index.page(q)['total'],1)
        self.assertEqual(index.page(q.model_copy(update={'group':'all'}))['total'],2)
        q.profile=Profile(keywords=['футбол'])
        self.assertEqual(index.page(q)['total'],0)
