"""Canlı izleme linki: saha görevinin seçilen dronlarını ve kameralarını dışarıdan kişilerin ŞİFREYLE, oturum açmadan izlemesi.

Akış:
- Yetkili kullanıcı (Canlı Uçuş yazma izni + görev üyesi / saha yöneticisi) görevde link üretir: dron(lar), kamera(lar), şifre, süre.
  `POST /api/field/tasks/{id}/shares` → `/izle/<token>` (şifrenin yalnız özeti saklanır; sonradan görüntülenemez).
- Dış izleyici `/izle/<token>` sayfasını açar (uygulama kabuğu YOK: static/izle/), şifreyi girer → `POST /api/pub/izle/{token}/login`
  imzalı, yalnız bu linke ait bir çerez verir (hesap oturumu DEĞİL; uygulamanın hiçbir ucunda geçmez).
- Sayfa yalnız şu uçları kullanır: `GET /api/pub/izle/{token}` (başlık + dron / kamera adları), `WS /ws/pub/izle/{token}` (telemetri),
  `WS /ws/pub/izle/{token}/video?camera_id=` (görüntü), `GET /api/pub/izle/{token}/tile/{z}/{x}/{y}` (uydu haritası).

Gizlilik / güvenlik:
- Telemetri canlı yayın kanalına (drone_hub.VIEWERS) BAĞLANMAZ; sunucu seçilen dronların son durumundan yalnız PUBLIC_FIELDS alanlarını
  kopyalayıp gönderir → konsol, parametre, komut, köprü, kullanıcı, görev kodu gibi hiçbir sistem bilgisi çıkamaz. Kanal tek yönlüdür
  (izleyiciden gelen her şey yok sayılır; komut gönderilemez).
- Görüntü iletileri drone_video.public_text ile süzülür; yalnız linkte seçilen kameralar izlenir.
- Link, görev açık (BASLANGIC / GOREVDE) değilse, süresi dolduysa ya da iptal edildiyse çalışmaz. Geçersiz link ile yanlış şifre aynı
  yanıtı verir (linkin varlığı sızmaz). Şifre denemesi IP + link başına sınırlıdır.
"""
import asyncio
import hashlib
import hmac
import json
import secrets
import time
from datetime import datetime, timedelta
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from . import auth, config, db, drone_hub, drone_video

router = APIRouter()
ws_router = APIRouter()
live_user = auth.require_module('field.live')

OPEN_TASK = drone_hub.OPEN_TASK
PW_MIN, PW_MAX = 4, 64
HOURS_MAX = 24 * 30
SHARES_PER_TASK = 20
COOKIE_PREFIX = 'izle_'
SESSION_S = 12 * 3600          # şifre girildikten sonra çerezin ömrü (linkin süresi daha kısaysa o)
FAIL_MAX, FAIL_WINDOW = 8, 600  # IP + link başına yanlış şifre sınırı
TEL_HZ = 4                     # dış izleyiciye telemetri hızı
RECHECK_S = 5                  # linkin geçerliliği bu aralıkla yeniden denetlenir (iptal / süre / görev kapanışı)
VIEWERS_MAX = 60               # link başına eşzamanlı telemetri bağlantısı
VIDEO_RESERVE = 4              # kamera başına izleyici sınırından içerideki kullanıcılara ayrılan pay
STALE_S = 8                    # son telemetriden bu kadar süre geçtiyse dron "bağlantı yok"
# Dış izleyiciye giden telemetri alanları (drone_hub.DroneState.d'den). Bunların dışındaki hiçbir alan gönderilmez.
PUBLIC_FIELDS = ('lat', 'lon', 'alt', 'alt_rel', 'hdg', 'yaw', 'roll', 'pitch', 'groundspeed', 'airspeed', 'climb', 'vz',
                 'batt_pct', 'armed', 'mode', 'fix', 'sats', 'flight_s', 'dist_m', 'home_lat', 'home_lon')

