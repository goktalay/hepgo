"""Robot makine API'si (docs/robot-api.md): fabrikada gezen robotun 3B yazıcı durumunu okuduğu SALT OKUNUR uçlar.

Kimlik kullanıcı oturumu DEĞİL, makine anahtarıdır: `Authorization: Bearer <anahtar>` (app/robotkeys.py). Oturum
çerezi bu uçlarda geçmez; robot anahtarı da başka hiçbir uçta geçmez. Yanıtlarda ağ bilgisi (IP, MAC, donanım
kimliği) YOKTUR — robotun bunlara ihtiyacı yok, anahtar sızarsa da ağ haritası vermesin.

Yazma uçları (tabla değişimi onayı, sıradaki işi başlatma — kapsam robot:write) bilerek YOK; tasarımı belgededir.
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security.utils import get_authorization_scheme_param
from pydantic import BaseModel

from .. import auth, bedpark, db, printer_layout, production, robotkeys
from ..printer_driver import DONE, ERROR, IDLE, OFFLINE, PAUSED, PRINTING

router = APIRouter(prefix='/api/robot/v1')
admin_router = APIRouter(prefix='/api/system/robot-access')

STATES = (IDLE, PRINTING, PAUSED, DONE, ERROR, OFFLINE)
MODE_PRODUCTION, MODE_MAINT, MODE_RND = 'URETIM', 'BAKIM', 'ARGE'
MODES = (MODE_PRODUCTION, MODE_MAINT, MODE_RND)
POLL_SECONDS = 15   # robota önerilen en sık yoklama aralığı (yazıcılar sunucuda 10 sn'de bir yoklanır)


def require_scope(scope):
    """Bearer makine anahtarı doğrulaması. Başlık yok / anahtar yanlış → 401; anahtar geçerli ama kapsam yetersiz → 403."""
    def dep(request: Request, response: Response, conn=db.DB):
        scheme, token = get_authorization_scheme_param(request.headers.get('authorization'))
        scopes = robotkeys.verify(conn, token.strip()) if scheme.lower() == 'bearer' else None
        if scopes is None:
            raise HTTPException(401, 'Geçerli bir makine anahtarı gerekli (Authorization: Bearer <anahtar>)',
                                headers={'WWW-Authenticate': 'Bearer'})
        if scope not in scopes:
            raise HTTPException(403, f'Bu anahtarın kapsamı yetersiz: {scope} gerekli')
        robotkeys.touch(conn)
        response.headers['Cache-Control'] = 'no-store'
        return scopes
    return dep


robot_read = require_scope(robotkeys.SCOPE_READ)


def _iso(s):
    """Veritabanındaki saat dilimsiz yerel zaman → açık ofsetli ISO-8601 (robot kendi saatine çevirebilsin)."""
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).astimezone().isoformat(timespec='seconds')
    except ValueError:
        return None


def _mode(r):
    return MODE_MAINT if r['maint_since'] else MODE_RND if r['arge_since'] else MODE_PRODUCTION


def _state(r):
    return r['live_state'] if r['live_state'] in STATES else OFFLINE   # hiç yoklanmamış yazıcı çevrimdışıdır


def _rows(conn):
    rows = db.rows(conn.execute(
        '''SELECT p.id, p.name, p.model, p.live_state, p.live_progress, p.live_file, p.live_since, p.live_print_s,
                  p.last_seen, p.maint_since, p.arge_since, p.rack_side, p.rack_level, p.rack_slot, p.current_part_id,
                  op.order_id, op.part_id, op.state AS part_state, op.printer_started_at, op.printer_done_at,
                  o.code AS order_code
           FROM printers p
           LEFT JOIN order_parts op ON op.id = p.current_part_id
           LEFT JOIN orders o ON o.id = op.order_id'''))
    rows.sort(key=lambda r: printer_layout.name_key(r['name']))
    return rows


def _part_names(conn):
    """Parça kodu → parça adı. Parçalar Ürün Yönetimi'nde 'part-<kod>' şemalı üründür; basılı özel ürün kendi koduyla."""
    names = {}
    for code, name, schema in conn.execute('SELECT code, name, schema FROM products ORDER BY active DESC, id'):
        names.setdefault(schema[len('part-'):] if (schema or '').startswith('part-') else code, name)
    return names


def _printer(r, names):
    state = _state(r)
    job = None
    if r['current_part_id'] and r['part_id']:
        job = {'order_id': r['order_id'], 'order_code': r['order_code'], 'part_code': r['part_id'],
               'part_name': names.get(r['part_id']) or r['part_id'], 'part_state': r['part_state'],
               'started_at': _iso(r['printer_started_at']), 'printer_done_at': _iso(r['printer_done_at'])}
    return {
        'id': r['id'], 'name': r['name'], 'model': r['model'] or None,
        'state': state,
        # Çevrimdışına düşüş anı kaydedilmez: o durumda state_since boştur, son temas last_seen'dedir.
        'state_since': None if state == OFFLINE else _iso(r['live_since']),
        'last_seen': _iso(r['last_seen']),
        'progress': round(float(r['live_progress'] or 0), 1),
        'file_name': r['live_file'] or None,
        'print_seconds': r['live_print_s'],
        'mode': _mode(r),
        'rack': {'side': r['rack_side'], 'level': r['rack_level'], 'row': r['rack_slot']} if r['rack_side'] else None,
        'job': job,
    }


def _now():
    return datetime.now().astimezone().isoformat(timespec='seconds')


