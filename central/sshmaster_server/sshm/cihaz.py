"""Master UI (mu) — aynı hesaptaki bilgisayarların listesi ve uzak masaüstü bağlantısının kurulması (docs/masterui-uzak.md).

- Her bilgisayar /api/mu/devices/poll ile bekler: yanıt, listesi değişince ya da kendisine ileti gelince döner (uzun yoklama, en çok 25 sn).
- `info` ve ileti `blob`ları istemcide hesabın anahtarından türetilen anahtarla şifrelenir; sunucu yalnız iletir, içeriği okuyamaz.
- Görüntü, fare ve klavye buradan GEÇMEZ: bilgisayarlar doğrudan (WebRTC) bağlanır.
- İletiler ve "çevrimiçi" bilgisi bellekte durur (servis tek süreçtir); tabloda yalnız son bilinen liste vardır."""
import asyncio
import hashlib
import re
import time
from collections import defaultdict, deque

from fastapi import Request

from . import db
from .main import Err, app, body, current, rate

WAIT = 25          # sn: bir yoklama en çok bu kadar bekler
STEP = 5           # sn: beklerken çevrimdışı kalan aygıtlar bu aralıkla fark edilir
ONLINE = 40        # sn: son yoklamadan bu kadar sonra çevrimdışı
KEEP = 60          # sn: alınmayan ileti silinir
MAX_DEVICES, MAX_QUEUE, MAX_BLOB, MAX_INFO = 50, 60, 64 * 1024, 2048
ID_RE = re.compile(r'^[0-9a-f]{32}$')
B64_RE = re.compile(r'^[A-Za-z0-9+/]+={0,2}$')

_DEV = {}                          # user_id → {did: {'info', 'seen', 'saved'}}
_BOX = defaultdict(deque)          # (user_id, did) → (zaman, gönderen, blob)
_WAIT = {}                         # (user_id, did) → asyncio.Event (bekleyen yoklama)


def _id(v):
    v = str(v or '')
    if not ID_RE.match(v):
        raise Err(422, 'invalid', 'Cihaz kimliği geçersiz')
    return v


def _blob(v, limit):
    if not isinstance(v, str) or not v or len(v) > limit or not B64_RE.match(v):
        raise Err(422, 'invalid', 'İçerik geçersiz ya da çok büyük')
    return v


def _devices(conn, uid):
    if uid not in _DEV:
        _DEV[uid] = {r['did']: {'info': r['info'], 'seen': r['seen'], 'saved': r['seen']}
                     for r in conn.execute('SELECT did, info, seen FROM mu_devices WHERE user_id = ?', (uid,))}
    return _DEV[uid]


def _view(uid):
    now = time.time()
    out = [{'id': k, 'info': d['info'], 'online': now - d['seen'] < ONLINE, 'seen': int(d['seen'])} for k, d in sorted(_DEV.get(uid, {}).items())]
    sig = hashlib.sha256(repr([(d['id'], d['info'], d['online']) for d in out]).encode()).hexdigest()[:16]
    return out, sig


def _wake(uid, did=None):
    for (u, d), ev in list(_WAIT.items()):
        if u == uid and did in (None, d):
            ev.set()


def _take(key):
    now, q = time.time(), _BOX.pop(key, ())
    return [{'from': f, 'blob': b} for t, f, b in q if now - t < KEEP]


@app.post('/api/mu/devices/poll')
async def devices_poll(request: Request):
    """Gövde {id, info, sig, wait}. Yanıt {devices: [{id, info, online, seen}], sig, messages: [{from, blob}]}."""
    rate(request, 'mudev', 240)
    b = await body(request)
    did, info = _id(b.get('id')), _blob(b.get('info'), MAX_INFO)
    with db.connect() as conn:
        u, _ = current(request, conn, a='mu')
        uid, now, mem = u['id'], time.time(), _devices(conn, u['id'])
        d = mem.get(did)
        if not d and len(mem) >= MAX_DEVICES:
            old = min(mem, key=lambda k: mem[k]['seen'])      # en uzun süredir görünmeyen düşer
            mem.pop(old)
            conn.execute('DELETE FROM mu_devices WHERE user_id = ? AND did = ?', (uid, old))
        fresh = not d or d['info'] != info or now - d['seen'] >= ONLINE
        if fresh or now - d['saved'] > 300:
            conn.execute('INSERT INTO mu_devices (user_id, did, info, seen) VALUES (?,?,?,?) '
                         'ON CONFLICT(user_id, did) DO UPDATE SET info = excluded.info, seen = excluded.seen', (uid, did, info, now))
            conn.commit()
            mem[did] = {'info': info, 'seen': now, 'saved': now}
        else:
            d['seen'] = now
    key = (uid, did)
    if key in _WAIT:
        _WAIT[key].set()                                        # aynı bilgisayarın eski beklemesi biter
    ev = _WAIT[key] = asyncio.Event()
    if fresh:
        for (x, y), e in list(_WAIT.items()):
            if x == uid and y != did:
                e.set()
    end = now + (WAIT if b.get('wait') else 0)
    try:
        while True:
            devices, sig = _view(uid)
            left = end - time.time()
            if _WAIT.get(key) is not ev or _BOX.get(key) or sig != b.get('sig') or left <= 0:
                break
            ev.clear()
            try:
                await asyncio.wait_for(ev.wait(), min(STEP, left))
            except asyncio.TimeoutError:
                pass
            if did in _DEV.get(uid, {}) and _WAIT.get(key) is ev:
                _DEV[uid][did]['seen'] = time.time()
        return {'devices': devices, 'sig': sig, 'messages': _take(key) if _WAIT.get(key) is ev else []}
    finally:
        if _WAIT.get(key) is ev:
            del _WAIT[key]


@app.post('/api/mu/devices/send')
async def devices_send(request: Request):
    """Gövde {id, to, blob}: ileti yalnız aynı hesaptaki çevrimiçi bilgisayara gider."""
    rate(request, 'mumsg', 300)
    b = await body(request)
    did, to, blob = _id(b.get('id')), _id(b.get('to')), _blob(b.get('blob'), MAX_BLOB)
    with db.connect() as conn:
        u, _ = current(request, conn, a='mu')
        mem = _devices(conn, u['id'])
    if did not in mem or to not in mem or time.time() - mem[to]['seen'] >= ONLINE:
        raise Err(404, 'device_offline', 'Bilgisayar çevrimiçi değil')
    q = _BOX[(u['id'], to)]
    while len(q) >= MAX_QUEUE or (q and time.time() - q[0][0] > KEEP):
        q.popleft()
    q.append((time.time(), did, blob))
    _wake(u['id'], to)
    return {'ok': True}


@app.post('/api/mu/devices/bye')
async def devices_bye(request: Request):
    """Gövde {id, forget?}: bilgisayar çevrimdışı oldu; forget → listeden silinir."""
    b = await body(request)
    did = _id(b.get('id'))
    with db.connect() as conn:
        u, _ = current(request, conn, a='mu')
        mem = _devices(conn, u['id'])
        if b.get('forget'):
            mem.pop(did, None)
            conn.execute('DELETE FROM mu_devices WHERE user_id = ? AND did = ?', (u['id'], did))
            conn.commit()
        elif did in mem:
            mem[did]['seen'] = min(mem[did]['seen'], time.time() - ONLINE)
    _BOX.pop((u['id'], did), None)
    ev = _WAIT.pop((u['id'], did), None)                        # süren bekleme aygıtı yeniden çevrimiçi göstermesin
    if ev:
        ev.set()
    _wake(u['id'])
    return {'ok': True}