_fails = {}      # (ip, token) → [zaman…]
_viewers = {}    # share id → açık telemetri bağlantısı sayısı


# ---------------- yardımcılar ----------------
def _ids(txt):
    try:
        v = json.loads(txt or '[]')
    except ValueError:
        return []
    return [int(x) for x in v if isinstance(x, int) or (isinstance(x, str) and x.isdigit())] if isinstance(v, list) else []


def _expired(share, now=None):
    return bool(share['expires_at']) and share['expires_at'] <= (now or db.now())


def share_by_token(conn, token):
    """Geçerli (iptal edilmemiş, süresi dolmamış) link + görev durumu; yoksa None."""
    if not token or len(token) > 64:
        return None
    s = db.row(conn.execute('''SELECT s.*, t.status AS task_status FROM field_live_shares s JOIN field_tasks t ON t.id = s.task_id
                               WHERE s.token = ?''', (token,)))
    if not s or s['revoked_at'] or _expired(s):
        return None
    return s


def _load(token):
    with db.connect() as conn:
        return share_by_token(conn, token)


def targets(conn, share):
    """Linkin dronları ve kameraları — yalnız dışarıya gösterilecek adlar + sunucu içi eşleme (köprü, sysid).
    Görevden sonradan çıkarılan uçuş / pasifleşen kamera listeden düşer."""
    _task, flights = drone_hub.task_live(conn, share['task_id'])
    want = set(_ids(share['flight_ids']))
    drones = []
    for f in flights:
        if f['id'] not in want:
            continue
        drones.append({'key': f['id'], 'name': f['name'] or str(f['label'] or ''),   # izleyiciye yalnız ad (ad yoksa kuyruk no / kod)
                       '_bridge': f['sim_bridge_id'] if f['sim_bridge_id'] is not None else f['bridge_id'], '_sysid': f['sysid']})
    cams = []
    cam_ids = _ids(share['camera_ids'])
    if cam_ids:
        marks = ','.join('?' * len(cam_ids))
        for r in conn.execute(f'SELECT id, name FROM drone_cameras WHERE active = 1 AND id IN ({marks}) ORDER BY name, id', cam_ids):
            cams.append({'id': r[0], 'name': r[1] or f'Kamera {r[0]}'})
    return drones, cams


def public_state(d):
    """DroneState.d → dış izleyiciye giden sözlük (yalnız PUBLIC_FIELDS + online)."""
    now = time.time()
    out = {k: d.get(k) for k in PUBLIC_FIELDS}
    seen = max(d.get('updated') or 0, d.get('last_hb') or 0)
    out['online'] = bool(seen and now - seen < STALE_S)
    return out


def drone_state(target):
    """Linkteki dronun son durumu (köprü çevrim dışıysa / dron henüz görünmediyse None)."""
    b = drone_hub._bridge_or_sim(target['_bridge']) if target['_bridge'] is not None else None
    if b is None or not b.drones:
        return None
    st = None
    for sid in (target['_sysid'], 1):
        if sid and int(sid) in b.drones:
            st = b.drones[int(sid)]
            break
    if st is None and not target['_sysid']:   # sysid seçilmemiş: köprüde son görülen hava aracı
        cands = [s for s in b.drones.values() if s.d.get('type') is not None]
        st = max(cands, key=lambda s: s.d.get('updated') or 0) if cands else None
    return public_state(st.d) if st is not None else None


# ---------------- link çerezi (hesap oturumu değil) ----------------
def _cookie_name(share):
    return COOKIE_PREFIX + hashlib.sha256(share['token'].encode()).hexdigest()[:12]


def _sign(share, exp):
    key = hashlib.sha256(f"{share['pw_hash']}|{share['token']}".encode()).digest()   # şifre değişir / link silinirse çerez düşer
    return hmac.new(key, f"{share['id']}:{exp}".encode(), hashlib.sha256).hexdigest()


