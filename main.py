"""Channel Atlas. Run with launch.py to get a private browser tab."""
import asyncio
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, SecretStr
from starlette.middleware.trustedhost import TrustedHostMiddleware
from telethon import errors

from storage import Store, legacy_dir
from filters import Profile, evaluate, MAX_ENTRY
from results import Index, Query, workbook
from worker import Engine
from telegram_api import Account


BASE = Path(__file__).parent
KEY = secrets.token_urlsafe(32)
logging.getLogger('telethon').setLevel(logging.CRITICAL)


class Login(BaseModel):
    action: Literal['connect','restore','code','password','disconnect','forget']
    api_id: int = Field(0,ge=0,le=2147483647)
    api_hash: SecretStr = SecretStr('')
    phone: SecretStr = SecretStr('')
    remember: bool = False
    code: SecretStr = SecretStr('')
    password: SecretStr = SecretStr('')


class Update(BaseModel):
    id: int = Field(gt=0)
    status: Literal['','написал','ответил','договорились','отказ','избранное'] | None = None
    proof: str | None = Field(None,max_length=250)


class JobAction(BaseModel):
    action: Literal['start','pause','resume','stop','refresh']
    profile: Profile
    id: int = 0


@asynccontextmanager
async def lifespan(app):
    db = Store()
    try:
        db.import_legacy(legacy_dir())
        index,account = Index(db),Account(db)
        engine = Engine(db,lambda:account.api)
        app.state.db,app.state.account = db,account
        app.state.index,app.state.engine = index,engine
        await asyncio.to_thread(index.rows,Profile.model_validate(db.get('profile',{})))
        yield
    finally:
        if hasattr(app.state,'engine'):
            if app.state.engine.status()['state']=='running':
                await app.state.engine.halt()
            await app.state.account.disconnect()
        db.close()


app = FastAPI(docs_url=None,redoc_url=None,openapi_url=None,lifespan=lifespan)
app.add_middleware(TrustedHostMiddleware,allowed_hosts=['127.0.0.1','localhost'])


@app.middleware('http')
async def guard(req: Request, call_next):
    if req.url.path.startswith('/api/'):
        supplied = req.headers.get('x-atlas','')
        origin = req.headers.get('origin')
        if not secrets.compare_digest(supplied.encode(),KEY.encode()) or (
                origin and origin!='http://'+req.headers['host']):
            return JSONResponse({'detail':'Для доступа откройте окно через run.bat.'},status_code=403)
        length = req.headers.get('content-length','0')
        if not length.isdecimal() or len(length)>8 or int(length)>200000:
            return JSONResponse({'detail':'Слишком большой запрос.'},status_code=413)
    response = await call_next(req)
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; "
        "base-uri 'none'; form-action 'self'; object-src 'none'; connect-src 'self'")
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Cache-Control']='no-store'
    return response


PROFILE_LABELS = {
    'keywords':'Темы и ключевые слова', 'phrases':'Фразы в публикациях',
    'seeds':'Стартовые каналы', 'stopwords':'Стоп-слова', 'stopwords_head':'Стоп-слова в заголовке',
    'subs_min':'Подписчики от', 'subs_max':'Подписчики до', 'min_er':'Минимальный ER',
    'max_er':'Максимальный ER', 'min_reach':'Минимальный охват', 'min_score':'Минимальный балл',
    'min_week':'Постов за 7 дней', 'max_inactive_days':'Дней без постов',
    'min_personal':'Личные посты', 'max_ad_share':'Рекламные посты',
    'want':'Цель по кандидатам', 'max_check':'Лимит проверок'
}
LIMITS = {name:{k:spec[k] for k in ('minimum','maximum','maxItems') if k in spec}
          for name,spec in Profile.model_json_schema()['properties'].items() if name in PROFILE_LABELS}


def field_error(name,err):
    # Allowlist messages. Never echo user input, login credentials or unknown JSON keys.
    limit = LIMITS[name]
    if err['type']=='too_long' and 'maxItems' in limit:
        count = (err.get('ctx') or {}).get('actual_length')
        prefix = f'Уникальных значений — {count}. ' if isinstance(count,int) else ''
        return prefix+f"Допустимо не больше {limit['maxItems']}."
    if err['type']=='value_error' and isinstance((err.get('ctx') or {}).get('error'), ValueError):
        return str(err['ctx']['error'])
    if 'minimum' in limit:
        return f"Укажите число от {limit['minimum']} до {limit['maximum']}."
    return 'Проверьте формат значения.'


@app.exception_handler(RequestValidationError)
async def validation(req, exc):
    fields = {}
    detail = 'Проверьте формат запроса.'
    for err in exc.errors():
        name = next((x for x in reversed(err['loc']) if x in PROFILE_LABELS),None)
        if name:
            fields.setdefault(name,field_error(name,err))
        elif 'api_id' in err['loc']:
            detail = 'API ID должен быть целым числом.'
        elif 'q' in err['loc']:
            detail = 'Запрос в таблице не должен превышать 140 символов.'
    if fields:
        first = next(iter(fields))
        detail = f'{PROFILE_LABELS[first]} — {fields[first]}'
    return JSONResponse({'detail':detail,'fields':fields},status_code=422)


def fail(message):
    raise HTTPException(400,message)


@app.get('/api/bootstrap')
def bootstrap():
    s = app.state
    return dict(profile=s.db.get('profile',Profile().model_dump()), defaults=Profile(),
                limits=LIMITS, entry_length=MAX_ENTRY,
                counts=s.db.counts(),migration=s.db.get('migration'),windows=os.name=='nt',
                statuses=[x['status'] for x in s.db.query("SELECT DISTINCT status FROM channels WHERE status<>''")])


