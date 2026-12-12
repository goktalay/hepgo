"""Yer Kontrol — tek dronun uçuşunu ve kamerasını izleyen bağımsız modül (alt modüller: Dronlar 'gcs.drones', Kameralar 'gcs.cameras').

Kayıtlar Yer Kontrol Köprüsü (Windows masaüstü programı; bridge/yer_kontrol) içinden oluşturulur: kullanıcı programa Hepgo kullanıcı adı /
şifresiyle girer (aynı oturum çerezi), sihirbazla dron / kamera ekler, "play" ile bağlar. Modülün web ekranı aynı kayıtları, bağlantı
durumunu ve geçmişini gösterir; satır sonundaki ekran düğmeleri ayrı monitörler için tam ekran sayfaları açar (static/gcs/).

Taşıma: her dron / kamera kaydının perde arkasında GİZLİ bir köprü kaydı vardır (drone_bridges.scope = 'gcs'); telemetri mevcut köprü
protokolüyle (/ws/drone/bridge → app/drone_hub.py), görüntü mevcut görüntü köprüsüyle (/ws/drone/video → app/drone_video.py) gelir. Gizli
köprüler Dron Yönetimi listelerinde görünmez; anahtarları yalnız yazma yetkili oturuma (köprü programına) verilir.
  - bağlantı geçmişi (dron): drone_bridge_sessions (başlama, bitiş, paket, KOPTU / KAPANDI)
  - bağlantı geçmişi (kamera): gcs_cam_sessions (izleyici döngüsü görüntü köprüsünün bağlanıp kopmasını kaydeder)
  - uçuş zamanları (ARM, kalkış, iniş): gcs_flights (izleyici döngüsü telemetriden çıkarır) — süre ekranı
  - ekranlar: /ws/gcs/drone/<id> (durum 5 Hz, iz, yüklü görev; 'mission_read' ile drondan görev okunur)
"""
import asyncio
import hashlib
import json
import os
import re
import secrets
import time
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from . import auth, cameras, config, db, drone_hub, drone_mprelay, drone_video

router = APIRouter(prefix='/api/gcs')
ws_router = APIRouter()
any_user = auth.require_module('gcs')
drones_user = auth.require_module('gcs.drones')
cams_user = auth.require_module('gcs.cameras')

VEHICLES = {'plane': 'Sabit Kanat', 'copter': 'Multikopter'}
SOFTWARE = {'mavlink': 'MAVLink'}
LINKS = {'udp': 'UDP', 'tcp': 'TCP', 'udpci': 'UDPCI', 'serial': 'Serial'}
BAUDS = (9600, 19200, 38400, 57600, 115200, 230400, 460800, 921600)
CAM_KINDS = {'rtsp': 'RTSP', 'rtp': 'RTP', 'mjpeg': 'MJPEG', 'usb': 'USB'}
RESOLUTIONS = {'kaynak': None, '480p': (854, 480), '720p': (1280, 720), '1080p': (1920, 1080)}
FPS = (0, 5, 10, 15, 20, 25, 30)
_RENK = re.compile(r'^#[0-9a-fA-F]{6}$')
TRAIL_MAX = 7200          # iz: en çok 2 saat (1 Hz)
AIR_ALT_M = 3.0           # kalkış sayılması için eve göre irtifa
AIR_SPEED = 4.0           # … ya da yer hızı (m/sn; sabit kanat rampadan / elden atışta irtifa geç artar)
STATE_HZ = 5

SCHEMA = '''
CREATE TABLE IF NOT EXISTS gcs_drones (
    id          INTEGER PRIMARY KEY,
    user_id     INTEGER REFERENCES users(id) ON DELETE SET NULL,
    name        TEXT NOT NULL,
    color       TEXT NOT NULL DEFAULT '#2f81f7',
    vehicle     TEXT NOT NULL DEFAULT 'copter',
    software    TEXT NOT NULL DEFAULT 'mavlink',
    link        TEXT NOT NULL,
    bridge_id   INTEGER REFERENCES drone_bridges(id) ON DELETE SET NULL,
    created_at  TEXT NOT NULL,
    updated_at  TEXT
);
CREATE TABLE IF NOT EXISTS gcs_cameras (
    id           INTEGER PRIMARY KEY,
    user_id      INTEGER REFERENCES users(id) ON DELETE SET NULL,
    name         TEXT NOT NULL,
    color        TEXT NOT NULL DEFAULT '#2f81f7',
    kind         TEXT NOT NULL,
    url          TEXT,
    opts         TEXT,
    password_enc TEXT,
    bridge_id    INTEGER REFERENCES drone_bridges(id) ON DELETE SET NULL,
    camera_id    INTEGER REFERENCES drone_cameras(id) ON DELETE SET NULL,
    created_at   TEXT NOT NULL,
    updated_at   TEXT
);
CREATE TABLE IF NOT EXISTS gcs_cam_sessions (
    id         INTEGER PRIMARY KEY,
    cam_id     INTEGER NOT NULL REFERENCES gcs_cameras(id) ON DELETE CASCADE,
    started_at TEXT NOT NULL,
    ended_at   TEXT,
    last_seen  TEXT,
    status     TEXT NOT NULL DEFAULT 'ACIK'
);
CREATE INDEX IF NOT EXISTS ix_gcs_cam_sessions ON gcs_cam_sessions(cam_id, started_at);
CREATE TABLE IF NOT EXISTS gcs_flights (
    id          INTEGER PRIMARY KEY,
    drone_id    INTEGER NOT NULL REFERENCES gcs_drones(id) ON DELETE CASCADE,
    session_id  INTEGER,
    armed_at    TEXT NOT NULL,
    takeoff_at  TEXT,
    land_at     TEXT,
    max_alt     REAL,
    dist_m      REAL
);
CREATE INDEX IF NOT EXISTS ix_gcs_flights ON gcs_flights(drone_id, armed_at);
'''


def init(conn):
    """db.init() sonunda çağrılır: tablolar + drone_bridges.scope sütunu."""
    conn.executescript(SCHEMA)
    cols = {r[1] for r in conn.execute('PRAGMA table_info(drone_bridges)')}
    if cols and 'scope' not in cols:   # 'gcs' = Yer Kontrol'ün gizli köprüsü (Dron Yönetimi listelerinde görünmez)
        conn.execute('ALTER TABLE drone_bridges ADD COLUMN scope TEXT')
    from . import gcs_guest
    gcs_guest.init(conn)


# ---------------- yardımcılar ----------------
def _clean(s, n):
    s = re.sub(r'[\x00-\x1f\x7f]', ' ', str(s or '')).strip()
    return s[:n]


def _yazabilir(user, dugum):
    return dugum in user.get('write_modules', user['modules'])


def _epoch(iso):
    try:
        from datetime import datetime
        return datetime.fromisoformat(iso).timestamp() if iso else None
    except ValueError:
        return None


def _link_dogrula(link):
    if not isinstance(link, dict) or link.get('type') not in LINKS:
        raise HTTPException(400, 'Bağlantı tipi geçersiz (UDP, TCP, UDPCI ya da Serial)')
    t = link['type']
    if t == 'serial':
        port = _clean(link.get('serial'), 80)
        if not re.fullmatch(r'[A-Za-z0-9_./\\-]{1,80}', port):
            raise HTTPException(400, 'Seri port adı gerekli (ör. COM5)')
        try:
            baud = int(link.get('baud') or 57600)
        except (TypeError, ValueError):
            raise HTTPException(400, 'Baudrate geçersiz')
        if not 1200 <= baud <= 3000000:
            raise HTTPException(400, 'Baudrate geçersiz')
        return {'type': 'serial', 'serial': port, 'baud': baud}
    host = _clean(link.get('host'), 120) or ('0.0.0.0' if t == 'udp' else '')
    if not re.fullmatch(r'[A-Za-z0-9_.:\[\]-]{1,120}', host):
        raise HTTPException(400, 'Adres gerekli (ör. 192.168.1.10)' if t != 'udp' else 'Dinlenecek adres geçersiz')
    try:
        port = int(link.get('port') or (14550 if t != 'tcp' else 5760))
    except (TypeError, ValueError):
        raise HTTPException(400, 'Port geçersiz')
    if not 1 <= port <= 65535:
        raise HTTPException(400, 'Port 1–65535 arasında olmalı')
    return {'type': t, 'host': host, 'port': port}


def link_ozet(link):
    if not link:
        return ''
    if link['type'] == 'serial':
        return 'Serial · {} · {}'.format(link.get('serial'), link.get('baud'))
    return '{} · {}:{}'.format(LINKS.get(link['type'], link['type']), link.get('host'), link.get('port'))


def _gizli_kopru(conn, user, ad, video=False):
    """Kaydın perde arkasındaki köprü: adı benzersiz olmalı (drone_bridges.name UNIQUE), anahtarı baştan üretilir."""
    key = secrets.token_urlsafe(32)
    cur = conn.execute('INSERT INTO drone_bridges (name, platform, owner_id, note, active, created_by, created_at, scope, key_enc, caps) VALUES (?,?,?,?,1,?,?,?,?,?)',
                       ('YK ' + secrets.token_hex(6), 'windows', user['id'], 'Yer Kontrol', user['id'], db.now(), 'gcs', cameras.encrypt(key),
                        json.dumps(['video']) if video else None))
    conn.execute('UPDATE drone_bridges SET name = ? WHERE id = ?', ('YK-{}{} {}'.format('K' if video else 'D', cur.lastrowid, ad)[:120], cur.lastrowid))
    drone_hub.GIZLI.add(cur.lastrowid)
    return cur.lastrowid