def make_cookie(share, now=None):
    exp = int((now or time.time()) + SESSION_S)
    if share['expires_at']:
        exp = min(exp, int(datetime.fromisoformat(share['expires_at']).timestamp()))
    return f'{exp}.{_sign(share, exp)}', exp


def cookie_ok(share, value, now=None):
    try:
        exp_s, sig = (value or '').split('.', 1)
        exp = int(exp_s)
    except ValueError:
        return False
    return exp > (now or time.time()) and hmac.compare_digest(sig, _sign(share, exp))


def _client_ip(scope_headers, client):
    h = scope_headers
    return (h.get('cf-connecting-ip') or (h.get('x-forwarded-for') or '').split(',')[0].strip() or (client.host if client else ''))[:64]


def _limited(key):
    now = time.time()
    lst = [t for t in _fails.get(key, []) if now - t < FAIL_WINDOW]
    if lst:
        _fails[key] = lst
    else:
        _fails.pop(key, None)
    return len(lst) >= FAIL_MAX


def _authed(share, cookies):
    return bool(share) and cookie_ok(share, cookies.get(_cookie_name(share)))


# ---------------- yönetim (oturumlu) ----------------
class ShareIn(BaseModel):
    flight_ids: List[int]
    camera_ids: List[int] = []
    password: str
    title: Optional[str] = None
    hours: Optional[int] = None    # None / 0: görev bitene kadar


def _task_cam_ids(conn, tid):
    """Görevde izlenebilecek kameralar: görevin dronlarına / uçuş köprülerine bağlı ya da Canlı Uçuş'ta göreve seçilmiş aktif kameralar."""
    return [r[0] for r in conn.execute(
        '''SELECT c.id FROM drone_cameras c WHERE c.active = 1 AND (
               c.drone_id IN (SELECT drone_id FROM field_flights WHERE task_id = ? AND drone_id IS NOT NULL)
               OR c.bridge_id IN (SELECT bridge_id FROM field_flights WHERE task_id = ? AND bridge_id IS NOT NULL)
               OR c.id IN (SELECT camera_id FROM field_task_cameras WHERE task_id = ?))''', (tid, tid, tid))]


def _access(conn, user, tid, write=False):
    from .routers.field import _member, get_task, is_manager
    t = get_task(conn, tid)
    if not (is_manager(user) or _member(t, user)):
        raise HTTPException(403, 'Bu görevin izleme linklerini yalnız görev üyeleri ve saha yöneticileri yönetebilir')
    if write and 'field.live' not in user.get('write_modules', []):
        raise HTTPException(403, 'İzleme linki oluşturmak için Canlı Uçuş yazma izni gerekir')
    return t


def _share_out(conn, s, names):
    state = 'IPTAL' if s['revoked_at'] else 'SURESI_DOLDU' if _expired(s) else 'ETKIN'
    return {'id': s['id'], 'path': f"/izle/{s['token']}", 'title': s['title'], 'state': state,
            'drones': [names['f'].get(i) or f'#{i}' for i in _ids(s['flight_ids'])],
            'cameras': [names['c'].get(i) or f'#{i}' for i in _ids(s['camera_ids'])],
            'expires_at': s['expires_at'], 'created_at': s['created_at'], 'created_by_name': s.get('created_by_name'),
            'views': s['views'], 'last_view': s['last_view'], 'watching': _viewers.get(s['id'], 0)}


