"""Yer Kontrol — misafir erişimi: sistem dışından kişiler /yer-kontrol sayfasından e-posta + kendilerine verilen şifreyle girip seçilen
dronların ekranlarını ve kameraları İZLER (komut yok).

Misafir hesabı bir Hepgo kullanıcısı DEĞİLDİR: users tablosuna girmez, ERP arayüzüne ve başka hiçbir API'ye erişemez. Ayrı çerez
('yk_misafir'), ayrı oturum tablosu (token'ın yalnız SHA-256 özeti saklanır), ayrı kaba kuvvet koruması.
  - yönetim (Yer Kontrol yazma yetkisi): /api/gcs/guests …            → modül sayfasındaki "Misafir erişimi" sekmesi
  - misafir: /api/gcs/guest/login | logout | me | cameras | cameras/{id}/snapshot.jpg, /ws/gcs/guest/video?k=<kamera>
  - dron ekranları: /ws/gcs/drone/<id> misafir çerezini de kabul eder (app/gcs.py → misafir_ws); komut / görev okuma / parametre /
    konsol / script / Mission Planner aktarımı misafire KAPALIDIR, bağlantı ayrıntısı (IP, port) gönderilmez.
"""
import asyncio
import hashlib
import json
import re
import secrets
import time
from datetime import datetime, timedelta
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response, WebSocket
from pydantic import BaseModel

from . import auth, config, db, drone_video, gcs

router = APIRouter(prefix='/api/gcs')
ws_router = APIRouter()

COOKIE = 'yk_misafir'
OTURUM_SAAT = 12
KILIT_DK = 15
KILIT_HESAP = 6          # aynı e-posta için KILIT_DK içinde bu kadar hatalı deneme → kilit
KILIT_IP = 30            # aynı IP'den (hangi e-posta olursa olsun)
SIFRE_EN_AZ = 8
_EPOSTA = re.compile(r'^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s.]{2,24}$')
_SIFRE_HARF = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnpqrstuvwxyz23456789'   # karışan harfler (0/O, 1/l/I) yok
_SAHTE_OZET = auth.hash_password(secrets.token_urlsafe(16))                  # hesap yokken de aynı süre harcansın

SCHEMA = '''
CREATE TABLE IF NOT EXISTS gcs_guests (
    id            INTEGER PRIMARY KEY,
    email         TEXT NOT NULL UNIQUE,
    name          TEXT NOT NULL,
    org           TEXT,
    password_hash TEXT NOT NULL,
    drone_ids     TEXT NOT NULL DEFAULT '[]',
    camera_ids    TEXT NOT NULL DEFAULT '[]',
    expires_at    TEXT,
    active        INTEGER NOT NULL DEFAULT 1,
    created_by    INTEGER REFERENCES users(id) ON DELETE SET NULL,
    created_at    TEXT NOT NULL,
    updated_at    TEXT,
    last_login    TEXT,
    logins        INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS gcs_guest_sessions (
    token_hash TEXT PRIMARY KEY,
    guest_id   INTEGER NOT NULL REFERENCES gcs_guests(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_seen  TEXT
);
CREATE TABLE IF NOT EXISTS gcs_guest_fails (
    id    INTEGER PRIMARY KEY,
    email TEXT,
    ip    TEXT,
    at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_gcs_guest_fails ON gcs_guest_fails(at);
'''


def init(conn):
    conn.executescript(SCHEMA)


# ---------------- yardımcılar ----------------
def _ozet(token):
    return hashlib.sha256((token or '').encode()).hexdigest()


def _ids(metin):
    try:
        return [int(x) for x in json.loads(metin or '[]')]
    except (ValueError, TypeError):
        return []


def sifre_uret(n=12):
    return ''.join(secrets.choice(_SIFRE_HARF) for _ in range(n))


def _yonetir(user):
    return gcs._yazabilir(user, 'gcs.drones') or gcs._yazabilir(user, 'gcs.cameras')


def yonetici(user=Depends(gcs.any_user)):
    if not _yonetir(user):
        raise HTTPException(403, 'Misafir erişimini yönetmek için Yer Kontrol yazma yetkisi gerekir')
    return user


def _ip(request):
    ip = request.client.host if request.client else None
    if ip in ('127.0.0.1', '::1'):
        return request.headers.get('cf-connecting-ip') or ip
    return ip