def _kopru_adi(conn, bid, ad, video=False):
    if bid:
        conn.execute('UPDATE drone_bridges SET name = ?, updated_at = ? WHERE id = ?', ('YK-{}{} {}'.format('K' if video else 'D', bid, ad)[:120], db.now(), bid))


def _anahtar(conn, bid):
    r = conn.execute('SELECT key_enc FROM drone_bridges WHERE id = ? AND scope = ?', (bid, 'gcs')).fetchone() if bid else None
    if not r or not r[0]:
        raise HTTPException(409, 'Bu kaydın bağlantı anahtarı yok; kaydı silip yeniden oluşturun')
    return cameras.decrypt(r[0])


def _oturum_ozeti(conn, bids):
    """Köprü başına bağlantı geçmişi özeti: oturum sayısı, kopma sayısı, kapalı oturumların toplam süresi, açık oturum."""
    out = {}
    if not bids:
        return out
    q = ','.join('?' * len(bids))
    for r in conn.execute(f'''SELECT bridge_id, COUNT(*), SUM(status = 'KOPTU'),
                                     SUM(CASE WHEN ended_at IS NOT NULL THEN (julianday(ended_at) - julianday(started_at)) * 86400 ELSE 0 END),
                                     MIN(started_at), MAX(last_seen), SUM(packets)
                              FROM drone_bridge_sessions WHERE bridge_id IN ({q}) GROUP BY bridge_id''', list(bids)):
        out[r[0]] = {'sessions': r[1], 'drops': r[2] or 0, 'closed_s': int(r[3] or 0), 'first_at': r[4], 'last_seen': r[5], 'packets': r[6] or 0}
    for r in conn.execute(f'SELECT bridge_id, id, started_at FROM drone_bridge_sessions WHERE bridge_id IN ({q}) AND ended_at IS NULL ORDER BY id', list(bids)):
        out.setdefault(r[0], {'sessions': 0, 'drops': 0, 'closed_s': 0, 'first_at': None, 'last_seen': None, 'packets': 0}).update(open_id=r[1], open_at=r[2])
    return out


def _arac(b):
    """Köprüdeki dron durumu: otopilot kalp atışı gelen en küçük sysid (GCS / telsiz bileşenleri hariç)."""
    if b is None:
        return None, None
    for sysid in sorted(b.drones):
        st = b.drones[sysid]
        if st.d.get('last_hb'):
            return sysid, st
    return None, None


def _dron_satiri(r, ozet, yaz):
    link = drone_hub.parse_link(r['link'])
    b = drone_hub.BRIDGES.get(r['bridge_id'])
    o = ozet.get(r['bridge_id']) or {}
    sysid, st = _arac(b)
    now = time.time()
    acik_s = int(now - _epoch(o['open_at'])) if b is not None and o.get('open_at') and _epoch(o['open_at']) else 0
    d = st.d if st else {}
    return {'id': r['id'], 'name': r['name'], 'color': r['color'], 'vehicle': r['vehicle'], 'vehicle_text': VEHICLES.get(r['vehicle'], r['vehicle']),
            'software': r['software'], 'software_text': SOFTWARE.get(r['software'], r['software']), 'link': link, 'link_text': link_ozet(link),
            'owner_id': r['user_id'], 'owner_name': r.get('owner_name'), 'created_at': r['created_at'], 'can_edit': yaz,
            'online': b is not None, 'connected_at': o.get('open_at') if b is not None else None, 'connected_s': acik_s,
            'total_s': (o.get('closed_s') or 0) + acik_s, 'sessions': o.get('sessions') or 0, 'drops': o.get('drops') or 0,
            'first_at': o.get('first_at'), 'last_seen': db.now() if b is not None else o.get('last_seen'),
            'packets': (b.packets if b is not None else 0) + (o.get('packets') or 0), 'host': b.host if b is not None else None,
            'telemetry': bool(st and now - (d.get('last_hb') or 0) < 5), 'sysid': sysid,
            'mode': d.get('mode'), 'armed': bool(d.get('armed')), 'batt_pct': d.get('batt_pct'), 'alt_rel': d.get('alt_rel'), 'sats': d.get('sats'),
            **_prog_alan('dron', r['id'])}


def _dronlar(conn, user, where='1=1', args=()):
    rows = db.rows(conn.execute(f'''SELECT g.*, u.full_name AS owner_name FROM gcs_drones g LEFT JOIN users u ON u.id = g.user_id
                                    WHERE {where} ORDER BY g.name COLLATE NOCASE, g.id''', args))
    ozet = _oturum_ozeti(conn, [r['bridge_id'] for r in rows if r['bridge_id']])
    yaz = _yazabilir(user, 'gcs.drones')
    return [_dron_satiri(r, ozet, yaz) for r in rows]


# ---------------- Dronlar ----------------
class DroneIn(BaseModel):
    name: str
    color: Optional[str] = None
    vehicle: str = 'copter'
    software: str = 'mavlink'
    link: dict


def _dron_dogrula(body):
    name = _clean(body.name, 60)
    if not name:
        raise HTTPException(400, 'Dron adı gerekli')
    if body.vehicle not in VEHICLES:
        raise HTTPException(400, 'Dron tipi geçersiz (Sabit Kanat ya da Multikopter)')
    if body.software not in SOFTWARE:
        raise HTTPException(400, 'Yazılım geçersiz (MAVLink)')
    color = body.color if body.color and _RENK.match(body.color) else '#2f81f7'
    return name, color.lower(), _link_dogrula(body.link)


@router.get('/meta')
def meta(user=Depends(any_user)):
    return {'vehicles': VEHICLES, 'software': SOFTWARE, 'links': LINKS, 'bauds': BAUDS, 'cam_kinds': CAM_KINDS,
            'resolutions': list(RESOLUTIONS), 'fps': FPS,
            'user': {'id': user['id'], 'name': user.get('full_name') or user['username'], 'username': user['username']},
            'drones': 'gcs.drones' in user['modules'], 'cameras': 'gcs.cameras' in user['modules'],
            'write': {'drones': _yazabilir(user, 'gcs.drones'), 'cameras': _yazabilir(user, 'gcs.cameras')},
            'guests': _yazabilir(user, 'gcs.drones') or _yazabilir(user, 'gcs.cameras'),       # misafir erişimini yönetebilir mi
            'sysadmin': bool(user.get('master') or auth.ADMIN in user.get('roles', []))}


@router.get('/drones')
def list_drones(user=Depends(drones_user), conn=db.DB):
    return _dronlar(conn, user)


@router.post('/drones')
def add_drone(body: DroneIn, user=Depends(drones_user), conn=db.DB):
    name, color, link = _dron_dogrula(body)
    if conn.execute('SELECT COUNT(*) FROM gcs_drones').fetchone()[0] >= 500:
        raise HTTPException(400, 'En çok 500 dron kaydı tanımlanabilir')
    bid = _gizli_kopru(conn, user, name)
    cur = conn.execute('INSERT INTO gcs_drones (user_id, name, color, vehicle, software, link, bridge_id, created_at) VALUES (?,?,?,?,?,?,?,?)',
                       (user['id'], name, color, body.vehicle, body.software, json.dumps(link), bid, db.now()))
    db.audit(conn, user['id'], 'Yer Kontrol: dron ekledi', 'gcs_drone', cur.lastrowid, f'{name} · {link_ozet(link)}')
    _harita_yenile()
    return _dronlar(conn, user, 'g.id = ?', (cur.lastrowid,))[0]


def _dron(conn, gid):
    r = db.row(conn.execute('SELECT * FROM gcs_drones WHERE id = ?', (gid,)))
    if not r:
        raise HTTPException(404, 'Dron kaydı bulunamadı')
    return r


@router.put('/drones/{gid}')
def update_drone(gid: int, body: DroneIn, user=Depends(drones_user), conn=db.DB):
    old = _dron(conn, gid)
    name, color, link = _dron_dogrula(body)
    conn.execute('UPDATE gcs_drones SET name = ?, color = ?, vehicle = ?, software = ?, link = ?, updated_at = ? WHERE id = ?',
                 (name, color, body.vehicle, body.software, json.dumps(link), db.now(), gid))
    _kopru_adi(conn, old['bridge_id'], name)
    db.audit(conn, user['id'], 'Yer Kontrol: dron kaydını güncelledi', 'gcs_drone', gid, f'{name} · {link_ozet(link)}')
    _harita_yenile()
    return _dronlar(conn, user, 'g.id = ?', (gid,))[0]


@router.delete('/drones/{gid}')
async def delete_drone(gid: int, user=Depends(drones_user), conn=db.DB):
    old = _dron(conn, gid)
    conn.execute('DELETE FROM gcs_drones WHERE id = ?', (gid,))
    if old['bridge_id']:
        conn.execute("DELETE FROM drone_bridges WHERE id = ? AND scope = 'gcs'", (old['bridge_id'],))   # oturum geçmişi CASCADE
    db.audit(conn, user['id'], 'Yer Kontrol: dron kaydını sildi', 'gcs_drone', gid, old['name'])
    conn.commit()
    _harita_yenile()
    drone_mprelay.close_gcs(gid, 'dron kaydı silindi', user)
    if old['bridge_id']:
        await drone_hub.disconnect_bridge(old['bridge_id'])
    return {'ok': True}


@router.get('/drones/{gid}/key')
def drone_key(gid: int, user=Depends(drones_user), conn=db.DB):
    """Köprü programı 'play' deyince: bu kaydın köprü anahtarı (yalnız yazma yetkisi; anahtar başka yerde gösterilmez)."""
    if not _yazabilir(user, 'gcs.drones'):
        raise HTTPException(403, 'Bağlantı başlatmak için Yer Kontrol › Dronlar yazma yetkisi gerekir')
    r = _dron(conn, gid)
    return {'key': _anahtar(conn, r['bridge_id']), 'link': drone_hub.parse_link(r['link']), 'name': r['name']}