@router.get('/api/field/tasks/{tid}/shares')
def list_shares(tid: int, user=Depends(live_user), conn=db.DB):
    t = _access(conn, user, tid)
    _task, flights = drone_hub.task_live(conn, tid)
    cam_ids = _task_cam_ids(conn, tid)
    cams = []
    if cam_ids:
        marks = ','.join('?' * len(cam_ids))
        cams = [{'id': r[0], 'name': r[1]} for r in conn.execute(f'SELECT id, name FROM drone_cameras WHERE id IN ({marks}) ORDER BY name, id', cam_ids)]
    names = {'f': {f['id']: ' · '.join(x for x in (str(f['label'] or ''), f['name'] or '') if x) for f in flights},
             'c': {r[0]: r[1] for r in conn.execute('SELECT id, name FROM drone_cameras')}}
    rows = db.rows(conn.execute('''SELECT s.*, u.full_name AS created_by_name FROM field_live_shares s LEFT JOIN users u ON u.id = s.created_by
                                   WHERE s.task_id = ? ORDER BY s.id DESC''', (tid,)))
    return {'task': {'id': t['id'], 'code': t['code'], 'status': t['status'], 'open': t['status'] in OPEN_TASK},
            'can_edit': 'field.live' in user.get('write_modules', []),
            'drones': [{'id': f['id'], 'label': f['label'], 'name': f['name']} for f in flights], 'cameras': cams,
            'shares': [_share_out(conn, s, names) for s in rows]}


@router.post('/api/field/tasks/{tid}/shares')
def create_share(tid: int, body: ShareIn, user=Depends(live_user), conn=db.DB):
    t = _access(conn, user, tid, True)
    if t['status'] not in OPEN_TASK:
        raise HTTPException(400, 'İzleme linki yalnız açık (başlangıç / görevde) görev için oluşturulur')
    _task, flights = drone_hub.task_live(conn, tid)
    fids = list(dict.fromkeys(body.flight_ids))
    if not fids:
        raise HTTPException(400, 'En az bir dron seçin')
    if set(fids) - {f['id'] for f in flights}:
        raise HTTPException(400, 'Seçilen dron bu görevde yok')
    cids = list(dict.fromkeys(body.camera_ids))
    if set(cids) - set(_task_cam_ids(conn, tid)):
        raise HTTPException(400, 'Seçilen kamera bu görevde kullanılamıyor')
    pw = body.password or ''
    if not (PW_MIN <= len(pw) <= PW_MAX):
        raise HTTPException(400, f'Şifre {PW_MIN}–{PW_MAX} karakter olmalı')
    hours = int(body.hours or 0)
    if hours < 0 or hours > HOURS_MAX:
        raise HTTPException(400, f'Süre 0–{HOURS_MAX} saat olmalı')
    active = conn.execute('SELECT COUNT(*) FROM field_live_shares WHERE task_id = ? AND revoked_at IS NULL', (tid,)).fetchone()[0]
    if active >= SHARES_PER_TASK:
        raise HTTPException(400, 'Bu görevde çok fazla izleme linki var; kullanılmayanları iptal edin')
    title = (body.title or '').strip()[:80] or None
    token = secrets.token_urlsafe(16)
    expires = (datetime.now() + timedelta(hours=hours)).isoformat(timespec='seconds') if hours else None
    cur = conn.execute('''INSERT INTO field_live_shares (token, task_id, title, flight_ids, camera_ids, pw_hash, expires_at, created_by, created_at)
                          VALUES (?,?,?,?,?,?,?,?,?)''',
                       (token, tid, title, json.dumps(fids), json.dumps(cids), auth.hash_password(pw), expires, user['id'], db.now()))
    db.audit(conn, user['id'], 'Canlı izleme linki oluşturdu', 'field_task', tid,
             f"{t.get('code') or tid} · {len(fids)} dron · {len(cids)} kamera · " + (f'{hours} saat' if hours else 'görev bitene kadar'))
    conn.commit()
    return {'id': cur.lastrowid, 'path': f'/izle/{token}', 'expires_at': expires}


