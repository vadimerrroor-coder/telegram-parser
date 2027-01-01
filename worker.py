"""Each Telegram operation has its own durable entry. Accepting a result,
scheduling the next steps and advancing the cursor is one transaction."""
import asyncio
import json
import time
from filters import Profile, evaluate
from storage import dump


class Wait(Exception):
    def __init__(self, seconds):
        self.seconds = max(1,int(seconds))


class Unavailable(Exception):
    """No public broadcast channel with that address and ID."""


def enqueue(con, job, kind, value, priority, source):
    con.execute('INSERT OR IGNORE INTO tasks(job,kind,value,priority,source) VALUES(?,?,?,?,?)',
                (job,kind,value,priority,source))


def event(con, job, message, ts):
    con.execute('INSERT INTO events(job,ts,msg) VALUES(?,?,?)',(job,ts,message))


class Engine:
    def __init__(self, db, client, interval=1.1, clock=time.time):
        self.db, self.client, self.interval, self.clock = db, client, interval, clock
        self.task = None
        self.signal = asyncio.Event()
        self.intent = None
        with db.transaction() as con:
            con.execute("""UPDATE jobs SET state='paused',reason='Приложение было закрыто'
                           WHERE state='running'""")

    def status(self, job=None):
        rows = self.db.query('SELECT *, (SELECT count(*) FROM tasks t WHERE t.job=j.id AND done=0) pending FROM jobs j '
                             + ('WHERE j.id=?' if job else 'ORDER BY j.id DESC LIMIT 1'), (job,) if job else ())
        if not rows:
            return dict(state='idle')
        obj = rows[0]
        opts = json.loads(obj.pop('config'))
        obj.update(limit=opts['max_check'], target=opts['want'])
        return obj

    def _ready(self):
        if self.task and not self.task.done():
            raise ValueError('Поиск уже выполняется.')
        if self.clock() < self.db.get('flood',0):
            raise ValueError('Telegram запросил паузу. Дождитесь окончания таймера.')
        if not self.client():
            raise ValueError('Подключите Telegram в настройках.')

    def start(self, f: Profile, refresh=None, suggestions=()):
        self._ready()
        if self.status()['state'] in ('paused','waiting'):
            raise ValueError('Продолжите или завершите текущую задачу.')
        terms = list(dict.fromkeys(t.rstrip('*') for t in (f.keywords or f.phrases)))
        if not (terms or f.seeds or refresh):
            raise ValueError('Укажите тему, фразы или стартовый канал.')
        now = int(self.clock())
        with self.db.transaction() as con:
            job = con.execute("INSERT INTO jobs(created,state,config) VALUES(?,'running',?)",
                              (now,f.model_dump_json())).lastrowid
            if refresh:
                enqueue(con,job,'refresh',dump(refresh),110,'Обновление')
            else:
                for seed in f.seeds:
                    enqueue(con,job,'resolve',seed,100,'Стартовый канал')
                for cid,name in suggestions[:5]:
                    enqueue(con,job,'related',dump([cid,name]),62,'Похожие на совпадение из базы')
                for t in terms:
                    enqueue(con,job,'search',t,65,'Поиск по названию')
            event(con,job,'Задача запущена',now)
        self._launch(job,f)
        return job

    def resume(self, job):
        self._ready()
        s = self.status()
        if s.get('id')!=job or s['state'] not in ('paused','waiting'):
            raise ValueError('Задачу нельзя продолжить.')
        f = Profile.model_validate_json(self.db.query('SELECT config FROM jobs WHERE id=?',(job,))[0]['config'])
        with self.db.transaction() as con:
            con.execute("UPDATE jobs SET state='running',reason='',until_ts=0 WHERE id=?", (job,))
            event(con,job,'Поиск продолжен',int(self.clock()))
        self._launch(job,f)

    def _launch(self, job, f):
        self.intent = None
        self.signal.clear()
        self.task = asyncio.create_task(self._run(job,f))

    async def halt(self, final=False):
        self.intent = 'stopped' if final else 'paused'
        self.signal.set()
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except asyncio.CancelledError:
                pass
        s = self.status()
        if s['state'] in ('running','waiting','paused'):
            self._state(s['id'],self.intent,'Остановлено' if final else 'Приостановлено')

    def _state(self, job, state, reason, until=0):
        now = int(self.clock())
        with self.db.transaction() as con:
            con.execute('UPDATE jobs SET state=?,reason=?,until_ts=?,finished=? WHERE id=?',
                        (state,reason,until,now if state in ('done','stopped') else None,job))
            if until:
                con.execute("INSERT OR REPLACE INTO meta VALUES('flood',?)",(dump(until),))
            event(con,job,reason,now)

    async def _run(self, job, f):
        try:
            while not self.signal.is_set():
                s = self.status(job)
                if not s['pending'] or s['checked']>=f.max_check or s['added']>=f.want:
                    end = ('Очередь обработана' if not s['pending'] else
                           'Достигнут лимит проверок' if s['checked']>=f.max_check else 'Набрано нужное число кандидатов')
                    self._state(job,'done',end)
                    return
                t = self.db.query("""SELECT * FROM tasks WHERE job=? AND done=0
                                     ORDER BY priority DESC, seq LIMIT 1""",(job,))[0]
                try:
                    remote = await asyncio.wait_for(self._step(job,t,f), timeout=55)
                except Wait as ex:
                    self._state(job,'waiting',f'Telegram запросил паузу на {ex.seconds} с. Продолжите после таймера.',
                                int(self.clock())+ex.seconds+1)
                    return
                except Unavailable as issue:
                    with self.db.transaction() as con:
                        con.execute('UPDATE tasks SET done=1 WHERE seq=?',(t['seq'],))
                        con.execute('UPDATE jobs SET errors=errors+1 WHERE id=?',(job,))
                        event(con,job,str(issue) or 'Пропуск · публичный канал недоступен или адрес сменил владельца',int(self.clock()))
                    remote = True
                except (OSError,asyncio.TimeoutError):
                    if t['tries']>=2:
                        self._state(job,'paused','Нет соединения. Проверьте сеть и продолжите поиск.')
                        return
                    with self.db.transaction() as con:
                        con.execute('UPDATE tasks SET tries=tries+1 WHERE seq=?',(t['seq'],))
                        event(con,job,'Сбой сети · повтор через несколько секунд',int(self.clock()))
                    await asyncio.sleep(2**(t['tries']+1))
                    continue
                await asyncio.sleep(self.interval if remote else 0)
        except asyncio.CancelledError:
            raise
        except Exception as ex:
            self._state(job,'paused','Поиск приостановлен. '+type(ex).__name__+' · проверьте доступ и продолжите.')

    async def _step(self, job, task, f):
        api = self.client()
        kind, value, source = task['kind'],task['value'],task['source']
        now = int(self.clock())
        next_ops = []
        raw, result, changed = None, None, False
        remote = True
        if kind == 'search':
            for cid,name in await api.search(value):
                next_ops.append(('check',dump([cid,name]),70,source))
        elif kind == 'resolve':
            cid,name = await api.lookup(value)
            next_ops.append(('check',dump([cid,name]),105,source))
        elif kind == 'related':
            cid,name = json.loads(value)
            for i,n in await api.related(name,cid):
                next_ops.append(('check',dump([i,n]),45,'Рекомендации'))
        elif kind in ('check','refresh'):
            cid,name = json.loads(value)
            previous = self.db.query('SELECT updated,username FROM channels WHERE id=?',(cid,))
            seen = self.db.query('SELECT 1 FROM hits WHERE job=? AND channel=?',(job,cid))
            if seen:
                remote = False
            elif (kind=='check' and f.skip_checked and previous and
                  previous[0]['username']==name and now-previous[0]['updated']<86400):
                remote = False
                if task['priority']==105:
                    next_ops.append(('related',value,44,source))
            else:
                raw, forwards = await api.fetch(name,cid)
                if raw['id']!=cid:
                    raise Unavailable()
                raw['source'] = source
                old = self.db.query('SELECT status FROM channels WHERE id=?',(cid,))
                result = evaluate(dict(raw,status=old[0]['status'] if old else ''), f)
                changed = True
                if kind!='refresh' and not result['blocked'] and (
                        result['group']!='reject' or task['priority']==105):
                    next_ops.append(('related',value,41+result['score']//10,'Рекомендации'))
                    for i,n in forwards[:5]:
                        next_ops.append(('check',dump([i,n]),50,'Публичный репост'))
        else:
            raise ValueError('Неподдерживаемая задача')
        with self.db.transaction() as con:
            if changed:
                con.execute("""INSERT INTO channels(id,username,raw,updated) VALUES(?,?,?,?)
                    ON CONFLICT(id) DO UPDATE SET raw=excluded.raw,updated=excluded.updated,
                    proof=CASE WHEN username=excluded.username THEN proof ELSE '' END,
                    verified=CASE WHEN username=excluded.username THEN verified ELSE 0 END,
                    username=excluded.username""",(cid,raw['username'],dump(raw),now))
                con.execute('INSERT INTO hits VALUES(?,?)',(job,cid))
                ok = result['group'] in ('ok','review')
                con.execute('UPDATE jobs SET checked=checked+1,added=added+? WHERE id=?',(int(ok),job))
                msg = 'На проверку' if ok else (result['reasons'][0] if result['reasons'] else 'Обновлён')
                event(con,job,f"Карточка {cid} · {msg}",now)
            if kind in ('search','resolve','related'):
                event(con,job,f'{source} · получено {len(next_ops)}',now)
            for op in next_ops:
                enqueue(con,job,*op)
            con.execute('UPDATE tasks SET done=1 WHERE seq=?',(task['seq'],))
        if changed:
            self.db.changed(cid)
        return remote