@router.get('/drones/{gid}/sessions')
def drone_sessions(gid: int, user=Depends(drones_user), conn=db.DB):
    r = _dron(conn, gid)
    rows = db.rows(conn.execute('''SELECT id, started_at, ended_at, status, packets, last_seen, error FROM drone_bridge_sessions
                                   WHERE bridge_id = ? ORDER BY id DESC LIMIT 300''', (r['bridge_id'] or 0,)))
    now = time.time()
    for s in rows:
        a, b = _epoch(s['started_at']), _epoch(s['ended_at'])
        s['seconds'] = int((b or now) - a) if a else 0
        s['open'] = s['ended_at'] is None
    ucus = db.rows(conn.execute('SELECT id, session_id, armed_at, takeoff_at, land_at, max_alt, dist_m FROM gcs_flights WHERE drone_id = ? ORDER BY id DESC LIMIT 100', (gid,)))
    return {'sessions': rows, 'flights': ucus}


# ---------------- Kameralar ----------------
class CameraIn(BaseModel):
    name: str
    color: Optional[str] = None
    kind: str
    url: Optional[str] = None
    resolution: str = 'kaynak'
    fps: int = 0
    bitrate_kbps: Optional[int] = None
    transport: str = 'tcp'
    rtp_port: Optional[int] = None
    codec: str = 'h264'
    username: Optional[str] = None
    password: Optional[str] = None


def _kamera_dogrula(body):
    name = _clean(body.name, 60)
    if not name:
        raise HTTPException(400, 'Kamera adı gerekli')
    if body.kind not in CAM_KINDS:
        raise HTTPException(400, 'Bağlantı tipi geçersiz (RTSP, RTP, MJPEG ya da USB)')
    if body.resolution not in RESOLUTIONS:
        raise HTTPException(400, 'Çözünürlük geçersiz')
    if body.fps not in FPS:
        raise HTTPException(400, 'FPS geçersiz')
    url = _clean(body.url, 500)
    o = {'resolution': body.resolution, 'fps': body.fps, 'bitrate_kbps': None, 'transport': 'tcp', 'rtp_port': None, 'codec': 'h264', 'username': ''}
    if body.bitrate_kbps:
        if not 100 <= int(body.bitrate_kbps) <= 20000:
            raise HTTPException(400, 'Bit hızı 100–20000 kbit/sn arasında olmalı')
        o['bitrate_kbps'] = int(body.bitrate_kbps)
    if body.kind == 'rtsp':
        if not re.match(r'^rtsps?://[^\s@]+$', url):
            raise HTTPException(400, 'RTSP adresi rtsp://sunucu:port/yol biçiminde olmalı (kullanıcı adı / parola ayrı alanlara yazılır)')
        o['transport'] = 'udp' if body.transport == 'udp' else 'tcp'
        o['username'] = _clean(body.username, 80)
    elif body.kind == 'mjpeg':
        if not re.match(r'^https?://[^\s@]+$', url):
            raise HTTPException(400, 'MJPEG adresi http://sunucu:port/yol biçiminde olmalı')
        o['username'] = _clean(body.username, 80)
    elif body.kind == 'rtp':
        try:
            port = int(body.rtp_port or (url if url.isdigit() else 0) or 5600)
        except (TypeError, ValueError):
            raise HTTPException(400, 'RTP portu geçersiz')
        if not 1024 <= port <= 65535:
            raise HTTPException(400, 'RTP portu 1024–65535 arasında olmalı')
        o['rtp_port'] = port
        o['codec'] = 'h265' if body.codec == 'h265' else 'h264'
        url = ''
    else:   # usb: Windows'ta aygıt adı (DirectShow) — köprü programı listeden seçtirir
        if not url:
            raise HTTPException(400, 'USB kamera aygıtını seçin')
    return name, (body.color if body.color and _RENK.match(body.color) else '#2f81f7').lower(), url, o


def _kamera_kaydi(conn, kid, name, kind, url, o, bid, parola_enc, user, camera_id=None):
    """Görüntü köprüsünün okuduğu drone_cameras satırı (köprüye video_cfg olarak gider). 'mjpeg' / 'usb' türlerini Yer Kontrol Köprüsü açar."""
    w, h = RESOLUTIONS.get(o['resolution']) or (None, None)
    alan = ('YK-K{} {}'.format(kid, name)[:120], bid, kind, url or None, o.get('username') or None, parola_enc, o.get('transport') or 'tcp', o.get('rtp_port'),
            o.get('codec') or 'h264', o.get('fps') or 0, w, h, o.get('bitrate_kbps'))
    if camera_id:
        conn.execute('''UPDATE drone_cameras SET name = ?, bridge_id = ?, kind = ?, url = ?, username = ?, password_enc = ?, transport = ?, rtp_port = ?, codec = ?,
                        fps = ?, width = ?, height = ?, bitrate_kbps = ?, updated_at = ? WHERE id = ?''', (*alan, db.now(), camera_id))
        return camera_id
    cur = conn.execute('''INSERT INTO drone_cameras (name, bridge_id, kind, url, username, password_enc, transport, rtp_port, codec, fps, width, height, bitrate_kbps,
                          active, note, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,1,'Yer Kontrol',?,?)''', (*alan, user['id'], db.now()))
    return cur.lastrowid


def _kam_ozeti(conn, ids):
    out = {}
    if not ids:
        return out
    q = ','.join('?' * len(ids))
    for r in conn.execute(f'''SELECT cam_id, COUNT(*), SUM(status = 'KOPTU'),
                                     SUM(CASE WHEN ended_at IS NOT NULL THEN (julianday(ended_at) - julianday(started_at)) * 86400 ELSE 0 END), MIN(started_at), MAX(last_seen)
                              FROM gcs_cam_sessions WHERE cam_id IN ({q}) GROUP BY cam_id''', list(ids)):
        out[r[0]] = {'sessions': r[1], 'drops': r[2] or 0, 'closed_s': int(r[3] or 0), 'first_at': r[4], 'last_seen': r[5]}
    for r in conn.execute(f'SELECT cam_id, started_at FROM gcs_cam_sessions WHERE cam_id IN ({q}) AND ended_at IS NULL ORDER BY id', list(ids)):
        out.setdefault(r[0], {'sessions': 0, 'drops': 0, 'closed_s': 0, 'first_at': None, 'last_seen': None})['open_at'] = r[1]
    return out


def _kameralar(conn, user, where='1=1', args=()):
    rows = db.rows(conn.execute(f'''SELECT g.*, u.full_name AS owner_name FROM gcs_cameras g LEFT JOIN users u ON u.id = g.user_id
                                    WHERE {where} ORDER BY g.name COLLATE NOCASE, g.id''', args))
    ozet = _kam_ozeti(conn, [r['id'] for r in rows])
    yaz = _yazabilir(user, 'gcs.cameras')
    now = time.time()
    out = []
    for r in rows:
        o = json.loads(r['opts'] or '{}')
        z = ozet.get(r['id']) or {}
        online = r['bridge_id'] in drone_video.VBRIDGES
        acik_s = int(now - _epoch(z['open_at'])) if online and z.get('open_at') and _epoch(z['open_at']) else 0
        st = drone_video.camera_status({'id': r['camera_id'], 'active': True, 'bridge_id': r['bridge_id']}) if r['camera_id'] else {'status': 'kopru_yok'}
        out.append({'id': r['id'], 'name': r['name'], 'color': r['color'], 'kind': r['kind'], 'kind_text': CAM_KINDS.get(r['kind'], r['kind']), 'url': r['url'],
                    'resolution': o.get('resolution') or 'kaynak', 'fps': o.get('fps') or 0, 'bitrate_kbps': o.get('bitrate_kbps'), 'transport': o.get('transport') or 'tcp',
                    'rtp_port': o.get('rtp_port'), 'codec': o.get('codec') or 'h264', 'username': o.get('username') or '', 'has_password': bool(r['password_enc']),
                    'camera_id': r['camera_id'], 'owner_id': r['user_id'], 'owner_name': r.get('owner_name'), 'created_at': r['created_at'], 'can_edit': yaz,
                    'online': online, 'connected_at': z.get('open_at') if online else None, 'connected_s': acik_s, 'total_s': (z.get('closed_s') or 0) + acik_s,
                    'sessions': z.get('sessions') or 0, 'drops': z.get('drops') or 0, 'first_at': z.get('first_at'),
                    'last_seen': db.now() if online else z.get('last_seen'), 'status': st.get('status'), 'detail': st.get('detail') or '',
                    'kbps': st.get('kbps'), 'out_fps': st.get('fps'), **_prog_alan('kamera', r['id'])})
    return out


def _kamera(conn, kid):
    r = db.row(conn.execute('SELECT * FROM gcs_cameras WHERE id = ?', (kid,)))
    if not r:
        raise HTTPException(404, 'Kamera kaydı bulunamadı')
    return r


@router.get('/cameras')
def list_cameras(user=Depends(cams_user), conn=db.DB):
    return _kameralar(conn, user)