@router.delete('/api/field/shares/{sid}')
def revoke_share(sid: int, user=Depends(live_user), conn=db.DB):
    s = db.row(conn.execute('SELECT id, task_id, revoked_at FROM field_live_shares WHERE id = ?', (sid,)))
    if not s:
        raise HTTPException(404, 'İzleme linki bulunamadı')
    t = _access(conn, user, s['task_id'], True)
    if not s['revoked_at']:
        conn.execute('UPDATE field_live_shares SET revoked_at = ? WHERE id = ?', (db.now(), sid))
        db.audit(conn, user['id'], 'Canlı izleme linkini iptal etti', 'field_task', s['task_id'], f"{t.get('code') or s['task_id']} · link #{sid}")
        conn.commit()
    return {'ok': True}   # açık izleyiciler RECHECK_S içinde düşer


# ---------------- dış izleyici (oturumsuz) ----------------
class LoginIn(BaseModel):
    password: str


def _no_store(response):
    response.headers['Cache-Control'] = 'no-store'


def _info(conn, share):
    drones, cams = targets(conn, share)
    title = share['title'] or (drones[0]['name'] if drones else '') or 'Canlı izleme'
    return {'auth': True, 'title': title, 'company': config.COMPANY_NAME, 'live': share['task_status'] in OPEN_TASK,
            'drones': [{'key': d['key'], 'name': d['name']} for d in drones], 'cameras': cams}


@router.get('/api/pub/izle/{token}')
def pub_info(token: str, request: Request, response: Response, conn=db.DB):
    """Şifre girilmemişse (ya da link geçersizse) yalnız {auth: false}: linkin var olup olmadığı anlaşılmaz."""
    _no_store(response)
    share = share_by_token(conn, token)
    if not _authed(share, request.cookies):
        return {'auth': False}
    return _info(conn, share)


@router.post('/api/pub/izle/{token}/login')
def pub_login(token: str, body: LoginIn, request: Request, response: Response, conn=db.DB):
    _no_store(response)
    key = (_client_ip(request.headers, request.client), token[:64])
    if _limited(key):
        raise HTTPException(429, 'Çok fazla deneme yapıldı; birkaç dakika sonra yeniden deneyin')
    share = share_by_token(conn, token)
    pw = (body.password or '')[:PW_MAX + 1]
    # link yoksa da özet hesaplanır: yanıt süresi linkin varlığını ele vermez
    ok = auth.verify_password(pw, share['pw_hash'] if share else _DUMMY_HASH) and bool(share)
    if not ok:
        _fails.setdefault(key, []).append(time.time())
        raise HTTPException(403, 'Bağlantı geçersiz ya da şifre hatalı')
    _fails.pop(key, None)
    value, exp = make_cookie(share)
    response.set_cookie(_cookie_name(share), value, httponly=True, samesite='lax', max_age=max(1, exp - int(time.time())),
                        secure=config.FORCE_SECURE_COOKIE or auth.is_https(request), path='/')
    conn.execute('UPDATE field_live_shares SET views = views + 1, last_view = ? WHERE id = ?', (db.now(), share['id']))
    conn.commit()
    return _info(conn, share)


_DUMMY_HASH = auth.hash_password(secrets.token_hex(8))


@router.get('/api/pub/izle/{token}/tile/{z}/{x}/{y}')
def pub_tile(token: str, z: int, x: int, y: int, request: Request, conn=db.DB):
    """Uydu görüntüsü karosu (sunucu önbelleğinden): izleyicinin tarayıcısı üçüncü taraf harita sunucusuna bağlanmaz."""
    share = share_by_token(conn, token)
    if not _authed(share, request.cookies):
        raise HTTPException(403, 'Yetkisiz')
    from . import sim_terrain
    try:
        data, ctype = sim_terrain.karo('img', z, x, y)
    except ValueError:
        raise HTTPException(404, 'Karo yok')
    except sim_terrain.KaynakHata:
        raise HTTPException(502, 'Harita kaynağına ulaşılamadı')
    return Response(content=data, media_type=ctype, headers={'Cache-Control': 'private, max-age=86400'})


