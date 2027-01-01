"""Read-only public channel access. No contacts import, subscription or messaging."""
import asyncio
import base64
import ctypes
import functools
import json
import os
from datetime import datetime, timezone

from telethon import TelegramClient, functions, types, errors
from telethon.sessions import StringSession

from worker import Wait, Unavailable


def protect(data, decrypt=False):
    """DPAPI in current-user scope. No plaintext fallback."""
    if os.name != 'nt':
        raise ValueError('Хранение сеанса доступно только в Windows.')

    class Blob(ctypes.Structure):
        _fields_ = [('size',ctypes.c_uint32), ('data',ctypes.c_void_p)]

    buf = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buf))
    dest = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    fn = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not fn(ctypes.byref(source),None,None,None,None,1,ctypes.byref(dest)):
        raise ValueError('Сеанс не открывается в этой учётной записи Windows.')
    try:
        return ctypes.string_at(dest.data, dest.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(dest.data))


def translate(fn):
    @functools.wraps(fn)
    async def call(*args, **kwargs):
        try:
            return await fn(*args, **kwargs)
        except (errors.FloodWaitError,errors.FloodPremiumWaitError) as e:
            raise Wait(e.seconds) from None
        except errors.PremiumAccountRequiredError:
            raise Unavailable('Пропуск · источник требует Premium') from None
        except (errors.ServerError,errors.TimeoutError):
            raise OSError('Ошибка сервера Telegram') from None
        except (errors.QueryTooShortError,errors.SearchQueryEmptyError):
            raise Unavailable('Пропуск · слишком короткий запрос') from None
        except (errors.UsernameNotOccupiedError,errors.UsernameInvalidError,
                errors.ChatAdminRequiredError,errors.ChannelPublicGroupNaError,
                errors.ChannelPrivateError,errors.ChannelInvalidError,ValueError):
            raise Unavailable() from None
    return call


def public(entity):
    return isinstance(entity,types.Channel) and entity.broadcast and bool(entity.username)


class Channels:
    def __init__(self, client):
        self.c = client
        self.entities = {}

    def add(self, obj):
        if not public(obj):
            raise Unavailable()
        name = obj.username.lower()
        self.entities[name] = obj
        return obj.id,name

    async def entity(self, name, expected=None):
        obj = self.entities.get(name)
        if not obj:
            obj = await self.c.get_entity('@'+name)
            self.add(obj)
        if expected and obj.id != expected:
            raise Unavailable()
        return obj

    @translate
    async def lookup(self,name):
        return self.add(await self.entity(name))

    @translate
    async def search(self,term):
        result = await self.c(functions.contacts.SearchRequest(q=term,limit=35))
        return [self.add(ch) for ch in result.chats if public(ch)]

    @translate
    async def related(self,name,expected):
        obj = await self.entity(name,expected)
        result = await self.c(functions.channels.GetChannelRecommendationsRequest(channel=obj))
        return [self.add(ch) for ch in result.chats if public(ch)]

    @translate
    async def fetch(self,name,expected):
        ent = await self.entity(name,expected)
        full = await self.c(functions.channels.GetFullChannelRequest(ent))
        meta = full.full_chat
        ent = next((x for x in full.chats if x.id==expected),ent)
        if not public(ent):
            raise Unavailable()
        chat = next((x.username for x in full.chats if x.id==meta.linked_chat_id and
                     getattr(x,'username',None)),None)
        messages = await self.c.get_messages(ent,limit=30)
        posts, links, pinned = [],{},''
        for m in messages:
            if not isinstance(m,types.Message):
                continue
            posts.append(dict(t=m.message or '', v=m.views, fw=bool(m.fwd_from),
                              vn=bool(m.video_note), d=m.date.isoformat()))
            if m.id==meta.pinned_msg_id:
                pinned = m.message or ''
            ch = getattr(getattr(m,'forward',None),'chat',None)
            if public(ch) and ch.id!=ent.id:
                links[ch.id] = self.add(ch)
        now = datetime.now(timezone.utc)
        return dict(id=expected,username=ent.username.lower(),title=ent.title,about=meta.about or '',
                    subs=meta.participants_count,ptxt=pinned,posts=posts,has_chat=bool(chat),
                    chat_link='https://t.me/'+chat if chat else '',fetched=now.date().isoformat()),list(links.values())


class Account:
    def __init__(self,store):
        self.db = store
        self.api = self.client = None
        self.phone = self.code_hash = None
        self.remember = False
        self.lock = asyncio.Lock()

    @property
    def saved(self):
        return bool(self.db.get('sealed'))

    async def disconnect(self):
        c,self.client,self.api = self.client,None,None
        self.phone = self.code_hash = None
        if c:
            await c.disconnect()

    async def connect(self, api_id, api_hash, phone, remember, restore=False):
        await self.disconnect()
        session = ''
        if restore:
            saved = self.db.get('sealed')
            if not saved:
                raise ValueError('Сохранённого сеанса нет.')
            api_id,api_hash,session = json.loads(protect(base64.b64decode(saved),True))
        elif not (api_id and api_hash and phone):
            raise ValueError('Заполните все поля для входа.')
        self.remember = (restore or remember) and os.name=='nt'
        c = self.client = TelegramClient(StringSession(session),api_id,api_hash,receive_updates=False,
                                         flood_sleep_threshold=0,request_retries=1,connection_retries=1)
        await c.connect()
        if await c.is_user_authorized():
            return self.finish()
        if restore:
            raise ValueError('Срок действия сеанса истёк. Войдите заново.')
        sent = await c.send_code_request(phone)
        self.phone,self.code_hash = phone,sent.phone_code_hash
        return 'code'

    async def confirm(self,code,password):
        if not self.client or not self.phone:
            raise ValueError('Начните вход заново.')
        try:
            if password:
                await self.client.sign_in(password=password)
            else:
                await self.client.sign_in(self.phone,code,phone_code_hash=self.code_hash)
        except errors.SessionPasswordNeededError:
            return 'password'
        return self.finish()

    def finish(self):
        c = self.client
        self.phone = self.code_hash = None
        if self.remember:
            secret = json.dumps([c.api_id,c.api_hash,c.session.save()]).encode()
            self.db.put('sealed',base64.b64encode(protect(secret)).decode('ascii'))
        self.api = Channels(c)
        return 'ready'