@router.post('/cameras')
def add_camera(body: CameraIn, user=Depends(cams_user), conn=db.DB):
    name, color, url, o = _kamera_dogrula(body)
    if conn.execute('SELECT COUNT(*) FROM gcs_cameras').fetchone()[0] >= 500:
        raise HTTPException(400, 'En çok 500 kamera kaydı tanımlanabilir')
    parola = cameras.encrypt(body.password) if body.password else None
    bid = _gizli_kopru(conn, user, name, video=True)
    cur = conn.execute('INSERT INTO gcs_cameras (user_id, name, color, kind, url, opts, password_enc, bridge_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                       (user['id'], name, color, body.kind, url, json.dumps(o), parola, bid, db.now()))
    cid = _kamera_kaydi(conn, cur.lastrowid, name, body.kind, url, o, bid, parola, user)
    conn.execute('UPDATE gcs_cameras SET camera_id = ? WHERE id = ?', (cid, cur.lastrowid))
    db.audit(conn, user['id'], 'Yer Kontrol: kamera ekledi', 'gcs_camera', cur.lastrowid, f'{name} · {CAM_KINDS[body.kind]}')
    _harita_yenile()
    return _kameralar(conn, user, 'g.id = ?', (cur.lastrowid,))[0]


@router.put('/cameras/{kid}')
def update_camera(kid: int, body: CameraIn, user=Depends(cams_user), conn=db.DB):
    old = _kamera(conn, kid)
    name, color, url, o = _kamera_dogrula(body)
    parola = cameras.encrypt(body.password) if body.password else (old['password_enc'] if body.kind in ('rtsp', 'mjpeg') and body.password is None else None)
    conn.execute('UPDATE gcs_cameras SET name = ?, color = ?, kind = ?, url = ?, opts = ?, password_enc = ?, updated_at = ? WHERE id = ?',
                 (name, color, body.kind, url, json.dumps(o), parola, db.now(), kid))
    _kopru_adi(conn, old['bridge_id'], name, video=True)
    cid = _kamera_kaydi(conn, kid, name, body.kind, url, o, old['bridge_id'], parola, user, old['camera_id'])
    if not old['camera_id']:
        conn.execute('UPDATE gcs_cameras SET camera_id = ? WHERE id = ?', (cid, kid))
    db.audit(conn, user['id'], 'Yer Kontrol: kamera kaydını güncelledi', 'gcs_camera', kid, f'{name} · {CAM_KINDS[body.kind]}')
    conn.commit()
    _harita_yenile()
    if old['bridge_id']:
        drone_video.notify_changed(old['bridge_id'])
    return _kameralar(conn, user, 'g.id = ?', (kid,))[0]


@router.delete('/cameras/{kid}')
def delete_camera(kid: int, user=Depends(cams_user), conn=db.DB):
    old = _kamera(conn, kid)
    conn.execute('DELETE FROM gcs_cameras WHERE id = ?', (kid,))
    if old['camera_id']:
        conn.execute('DELETE FROM drone_cameras WHERE id = ?', (old['camera_id'],))
    if old['bridge_id']:
        conn.execute("DELETE FROM drone_bridges WHERE id = ? AND scope = 'gcs'", (old['bridge_id'],))
    db.audit(conn, user['id'], 'Yer Kontrol: kamera kaydını sildi', 'gcs_camera', kid, old['name'])
    conn.commit()
    _harita_yenile()
    if old['bridge_id']:
        drone_video.notify_changed(old['bridge_id'])
    return {'ok': True}


@router.get('/cameras/{kid}/key')
def camera_key(kid: int, user=Depends(cams_user), conn=db.DB):
    if not _yazabilir(user, 'gcs.cameras'):
        raise HTTPException(403, 'Bağlantı başlatmak için Yer Kontrol › Kameralar yazma yetkisi gerekir')
    r = _kamera(conn, kid)
    return {'key': _anahtar(conn, r['bridge_id']), 'name': r['name'], 'camera_id': r['camera_id']}


@router.get('/cameras/{kid}/sessions')
def camera_sessions(kid: int, user=Depends(cams_user), conn=db.DB):
    _kamera(conn, kid)
    rows = db.rows(conn.execute('SELECT id, started_at, ended_at, status, last_seen FROM gcs_cam_sessions WHERE cam_id = ? ORDER BY id DESC LIMIT 300', (kid,)))
    now = time.time()
    for s in rows:
        a, b = _epoch(s['started_at']), _epoch(s['ended_at'])
        s['seconds'] = int((b or now) - a) if a else 0
        s['open'] = s['ended_at'] is None
    return {'sessions': rows}


# ---------------- Köprü programı: uzaktan yönetim ----------------
# Köprü programı (1.1.0+) açık ve oturumluyken birkaç saniyede bir /program/poll çağırır: kendini tanıtır, çalışan köprülerini bildirir ve
# web'den verilen komutları (başlat / durdur / yeniden başlat / programı kapat) alır. Durum bellektedir: sunucu yeniden başlarsa program bir
# sonraki yoklamada yeniden görünür. Kapalı bir program komut alamaz — uzaktan yeniden AÇILAMAZ.
PROGRAMLAR = {}           # inst → {'pid', 'user_id', 'user', 'host', 'ver', 'last', 'running': {(tur, id)}, 'queue': [komut], 'n'}
UZAK_SON = {}             # (tur, id) → {'n', 'cmd', 'state': 'bekliyor' | 'tamam' | 'hata', 'error', 'at', 'by'}
PROG_CANLI_SN = 12        # bu kadar süredir yoklamayan program çevrimdışı sayılır
UZAK_BEKLEME_SN = 30      # komut bu sürede uygulanmazsa 'hata' (program yanıt vermedi)
_UZAK_AD = {'start': 'başlat', 'stop': 'durdur', 'restart': 'yeniden başlat'}
_INST_RE = re.compile(r'^[A-Za-z0-9_-]{16,64}$')
_TUR_DUGUM = {'dron': 'gcs.drones', 'kamera': 'gcs.cameras'}


def _prog_temizle(now=None):
    now = now or time.time()
    for inst in [i for i, p in PROGRAMLAR.items() if now - p['last'] > PROG_CANLI_SN]:
        for c in PROGRAMLAR.pop(inst)['queue']:
            _uzak_bitir(c, False, 'Köprü programı çevrimdışı oldu')
    for u in UZAK_SON.values():
        if u['state'] == 'bekliyor' and now - u['at'] > UZAK_BEKLEME_SN:
            u.update(state='hata', error='Köprü programı yanıt vermedi')
    for a in [a for a, u in UZAK_SON.items() if now - u['at'] > 600]:
        del UZAK_SON[a]


def _uzak_bitir(c, ok, hata=None):
    u = UZAK_SON.get((c.get('tur'), c.get('id')))
    if u and u['n'] == c['n'] and u['state'] == 'bekliyor':
        u.update(state='tamam' if ok else 'hata', error=None if ok else _clean(hata, 200) or 'Uygulanamadı', at=time.time())


def _prog_ozet(p):
    return {'id': p['pid'], 'host': p['host'], 'ver': p['ver'], 'user': p['user'], 'running': len(p['running']), 'seen_s': int(time.time() - p['last'])}


def _prog_alan(tur, kid):
    """Kayıt satırına eklenen uzaktan yönetim bilgisi: köprüyü çalıştıran program + son uzaktan komutun durumu."""
    _prog_temizle()
    p = next((p for p in PROGRAMLAR.values() if (tur, kid) in p['running']), None)
    u = UZAK_SON.get((tur, kid))
    return {'program': _prog_ozet(p) if p else None, 'programs': len(PROGRAMLAR),
            'remote': {'n': u['n'], 'cmd': u['cmd'], 'state': u['state'], 'error': u['error'], 'age_s': int(time.time() - u['at'])} if u else None}


class ProgPollIn(BaseModel):
    inst: str
    host: Optional[str] = None
    ver: Optional[str] = None
    running: list = []
    results: list = []
    bye: bool = False


@router.post('/program/poll')
def program_poll(body: ProgPollIn, user=Depends(any_user)):
    """Köprü programının kalp atışı: çalışan köprüler + uygulanan komutların sonucu gelir, bekleyen komutlar döner."""
    if not _INST_RE.match(body.inst or ''):
        raise HTTPException(400, 'Program kimliği geçersiz')
    now = time.time()
    _prog_temizle(now)
    p = PROGRAMLAR.get(body.inst)
    if p is not None and p['user_id'] != user['id']:
        raise HTTPException(403, 'Bu program kimliği başka bir kullanıcıya ait')
    if p is None:
        if len(PROGRAMLAR) >= 50:
            raise HTTPException(429, 'Çok fazla köprü programı açık')
        p = PROGRAMLAR[body.inst] = {'pid': hashlib.sha256(body.inst.encode()).hexdigest()[:12], 'user_id': user['id'], 'queue': [], 'n': 0, 'running': set()}
    p.update(user=user.get('full_name') or user['username'], host=_clean(body.host, 60) or '?', ver=_clean(body.ver, 20) or '?', last=now)
    calisan = set()
    for x in (body.running or [])[:200]:
        if isinstance(x, dict) and x.get('tur') in _TUR_DUGUM and isinstance(x.get('id'), int):
            calisan.add((x['tur'], x['id']))
    p['running'] = calisan
    for x in (body.results or [])[:50]:
        if not isinstance(x, dict):
            continue
        c = next((c for c in p['queue'] if c['n'] == x.get('n')), None)
        if c:
            p['queue'].remove(c)
            _uzak_bitir(c, bool(x.get('ok')), x.get('error'))
    if body.bye:
        for c in PROGRAMLAR.pop(body.inst)['queue']:
            _uzak_bitir(c, False, 'Köprü programı kapandı')
        return {'cmds': []}
    return {'cmds': [{k: c[k] for k in ('n', 'tur', 'id', 'cmd')} for c in p['queue']], 'interval': 3}


@router.get('/programs')
def list_programs(user=Depends(any_user)):
    _prog_temizle()
    return {'programs': sorted((_prog_ozet(p) for p in PROGRAMLAR.values()), key=lambda x: (x['host'], x['id'])),
            'can_exit': _yazabilir(user, 'gcs.drones') or _yazabilir(user, 'gcs.cameras')}


class RemoteIn(BaseModel):
    cmd: str
    program: Optional[str] = None


def _uzak_komut(conn, user, tur, kid, ad, body):
    if not _yazabilir(user, _TUR_DUGUM[tur]):
        raise HTTPException(403, 'Köprüyü uzaktan yönetmek için yazma yetkisi gerekir')
    if body.cmd not in _UZAK_AD:
        raise HTTPException(400, 'Komut geçersiz (start, stop, restart)')
    _prog_temizle()
    calistiran = next((p for p in PROGRAMLAR.values() if (tur, kid) in p['running']), None)
    if body.cmd == 'start':
        if calistiran:
            raise HTTPException(409, f'Bu köprü zaten çalışıyor ({calistiran["host"]})')
        adaylar = [p for p in PROGRAMLAR.values() if not body.program or p['pid'] == body.program]
        if not adaylar:
            raise HTTPException(409, 'Açık bir köprü programı yok. Uzaktan başlatmak için köprü programı (1.1.0 ve üzeri) bilgisayarda açık ve oturumlu olmalı.')
        if len(adaylar) > 1:
            raise HTTPException(409, 'Birden fazla köprü programı açık; hangisinde başlatılacağını seçin.')
        p = adaylar[0]
    else:
        p = calistiran
        if not p:
            raise HTTPException(409, 'Bu köprü şu anda uzaktan yönetilebilen bir programda çalışmıyor. (Köprü çevrimiçi görünüyorsa program eski sürümdür: 1.1.0 ve üzeri gerekir.)')
    if any(c['tur'] == tur and c['id'] == kid for c in p['queue']):
        raise HTTPException(409, 'Bu köprü için bekleyen bir komut var')
    p['n'] += 1
    c = {'n': p['n'], 'tur': tur, 'id': kid, 'cmd': body.cmd, 'at': time.time()}
    p['queue'].append(c)
    UZAK_SON[(tur, kid)] = {'n': c['n'], 'cmd': body.cmd, 'state': 'bekliyor', 'error': None, 'at': c['at'], 'by': user['id']}
    db.audit(conn, user['id'], f'Yer Kontrol: köprüyü uzaktan {_UZAK_AD[body.cmd]} komutu verdi', 'gcs_drone' if tur == 'dron' else 'gcs_camera', kid, f'{ad} · {p["host"]}')
    conn.commit()
    return {'ok': True, 'n': c['n'], 'program': _prog_ozet(p)}


@router.post('/drones/{gid}/remote')
def drone_remote(gid: int, body: RemoteIn, user=Depends(drones_user), conn=db.DB):
    return _uzak_komut(conn, user, 'dron', gid, _dron(conn, gid)['name'], body)


@router.post('/cameras/{kid}/remote')
def camera_remote(kid: int, body: RemoteIn, user=Depends(cams_user), conn=db.DB):
    return _uzak_komut(conn, user, 'kamera', kid, _kamera(conn, kid)['name'], body)


@router.post('/programs/{pid}/exit')
def program_exit(pid: str, user=Depends(any_user), conn=db.DB):
    """Köprü programını uzaktan kapatır (tüm köprüleri durur). Program kapandıktan sonra uzaktan yeniden açılamaz."""
    if not (_yazabilir(user, 'gcs.drones') or _yazabilir(user, 'gcs.cameras')):
        raise HTTPException(403, 'Köprü programını kapatmak için Yer Kontrol yazma yetkisi gerekir')
    _prog_temizle()
    p = next((p for p in PROGRAMLAR.values() if p['pid'] == pid), None)
    if not p:
        raise HTTPException(404, 'Köprü programı çevrimiçi değil')
    if not any(c['cmd'] == 'exit' for c in p['queue']):
        p['n'] += 1
        p['queue'].append({'n': p['n'], 'tur': None, 'id': None, 'cmd': 'exit', 'at': time.time()})
    db.audit(conn, user['id'], 'Yer Kontrol: köprü programını uzaktan kapattı', 'gcs_app', None, f'{p["host"]} · v{p["ver"]} · {len(p["running"])} köprü çalışıyordu')
    conn.commit()
    return {'ok': True}


# ---------------- Köprü programı (indirme) ----------------
# Dosyalar: <BASE_DIR>/data/releases/yerkontrol/<sürüm>/ (tüm kiracılar ortak). En yüksek sürüm klasörü "son sürüm".
_DOSYA = re.compile(r'^[A-Za-z0-9._-]{1,120}$')
_SURUM = re.compile(r'^\d{1,4}(\.\d{1,4}){1,3}$')
APP_MAX = 400 * 1024 * 1024


def _app_kok():
    return Path(os.environ.get('HEPGO_YERKONTROL_DIR') or (config.BASE_DIR / 'data' / 'releases' / 'yerkontrol'))


def _surum_anahtari(v):
    return [int(x) for x in v.split('.')]


@router.get('/app')
def app_info(user=Depends(any_user)):
    kok = _app_kok()
    surumler = sorted([d.name for d in kok.iterdir() if d.is_dir() and _SURUM.match(d.name)], key=_surum_anahtari) if kok.is_dir() else []
    for v in reversed(surumler):
        files = []
        for f in sorted((kok / v).iterdir()):
            if f.is_file() and _DOSYA.match(f.name) and f.name.lower().endswith('.exe'):
                sha_f = f.with_name(f.name + '.sha256')
                files.append({'name': f.name, 'version': v, 'size': f.stat().st_size, 'sha256': sha_f.read_text().split()[0] if sha_f.is_file() else None,
                              'url': f'/api/gcs/app/{v}/{f.name}'})
        if files:
            return {'version': v, 'files': files}
    return {'version': None, 'files': []}


@router.get('/app/{version}/{name}')
def app_file(version: str, name: str, user=Depends(any_user)):
    if not _SURUM.match(version) or not _DOSYA.match(name):
        raise HTTPException(404, 'Bulunamadı')
    f = _app_kok() / version / name
    if not f.is_file():
        raise HTTPException(404, 'Bulunamadı')
    return FileResponse(f, filename=name, media_type='application/octet-stream')


@router.post('/app')
async def app_upload(version: str = Form(...), file: UploadFile = File(...), user=Depends(auth.require_sysadmin()), conn=db.DB):
    """Sistem yöneticisi: derlenen kurulum dosyasını (.exe) yükler → indirme kartında yeni sürüm."""
    name = os.path.basename(file.filename or '')
    if not _SURUM.match(version or ''):
        raise HTTPException(400, 'Sürüm 1.0.0 biçiminde olmalı')
    if not _DOSYA.match(name) or not name.lower().endswith('.exe'):
        raise HTTPException(400, 'Yalnız .exe dosyası yüklenebilir (ad: harf, rakam, nokta, tire)')
    d = _app_kok() / version
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / ('.' + name + '.yukleniyor')
    h, n = hashlib.sha256(), 0
    try:
        with open(tmp, 'wb') as out:
            while True:
                parca = await file.read(1024 * 1024)
                if not parca:
                    break
                n += len(parca)
                if n > APP_MAX:
                    raise HTTPException(413, 'Dosya çok büyük (en çok 400 MB)')
                h.update(parca)
                out.write(parca)
        if n < 100000:
            raise HTTPException(400, 'Dosya boş ya da eksik görünüyor')
        with open(tmp, 'rb') as f:
            if f.read(2) != b'MZ':
                raise HTTPException(400, 'Dosya bir Windows programı (.exe) değil')
        os.replace(tmp, d / name)
    finally:
        if tmp.exists():
            tmp.unlink()
    (d / (name + '.sha256')).write_text(h.hexdigest() + '  ' + name + '\n')
    db.audit(conn, user['id'], 'Yer Kontrol: köprü programı yükledi', 'gcs_app', None, f'{version} · {name} · {n} bayt')
    return {'ok': True, 'version': version, 'name': name, 'size': n, 'sha256': h.hexdigest()}


# ---------------- izleyici döngüsü: iz, uçuş zamanları, kamera bağlantı geçmişi ----------------
_harita = {'at': 0.0, 'dron': {}, 'kam': {}}     # bridge_id → kayıt (5 sn'de bir yenilenir)
IZ = {}       # gcs_drone id → [[lat, lon, alt_rel, epoch], …]
UCUS = {}     # gcs_drone id → {'id', 'armed_at', 'takeoff_at', 'land_at', 'max_alt', 'session_id'} (son uçuş; epoch)
_kam_acik = {}   # gcs_camera id → gcs_cam_sessions.id
_gorev = None


def _harita_yenile():
    _harita['at'] = 0.0


def _harita_oku():
    with db.connect() as conn:
        dron = {r[1]: {'id': r[0], 'name': r[2], 'color': r[3], 'vehicle': r[4]} for r in conn.execute('SELECT id, bridge_id, name, color, vehicle FROM gcs_drones WHERE bridge_id IS NOT NULL')}
        kam = {r[1]: {'id': r[0], 'camera_id': r[2]} for r in conn.execute('SELECT id, bridge_id, camera_id FROM gcs_cameras WHERE bridge_id IS NOT NULL')}
    return dron, kam


def _ucus_yaz(gid, u):
    with db.connect() as conn:
        iso = lambda t: time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(t)) if t else None   # noqa: E731
        if u.get('id'):
            conn.execute('UPDATE gcs_flights SET takeoff_at = ?, land_at = ?, max_alt = ?, dist_m = ? WHERE id = ?',
                         (iso(u.get('takeoff_at')), iso(u.get('land_at')), u.get('max_alt'), u.get('dist_m'), u['id']))
        else:
            u['id'] = conn.execute('INSERT INTO gcs_flights (drone_id, session_id, armed_at, takeoff_at) VALUES (?,?,?,?)',
                                   (gid, u.get('session_id'), iso(u['armed_at']), iso(u.get('takeoff_at')))).lastrowid
        conn.commit()


