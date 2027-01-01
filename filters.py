"""Deterministic, local assessment. Topic fit never establishes the age of an audience."""
import re
import time
from datetime import datetime, timezone
from functools import lru_cache
from statistics import median

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_ENTRY = 120


class Profile(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    keywords: list[str] = Field(default_factory=list, max_length=200)
    phrases: list[str] = Field(default_factory=list, max_length=35)
    seeds: list[str] = Field(default_factory=list, max_length=30)
    stopwords: list[str] = Field(default_factory=lambda: ['казино', 'букмекер*', 'обнал*'], max_length=200)
    stopwords_head: list[str] = Field(default_factory=lambda: ['барахолка', 'вакансии', 'магазин'], max_length=200)
    match_all: bool = False
    subs_min: int = Field(50, ge=0, le=500_000_000)
    subs_max: int = Field(1500, ge=1, le=500_000_000, validate_default=True)
    min_reach: int = Field(0, ge=0, le=500_000_000)
    min_er: float = Field(0, ge=0, le=10000)
    max_er: float = Field(0, ge=0, le=10000, validate_default=True)
    min_personal: int = Field(20, ge=0, le=100)
    max_inactive_days: int = Field(7, ge=1, le=3650)
    min_week: int = Field(3, ge=0, le=30)
    max_ad_share: int = Field(40, ge=0, le=100)
    min_score: int = Field(0, ge=0, le=100)
    need_chat: bool = False
    require_ad_signal: bool = False
    ru_only: bool = True
    skip_checked: bool = True
    max_check: int = Field(100, ge=1, le=2000)
    want: int = Field(30, ge=1, le=1000)

    @field_validator('keywords','phrases','stopwords','stopwords_head','seeds',mode='before')
    @classmethod
    def clean(cls, values, info):
        # Normalize before Field(max_length=...) counts the entries.
        if not isinstance(values, (tuple,list)):
            raise ValueError('Ожидается список значений.')
        unique = {}
        for pos, entry in enumerate(values,1):
            if not isinstance(entry,str):
                raise ValueError(f'Значение №{pos} должно быть текстом.')
            value = ' '.join(entry.split())
            if not value:
                continue
            if len(value)>MAX_ENTRY:
                raise ValueError(f'Значение №{pos} длиннее {MAX_ENTRY} символов.')
            if value=='*' or '*' in value[:-1]:
                raise ValueError(f'В значении №{pos} звёздочку можно ставить только в конце слова.')
            if info.field_name=='seeds':
                m = re.fullmatch(r'(?:(?:https?://)?t\.me/|@)?([a-zA-Z][a-zA-Z0-9_]{3,31})/?',value,re.I|re.ASCII)
                if not m:
                    raise ValueError(f'Для значения №{pos} укажите публичный адрес @channel или t.me/channel.')
                value = m[1].lower()
            unique.setdefault(normalize(value),value)
        return list(unique.values())

    @field_validator('subs_max','max_er')
    @classmethod
    def valid_upper_bound(cls, value, info):
        if info.field_name=='subs_max' and value<info.data.get('subs_min',0):
            raise ValueError('Максимум подписчиков меньше минимума.')
        if info.field_name=='max_er' and value and value<info.data.get('min_er',0):
            raise ValueError('Максимальный ER меньше минимального. Ноль отключает верхний предел.')
        return value


def relax(f):
    return f.model_copy(update=dict(
        subs_min=int(f.subs_min*.75), subs_max=min(500_000_000,round(f.subs_max*1.5)),
        max_inactive_days=min(3650,2*f.max_inactive_days), min_week=max(0,f.min_week-1),
        min_personal=max(0,f.min_personal-10), min_reach=int(f.min_reach*.8),
        min_score=max(0,f.min_score-10), min_er=round(f.min_er*.8,1),
        max_er=min(10000,f.max_er*1.2), max_ad_share=min(100,f.max_ad_share+10)))


FIRST = re.compile(r'\b(?:я|меня|мне|мной|мои|мой|моя|мо[её]|мою|нам|мы|нас|наш[аи]?)\b')
AD = re.compile(r'\b(?:erid|промокод\w*|скидк\w*|закажи\w*|купить|реклама|партнерск\w*)\b')
NO_AD = re.compile(r'\b(?:без рекламы|не (?:беру|размещаю|принимаю|публикую|продаю) реклам\w*|'
                   r'реклам\w* не (?:беру|размещаю|принимаю|публикую|продаю)\w*|no ads)\b')
YOUNG = re.compile(r'\b(?:школ(?:а|ы|е|у|ой|ьн\w*)|лицеист\w*|несовершеннолетн\w*|'
                   r'(?:[1-9]|10|11)[ -]?(?:й |ом )?класс\w*|огэ|егэ|подростк\w*|'
                   r'мне\s+(?:1[0-7]|[6-9])(?:\s+лет)?|1[0-7]\s+лет)\b')
OFFER = re.compile(r'\b(?:по рекламе|для рекламы|сотрудничеств\w*|рекламодател\w*|прайс|'
                   r'реклам(?:а|ы|у)\s*[:—-]|по вопросам размещения)')
CONTACT = re.compile(r'(?<![\w/])@[a-z][a-z0-9_]{4,31}\b|[\w.+-]+@[\w-]+\.[\w.-]+', re.I)
LAT = re.compile('[a-z]+')
CYR = re.compile('[а-я]+')


def normalize(text):
    return ' '.join(text.lower().replace('ё','е').split())


@lru_cache(maxsize=1024)
def pattern(word):
    word = normalize(word)
    key = word.rstrip('*')
    return key, re.compile(r'(?<!\w)'+re.escape(key)+('' if word.endswith('*') else r'(?!\w)'))


def hits(words, text):
    return [word for word in words if pattern(word)[0] in text and pattern(word)[1].search(text)]


def facts(raw):
    if '_facts' in raw:
        return raw['_facts']
    posts = raw.get('posts',[])[:30]
    head = normalize(raw['title']+' '+raw.get('about',''))
    adtext = normalize(raw.get('about','')+'\n'+raw.get('ptxt',''))
    texts = [normalize(p.get('t') or '') for p in posts]
    content = '\n'.join(texts)
    blob = head+'\n'+content
    n = len(posts) or 1
    dates = []
    for p in posts:
        d = datetime.fromisoformat(p['d'].replace('Z','+00:00'))
        dates.append((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())
    count = lambda rx: sum(bool(rx.search(t)) for t in texts)
    contact = ''
    for line in (raw.get('about','')+'\n'+raw.get('ptxt','')).splitlines():
        if OFFER.search(normalize(line)):
            x = CONTACT.search(line)
            if x and x[0].lower() != '@'+raw['username'].lower():
                contact = x[0]
                break
    latin_count = sum(map(len,LAT.findall(blob)))
    is_ru = bool(CYR.search(blob)) if not latin_count else sum(map(len,CYR.findall(blob))) >= latin_count
    a = dict(head=head, content=content, blob=blob, dates=dates,
             young=bool(YOUNG.search(head) or YOUNG.search(adtext) or YOUNG.search(content)),
             no_ad=bool(NO_AD.search(head+' '+adtext)), offer=bool(OFFER.search(adtext)),
             personal=round(100*sum(bool(FIRST.search(t)) or bool(p.get('vn'))
                                    for t,p in zip(texts,posts))/n),
             forward=round(100*sum(bool(p.get('fw')) for p in posts)/n),
             ads=round(100*count(AD)/n), contact=contact,
             russian=is_ru)
    raw['_facts'] = a
    return a


def evaluate(raw, f, now=None):
    now = time.time() if now is None else now
    a = facts(raw)
    hard, soft, missing = [], [], []
    topics = hits(f.keywords,a['blob'])
    phrases = hits(f.phrases,a['content'])
    if a['young']:
        hard.append('Школьная тематика или признаки несовершеннолетней аудитории')
    if a['no_ad'] or raw.get('status')=='отказ':
        hard.append('Автор отказался от рекламы')
    if f.ru_only and not a['russian']:
        hard.append('Мало русскоязычного текста')
    stop = hits(f.stopwords,a['blob']) + hits(f.stopwords_head,a['head'])
    if stop:
        hard.append('Стоп-слова · '+', '.join(stop[:4]))
    need = len(f.keywords)+len(f.phrases)
    if need and (len(topics)+len(phrases) < (need if f.match_all else 1)):
        hard.append('Недостаточно совпадений по теме')
    if a['forward'] > 50:
        hard.append('Репосты составляют больше половины публикаций')
    if f.need_chat and not raw.get('chat_link'):
        hard.append('Нет публичной ссылки на чат')
    if f.require_ad_signal and not a['offer']:
        hard.append('Нет условий сотрудничества')
    if not raw.get('proof') or not 0 <= now-raw.get('verified',0) < 30*86400:
        missing.append('Нужна проверка ограничения доступа 18+')
    if len(a['dates']) < 5:
        missing.append('Нужно хотя бы 5 публикаций')
    latest = max(a['dates'],default=None)
    days = max(0,int((now-latest)/86400)) if latest else None
    if days is not None and days>f.max_inactive_days:
        soft.append(f"Последний пост {days} дн. назад, предел {f.max_inactive_days}")
    week = sum(0<=now-d<7*86400 for d in a['dates'])
    if week<f.min_week:
        soft.append(f"Постов за 7 дней · {week} из {f.min_week}")
    subs = raw.get('subs')
    if subs is None:
        missing.append('Нет данных о подписчиках')
    elif not f.subs_min<=subs<=f.subs_max:
        soft.append(f"Подписчиков {subs}, диапазон {f.subs_min}–{f.subs_max}")
    v = [p['v'] for p,d in zip(raw['posts'],a['dates']) if now-d>=86400 and p.get('v') is not None][:10]
    reach = round(median(v)) if v else None
    er = round(reach*100/subs,1) if subs and reach is not None else None
    if reach is None and (f.min_reach or f.min_er or f.max_er):
        missing.append('Нет просмотров у постов старше суток')
    if reach is not None and reach<f.min_reach:
        soft.append(f"Охват {reach} ниже {f.min_reach}")
    if er is not None and (er<f.min_er or (f.max_er and er>f.max_er)):
        soft.append(f"ER {er}% вне диапазона")
    if a['personal']<f.min_personal:
        soft.append(f"Личных постов {a['personal']}%, минимум {f.min_personal}%")
    if a['ads']>f.max_ad_share:
        soft.append(f"Признаки рекламы в {a['ads']}%, максимум {f.max_ad_share}%")
    score = round(30*(len(topics)+len(phrases))/max(1,need) if need else 15)
    score += round(min(25,a['personal']*.35)+min(20,week*4)+min(15,(er or 0)*.5)+10*(1-a['forward']/100))
    if score<f.min_score:
        soft.append(f"Балл {score} ниже {f.min_score}")
    group = 'reject' if hard else 'near' if soft else 'review' if missing else 'ok'
    blocked = a['young'] or a['no_ad'] or raw.get('status')=='отказ'
    return dict(id=raw['id'], title=raw['title'], username=raw['username'], group=group,
                subs=subs, reach=reach, er=er, week=week, days=days, score=score,
                status=raw.get('status',''), reasons=hard+missing+soft, soft=soft,
                matched=topics+phrases, personal=a['personal'], ads=a['ads'], blocked=blocked,
                offer=a['offer'], contact=a['contact'] if group=='ok' else '',
                source=raw.get('source','Архив'), fetched=raw.get('fetched',''),
                verified=bool(raw.get('proof') and 0<=now-raw.get('verified',0)<30*86400),
                proof=raw.get('proof','') if not blocked else '', archived=not raw.get('updated'))


def assess(cards, profile, now=None):
    now = now or time.time()
    rows = []
    for raw in cards:
        try:
            rows.append(evaluate(raw,profile,now))
        except (ValueError,TypeError,KeyError,OverflowError,AttributeError):
            rows.append(dict(id=raw['id'],username=raw.get('username',''), title=raw.get('title',''),
                        group='review',score=0, reasons=['Карточка повреждена, обновите данные'],
                        matched=[],soft=[],blocked=True,status=raw.get('status',''),archived=True))
    return rows