async def _ws_share(ws, token):
    """WebSocket için link + çerez denetimi; geçersizse 4403 ile kapatır ve None döner."""
    share = await asyncio.to_thread(_load, token)
    if not _authed(share, ws.cookies):
        try:
            await ws.send_text(json.dumps({'t': 'error', 'error': 'auth'}))
            await ws.close(code=4403)
        except Exception:   # noqa: BLE001
            pass
        return None
    return share


def _targets(share):
    with db.connect() as conn:
        return targets(conn, share)


async def _drain(ws):
    """İzleyiciden gelen her şey yok sayılır (kanal tek yönlü); bağlantı kapanınca döner."""
    try:
        while True:
            await ws.receive()
            if ws.client_state.name != 'CONNECTED':
                return
    except (WebSocketDisconnect, RuntimeError, Exception):   # noqa: BLE001
        return


@ws_router.websocket('/ws/pub/izle/{token}')
async def ws_pub_live(ws: WebSocket, token: str):
    await ws.accept()
    share = await _ws_share(ws, token)
    if share is None:
        return
    sid = share['id']
    if _viewers.get(sid, 0) >= VIEWERS_MAX:
        await ws.send_text(json.dumps({'t': 'error', 'error': 'İzleyici sayısı sınırda; biraz sonra yeniden deneyin'}, ensure_ascii=False))
        await ws.close(code=4429)
        return
    _viewers[sid] = _viewers.get(sid, 0) + 1
    drain = asyncio.create_task(_drain(ws))
    try:
        drones, _cams = await asyncio.to_thread(_targets, share)
        checked = time.time()
        last, sent = None, 0.0
        while not drain.done():
            now = time.time()
            if now - checked >= RECHECK_S:   # iptal / süre / görev kapanışı / dron listesi değişimi
                checked = now
                share = await asyncio.to_thread(_load, token)
                if share is None or not cookie_ok(share, ws.cookies.get(_cookie_name(share))) or share['task_status'] not in OPEN_TASK:
                    await ws.send_text(json.dumps({'t': 'ended'}))
                    await ws.close(code=4410)
                    return
                drones, _cams = await asyncio.to_thread(_targets, share)
            msg = json.dumps({'t': 'tel', 'drones': {str(d['key']): drone_state(d) for d in drones}}, ensure_ascii=False)
            if msg != last or now - sent >= 2:   # değişmediyse gönderme (2 sn'de bir canlılık paketi)
                await ws.send_text(msg)
                last, sent = msg, now
            await asyncio.sleep(1.0 / TEL_HZ)
    except Exception:   # noqa: BLE001 — bağlantı koptu
        pass
    finally:
        drain.cancel()
        n = _viewers.get(sid, 1) - 1
        if n > 0:
            _viewers[sid] = n
        else:
            _viewers.pop(sid, None)


@ws_router.websocket('/ws/pub/izle/{token}/video')
async def ws_pub_video(ws: WebSocket, token: str):
    await ws.accept()
    share = await _ws_share(ws, token)
    if share is None:
        return
    try:
        cam_id = int(ws.query_params.get('camera_id') or 0)
    except ValueError:
        cam_id = 0
    if cam_id not in _ids(share['camera_ids']) or share['task_status'] not in OPEN_TASK:
        await ws.send_text(json.dumps({'t': 'error', 'error': 'Görüntü şu anda izlenemiyor'}, ensure_ascii=False))
        await ws.close(code=4404)
        return

    async def guard():   # link iptal edilir / süresi dolar / görev kapanırsa görüntü de kesilir
        while True:
            await asyncio.sleep(RECHECK_S)
            s = await asyncio.to_thread(_load, token)
            if s is None or cam_id not in _ids(s['camera_ids']) or s['task_status'] not in OPEN_TASK:
                try:
                    await ws.close(code=4410)
                except Exception:   # noqa: BLE001
                    pass
                return
    g = asyncio.create_task(guard())
    try:
        await drone_video.serve_watch(ws, {'id': None, 'full_name': 'izleyici'}, cam_id, reserve=VIDEO_RESERVE, public=True)
    finally:
        g.cancel()