def _kam_oturum(kid, ac, durum='KOPTU'):
    with db.connect() as conn:
        if ac:
            conn.execute("UPDATE gcs_cam_sessions SET ended_at = COALESCE(last_seen, started_at), status = 'KESILDI' WHERE cam_id = ? AND ended_at IS NULL", (kid,))
            sid = conn.execute('INSERT INTO gcs_cam_sessions (cam_id, started_at, last_seen) VALUES (?,?,?)', (kid, db.now(), db.now())).lastrowid
            conn.commit()
            return sid
        conn.execute('UPDATE gcs_cam_sessions SET ended_at = ?, last_seen = ?, status = ? WHERE cam_id = ? AND ended_at IS NULL', (db.now(), db.now(), durum, kid))
        conn.commit()
    return None


def _kam_canli(ids):
    if not ids:
        return
    with db.connect() as conn:
        conn.execute('UPDATE gcs_cam_sessions SET last_seen = ? WHERE ended_at IS NULL AND cam_id IN ({})'.format(','.join('?' * len(ids))), (db.now(), *ids))
        conn.commit()


def _acilis_temizligi():
    """Önceki süreçten açık kalan kamera oturumları (sunucu yeniden başladı)."""
    with db.connect() as conn:
        conn.execute("UPDATE gcs_cam_sessions SET ended_at = COALESCE(last_seen, started_at), status = 'KESILDI' WHERE ended_at IS NULL")
        conn.commit()