def misafir_coz(conn, token):
    """Çerez tokenından geçerli misafir (aktif, süresi dolmamış) ya da None."""
    if not token:
        return None
    now = db.now()
    g = db.row(conn.execute('''SELECT g.id, g.email, g.name, g.org, g.drone_ids, g.camera_ids, g.expires_at, s.expires_at AS oturum_bitis
                               FROM gcs_guest_sessions s JOIN gcs_guests g ON g.id = s.guest_id
                               WHERE s.token_hash = ? AND s.expires_at > ? AND g.active = 1''', (_ozet(token), now)))
    if not g or (g['expires_at'] and g['expires_at'] <= now):
        return None
    g['drone_ids'], g['camera_ids'] = _ids(g['drone_ids']), _ids(g['camera_ids'])
    return g


def misafir_ws(token):
    """WebSocket'ler için (Depends yok): kendi bağlantısıyla çözer."""
    if not token:
        return None
    with db.connect() as conn:
        return misafir_coz(conn, token)


def misafir(request: Request, conn=db.DB):
    g = misafir_coz(conn, request.cookies.get(COOKIE))
    if not g:
        raise HTTPException(401, 'Oturum açılmamış ya da süresi dolmuş')
    return g


# ---------------- yönetim (Hepgo kullanıcısı) ----------------
class GuestIn(BaseModel):
    email: str
    name: str
    org: Optional[str] = None
    password: Optional[str] = None      # boş: yeni kayıtta üretilir, güncellemede değişmez
    drone_ids: list = []
    camera_ids: list = []
    days: Optional[int] = None          # geçerlilik (gün); None / 0 = süresiz
    active: bool = True


def _satir(r, now=None):
    now = now or db.now()
    bitti = bool(r['expires_at'] and r['expires_at'] <= now)
    return {'id': r['id'], 'email': r['email'], 'name': r['name'], 'org': r['org'] or '', 'drone_ids': _ids(r['drone_ids']), 'camera_ids': _ids(r['camera_ids']),
            'expires_at': r['expires_at'], 'expired': bitti, 'active': bool(r['active']), 'created_at': r['created_at'], 'created_by_name': r.get('created_by_name'),
            'last_login': r['last_login'], 'logins': r['logins'] or 0, 'online': r.get('acik') or 0}


def _liste(conn, where='1=1', args=()):
    now = db.now()
    rows = db.rows(conn.execute(f'''SELECT g.*, u.full_name AS created_by_name,
                                           (SELECT count(*) FROM gcs_guest_sessions s WHERE s.guest_id = g.id AND s.expires_at > ? AND s.last_seen > ?) AS acik
                                    FROM gcs_guests g LEFT JOIN users u ON u.id = g.created_by WHERE {where} ORDER BY g.name COLLATE NOCASE, g.id''',
                                (now, (datetime.now() - timedelta(seconds=90)).isoformat(timespec='seconds'), *args)))
    return [_satir(r, now) for r in rows]


def _dogrula(conn, body, kid=None):
    email = (body.email or '').strip().lower()
    if not _EPOSTA.match(email):
        raise HTTPException(400, 'Geçerli bir e-posta adresi gerekli')
    name = gcs._clean(body.name, 80)
    if not name:
        raise HTTPException(400, 'Ad soyad gerekli')
    if conn.execute('SELECT 1 FROM gcs_guests WHERE email = ? AND id != ?', (email, kid or 0)).fetchone():
        raise HTTPException(409, 'Bu e-posta adresiyle bir misafir hesabı zaten var')
    try:
        dron = sorted({int(x) for x in body.drone_ids})
        kam = sorted({int(x) for x in body.camera_ids})
    except (ValueError, TypeError):
        raise HTTPException(400, 'Dron / kamera seçimi geçersiz') from None
    var_d = {r[0] for r in conn.execute('SELECT id FROM gcs_drones')}
    var_k = {r[0] for r in conn.execute('SELECT id FROM gcs_cameras')}
    dron, kam = [x for x in dron if x in var_d], [x for x in kam if x in var_k]
    if not dron and not kam:
        raise HTTPException(400, 'En az bir dron ya da kamera seçin')
    if body.password is not None and body.password != '' and len(body.password) < SIFRE_EN_AZ:
        raise HTTPException(400, f'Şifre en az {SIFRE_EN_AZ} karakter olmalı')
    gun = int(body.days or 0)
    if gun < 0 or gun > 3650:
        raise HTTPException(400, 'Geçerlilik süresi geçersiz')
    return email, name, gcs._clean(body.org, 80) or None, dron, kam, gun