@app.get('/api/state')
def state(since:int=0):
    s = app.state
    job = s.engine.status()
    events = s.db.query('SELECT * FROM events WHERE job=? AND seq>? ORDER BY seq DESC LIMIT 25',
                        (job.get('id',0),since))[::-1]
    return dict(job=job,events=events,revision=s.db.revision,connected=bool(s.account.api),
                saved=s.account.saved,wait=max(0,s.db.get('flood',0)-int(time.time())),counts=s.db.counts())


@app.get('/api/history')
def history():
    return app.state.db.query("""SELECT id,created,state,checked,added,errors,reason,finished,
                json_extract(config,'$.keywords') AS keywords FROM jobs ORDER BY id DESC LIMIT 200""")


@app.get('/api/history/{job}')
def journal(job:int):
    db = app.state.db
    config = db.query('SELECT config FROM jobs WHERE id=?',(job,))
    if not config:
        fail('Задача не найдена.')
    return dict(profile=Profile.model_validate_json(config[0]['config']),
                events=db.query('SELECT ts,msg FROM events WHERE job=? ORDER BY seq DESC LIMIT 100',(job,)))


@app.post('/api/profile')
def profile(f:Profile):
    app.state.db.put('profile',f.model_dump())
    return f


@app.post('/api/list')
def page(q:Query):
    return app.state.index.page(q)


@app.post('/api/preview')
def preview(f:Profile):
    return app.state.index.preview(f)


@app.post('/api/channel')
def annotate(u:Update):
    db = app.state.db
    proof = u.proof.strip() if u.proof is not None else None
    if proof:
        raw = next((r for r in db.cards() if r['id']==u.id),None)
        if not raw or evaluate(raw,Profile())['blocked']:
            fail('Площадка исключена из размещений.')
        if len(proof)<12:
            fail('Опишите, как подтверждено ограничение доступа 18+.')
    try:
        db.annotate(u.id,u.status,proof)
    except KeyError:
        fail('Канал не найден.')
    return dict(ok=True)


@app.post('/api/export')
def export(q:Query):
    rows,_ = app.state.index.select(q,live=True)
    if not rows:
        fail('Нет подходящих площадок с подтверждённым ограничением 18+.')
    return Response(content=workbook(rows),
                    media_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                    headers={'Content-Disposition':'attachment; filename="channels.xlsx"'})


@app.post('/api/job')
async def job(action:JobAction):
    s = app.state
    eng = s.engine
    if s.account.lock.locked():
        fail('Дождитесь окончания входа.')
    try:
        if action.action=='start':
            suggestions = []
            if not s.account.api:
                fail('Подключите Telegram в настройках.')
            if action.profile.keywords or action.profile.phrases:
                cached = await asyncio.to_thread(s.index.rows,action.profile)
                matches = (x for x in cached if x['group']!='reject' and x['matched'])
                suggestions = [(x['id'],x['username']) for x in
                               sorted(matches,key=lambda r:-r['score'])[:5]]
            eng.start(action.profile,suggestions=suggestions)
        elif action.action=='refresh':
            record = s.db.query('SELECT username FROM channels WHERE id=? AND raw IS NOT NULL',(action.id,))
            if not record:
                fail('Канал не найден.')
            eng.start(action.profile,[action.id,record[0]['username']])
        elif action.action=='resume':
            eng.resume(action.id)
        elif action.id and eng.status().get('id')==action.id:
            await eng.halt(final=action.action=='stop')
        else:
            fail('Обновите страницу для получения текущей задачи.')
    except ValueError as ex:
        fail(str(ex))
    return eng.status()


@app.post('/api/account')
async def account(a:Login):
    s = app.state
    acct = s.account
    if s.engine.status()['state']=='running':
        fail('Сначала поставьте поиск на паузу.')
    if acct.lock.locked():
        fail('Ожидайте ответа Telegram.')
    async with acct.lock:
        if a.action in ('disconnect','forget'):
            await acct.disconnect()
            if a.action=='forget':
                s.db.put('sealed',None)
            return dict(step='idle')
        if s.db.get('auth_wait',0)>time.time():
            fail('Дождитесь окончания паузы Telegram.')
        try:
            if a.action in ('connect','restore'):
                result = await asyncio.wait_for(acct.connect(
                    a.api_id,a.api_hash.get_secret_value(),a.phone.get_secret_value(),
                    a.remember,a.action=='restore'),timeout=40)
            else:
                result = await asyncio.wait_for(acct.confirm(a.code.get_secret_value(),
                                             a.password.get_secret_value()),timeout=40)
            return dict(step=result)
        except (errors.FloodWaitError,errors.FloodPremiumWaitError) as ex:
            s.db.put('auth_wait',int(time.time())+ex.seconds+1)
            fail(f'Повторите вход через {ex.seconds} с.')
        except errors.PhoneCodeInvalidError:
            fail('Неверный код. Проверьте сообщение от Telegram.')
        except errors.PasswordHashInvalidError:
            fail('Неверный пароль двухэтапной проверки.')
        except errors.PhoneCodeExpiredError:
            fail('Код истёк. Начните вход заново.')
        except (OSError,asyncio.TimeoutError):
            fail('Нет соединения с Telegram. Проверьте сеть.')
        except Exception:
            fail('Не удалось войти. Проверьте реквизиты или начните вход заново.')


@app.get('/')
def root():
    return FileResponse(BASE/'static'/'index.html')


app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')