def _adim(now):
    """Saniyede bir: bağlı Yer Kontrol dronlarının izi ve uçuş zamanları; kameraların bağlanma / kopma kaydı. Yazılacak işleri döndürür."""
    isler = []
    for bid, g in _harita['dron'].items():
        b = drone_hub.BRIDGES.get(bid)
        sysid, st = _arac(b)
        if st is None:
            continue
        d, gid = st.d, g['id']
        if d.get('lat') and d.get('lon'):
            iz = IZ.setdefault(gid, [])
            son = iz[-1] if iz else None
            if son is None or abs(son[0] - d['lat']) > 1e-6 or abs(son[1] - d['lon']) > 1e-6 or now - son[3] > 10:
                iz.append([round(d['lat'], 7), round(d['lon'], 7), round(d.get('alt_rel') or 0, 1), int(now)])
                if len(iz) > TRAIL_MAX:
                    del iz[:len(iz) - TRAIL_MAX]
        u = UCUS.get(gid)
        if d.get('armed'):
            if u is None or u.get('land_at'):   # yeni ARM = yeni uçuş kaydı; iz sıfırlanır
                u = UCUS[gid] = {'id': None, 'armed_at': st.armed_at or now, 'takeoff_at': None, 'land_at': None, 'max_alt': 0.0, 'dist_m': 0.0, 'session_id': b.session_id}
                IZ[gid] = IZ.get(gid, [])[-1:]
                isler.append((_ucus_yaz, gid, u))
            alt = d.get('alt_rel') or 0
            u['max_alt'] = round(max(u['max_alt'] or 0, alt), 1)
            u['dist_m'] = d.get('dist_m') or 0
            if not u['takeoff_at'] and (alt >= AIR_ALT_M or (d.get('groundspeed') or 0) >= AIR_SPEED):
                u['takeoff_at'] = now
                isler.append((_ucus_yaz, gid, u))
        elif u is not None and not u.get('land_at'):
            u['land_at'] = now
            isler.append((_ucus_yaz, gid, u))
    acik = set()
    for bid, k in _harita['kam'].items():
        if bid in drone_video.VBRIDGES:
            acik.add(k['id'])
            if k['id'] not in _kam_acik:
                _kam_acik[k['id']] = True
                isler.append((_kam_oturum, k['id'], True))
    for kid in [k for k in _kam_acik if k not in acik]:
        _kam_acik.pop(kid, None)
        isler.append((_kam_oturum, kid, False))
    if acik and int(now) % 30 == 0:
        isler.append((_kam_canli, sorted(acik)))
    return isler


async def _dongu():
    await asyncio.to_thread(_acilis_temizligi)
    while True:
        try:
            now = time.time()
            if now - _harita['at'] > 5:
                _harita['dron'], _harita['kam'] = await asyncio.to_thread(_harita_oku)
                _harita['at'] = now
                for gid in [g for g in IZ if g not in {v['id'] for v in _harita['dron'].values()}]:
                    IZ.pop(gid, None)
                    UCUS.pop(gid, None)
            for fn, *a in _adim(now):
                await asyncio.to_thread(fn, *a)
        except asyncio.CancelledError:
            raise
        except Exception as e:   # noqa: BLE001 — izleyici döngüsü süreci düşürmez
            print('[gcs] izleyici hatası:', repr(e)[:200], flush=True)
        await asyncio.sleep(1)


def start():
    global _gorev
    with db.connect() as conn:
        drone_hub.GIZLI.update(r[0] for r in conn.execute("SELECT id FROM drone_bridges WHERE scope = 'gcs'"))
    if _gorev is None:
        _gorev = asyncio.get_running_loop().create_task(_dongu())


async def stop():
    global _gorev
    g, _gorev = _gorev, None
    if g is not None:
        g.cancel()
    await asyncio.to_thread(_acilis_temizligi)


# ---------------- ekranlar: /ws/gcs/drone/<id> ----------------
_DURUM_ALAN = ('sysid', 'type', 'type_name', 'armed', 'mode', 'lat', 'lon', 'alt', 'alt_rel', 'hdg', 'vx', 'vy', 'vz', 'airspeed', 'groundspeed', 'throttle', 'climb',
               'roll', 'pitch', 'yaw', 'volt', 'curr', 'batt_pct', 'mah', 'fix', 'sats', 'hdop', 'rpm', 'wp_dist', 'mission_seq', 'mission_count',
               'home_lat', 'home_lon', 'home_alt', 'last_text', 'flight_s', 'dist_m', 'last_hb', 'updated', 'pkt', 'mis_dl', 'scr')


def _vekilsiz_host():
    try:
        from . import live_rtmp
        return (live_rtmp.HOST or '')[:120]
    except Exception:   # noqa: BLE001
        return ''


def _mp_bilgi(g, host=None):
    """Mission Planner / QGroundControl aktarımının durumu (app/drone_mprelay.py; Telemetri ekranının alt şeridi)."""
    r = drone_mprelay.get_gcs(g['id'])
    if r is None:
        return {'active': False, 'host': drone_mprelay.PUBLIC_HOST or host or None, 'port': drone_mprelay.preferred_port({'id': -g['id']})}
    i = r.info()
    return {'active': True, 'host': i['host'], 'port': i['port'], 'connected': i['connected'], 'peer': i['peer'], 'locked_ip': i['locked_ip'], 'transport': i['transport'],
            'rx_packets': i['rx_packets'], 'tx_packets': i['tx_packets'], 'closes_in_s': i['closes_in_s'], 'opened_by': i['opened_by'], 'opened_at': r.opened_at,
            'rejected': sorted(r.rejected_ips)[:5], 'rejected_count': r.dropped_ip, 'open': i['open_mode'], 'clients': i['clients']}   # kilit dışı kalan (bağlanamayan) yer istasyonu adresleri


async def mp_komut(user, g, yaz, ac, host):
    """Telemetri ekranındaki BAŞLAT / DURDUR: drona Mission Planner ya da QGroundControl'ün TCP ile bağlanacağı sunucu portunu açar / kapatır."""
    if not yaz:
        return {'t': 'mp_res', 'ok': False, 'error': 'Bağlantıyı başlatmak için Yer Kontrol › Dronlar yazma yetkisi gerekir'}
    try:
        if ac:
            if not g.get('bridge_id'):
                return {'t': 'mp_res', 'ok': False, 'error': 'Dron kaydının köprüsü yok'}
            await drone_mprelay.open_gcs(g['id'], g['name'], g['bridge_id'], user, drone_mprelay.PUBLIC_HOST or host or None)
        else:
            drone_mprelay.close_gcs(g['id'], 'kullanıcı durdurdu', user)
        return {'t': 'mp_res', 'ok': True, 'mp': _mp_bilgi(g, host)}
    except Exception as e:   # noqa: BLE001 — köprü bağlı değil / eski sürüm / boş port yok
        return {'t': 'mp_res', 'ok': False, 'error': str(e)[:240] or 'Bağlantı başlatılamadı'}


def mp_kilit(user, g, yaz, m, host):
    """Aktarımın IP kilidi: 'mp_reset' kilidi kaldırır (sıradaki yer istasyonu kilitler), 'mp_allow' {ip} kilidi reddedilmiş bir adrese devreder."""
    if not yaz:
        return {'t': 'mp_res', 'ok': False, 'error': 'Bunun için Yer Kontrol › Dronlar yazma yetkisi gerekir'}
    try:
        r = drone_mprelay.reset_ip(-g['id'], user) if m.get('t') == 'mp_reset' else drone_mprelay.switch_ip(-g['id'], str(m.get('ip') or ''), user)
    except ValueError as e:
        return {'t': 'mp_res', 'ok': False, 'error': str(e)}
    if r is None:
        return {'t': 'mp_res', 'ok': False, 'error': 'Aktarım açık değil'}
    return {'t': 'mp_res', 'ok': True, 'mp': _mp_bilgi(g, host)}


# Telemetri ekranındaki komut panelleri (static/gcs/js/ekran_komut.js). Komutlar Canlı Uçuş'un kurallarıyla (drone_hub: ön adımlar, konsol
# satırları, akış kilidi) gider; yetki Yer Kontrol › Dronlar yazma iznidir, denetim kaydı 'gcs_drone' üzerine yazılır.
KOMUTLAR = {'arm', 'disarm', 'set_mode', 'takeoff', 'land', 'rtl', 'altitude_change', 'set_home', 'reboot', 'mission_run', 'mission_pause',
            'mission_resume', 'mission_jump', 'mission_clear', 'param_list', 'param_get', 'param_set'}