@router.get('/guests')
def list_guests(user=Depends(yonetici), conn=db.DB):
    return {'guests': _liste(conn), 'path': '/yer-kontrol', 'min_password': SIFRE_EN_AZ}


@router.post('/guests')
def add_guest(body: GuestIn, user=Depends(yonetici), conn=db.DB):
    email, name, org, dron, kam, gun = _dogrula(conn, body)
    sifre = body.password or sifre_uret()
    bitis = (datetime.now() + timedelta(days=gun)).isoformat(timespec='seconds') if gun else None
    cur = conn.execute('''INSERT INTO gcs_guests (email, name, org, password_hash, drone_ids, camera_ids, expires_at, active, created_by, created_at)
                          VALUES (?,?,?,?,?,?,?,?,?,?)''',
                       (email, name, org, auth.hash_password(sifre), json.dumps(dron), json.dumps(kam), bitis, 1 if body.active else 0, user['id'], db.now()))
    db.audit(conn, user['id'], 'Yer Kontrol: misafir hesabı ekledi', 'gcs_guest', cur.lastrowid, f'{name} · {email} · {len(dron)} dron, {len(kam)} kamera' + (f' · {gun} gün' if gun else ''))
    conn.commit()
    return {**_liste(conn, 'g.id = ?', (cur.lastrowid,))[0], 'password': sifre}   # şifre yalnız bu yanıtta görünür


def _kayit(conn, kid):
    r = db.row(conn.execute('SELECT * FROM gcs_guests WHERE id = ?', (kid,)))
    if not r:
        raise HTTPException(404, 'Misafir hesabı bulunamadı')
    return r


@router.put('/guests/{kid}')
def update_guest(kid: int, body: GuestIn, user=Depends(yonetici), conn=db.DB):
    old = _kayit(conn, kid)
    email, name, org, dron, kam, gun = _dogrula(conn, body, kid)
    # days: None → geçerlilik değişmez; 0 → süresiz; N → bugünden N gün
    bitis = old['expires_at'] if body.days is None else ((datetime.now() + timedelta(days=gun)).isoformat(timespec='seconds') if gun else None)
    conn.execute('UPDATE gcs_guests SET email = ?, name = ?, org = ?, drone_ids = ?, camera_ids = ?, expires_at = ?, active = ?, updated_at = ? WHERE id = ?',
                 (email, name, org, json.dumps(dron), json.dumps(kam), bitis, 1 if body.active else 0, db.now(), kid))
    ek = ''
    if body.password:
        conn.execute('UPDATE gcs_guests SET password_hash = ? WHERE id = ?', (auth.hash_password(body.password), kid))
        ek = ' · şifre değişti'
    if body.password or not body.active or email != old['email']:      # şifre / e-posta değişti ya da hesap kapatıldı: açık oturumlar düşer
        conn.execute('DELETE FROM gcs_guest_sessions WHERE guest_id = ?', (kid,))
    db.audit(conn, user['id'], 'Yer Kontrol: misafir hesabını güncelledi', 'gcs_guest', kid, f'{name} · {email}{ek}' + ('' if body.active else ' · pasif'))
    conn.commit()
    return _liste(conn, 'g.id = ?', (kid,))[0]


@router.post('/guests/{kid}/password')
def reset_guest_password(kid: int, user=Depends(yonetici), conn=db.DB):
    """Yeni şifre üretir (eskisi geçersiz olur, açık oturumlar düşer); şifre yalnız bu yanıtta görünür."""
    old = _kayit(conn, kid)
    sifre = sifre_uret()
    conn.execute('UPDATE gcs_guests SET password_hash = ?, updated_at = ? WHERE id = ?', (auth.hash_password(sifre), db.now(), kid))
    conn.execute('DELETE FROM gcs_guest_sessions WHERE guest_id = ?', (kid,))
    db.audit(conn, user['id'], 'Yer Kontrol: misafir şifresini yeniledi', 'gcs_guest', kid, f'{old["name"]} · {old["email"]}')
    conn.commit()
    return {'ok': True, 'password': sifre}


