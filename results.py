from collections import Counter
import io
import threading
import time
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from filters import Profile, assess, relax


class Query(BaseModel):
    model_config = ConfigDict(extra='forbid')
    profile: Profile
    group: Literal['all','candidates','ok','near','review','reject'] = 'all'
    sort: Literal['score','title','subs','reach','er','week','days','status','fetched'] = 'score'
    descending: bool = True
    q: str = Field('',max_length=140)
    status: str = Field('',max_length=60)
    job: int = Field(0,ge=0)
    page: int = Field(1,ge=1)
    size: int = Field(30,ge=1,le=100)


class Index:
    def __init__(self,db):
        self.db = db
        self.lock = threading.Lock()
        self.key = self.cached = None

    def rows(self,f):
        with self.lock:
            key = (self.db.revision, f.model_dump_json(), int(time.time()/60))
            if self.key!=key:
                self.cached = assess(self.db.cards(),f)
                self.key = key
            return self.cached

    def select(self,q,live=False):
        rows = assess(self.db.cards(), q.profile) if live else self.rows(q.profile)
        if q.job:
            ids = {x['channel'] for x in self.db.query('SELECT channel FROM hits WHERE job=?',(q.job,))}
            rows = [r for r in rows if r['id'] in ids]
        if q.q.strip():
            part = q.q.strip().casefold().lstrip('@')
            rows = [r for r in rows if part in (r['title']+' '+r['username']).casefold()]
        if q.status:
            rows = [r for r in rows if r['status']==q.status]
        counts = dict(Counter(r['group'] for r in rows),all=len(rows))
        counts['candidates'] = counts.get('ok',0)+counts.get('review',0)
        if q.group=='candidates':
            rows = [r for r in rows if r['group'] in ('ok','review')]
        elif q.group!='all':
            rows = [r for r in rows if r['group']==q.group]
        if live:
            rows = [r for r in rows if r['group']=='ok' and r['verified'] and not r['blocked']]
        valid = [r for r in rows if r.get(q.sort) is not None]
        valid.sort(key=lambda r:r[q.sort],reverse=q.descending)
        return valid+[r for r in rows if r.get(q.sort) is None],counts

    def page(self,q):
        rows,counts = self.select(q)
        n = len(rows)
        page = min(q.page,max(1,(n+q.size-1)//q.size))
        begin = (page-1)*q.size
        reasons = Counter(s.split(' · ')[0] for r in rows for s in r['reasons'])
        return dict(rows=rows[begin:begin+q.size],total=n,page=page,counts=counts,
                    eligible=sum(r['group']=='ok' for r in rows), reasons=reasons.most_common(5))

    def preview(self,f):
        before = self.rows(f)
        after = assess(self.db.cards(),relax(f))
        def totals(rows):
            return dict(candidates=sum(r['group'] in ('ok','review') for r in rows),
                        accepted=sum(r['group']=='ok' for r in rows))
        return dict(profile=relax(f),before=totals(before),after=totals(after))


COLS = [('Название','title',32),('Канал','username',21),('Ссылка','link',34),('Балл','score',10),
        ('Подписчики','subs',15),('Медианный охват','reach',21),('ER, %','er',11),
        ('Постов за 7 дней','week',19),('Дней без постов','days',19),('Статус','status',20),
        ('Контакт для сотрудничества','contact',32),('Совпадения','matched',38),('Источник','source',26),
        ('Дата сбора','fetched',17),('Проверено 18+','confirmed',18)]


def workbook(rows):
    book = Workbook()
    sheet = book.active
    sheet.title = 'Каналы'
    for i,(name,_,width) in enumerate(COLS,1):
        cell = sheet.cell(1,i,name)
        cell.font = Font(bold=True,color='FFFFFF')
        cell.fill = PatternFill('solid',fgColor='17181A')
        sheet.column_dimensions[get_column_letter(i)].width = width
    sheet.row_dimensions[1].height = 23
    for j,row in enumerate(rows,2):
        data = dict(row, link='https://t.me/'+row['username'],username='@'+row['username'],
                    matched=', '.join(row['matched']), confirmed='Да')
        for i,(_,key,_) in enumerate(COLS,1):
            v = data.get(key)
            cell = sheet.cell(j,i)
            if isinstance(v,str):
                cell.value = ''.join(c for c in v if c.isprintable())[:32000]
                cell.data_type = 's'
            else:
                cell.value = v
            if key=='link':
                cell.hyperlink = v
                cell.style = 'Hyperlink'
            cell.alignment = Alignment(vertical='top',wrap_text=True)
    sheet.freeze_panes = 'A2'
    sheet.auto_filter.ref = sheet.dimensions
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