async def komut(user, g, yaz, m):
    """{t:'cmd', rid, name, params} → {t:'cmd_res', rid, ok, result?, error?}"""
    rid, name = m.get('rid'), str(m.get('name') or '')
    params = dict(m.get('params')) if isinstance(m.get('params'), dict) else {}

    def son(ok, **ek):
        return {'t': 'cmd_res', 'rid': rid, 'ok': ok, **ek}
    if not yaz:
        return son(False, error='Komut için Yer Kontrol › Dronlar yazma yetkisi gerekir')
    if name not in KOMUTLAR:
        return son(False, error='Bilinmeyen komut')
    b = drone_hub.BRIDGES.get(g['bridge_id'])
    sysid, st = _arac(b)
    if st is None:
        return son(False, error='Dron bağlı değil ya da telemetri gelmiyor')
    params.pop('kontrol', None)   # kalkış kontrol listesi kaydı Canlı Uçuş görevlerine özgüdür

    def audit():
        with db.connect() as conn:
            db.audit(conn, user['id'], 'Yer Kontrol: dron komutu', 'gcs_drone', g['id'], f"{g['name']} · {name} · {json.dumps(params, ensure_ascii=False)[:200]}")
            conn.commit()
    try:
        if name in drone_hub.SEQ_CMDS:
            drone_hub._mission_cache(b, int(sysid), name, None)
            res = await drone_hub._start_sequence(user, b, False, int(sysid), name, params, None, audit)
        else:
            res = await drone_hub._single_command(b, False, int(sysid), name, params, None, None, audit)
            drone_hub._mission_cache(b, int(sysid), name, res)
        res = res or {}
        return son(bool(res.get('ok')), result=res.get('result'), error=None if res.get('ok') else str(res.get('error') or 'Komut reddedildi')[:240])
    except Exception as e:   # noqa: BLE001 — köprü koptu / zaman aşımı
        return son(False, error=str(e)[:240] or 'Komut gönderilemedi')