@router.delete('/guests/{kid}')
def delete_guest(kid: int, user=Depends(yonetici), conn=db.DB):
    old = _kayit(conn, kid)
    conn.execute('DELETE FROM gcs_guest_sessions WHERE guest_id = ?', (kid,))
    conn.execute('DELETE FROM gcs_guests WHERE id = ?', (kid,))
    db.audit(conn, user['id'], 'Yer Kontrol: misafir hesabını sildi', 'gcs_guest', kid, f'{old["name"]} · {old["email"]}')
    conn.commit()
    return {'ok': True}


# ---------------- misafir oturumu ----------------
class LoginIn(BaseModel):
    email: str
    password: str


def _kilitli(conn, email, ip):
    since = (datetime.now() - timedelta(minutes=KILIT_DK)).isoformat(timespec='seconds')
    if conn.execute('SELECT count(*) FROM gcs_guest_fails WHERE email = ? AND at > ?', (email, since)).fetchone()[0] >= KILIT_HESAP:
        return True
    return bool(ip) and conn.execute('SELECT count(*) FROM gcs_guest_fails WHERE ip = ? AND at > ?', (ip, since)).fetchone()[0] >= KILIT_IP


@router.post('/guest/login')
def guest_login(body: LoginIn, request: Request, response: Response, conn=db.DB):
    email, ip, now = (body.email or '').strip().lower()[:256], _ip(request), db.now()
    if _kilitli(conn, email, ip):
        raise HTTPException(429, f'Çok fazla hatalı deneme. {KILIT_DK} dakika sonra yeniden deneyin.')
    g = db.row(conn.execute('SELECT * FROM gcs_guests WHERE email = ?', (email,)))
    dogru = auth.verify_password(body.password or '', g['password_hash'] if g else _SAHTE_OZET) and bool(g)
    if not dogru or not g['active'] or (g['expires_at'] and g['expires_at'] <= now):
        conn.execute('DELETE FROM gcs_guest_fails WHERE at < ?', ((datetime.now() - timedelta(days=1)).isoformat(timespec='seconds'),))
        conn.execute('INSERT INTO gcs_guest_fails (email, ip, at) VALUES (?,?,?)', (email, ip, now))
        conn.commit()
        # şifre doğruysa nedenini söylemek güvenli; değilse hesabın var olup olmadığı belli edilmez
        if dogru and g['expires_at'] and g['expires_at'] <= now:
            raise HTTPException(403, 'Bu hesabın erişim süresi dolmuş. Size erişim veren kişiyle görüşün.')
        if dogru:
            raise HTTPException(403, 'Bu hesap kapatılmış. Size erişim veren kişiyle görüşün.')
        raise HTTPException(401, 'E-posta ya da şifre hatalı')
    token = secrets.token_urlsafe(32)
    bitis = datetime.now() + timedelta(hours=OTURUM_SAAT)
    if g['expires_at']:
        bitis = min(bitis, datetime.fromisoformat(g['expires_at']))
    conn.execute('DELETE FROM gcs_guest_sessions WHERE expires_at < ?', (now,))
    conn.execute('INSERT INTO gcs_guest_sessions (token_hash, guest_id, created_at, expires_at, last_seen) VALUES (?,?,?,?,?)',
                 (_ozet(token), g['id'], now, bitis.isoformat(timespec='seconds'), now))
    conn.execute('UPDATE gcs_guests SET last_login = ?, logins = logins + 1 WHERE id = ?', (now, g['id']))
    conn.execute('DELETE FROM gcs_guest_fails WHERE email = ?', (email,))
    db.audit(conn, None, 'Yer Kontrol: misafir giriş yaptı', 'gcs_guest', g['id'], f'{g["name"]} · {g["email"]} · {ip or "?"}')
    conn.commit()
    response.set_cookie(COOKIE, token, max_age=OTURUM_SAAT * 3600, httponly=True, samesite='lax', path='/',
                        secure=bool(config.FORCE_SECURE_COOKIE or auth.is_https(request)))
    return {'ok': True, 'name': g['name']}


@router.post('/guest/logout')
def guest_logout(request: Request, response: Response, conn=db.DB):
    token = request.cookies.get(COOKIE)
    if token:
        conn.execute('DELETE FROM gcs_guest_sessions WHERE token_hash = ?', (_ozet(token),))
        conn.commit()
    response.delete_cookie(COOKIE, path='/')
    return {'ok': True}