@router.get('/printers')
def printers(_=Depends(robot_read), conn=db.DB):
    """Tüm yazıcılar (ada göre sıralı): canlı durum, kip, raf yeri ve varsa sistemdeki işi."""
    names = _part_names(conn)
    return {'generated_at': _now(), 'poll_seconds': POLL_SECONDS,
            'printers': [_printer(r, names) for r in _rows(conn)]}


@router.get('/summary')
def summary(_=Depends(robot_read), conn=db.DB):
    """Özet sayılar: duruma ve kipe göre yazıcı adedi, toplanmayı bekleyen tabla, bekleyen / üretimdeki parça."""
    rows = _rows(conn)
    by_state = {s: 0 for s in STATES}
    by_mode = {m: 0 for m in MODES}
    pickup = 0
    for r in rows:
        state = _state(r)
        by_state[state] += 1
        by_mode[_mode(r)] += 1
        # Baskısı bitmiş, parçası henüz depoya teslim edilmemiş (sistemde hâlâ bu yazıcıda görünen) iş
        pickup += bool(state == DONE and r['current_part_id'])
    parts = dict(conn.execute('SELECT state, COUNT(*) FROM order_parts GROUP BY state').fetchall())
    return {'generated_at': _now(), 'poll_seconds': POLL_SECONDS,
            'printers': {'total': len(rows), 'by_state': by_state, 'by_mode': by_mode, 'done_waiting_pickup': pickup},
            'parts': {'waiting': parts.get(production.WAITING, 0), 'in_production': parts.get(production.PRINTING, 0)}}


# --- Anahtar yönetimi (Program Ayarları › Entegrasyonlar › Yazıcılar › Robot erişimi). YALNIZCA MASTER ---
def _master(user=Depends(auth.current_user)):
    if not user.get('master'):
        raise HTTPException(403, 'Bu ayar yalnızca sistem sahibine (MASTER) açıktır')
    return user


def _status(conn):
    return {**robotkeys.status(conn), 'base_path': router.prefix, 'poll_seconds': POLL_SECONDS}


@admin_router.get('')
def access_status(user=Depends(_master), conn=db.DB):
    """Robot anahtarı tanımlı mı, ne zaman üretildi / en son ne zaman kullanıldı. Anahtarın kendisi dönmez."""
    return _status(conn)


@admin_router.post('/genkey')
def access_genkey(user=Depends(_master), conn=db.DB):
    """Yeni robot anahtarı üretir ve DÜZ metni bir kez döndürür (sunucuda yalnız özeti saklanır). Eskisi geçersiz olur."""
    key = robotkeys.gen_key(conn)
    db.audit(conn, user['id'], 'Robot erişim anahtarı üretti', 'settings', None, ', '.join(robotkeys.SCOPES))
    return {**_status(conn), 'key': key}


@admin_router.delete('')
def access_revoke(user=Depends(_master), conn=db.DB):
    """Robot anahtarını iptal eder; robot yeni anahtar girilene dek erişemez."""
    if robotkeys.revoke(conn):
        db.audit(conn, user['id'], 'Robot erişim anahtarını iptal etti', 'settings', None, None)
    return _status(conn)


# --- Baskı sonu tabla konumu (app/bedpark.py). YALNIZCA MASTER; varsayılan kapalı ---
class BedParkIn(BaseModel):
    enabled: bool
    park_z: float
    bottom_z: float
    printer_names: list[str] = []   # boş = tüm yazıcılar


def _bed_park(conn, cfg=None):
    cfg = cfg or bedpark.load(conn)
    names = {r[0]: r[1] for r in conn.execute('SELECT id, name FROM printers')}
    return {'enabled': cfg['enabled'], 'park_z': cfg['park_z'], 'bottom_z': cfg['bottom_z'],
            'printer_names': sorted((names[i] for i in cfg['printer_ids'] if i in names), key=printer_layout.name_key),
            'clearance': bedpark.CLEARANCE, 'z_limit': bedpark.Z_LIMIT, 'model': bedpark.MODEL,
            'max_robot_height': round(cfg['park_z'] - bedpark.CLEARANCE, 1)}


@admin_router.get('/bed-park')
def bed_park_status(user=Depends(_master), conn=db.DB):
    """Baskı bitince tablanın bırakılacağı yer ayarı (gönderilen G-code'un sonuna eklenen tabla hareketi)."""
    return _bed_park(conn)


@admin_router.put('/bed-park')
def bed_park_save(body: BedParkIn, user=Depends(_master), conn=db.DB):
    """Ayarı kaydeder. Yalnız bundan SONRA gönderilen işleri etkiler; süren baskılara dokunmaz."""
    ids = {r[1]: r[0] for r in conn.execute('SELECT id, name FROM printers')}
    wanted = [n.strip() for n in body.printer_names if n.strip()]
    unknown = [n for n in wanted if n not in ids]
    if unknown:
        raise HTTPException(400, 'Bu adda yazıcı yok: ' + ', '.join(unknown))
    try:
        cfg = bedpark.save(conn, body.enabled, body.park_z, body.bottom_z, [ids[n] for n in wanted])
    except ValueError as err:
        raise HTTPException(400, str(err)) from None
    db.audit(conn, user['id'], 'Baskı sonu tabla konumu ayarını değiştirdi', 'settings', None,
             f"{'açık' if cfg['enabled'] else 'kapalı'} · hedef Z{cfg['park_z']:g} · en alt Z{cfg['bottom_z']:g} · "
             f"yazıcılar: {', '.join(wanted) if wanted else 'tümü'}")
    return _bed_park(conn, cfg)