async def script_istegi(user, g, yaz, m):
    """Lua script yönetimi (app/drone_scripts.py; Canlı Uçuş'taki panelin Yer Kontrol karşılığı).
    {t:'scr', rid, op, …} → {t:'scr_res', rid, ok, state?, list?, error?}
    op: status [files] | enable {enabled} | upload {name, data_b64} | resume | cancel | delete {name} | restart | download {name} → name, data_b64"""
    import base64
    import binascii
    from . import drone_scripts
    op = str(m.get('op') or 'status')
    out = {'t': 'scr_res', 'rid': m.get('rid'), 'op': op, 'ok': False}
    b = drone_hub.BRIDGES.get(g['bridge_id'])
    sysid, st = _arac(b)
    if st is None:
        out['error'] = 'Dron bağlı değil ya da telemetri gelmiyor'
        return out
    sid = int(sysid)
    kim = user.get('full_name') or user.get('username') or ''

    def durum():
        return {'enabled': st.d.get('scr'), 'armed': bool(st.d.get('armed')), 'dir': drone_scripts.script_dir(b), 'ftp': drone_scripts.supported(b),
                'param': 'param' in (b.caps or []), 'reboot': 'reboot' in (b.caps or []), 'job': drone_scripts.job_info(b.id, sid),
                'max_kb': drone_scripts.MAX_BYTES // 1024, 'can_manage': bool(yaz)}

    def audit(eylem, ayrinti):
        with db.connect() as conn:
            db.audit(conn, user['id'], 'Yer Kontrol: ' + eylem, 'gcs_drone', g['id'], f"{g['name']} · {ayrinti}")
            conn.commit()
    try:
        if op not in ('status', 'download') and not yaz:
            raise drone_scripts.FtpError('Bu işlem için Yer Kontrol › Dronlar yazma yetkisi gerekir')
        if op in ('upload', 'resume', 'delete', 'restart', 'download') and not drone_scripts.supported(b):
            raise drone_scripts.FtpError('Köprü programı dosya aktarımını desteklemiyor (güncel sürümü kurun)')
        if op == 'status':
            if st.d.get('scr') is None:
                drone_hub._scr_sor(b, sid, st, zorla=True)
                await drone_hub._wait_for(lambda: st.d.get('scr') is not None, 2.0)
            if m.get('files'):
                if not drone_scripts.supported(b):
                    raise drone_scripts.FtpError('Köprü programı dosya aktarımını desteklemiyor (güncel sürümü kurun)')
                j = drone_scripts.job_info(b.id, sid)
                if j and j['state'] == 'YUKLENIYOR':
                    raise drone_scripts.FtpError('Yükleme sürerken liste alınamaz')
                out['list'] = await drone_scripts.list_files(b, sid)
        elif op == 'enable':
            ac = bool(m.get('enabled'))
            if 'param' not in (b.caps or []):
                raise drone_scripts.FtpError('Köprü programı parametre yazmayı desteklemiyor')
            r = await drone_hub._dispatch(b, False, sid, 'param_set', {'name': 'SCR_ENABLE', 'value': 1.0 if ac else 0.0})
            if not r.get('ok'):
                raise drone_scripts.FtpError(f"SCR_ENABLE yazılamadı: {r.get('error') or 'dron reddetti'}")
            await drone_hub._wait_for(lambda: st.d.get('scr') is not None and bool(st.d.get('scr')) == ac, 3.0)
            drone_hub.console_line(b, sid, 'SCRIPT', f"Scriptler {'AÇILDI' if ac else 'KAPATILDI'} (SCR_ENABLE = {1 if ac else 0}) · {kim} — yeniden başlatınca geçerli olur", 'uyari')
            await asyncio.to_thread(audit, 'dron scriptlerini ' + ('açtı' if ac else 'kapattı'), f'sysid {sid}')
        elif op == 'upload':
            ad, veri64 = str(m.get('name') or '').strip(), str(m.get('data_b64') or '')
            if len(veri64) > drone_scripts.MAX_BYTES * 2:
                raise drone_scripts.FtpError(f'Dosya çok büyük (en çok {drone_scripts.MAX_BYTES // 1024} KB)')
            try:
                veri = base64.b64decode(veri64, validate=True)
            except (binascii.Error, ValueError):
                raise drone_scripts.FtpError('Dosya içeriği okunamadı') from None
            drone_scripts.start_upload(b, sid, ad, veri, user)
            await asyncio.to_thread(audit, 'drona script yükledi', f'{ad} ({len(veri)} bayt) · sysid {sid}')
        elif op == 'resume':
            drone_scripts.resume_upload(b.id, sid)
        elif op == 'cancel':
            drone_scripts.cancel_upload(b.id, sid)
        elif op == 'delete':
            ad = str(m.get('name') or '')
            await drone_scripts.remove_file(b, sid, ad)
            drone_hub.console_line(b, sid, 'SCRIPT', f'{ad} silindi · {kim}', 'uyari')
            await asyncio.to_thread(audit, 'drondan script sildi', f'{ad} · sysid {sid}')
            out['list'] = await drone_scripts.list_files(b, sid)
        elif op == 'download':   # dışa aktarma: dosya drondan okunur, tarayıcıya verilir
            ad = str(m.get('name') or '')
            j = drone_scripts.job_info(b.id, sid)
            if j and j['state'] == 'YUKLENIYOR':
                raise drone_scripts.FtpError('Yükleme sürerken dosya okunamaz')
            veri = await drone_scripts.read_file(b, sid, ad)
            out['name'], out['data_b64'] = ad, base64.b64encode(veri).decode()
            await asyncio.to_thread(audit, 'drondan script indirdi', f'{ad} ({len(veri)} bayt) · sysid {sid}')
        elif op == 'restart':
            await drone_scripts.restart_scripts(b, sid)
            drone_hub.console_line(b, sid, 'SCRIPT', f'Scriptler yeniden başlatıldı · {kim}', 'uyari')
        else:
            raise drone_scripts.FtpError('Bilinmeyen işlem')
        out['ok'] = True
    except drone_scripts.FtpTimeout as e:
        out['error'] = f'{e}. Bağlantı zayıf olabilir; yeniden deneyin.'
    except drone_scripts.FtpError as e:
        out['error'] = str(e)
    except Exception as e:   # noqa: BLE001 — köprü koptu
        out['error'] = str(e)[:240] or 'İşlem yapılamadı'
    out['state'] = durum()
    return out


def bilgi_istegi(g, m):
    """Salt okunur istekler: {t:'ask', rid, what: 'modes' | 'params' | 'console' | 'arm_check'} → {t:'ask_res', rid, what, …}"""
    what = m.get('what')
    b = drone_hub.BRIDGES.get(g['bridge_id'])
    sysid, st = _arac(b)
    r = {'t': 'ask_res', 'rid': m.get('rid'), 'what': what, 'ok': st is not None}
    if st is None:
        r['error'] = 'Dron bağlı değil ya da telemetri gelmiyor'
    elif what == 'modes':
        try:
            from pymavlink import mavutil
            r['items'] = sorted((mavutil.mode_mapping_byname(st.d.get('type') if st.d.get('type') is not None else 2) or {}).keys())
        except Exception:   # noqa: BLE001
            r['items'] = []
    elif what == 'params':   # sunucudaki PARAM_VALUE önbelleği: ad → [değer, sıra, toplam, tür]
        r['items'] = dict(st.params)
        r['count'] = max((v[2] for v in st.params.values()), default=0)
    elif what == 'console':
        r['lines'] = list(st.console[-80:])
    elif what == 'arm_check':
        try:
            r['report'] = drone_hub.arm_check_report(st)
        except Exception as e:   # noqa: BLE001
            r['ok'], r['error'] = False, str(e)[:200]
    else:
        r['ok'], r['error'] = False, 'Bilinmeyen istek'
    return r


def _durum_paketi(g, o_at):
    b = drone_hub.BRIDGES.get(g['bridge_id'])
    sysid, st = _arac(b)
    now = time.time()
    u = UCUS.get(g['id'])
    return {'t': 's', 'now': round(now, 2), 'online': b is not None, 'connected_at': o_at if b is not None else None,
            'telemetry': bool(st and now - (st.d.get('last_hb') or 0) < 5), 'sysid': sysid,
            'd': {k: st.d.get(k) for k in _DURUM_ALAN} if st else None,
            'flight': {k: u.get(k) for k in ('armed_at', 'takeoff_at', 'land_at', 'max_alt')} if u else None,
            'mission_at': (st.mission or {}).get('at') if st else None}


@ws_router.websocket('/ws/gcs/drone/{gid}')
async def ws_drone(ws: WebSocket, gid: int):
    from . import gcs_guest
    user = await asyncio.to_thread(drone_hub._ws_user, ws.cookies.get(auth.COOKIE))
    await ws.accept()
    misafir, m_token = None, ws.cookies.get(gcs_guest.COOKIE)
    if not user or 'gcs.drones' not in user['modules']:
        # Misafir erişimi (app/gcs_guest.py): yalnız izinli dronlar, yalnız izleme
        misafir = await asyncio.to_thread(gcs_guest.misafir_ws, m_token)
        if not misafir or gid not in misafir['drone_ids']:
            await ws.close(code=4403)
            return
        user = {'id': None, 'username': misafir['email'], 'full_name': misafir['name'], 'modules': [], 'write_modules': [], 'roles': []}

    def oku():
        with db.connect() as conn:
            r = db.row(conn.execute('SELECT id, name, color, vehicle, software, link, bridge_id FROM gcs_drones WHERE id = ?', (gid,)))
            if r:
                o = conn.execute('SELECT started_at FROM drone_bridge_sessions WHERE bridge_id = ? AND ended_at IS NULL ORDER BY id DESC LIMIT 1', (r['bridge_id'] or 0,)).fetchone()
                r['open_at'] = _epoch(o[0]) if o else None
            return r
    g = await asyncio.to_thread(oku)
    if not g:
        await ws.close(code=4404)
        return
    yaz = _yazabilir(user, 'gcs.drones') and not misafir
    # Gösterilecek sunucu adresi: LIVE_MP_PUBLIC_HOST → (yoksa) RTMP için tanımlı vekilsiz adres LIVE_RTMP_HOST → (yoksa) istek Host'u.
    # Alan adı Cloudflare vekilinin arkasındaysa TCP portu oradan geçmez; bu yüzden vekilsiz adres önceliklidir.
    host = _vekilsiz_host() or re.sub(r':\d+$', '', (ws.headers.get('host') or '').strip())[:120]
    link = drone_hub.parse_link(g['link'])
    await ws.send_text(json.dumps({'t': 'hello', 'drone': {'id': g['id'], 'name': g['name'], 'color': g['color'], 'vehicle': g['vehicle'],
                                                             'vehicle_text': VEHICLES.get(g['vehicle']), 'link_text': '' if misafir else link_ozet(link)},
                                   'trail': IZ.get(gid, []), 'can_command': yaz, 'guest': bool(misafir)}, ensure_ascii=False))

    async def gonderici():
        son_gorev, son_kayit, cevrimici = -1, 0.0, None
        while True:
            now = time.time()
            if now - son_kayit > 5:   # ad / renk değişikliği, oturum başlangıcı
                son_kayit = now
                y = await asyncio.to_thread(oku)
                if not y:
                    await ws.close(code=4404)
                    return
                if (y['name'], y['color'], y['vehicle']) != (g['name'], g['color'], g['vehicle']):
                    await ws.send_text(json.dumps({'t': 'drone', 'drone': {'id': y['id'], 'name': y['name'], 'color': y['color'], 'vehicle': y['vehicle'],
                                                                             'vehicle_text': VEHICLES.get(y['vehicle'])}}, ensure_ascii=False))
                g.update(y)
                if misafir:        # hesap kapatıldı / süresi doldu / bu dronun izni kaldırıldı: ekran kapanır
                    ym = await asyncio.to_thread(gcs_guest.misafir_ws, m_token)
                    if not ym or gid not in ym['drone_ids']:
                        await ws.close(code=4403)
                        return
                    await asyncio.to_thread(gcs_guest.gorulme_isaretle, m_token, misafir['id'])
            p = _durum_paketi(g, g.get('open_at'))
            p['mp'] = {'active': False} if misafir else _mp_bilgi(g, host)
            if p['online'] != cevrimici:
                cevrimici, son_kayit = p['online'], 0.0   # bağlandı / koptu: oturum başlangıcı hemen yenilensin
            await ws.send_text(json.dumps(p, ensure_ascii=False))
            if p['mission_at'] != son_gorev:
                son_gorev = p['mission_at']
                _, st = _arac(drone_hub.BRIDGES.get(g['bridge_id']))
                m = st.mission if st else None
                await ws.send_text(json.dumps({'t': 'mission', 'items': m['items'] if m else None, 'at': m['at'] if m else None}))
            await asyncio.sleep(1 / STATE_HZ if p['online'] else 1.0)

    gorev = asyncio.ensure_future(gonderici())
    isler = set()
    try:
        while True:
            try:
                m = json.loads(await ws.receive_text())
            except ValueError:
                continue
            if misafir:     # misafir yalnız izler: drona giden ya da drondan ayrıntı okuyan hiçbir istek işlenmez
                t = m.get('t')
                yanit = {'mission_read': 'mission_res', 'cmd': 'cmd_res', 'scr': 'scr_res', 'ask': 'ask_res', 'mp_start': 'mp_res', 'mp_stop': 'mp_res', 'mp_reset': 'mp_res', 'mp_allow': 'mp_res'}.get(t)
                if yanit:
                    await ws.send_text(json.dumps({'t': yanit, 'rid': m.get('rid'), 'ok': False, 'error': 'Misafir hesabı yalnız izleyebilir'}, ensure_ascii=False))
                continue
            if m.get('t') == 'mission_read':
                await ws.send_text(json.dumps(await gorev_oku(user, g, yaz), ensure_ascii=False))
            elif m.get('t') == 'cmd':   # akış komutları (kalkış / görev) uzun sürebilir: kanal okuması beklemesin
                async def calis(mm=m):
                    try:
                        await ws.send_text(json.dumps(await komut(user, g, yaz, mm), ensure_ascii=False, default=str))
                    except Exception:   # noqa: BLE001 — ekran kapandı
                        pass
                isler.add(t := asyncio.ensure_future(calis()))
                t.add_done_callback(isler.discard)
            elif m.get('t') == 'scr':   # dosya listesi / silme MAVLink FTP ile yavaş olabilir
                async def scr(mm=m):
                    try:
                        await ws.send_text(json.dumps(await script_istegi(user, g, yaz, mm), ensure_ascii=False, default=str))
                    except Exception:   # noqa: BLE001 — ekran kapandı
                        pass
                isler.add(t := asyncio.ensure_future(scr()))
                t.add_done_callback(isler.discard)
            elif m.get('t') == 'ask':
                await ws.send_text(json.dumps(bilgi_istegi(g, m), ensure_ascii=False, default=str))
            elif m.get('t') in ('mp_reset', 'mp_allow'):
                await ws.send_text(json.dumps(mp_kilit(user, g, yaz, m, host), ensure_ascii=False))
            elif m.get('t') in ('mp_start', 'mp_stop'):
                await ws.send_text(json.dumps(await mp_komut(user, g, yaz, m['t'] == 'mp_start', host), ensure_ascii=False))
    except (WebSocketDisconnect, RuntimeError):
        pass
    finally:
        gorev.cancel()


_okunuyor = set()


async def gorev_oku(user, g, yaz):
    """Drondaki yüklü görevi köprü üzerinden okur (mission_download); sonuç DroneState.mission'a yazılır ve ekranlara 'mission' paketiyle gider."""
    if not yaz:
        return {'t': 'mission_res', 'ok': False, 'error': 'Görevi okumak için Yer Kontrol › Dronlar yazma yetkisi gerekir'}
    b = drone_hub.BRIDGES.get(g['bridge_id'])
    sysid, st = _arac(b)
    if st is None:
        return {'t': 'mission_res', 'ok': False, 'error': 'Dron bağlı değil ya da telemetri gelmiyor'}
    if g['id'] in _okunuyor:
        return {'t': 'mission_res', 'ok': False, 'error': 'Görev zaten okunuyor'}
    _okunuyor.add(g['id'])
    try:
        def audit():
            with db.connect() as conn:
                db.audit(conn, user['id'], 'Yer Kontrol: drondan görev okudu', 'gcs_drone', g['id'], g['name'])
                conn.commit()
        res = await drone_hub._single_command(b, False, int(sysid), 'mission_download', {}, None, None, audit)
        drone_hub._mission_cache(b, int(sysid), 'mission_download', res)
        if not (res or {}).get('ok'):
            return {'t': 'mission_res', 'ok': False, 'error': (res or {}).get('error') or 'Görev okunamadı'}
        return {'t': 'mission_res', 'ok': True, 'count': len(((res.get('result') or {}).get('items')) or [])}
    except Exception as e:   # noqa: BLE001
        return {'t': 'mission_res', 'ok': False, 'error': str(e)[:200] or 'Görev okunamadı'}
    finally:
        _okunuyor.discard(g['id'])