_KIMSE = {'id': None, 'modules': [], 'write_modules': [], 'roles': []}
_DRON_ALAN = ('id', 'name', 'color', 'vehicle', 'vehicle_text', 'online', 'telemetry', 'mode', 'armed', 'batt_pct', 'alt_rel', 'sats', 'connected_s')
_KAM_ALAN = ('id', 'name', 'color', 'kind_text', 'resolution', 'camera_id', 'online', 'connected_s', 'status', 'kbps', 'out_fps')


def _dronlar(conn, g):
    if not g['drone_ids']:
        return []
    q = ','.join('?' * len(g['drone_ids']))
    return [{k: r.get(k) for k in _DRON_ALAN} for r in gcs._dronlar(conn, _KIMSE, f'g.id IN ({q})', tuple(g['drone_ids']))]


def _kameralar(conn, g):
    if not g['camera_ids']:
        return []
    q = ','.join('?' * len(g['camera_ids']))
    return [{k: r.get(k) for k in _KAM_ALAN} for r in gcs._kameralar(conn, _KIMSE, f'g.id IN ({q})', tuple(g['camera_ids']))]


@router.get('/guest/me')
def guest_me(request: Request, g=Depends(misafir), conn=db.DB):
    conn.execute('UPDATE gcs_guest_sessions SET last_seen = ? WHERE token_hash = ?', (db.now(), _ozet(request.cookies.get(COOKIE))))
    conn.commit()
    return {'guest': {'name': g['name'], 'email': g['email'], 'org': g['org'] or '', 'expires_at': g['expires_at'], 'session_until': g['oturum_bitis']},
            'company': config.COMPANY_NAME or '', 'drones': _dronlar(conn, g), 'cameras': _kameralar(conn, g)}


@router.get('/guest/cameras')
def guest_cameras(g=Depends(misafir), conn=db.DB):
    """Kamera ekranı (ekran_kamera.js) için: misafirin izinli kameraları."""
    return _kameralar(conn, g)


def _kamera(conn, g, kid):
    if kid not in g['camera_ids']:
        return None
    return db.row(conn.execute('SELECT id, camera_id, bridge_id FROM gcs_cameras WHERE id = ?', (kid,)))


@router.get('/guest/cameras/{kid}/snapshot.jpg')
async def guest_snapshot(kid: int, g=Depends(misafir), conn=db.DB):
    k = _kamera(conn, g, kid)
    if not k or not k['camera_id']:
        raise HTTPException(404, 'Kamera bulunamadı')
    try:
        jpg = await drone_video.snapshot(k['camera_id'], k['bridge_id'])
    except RuntimeError as e:
        raise HTTPException(503, str(e)) from None
    return Response(jpg, media_type='image/jpeg', headers={'Cache-Control': 'no-store'})


@ws_router.websocket('/ws/gcs/guest/video')
async def ws_guest_video(ws: WebSocket):
    """Misafir için canlı kamera görüntüsü: ?k=<Yer Kontrol kamera no> (izinli kameralar)."""
    await ws.accept()
    token = ws.cookies.get(COOKIE)
    try:
        kid = int(ws.query_params.get('k') or 0)
    except ValueError:
        kid = 0

    def coz():
        with db.connect() as conn:
            g = misafir_coz(conn, token)
            return g, (_kamera(conn, g, kid) if g else None)
    g, k = await asyncio.to_thread(coz)
    if not g or not k or not k['camera_id']:
        await ws.close(code=4403 if not g else 4404)
        return

    async def bekci():          # hesap kapatılır / süresi dolar / kamera izni kalkarsa görüntü kesilir
        while True:
            await asyncio.sleep(20)
            y, yk = await asyncio.to_thread(coz)
            if not y or not yk:
                try:
                    await ws.close(code=4403)
                except Exception:   # noqa: BLE001
                    pass
                return
    b = asyncio.create_task(bekci())
    try:
        await drone_video.serve_watch(ws, {'id': None, 'full_name': 'misafir: ' + g['name']}, k['camera_id'], public=True)
    finally:
        b.cancel()


_son_gorulme = {}   # guest id → epoch (WS'ten 'çevrimiçi' işareti; 30 sn'de bir DB'ye yazılır)


def gorulme_isaretle(token, gid_misafir):
    now = time.time()
    if now - _son_gorulme.get(gid_misafir, 0) < 30:
        return
    _son_gorulme[gid_misafir] = now
    with db.connect() as conn:
        conn.execute('UPDATE gcs_guest_sessions SET last_seen = ? WHERE token_hash = ?', (db.now(), _ozet(token)))
        conn.commit()
