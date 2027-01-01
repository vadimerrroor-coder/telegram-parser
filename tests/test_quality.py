"""Small independent, synthetic topic labels. This is not a real-world precision estimate."""
import unittest
from test_filters import sample
from filters import Profile
from results import Query, Index
from types import SimpleNamespace


# Topic: a blog about creative photography, not a random mention of a picture.
LABELS = [
    (True,'Моя первая ночная фотосъёмка'),
    (True,'Вчера я снимал портреты в студии. Разбираю свет'),
    (False,'Я фотографировал расписание автобуса, чтобы не забыть'),
    (True,'Покажу мои уличные фотографии'),
    (True,'Фотодневник. Как я ищу сюжеты в поездках'),
    (False,'Я бегаю десять километров в день'),
    (True,'Что я беру на выездную съёмку'),
    (True,'Фотопроект о городе, который я так люблю'),
    (True,'Собираю свою первую фотокнигу'),
    (True,'Мой опыт с длинной выдержкой на воде'),
    (True,'Я сравнил объективы для съёмки деталей'),
    (False,'Я заказал фото на паспорт, как обещал'),
    (True,'Я вернулся к плёнке. Почему я выбрал аналоговую фотографию'),
    (True,'Как я снимаю портрет без вспышки'),
    (True,'Мой фотоаппарат после года в горах'),
    (True,'Что мне дала первая фотопрогулка'),
    (False,'Мой походный дневник и советы по снаряжению'),
    (True,'Я учусь технике съёмки с проводкой'),
    (True,'Мой портретный проект для выставки'),
    (True,'Фотографии с места, куда я вернулся спустя год'),
    (True,'Я тестирую новый объектив на закате'),
    (True,'Я фотографирую танец и движение'),
    (False,'Выбираю велосипед и собираю отзывы'),
    (True,'Мои заметки по обработке снимков'),
    (True,'Я осваиваю макрофотографию'),
    (True,'Мои приёмы съёмки в дождь'),
    (False,'Я изучаю словарь и читаю книги'),
    (True,'Как я выбираю фокусное расстояние для портрета'),
    (True,'Мой первый фоторепортаж с фестиваля'),
]


class Precision(unittest.TestCase):
    def test_top_twenty(self):
        cards=[sample(text,id=i+1,username='sample_'+str(i),proof='') for i,(_,text) in enumerate(LABELS)]
        db=SimpleNamespace(revision=1,cards=lambda:cards)
        f=Profile(keywords=['фото*','портрет*','съёмк*','объектив*','выдержк*'])
        result=Index(db).page(Query(profile=f,group='candidates'))
        matches=result['rows'][:20]
        score=sum(LABELS[r['id']-1][0] for r in matches)
        self.assertEqual(len(matches),20)
        self.assertGreaterEqual(score,16)
        self.assertEqual(result['eligible'],0)
        print(f'Synthetic topic precision: {score}/20 ({len(cards)} cards)')
