"""Dron Yönetimi (Saha Yönetimi alt modülleri — Faz 1): dron envanteri, köprüler (köprü kodu / eşleştirme kodu / anahtar),
canlı uçuş oturumları, rota merkezleri + rotalar + ara noktalar. Canlı telemetri WebSocket'leri app/drone_hub.py'de.

Faz 1 kararları: dron kaydında BAĞLANTI BİLGİSİ yok (köprü/sysid/seri-tcp-udp saha görevindeki uçuşta seçilir — routers/field.py);
protocol mavlink | sanal (sunucu içi simülatör) | dji; köprü eklenince <domain>/<key> biçiminde KÖPRÜ KODU bir kez döner.

Rol Yönetimi düğümleri: field.drones (Dron Envanteri), field.live (Canlı Uçuş), field.routes (Rotalar), field.bridges
(Dron Köprüleri). Ayar yoksa 'field' modülünün izni miras alınır (rbac.node_chain).
"""
import json
import re
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, PlainTextResponse, Response
from pydantic import BaseModel

from .. import agentkeys, auth, cameras, db, drone_hub, drone_params, drone_sitl, drone_video

router = APIRouter(prefix='/api/drone')
drones_user = auth.require_module('drone.drones')
live_user = auth.require_module('field.live')
routes_user = auth.require_module('drone.routes')
bridges_user = auth.require_module('drone.bridges')
cameras_user = auth.require_module('drone.cameras')   # Dron Kameraları (görüntü köprüsü; app/drone_video.py)

DRONE_STATUS = {'AKTIF': 'Aktif', 'BAKIMDA': 'Bakımda', 'ARIZALI': 'Arızalı', 'PASIF': 'Pasif'}
PROTOCOLS = {'mavlink': 'MAVLink', 'sanal': 'Sanal Dron', 'dji': 'DJI'}
# Araç tipi (drone_drones.sim_type; anahtarlar drone_sitl.TIP_ESLEME ile aynı): sanal dron bu tipte SITL ile başlar; Canlı Uçuş'ta sabit kanat
# CAYMAZ gövdesiyle çizilir, fırlatma yöntemi (rampa / araç üstü / taşıyıcı dron) sabit kanatta anlamlıdır. Sıra = formdaki sıra.
SIM_TYPES = {'multirotor': 'Çok Rotorlu (Multi)', 'sabit_kanat': 'Sabit Kanat', 'vtol': 'VTOL', 'hexarotor': 'Hexa', 'helikopter': 'Helikopter'}
SESSION_STATUS = {'ACIK': 'Açık', 'KAPANDI': 'Kapandı', 'KOPTU': 'Koptu', 'KESILDI': 'Kesildi (sunucu yeniden başladı)'}
PLATFORMS = ('android', 'windows', 'linux', 'macos', 'other')
CAMERA_KINDS = {'rtsp': 'RTSP', 'rtp': 'RTP'}   # Dron Kameraları bağlantı türü (şimdilik yalnız bu ikisi)
CAMERA_STATUS = {'canli': 'Canlı', 'hazir': 'Hazır (izleyen yok)', 'goruntu_yok': 'Görüntü yok', 'kopru_cevrimdisi': 'Köprü çevrim dışı',
                 'kopru_yok': 'Köprü seçilmedi', 'pasif': 'Pasif'}
_RTSP_URL = re.compile(r'^rtsps?://(\[[0-9A-Fa-f:.]+\]|[A-Za-z0-9._-]+)(:(\d{1,5}))?(/[^\s]*)?$')
CONN_TYPES = ('tcp', 'udp', 'serial')   # uçuşun link.type seçenekleri (field_flights.link; routers/field.py doğrular)
ROUTE_KINDS = {'line': 'Hat', 'loop': 'Döngü', 'survey': 'Tarama'}
WP_ACTIONS = {'waypoint': 'Ara nokta', 'loiter': 'Bekle (loiter)', 'takeoff': 'Kalkış', 'land': 'İniş', 'rtl': 'Eve dön (RTL)'}


class DroneIn(BaseModel):
    """Dron envanteri kaydı — conn_* / bridge_id / sysid YOK (bağlantı uçuş düzeyinde)."""
    name: str
    serial: Optional[str] = None
    model: Optional[str] = None
    protocol: str = 'mavlink'       # mavlink | sanal | dji
    sim_type: Optional[str] = None  # araç tipi (SIM_TYPES); sanal dronda zorunlu — SITL bu tipte başlar
    order_id: Optional[int] = None
    pilot_id: Optional[int] = None
    status: str = 'AKTIF'
    note: Optional[str] = None
    active: bool = True


class BridgeIn(BaseModel):
    name: str
    platform: Optional[str] = None
    owner_id: Optional[int] = None
    note: Optional[str] = None
    active: bool = True


class StreamIn(BaseModel):
    name: str
    drone_id: Optional[int] = None
    note: Optional[str] = None
    active: bool = True


class CameraIn(BaseModel):
    """Dron kamerası. password: None = değiştirme, metin = yeni parola; password_clear = parolayı sil. Parola yanıtlarda ASLA dönmez."""
    name: str
    drone_id: Optional[int] = None
    bridge_id: Optional[int] = None
    kind: str = 'rtsp'                 # rtsp | rtp
    url: Optional[str] = None          # RTSP: rtsp://host:port/yol
    username: Optional[str] = None
    password: Optional[str] = None
    password_clear: bool = False
    transport: str = 'tcp'             # RTSP: tcp | udp
    rtp_port: Optional[int] = None     # RTP: köprüde dinlenen UDP portu
    codec: str = 'h264'                # RTP: h264 | h265
    payload_type: Optional[int] = None
    sdp: Optional[str] = None
    fps: int = 0                       # 0 = kaynak FPS'i
    width: Optional[int] = None
    height: Optional[int] = None
    bitrate_kbps: Optional[int] = None
    note: Optional[str] = None
    active: bool = True


class CameraActiveIn(BaseModel):
    active: bool


class CenterIn(BaseModel):
    name: str
    lat: float
    lon: float
    alt: Optional[float] = None
    location_id: Optional[int] = None
    note: Optional[str] = None
    active: bool = True


class WaypointIn(BaseModel):
    lat: float
    lon: float
    alt: Optional[float] = None
    action: str = 'waypoint'
    hold_s: Optional[float] = None
    note: Optional[str] = None


class RouteIn(BaseModel):
    name: str
    center_id: Optional[int] = None
    kind: str = 'line'
    cruise_alt: Optional[float] = None
    cruise_speed: Optional[float] = None
    note: Optional[str] = None
    active: bool = True
    waypoints: list[WaypointIn] = []


class CmdIn(BaseModel):
    bridge_id: int
    sysid: int = 1
    name: str
    params: dict = {}


class ParamImportIn(BaseModel):
    text: str                       # Mission Planner .param içeriği (AD,DEĞER satırları)


class SimPowerIn(BaseModel):
    """§23 dron kaydı güç/yakıt seçenekleri (drone_sitl_options): None = kaydı sil (tip varsayılanına dön)."""
    max_speed_ms: Optional[float] = None
    fuel_l: Optional[float] = None
    fuel_km_per_l_last: Optional[float] = None
    elec_cells: Optional[int] = None
    elec_mah: Optional[float] = None
    elec_w_last: Optional[float] = None


def _clean(s, n=200):
    s = (s or '').strip()
    return s[:n] or None


def _latlon(lat, lon):
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise HTTPException(400, 'Enlem -90…90, boylam -180…180 olmalı')


def _req_host(request):
    """İsteğin Host başlığı (ters vekil arkasında x-forwarded-host) — şemasız, port'suz, yol'suz."""
    host = (request.headers.get('x-forwarded-host') or request.headers.get('host') or '').split(',')[0].strip()
    host = re.sub(r'^[a-zA-Z][a-zA-Z0-9+.-]*://', '', host).split('/', 1)[0]
    if host.startswith('['):   # IPv6 [::1]:8000
        return host.split(']', 1)[0] + ']'
    return host.rsplit(':', 1)[0] if host.count(':') == 1 else host


def bridge_code(conn, request_host, key):
    """KÖPRÜ KODU `<domain>/<key>`: domain = Entegrasyonlar'daki ortak domain (agentkeys.domain) varsa o, yoksa isteğin Host'u.
    Köprüyü kuran kişi bu kodu köprü yazılımına girer; yazılım domain'den wss://<domain>/ws/drone/bridge adresini türetir ve
    key ile `auth` olur → köprü bu şirkete (tenant) ve köprü kaydının sahibine (owner) bağlanır. Kod bir kez gösterilir."""
    domain = agentkeys._strip_scheme(agentkeys.domain(conn)) or request_host or ''
    return f'{domain}/{key}'


# ---------------- Meta ----------------
@router.get('/meta')
def meta(user=Depends(auth.current_user)):
    return {'drone_status': DRONE_STATUS, 'protocols': PROTOCOLS, 'sim_types': SIM_TYPES, 'session_status': SESSION_STATUS, 'platforms': PLATFORMS,
            'conn_types': CONN_TYPES, 'route_kinds': ROUTE_KINDS, 'wp_actions': WP_ACTIONS, 'commands': sorted(drone_hub.CMD_NAMES),
            'can': {'drones': 'drone.drones' in user['modules'], 'live': 'field.live' in user['modules'],
                    'routes': 'drone.routes' in user['modules'], 'bridges': 'drone.bridges' in user['modules'],
                    'sim': 'drone.sim' in user['modules'], 'cameras': 'drone.cameras' in user['modules'],
                    'packages': 'drone.packages' in user['modules'],
                    'camera_view': drone_video.can_view(user),
                    'command': drone_hub.can_command(user) if 'write_modules' in user else False},
            'write': {'drones': 'drone.drones' in user.get('write_modules', []), 'cameras': drone_video.can_edit(user)},
            'camera_kinds': CAMERA_KINDS, 'camera_fps': list(drone_video.FPS_CHOICES), 'camera_status': CAMERA_STATUS}


# ---------------- Dron envanteri ----------------
def _drones(conn, where='1=1', args=()):
    """Envanter satırları: bağlantı/köprü/canlı alanları YOK (Faz 1); protocol_text eklenir."""
    rows = db.rows(conn.execute(
        f'''SELECT d.*, pl.full_name AS pilot_name, o.code AS order_code, o.queue_no,
                   (SELECT COUNT(*) FROM field_flights f JOIN field_tasks t ON t.id = f.task_id
                    WHERE f.drone_id = d.id AND t.status != 'IPTAL') AS task_count,
                   (SELECT t.code FROM field_flights f JOIN field_tasks t ON t.id = f.task_id
                    WHERE f.drone_id = d.id AND t.status IN ('BASLANGIC', 'GOREVDE') ORDER BY t.id DESC LIMIT 1) AS open_task_code,
                   (SELECT MAX(l.uploaded_at) FROM flight_logs l JOIN field_flights f ON f.id = l.flight_id WHERE f.drone_id = d.id) AS last_log_at
            FROM drone_drones d
            LEFT JOIN users pl ON pl.id = d.pilot_id
            LEFT JOIN orders o ON o.id = d.order_id
            WHERE {where} ORDER BY d.active DESC, d.code''', args))
    for r in rows:
        r['status_text'] = DRONE_STATUS.get(r['status'], r['status'])
        r['protocol_text'] = PROTOCOLS.get(r['protocol'], r['protocol'])
        r['sim_type_text'] = SIM_TYPES.get(r.get('sim_type'))
    return rows


def _check_drone_refs(conn, body):
    if body.status not in DRONE_STATUS:
        raise HTTPException(400, 'Geçersiz durum')
    if body.protocol not in PROTOCOLS:
        raise HTTPException(400, 'Dron türü MAVLink, Sanal Dron ya da DJI olmalı')
    if body.sim_type is not None and body.sim_type not in SIM_TYPES:
        raise HTTPException(400, 'Geçersiz araç tipi')
    if body.protocol == 'sanal' and not body.sim_type:   # eski istemci / tip gönderilmedi: model metninden sezilir (önceki davranış), kayda yazılır
        sezgi = drone_sitl.model_tipi(body.model)
        body.sim_type = sezgi if sezgi in SIM_TYPES else None
    if body.pilot_id and not conn.execute('SELECT 1 FROM users u JOIN user_roles r ON r.user_id = u.id WHERE u.id = ? AND r.role = ?',
                                          (body.pilot_id, auth.PILOT)).fetchone():
        raise HTTPException(400, 'Seçilen kişi pilot değil')
    if body.order_id and not conn.execute('SELECT 1 FROM orders WHERE id = ?', (body.order_id,)).fetchone():
        raise HTTPException(400, 'Sipariş bulunamadı')


@router.get('/drones')
def list_drones(user=Depends(drones_user), conn=db.DB):
    return _drones(conn)


@router.get('/drones/{did}')
def get_drone(did: int, user=Depends(drones_user), conn=db.DB):
    rows = _drones(conn, 'd.id = ?', (did,))
    if not rows:
        raise HTTPException(404, 'Dron bulunamadı')
    d = rows[0]
    d['flights'] = db.rows(conn.execute(
        '''SELECT f.id, f.task_id, f.bridge_id, f.sysid, t.code AS task_code, t.status AS task_status, t.started_at, t.finished_at, loc.name AS location_name,
                  l.id AS log_id, l.status AS log_status, l.source AS log_source, json_extract(l.analysis, '$.summary.flight_s') AS flight_s
           FROM field_flights f JOIN field_tasks t ON t.id = f.task_id
           LEFT JOIN field_locations loc ON loc.id = t.location_id
           LEFT JOIN flight_logs l ON l.id = (SELECT MAX(id) FROM flight_logs WHERE flight_id = f.id)
           WHERE f.drone_id = ? ORDER BY t.id DESC''', (did,)))
    d['cameras'] = _cameras(conn, 'c.drone_id = ? AND c.active = 1', (did,)) if drone_video.can_view(user) else []
    d['sessions'] = db.rows(conn.execute(
        '''SELECT s.*, b.name AS bridge_name, u.full_name AS started_by_name FROM drone_bridge_sessions s
           JOIN drone_bridges b ON b.id = s.bridge_id LEFT JOIN users u ON u.id = s.started_by
           WHERE s.drone_id = ? ORDER BY s.id DESC LIMIT 50''', (did,)))
    return d


@router.post('/drones')
def add_drone(body: DroneIn, user=Depends(drones_user), conn=db.DB):
    name = _clean(body.name, 120)
    if not name:
        raise HTTPException(400, 'Dron adı gerekli')
    _check_drone_refs(conn, body)
    serial = _clean(body.serial, 80)
    if serial and conn.execute('SELECT 1 FROM drone_drones WHERE serial = ? COLLATE NOCASE', (serial,)).fetchone():
        raise HTTPException(400, 'Bu seri numarası kayıtlı')
    code = db.next_code(conn, 'drone_drones', 'code', 'D')
    cur = conn.execute(
        '''INSERT INTO drone_drones (code, name, serial, model, sim_type, protocol, order_id, pilot_id, status, note, active, created_by, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (code, name, serial, _clean(body.model, 80), body.sim_type, body.protocol, body.order_id, body.pilot_id, body.status,
         _clean(body.note, 1000), int(body.active), user['id'], db.now()))
    db.audit(conn, user['id'], 'Dron ekledi', 'drone', cur.lastrowid, f'{code} {name} · {PROTOCOLS[body.protocol]}')
    return {'id': cur.lastrowid, 'code': code}


@router.put('/drones/{did}')
def update_drone(did: int, body: DroneIn, user=Depends(drones_user), conn=db.DB):
    old = db.row(conn.execute('SELECT * FROM drone_drones WHERE id = ?', (did,)))
    if not old:
        raise HTTPException(404, 'Dron bulunamadı')
    name = _clean(body.name, 120)
    if not name:
        raise HTTPException(400, 'Dron adı gerekli')
    _check_drone_refs(conn, body)
    serial = _clean(body.serial, 80)
    if serial and conn.execute('SELECT 1 FROM drone_drones WHERE serial = ? COLLATE NOCASE AND id != ?', (serial, did)).fetchone():
        raise HTTPException(400, 'Bu seri numarası başka bir dronda kayıtlı')
    conn.execute(
        '''UPDATE drone_drones SET name = ?, serial = ?, model = ?, sim_type = ?, protocol = ?, order_id = ?, pilot_id = ?, status = ?, note = ?, active = ?,
                  updated_at = ? WHERE id = ?''',
        (name, serial, _clean(body.model, 80), body.sim_type, body.protocol, body.order_id, body.pilot_id, body.status,
         _clean(body.note, 1000), int(body.active), db.now(), did))
    db.audit(conn, user['id'], 'Dron güncelledi', 'drone', did, f"{old['code']} {name}")
    return {'ok': True}


@router.delete('/drones/{did}')
def delete_drone(did: int, user=Depends(drones_user), conn=db.DB):
    old = db.row(conn.execute('SELECT * FROM drone_drones WHERE id = ?', (did,)))
    if not old:
        raise HTTPException(404, 'Dron bulunamadı')
    used = conn.execute('SELECT COUNT(*) FROM field_flights WHERE drone_id = ?', (did,)).fetchone()[0]
    if used:   # uçuş geçmişi olan dron silinmez; pasife alınır
        conn.execute("UPDATE drone_drones SET active = 0, status = 'PASIF', updated_at = ? WHERE id = ?", (db.now(), did))
        db.audit(conn, user['id'], 'Dronu pasife aldı', 'drone', did, f"{old['code']} ({used} uçuş kaydı var)")
        return {'ok': True, 'deactivated': True}
    conn.execute('DELETE FROM drone_drones WHERE id = ?', (did,))
    db.audit(conn, user['id'], 'Dron sildi', 'drone', did, old['code'])
    return {'ok': True}


# ---------------- Kalıcı parametreler (drone_params; tablo drone_sitl_params) ----------------
# Sanal dron: HEPGO paneli + Mission Planner (simülatör) değişiklikleri; MAVLink (gerçek) dron: Canlı Uçuş › Mission Planner aktarımı açıkken
# MP'den (ve HEPGO panelinden) yazılan parametreler (app/drone_mprelay.py). DJI için tutulmaz.
def _sanal_dron(conn, did):
    d = db.row(conn.execute('SELECT id, code, name, protocol, model, sim_type FROM drone_drones WHERE id = ?', (did,)))
    if not d:
        raise HTTPException(404, 'Dron bulunamadı')
    if d['protocol'] not in ('sanal', 'mavlink'):
        raise HTTPException(400, 'Kalıcı parametreler yalnız sanal ve MAVLink dronlarda tutulur')
    return d


@router.get('/drones/{did}/sitl-params')
def list_sitl_params(did: int, user=Depends(drones_user), conn=db.DB):
    """Dronun kayıtlı SITL parametreleri + hariç tutma listesi (okuma yetkisi yeter)."""
    d = _sanal_dron(conn, did)
    items = drone_params.yukle(did, conn)
    # §20.1 sanal montaj: SITL ikilisi SIM_SRV_REV tanıyor mu (rozet metni) + kayıtlı SERVOn_REVERSED'den üretilen maske
    tip = drone_hub.flight_frame('sanal', d.get('sim_type'), d.get('model'))   # kayıtlı araç tipi; yoksa model metninden
    sanal_montaj = drone_sitl.sanal_montaj_destegi(tip)
    motor = []
    mask = drone_params.srv_rev_mask(items, tip, motor)
    return {'items': items, 'count': len(items), 'excluded': drone_params.haric_listesi(), 'can_write': 'drone.drones' in user.get('write_modules', []),
            'mount': {'virtual_mount': sanal_montaj, 'srv_rev_mask': mask, 'motor_skipped': motor,
                      'badge': drone_params.MONTAJ_ROZET if sanal_montaj else drone_params.MONTAJ_ROZET_NOTR,
                      'note': None if sanal_montaj else drone_params.MONTAJ_DESTEK_YOK}}


@router.get('/drones/{did}/sitl-params/export')
def export_sitl_params(did: int, user=Depends(drones_user), conn=db.DB):
    """Mission Planner `.param` dosyası (`AD,DEĞER`)."""
    d = _sanal_dron(conn, did)
    rows = drone_params.yukle(did, conn)
    body = drone_params.param_metni(rows, f"HEPGO {d['code']} {d['name']} · {len(rows)} parametre · {db.now()}")
    return PlainTextResponse(body, media_type='text/plain; charset=utf-8',
                             headers={'Content-Disposition': f'attachment; filename="{d["code"]}.param"'})


@router.post('/drones/{did}/sitl-params/import')
def import_sitl_params(did: int, body: ParamImportIn, user=Depends(drones_user), conn=db.DB):
    """`.param` metnini kayıtlara yazar (source hepgo); hariç/bozuk satırlar atlanır. Çalışan SITL'e sonraki açılışta yüklenir."""
    d = _sanal_dron(conn, did)
    if len(body.text) > 2_000_000:
        raise HTTPException(400, 'Dosya çok büyük (en çok 2 MB)')
    try:
        r = drone_params.ice_aktar(did, body.text, user['id'], conn)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.audit(conn, user['id'], 'Sanal dron parametreleri içe aktardı', 'drone', did, f"{d['code']} · {r['imported']} parametre, {r['skipped_count']} atlandı")
    return r


@router.delete('/drones/{did}/sitl-params')
def reset_sitl_params(did: int, user=Depends(drones_user), conn=db.DB):
    """Tümünü sıfırla: dronun kayıtlı parametreleri silinir (çalışan SITL etkilenmez; sonraki açılış firmware varsayılanlarıyla)."""
    d = _sanal_dron(conn, did)
    n = drone_params.sil(did, None, conn)
    db.audit(conn, user['id'], 'Sanal dron parametrelerini sıfırladı', 'drone', did, f"{d['code']} · {n} parametre")
    return {'ok': True, 'deleted': n}


@router.delete('/drones/{did}/sitl-params/{name}')
def delete_sitl_param(did: int, name: str, user=Depends(drones_user), conn=db.DB):
    d = _sanal_dron(conn, did)
    n = drone_params.sil(did, name, conn)
    if not n:
        raise HTTPException(404, 'Parametre kaydı bulunamadı')
    db.audit(conn, user['id'], 'Sanal dron parametresi sildi', 'drone', did, f"{d['code']} · {name.upper()}")
    return {'ok': True}


# ---------------- §23 güç ve yakıt seçenekleri (drone_sitl_options; docs/ucus-simulatoru.md §23) ----------------
@router.get('/drones/{did}/sim-power')
def get_sim_power(did: int, user=Depends(drones_user), conn=db.DB):
    """Dron kaydının simülasyon güç/yakıt seçenekleri: kayıtlı anahtarlar (`options`), sihirbaz önerisi (`suggested`: kayıtlı + tip varsayılanı)."""
    from .. import flightsim_power
    d = db.row(conn.execute('SELECT id, code, name, protocol, model, sim_type FROM drone_drones WHERE id = ?', (did,)))
    if not d:
        raise HTTPException(404, 'Dron bulunamadı')
    tip = drone_hub.flight_frame('sanal', d.get('sim_type'), d.get('model'))   # kayıtlı araç tipi; yoksa model metninden
    opts = drone_params.secenekleri_oku(did, conn)
    return {'drone': d, 'type': tip, 'options': opts, 'suggested': flightsim_power.dogrula({}, tip, drone_params.guc_onerisi(did, conn)),
            'defaults': flightsim_power.varsayilanlar(tip), 'limits': {k: list(v) for k, v in flightsim_power.SINIRLAR.items()},
            'can_write': 'drone.drones' in user.get('write_modules', [])}


@router.put('/drones/{did}/sim-power')
def put_sim_power(did: int, body: SimPowerIn, user=Depends(drones_user), conn=db.DB):
    """Seçenekleri yazar (yalnız gönderilen alanlar; `null` gönderilen alan silinir). Sınır dışı değer 400."""
    from .. import flightsim_power
    d = db.row(conn.execute('SELECT id, code, name, model FROM drone_drones WHERE id = ?', (did,)))
    if not d:
        raise HTTPException(404, 'Dron bulunamadı')
    sinir = {'max_speed_ms': 'max_speed_ms', 'fuel_l': 'fuel_l', 'fuel_km_per_l_last': 'fuel_km_per_l', 'elec_cells': 'elec_cells', 'elec_mah': 'elec_mah', 'elec_w_last': 'elec_w'}
    degerler = {}
    for k, v in body.model_dump(exclude_unset=True).items():
        if v is not None:
            alt, ust = flightsim_power.SINIRLAR[sinir[k]]
            if not (alt <= float(v) <= ust):
                raise HTTPException(400, f'{k} {alt:g}…{ust:g} arasında olmalı')
        degerler[k] = v
    n = drone_params.secenek_yaz(did, degerler, user['id'], conn)
    db.audit(conn, user['id'], 'Dron simülasyon güç/yakıt seçeneklerini güncelledi', 'drone', did, f"{d['code']} · " + ', '.join(f'{k}={v}' for k, v in degerler.items()))
    return {'ok': True, 'written': n, 'options': drone_params.secenekleri_oku(did, conn)}


# ---------------- Köprüler ----------------
def _bridges(conn, where='1=1', args=()):
    """Köprü satırları: anahtar/kod ASLA dönmez (has_key yalnız tanımlı mı); flight_count = köprüye bağlı uçuşlar (açık görevler)."""
    rows = db.rows(conn.execute(
        f'''SELECT b.id, b.name, b.platform, b.owner_id, b.host, b.bridge_ver, b.status, b.last_seen, b.note, b.active, b.created_at,
                   b.key_enc IS NOT NULL AS has_key, u.full_name AS owner_name, b.caps, b.parent_id, b.channel,
                   (SELECT COUNT(*) FROM drone_cameras c WHERE c.bridge_id = b.id) AS camera_count,
                   (SELECT COUNT(*) FROM field_flights f JOIN field_tasks t ON t.id = f.task_id
                    WHERE f.bridge_id = b.id AND t.status IN ('BASLANGIC', 'GOREVDE')) AS flight_count,
                   (SELECT COUNT(*) FROM drone_bridge_sessions s WHERE s.bridge_id = b.id) AS session_count
            FROM drone_bridges b LEFT JOIN users u ON u.id = b.owner_id WHERE b.scope IS NULL AND ({where}) ORDER BY b.active DESC, b.name COLLATE NOCASE''', args))
    online = drone_hub.online_bridges()
    for r in rows:
        r['has_key'] = bool(r['has_key'])
        r['drone_count'] = r['flight_count']   # eski alan adı (liste sütunu) — açık görevlerdeki bağlı uçuş sayısı
        r['online'] = r['id'] in online
        r['live'] = online.get(r['id'])
        try:
            r['caps'] = json.loads(r['caps']) if r['caps'] else []
        except ValueError:
            r['caps'] = []
        if r['live']:
            r['caps'] = r['live'].get('caps') or r['caps']
        r['video_online'] = drone_video.bridge_online(r['id'])   # görüntü bağlantısı (/ws/drone/video) açık
        r['video'] = drone_video.CAP in r['caps'] or r['video_online']
    return rows


# ---------- Köprü uygulaması indirme (Hepgo Dron Köprüsü; bridge/dron_koprusu, CI: .github/workflows/dron-koprusu.yml) ----------
# Dosyalar: <BASE_DIR>/data/releases/kopru/<sürüm>/ (tüm kiracılar ortak) (HepgoDronKoprusu.exe …). En yüksek sürüm klasörü "son sürüm" sayılır.
KOPRU_DIR_ADI = 'kopru'
_KOPRU_DOSYA = re.compile(r'^[A-Za-z0-9._-]{1,120}$')


def _kopru_kok():
    # Tüm kiracılar için ORTAK (SITL ikilileri gibi): <BASE_DIR>/data/releases/kopru — kiracı DATA_DIR'inden bağımsız; HEPGO_KOPRU_DIR ile değiştirilebilir
    import os
    from pathlib import Path
    from .. import config
    return Path(os.environ.get('HEPGO_KOPRU_DIR') or (config.BASE_DIR / 'data' / 'releases' / KOPRU_DIR_ADI))


def _kopru_os(name):
    """İndirme kartı için işletim sistemi: .exe/.msix → windows; Linux/Jetson tar.gz (kurulum betiği + kaynak; tools/kopru_linux_paket.py)
    → linux-arm64 (adında 'jetson' ya da 'arm64'/'aarch64' geçen) ya da linux."""
    n = name.lower()
    if n.endswith('.exe') and 'servis' in n:   # arka plan servisi (arayüzsüz; yerel web arayüzü, çok bağlantı + çok kamera)
        return 'windows-servis'
    if n.endswith(('.exe', '.msix', '.msi')):
        return 'windows'
    if n.endswith(('.tar.gz', '.tgz')) and any(k in n for k in ('jetson', 'arm64', 'aarch64')):
        return 'linux-arm64'
    if n.endswith(('.gz', '.appimage')) or '.' not in n:
        return 'linux'
    return 'other'


def _surum_anahtari(v):
    return [int(x) if x.isdigit() else x for x in re.split(r'[.\-]', v)]


@router.get('/bridge-app')
def bridge_app(user=Depends(bridges_user)):
    """Köprü uygulamasının son sürümleri: {version, files:[{name, os, version, size, sha256, url}]} (yoksa version None).
    İşletim sistemi başına (windows / linux-arm64 / linux) o sistemin dosyası bulunan EN YÜKSEK sürüm klasörü kullanılır — Windows ve
    Linux/Jetson paketleri ayrı sürüm numarası taşıyabilir."""
    import hashlib
    kok = _kopru_kok()
    surumler = sorted([d.name for d in kok.iterdir() if d.is_dir() and _KOPRU_DOSYA.match(d.name)], key=_surum_anahtari) if kok.is_dir() else []
    if not surumler:
        return {'version': None, 'files': []}
    out, seen = [], set()
    for v in reversed(surumler):
        cur = {}
        for f in sorted((kok / v).iterdir()):
            if not f.is_file() or not _KOPRU_DOSYA.match(f.name) or f.name.endswith('.sha256'):
                continue
            os_ad = _kopru_os(f.name)
            if os_ad in seen:
                continue
            sha_f = f.with_name(f.name + '.sha256')
            sha = sha_f.read_text().split()[0] if sha_f.is_file() else hashlib.sha256(f.read_bytes()).hexdigest()
            cur.setdefault(os_ad, []).append({'name': f.name, 'os': os_ad, 'version': v, 'size': f.stat().st_size, 'sha256': sha,
                                              'url': f'/api/drone/bridge-app/{v}/{f.name}'})
        for os_ad, files in cur.items():
            seen.add(os_ad)
            out += files
    return {'version': surumler[-1], 'files': out}


@router.get('/bridge-app/{version}/{name}')
def bridge_app_file(version: str, name: str, user=Depends(bridges_user)):
    if not _KOPRU_DOSYA.match(version) or not _KOPRU_DOSYA.match(name):
        raise HTTPException(404, 'Bulunamadı')
    f = _kopru_kok() / version / name
    if not f.is_file():
        raise HTTPException(404, 'Bulunamadı')
    return FileResponse(f, filename=name, media_type='application/octet-stream')


@router.get('/bridges')
def list_bridges(user=Depends(bridges_user), conn=db.DB):
    return _bridges(conn)


@router.post('/bridges')
def add_bridge(body: BridgeIn, request: Request, user=Depends(bridges_user), conn=db.DB):
    """Köprü oluşturur ve KÖPRÜ KODU döndürür ({id, code}; code = <domain>/<key>, anahtar o anda üretilir, yalnız bu yanıtta görünür).
    Sahip (owner_id) verilmezse oluşturan kullanıcı olur: köprü bu şirkete ve bu kişiye bağlanır."""
    name = _clean(body.name, 80)
    if not name:
        raise HTTPException(400, 'Köprü adı gerekli')
    if body.platform and body.platform not in PLATFORMS:
        raise HTTPException(400, 'Geçersiz platform')
    if conn.execute('SELECT 1 FROM drone_bridges WHERE name = ? COLLATE NOCASE', (name,)).fetchone():
        raise HTTPException(400, 'Bu adda köprü var')
    owner = body.owner_id or user['id']
    cur = conn.execute('INSERT INTO drone_bridges (name, platform, owner_id, note, active, created_by, created_at) VALUES (?,?,?,?,?,?,?)',
                       (name, body.platform, owner, _clean(body.note, 1000), int(body.active), user['id'], db.now()))
    key = drone_hub.issue_key(conn, cur.lastrowid)
    db.audit(conn, user['id'], 'Dron köprüsü ekledi', 'drone_bridge', cur.lastrowid, f'{name} · köprü kodu üretildi')
    return {'id': cur.lastrowid, 'code': bridge_code(conn, _req_host(request), key)}


@router.put('/bridges/{bid}')
def update_bridge(bid: int, body: BridgeIn, user=Depends(bridges_user), conn=db.DB):
    old = db.row(conn.execute('SELECT * FROM drone_bridges WHERE id = ?', (bid,)))
    if not old:
        raise HTTPException(404, 'Köprü bulunamadı')
    name = _clean(body.name, 80)
    if not name:
        raise HTTPException(400, 'Köprü adı gerekli')
    if body.platform and body.platform not in PLATFORMS:
        raise HTTPException(400, 'Geçersiz platform')
    if conn.execute('SELECT 1 FROM drone_bridges WHERE name = ? COLLATE NOCASE AND id != ?', (name, bid)).fetchone():
        raise HTTPException(400, 'Bu adda köprü var')
    conn.execute('UPDATE drone_bridges SET name = ?, platform = ?, owner_id = ?, note = ?, active = ?, updated_at = ? WHERE id = ?',
                 (name, body.platform, body.owner_id, _clean(body.note, 1000), int(body.active), db.now(), bid))
    if not old['parent_id']:   # çok hatlı köprü: ek hatlar ana köprünün adını / sahibini / etkinliğini izler
        for c in db.rows(conn.execute('SELECT id, name, channel FROM drone_bridges WHERE parent_id = ?', (bid,))):
            yeni = c['name']
            if name != old['name'] and yeni.lower().startswith(old['name'].lower() + ' · '):
                yeni = (name[:68] + yeni[len(old['name']):])[:80]
                if conn.execute('SELECT 1 FROM drone_bridges WHERE name = ? COLLATE NOCASE AND id != ?', (yeni, c['id'])).fetchone():
                    yeni = c['name']
            conn.execute('UPDATE drone_bridges SET name = ?, owner_id = ?, active = CASE WHEN ? = 0 THEN 0 ELSE active END, updated_at = ? WHERE id = ?',
                         (yeni, body.owner_id, int(body.active), db.now(), c['id']))
    db.audit(conn, user['id'], 'Dron köprüsü güncelledi', 'drone_bridge', bid, name)
    return {'ok': True}


@router.delete('/bridges/{bid}')
def delete_bridge(bid: int, user=Depends(bridges_user), conn=db.DB):
    old = db.row(conn.execute('SELECT * FROM drone_bridges WHERE id = ?', (bid,)))
    if not old:
        raise HTTPException(404, 'Köprü bulunamadı')
    if bid in drone_hub.BRIDGES or drone_video.bridge_online(bid):
        raise HTTPException(400, 'Köprü şu an bağlı; önce bağlantıyı kesin')
    ekler = [r['id'] for r in conn.execute('SELECT id FROM drone_bridges WHERE parent_id = ?', (bid,))]
    if any(e in drone_hub.BRIDGES for e in ekler):
        raise HTTPException(400, 'Köprünün ek hatlarından biri şu an bağlı; önce bağlantıyı kesin')
    if ekler:   # ek hatlar ana köprüyle birlikte silinir
        conn.execute('DELETE FROM drone_bridges WHERE parent_id = ?', (bid,))
    conn.execute('DELETE FROM drone_bridges WHERE id = ?', (bid,))   # oturumlar CASCADE, uçuşların (field_flights) bridge_id NULL
    db.audit(conn, user['id'], 'Dron köprüsü sildi', 'drone_bridge', bid, old['name'])
    return {'ok': True}


@router.post('/bridges/{bid}/pair')
def pair_bridge(bid: int, user=Depends(bridges_user), conn=db.DB):
    """6 karakterlik tek kullanımlık eşleştirme kodu (10 dk). Köprü yazılımı bu kodla bağlanır, kalıcı anahtarını alır."""
    b = db.row(conn.execute('SELECT id, name, active, parent_id FROM drone_bridges WHERE id = ?', (bid,)))
    if not b or not b['active']:
        raise HTTPException(404, 'Köprü bulunamadı ya da pasif')
    if b['parent_id']:
        raise HTTPException(400, 'Bu kayıt çok hatlı köprünün ek hattıdır; ana köprünün koduyla bağlanır')
    out = drone_hub.make_pair_code(bid)
    db.audit(conn, user['id'], 'Dron köprüsü eşleştirme kodu üretti', 'drone_bridge', bid, b['name'])
    return out


@router.post('/bridges/{bid}/rekey')
def rekey_bridge(bid: int, request: Request, user=Depends(bridges_user), conn=db.DB):
    """Yeni kalıcı anahtar + köprü kodu ({key, code}; düz metin yalnız bu yanıtta); eski anahtar hemen geçersiz, bağlı köprü düşürülür."""
    b = db.row(conn.execute('SELECT id, name, parent_id FROM drone_bridges WHERE id = ?', (bid,)))
    if not b:
        raise HTTPException(404, 'Köprü bulunamadı')
    if b['parent_id']:
        raise HTTPException(400, 'Bu kayıt çok hatlı köprünün ek hattıdır; kod ana köprüden yenilenir')
    key = drone_hub.issue_key(conn, bid)
    db.audit(conn, user['id'], 'Dron köprüsü anahtarını yeniledi', 'drone_bridge', bid, b['name'])
    import asyncio
    for kid in [bid] + [r['id'] for r in conn.execute('SELECT id FROM drone_bridges WHERE parent_id = ?', (bid,))]:   # ek hatlar da düşer
        if drone_hub.BRIDGES.get(kid) is not None:
            try:
                asyncio.get_running_loop().create_task(drone_hub.disconnect_bridge(kid, 'KAPANDI'))
            except RuntimeError:
                pass
    drone_video.disconnect_threadsafe(bid)   # eski anahtarla açık görüntü bağlantısı da düşer
    return {'key': key, 'code': bridge_code(conn, _req_host(request), key)}


@router.post('/bridges/{bid}/disconnect')
async def disconnect_bridge(bid: int, user=Depends(bridges_user), conn=db.DB):
    video = await drone_video.disconnect(bid)
    if not await drone_hub.disconnect_bridge(bid, 'KAPANDI') and not video:
        raise HTTPException(400, 'Köprü bağlı değil')
    db.audit(conn, user['id'], 'Dron köprüsü bağlantısını kesti', 'drone_bridge', bid)
    return {'ok': True}


@router.get('/bridges/{bid}/sessions')
def bridge_sessions(bid: int, limit: int = 100, user=Depends(bridges_user), conn=db.DB):
    rows = db.rows(conn.execute(
        '''SELECT s.*, u.full_name AS started_by_name, d.code AS drone_code FROM drone_bridge_sessions s
           LEFT JOIN users u ON u.id = s.started_by LEFT JOIN drone_drones d ON d.id = s.drone_id
           WHERE s.bridge_id = ? ORDER BY s.id DESC LIMIT ?''', (bid, max(1, min(limit, 500)))))
    for r in rows:
        r['status_text'] = SESSION_STATUS.get(r['status'], r['status'])
    return rows


# ---------------- Dron Kameraları (görüntü köprüsü; app/drone_video.py, protokol v1.3) ----------------
def _cameras(conn, where='1=1', args=()):
    """Kamera satırları: parola ASLA dönmez (has_password); durum drone_video'dan (canlı / hazır / görüntü yok / köprü çevrim dışı)."""
    rows = db.rows(conn.execute(
        f'''SELECT c.id, c.name, c.drone_id, c.bridge_id, c.kind, c.url, c.username, c.password_enc IS NOT NULL AS has_password, c.transport,
                   c.rtp_port, c.codec, c.payload_type, c.sdp, c.fps, c.width, c.height, c.bitrate_kbps, c.active, c.note, c.created_at, c.updated_at,
                   d.code AS drone_code, d.name AS drone_name, b.name AS bridge_name, b.caps AS bridge_caps, {drone_video.EFF_BRIDGE} AS eff_bridge_id
            FROM drone_cameras c LEFT JOIN drone_drones d ON d.id = c.drone_id LEFT JOIN drone_bridges b ON b.id = c.bridge_id
            WHERE (b.scope IS NULL) AND ({where}) ORDER BY c.active DESC, c.name COLLATE NOCASE''', args))
    for r in rows:
        r['has_password'] = bool(r['has_password'])
        r['active'] = bool(r['active'])
        try:
            caps = json.loads(r.pop('bridge_caps') or '[]')
        except ValueError:
            caps = []
        r['bridge_video'] = drone_video.CAP in caps or drone_video.bridge_online(r['bridge_id'])
        eb = r['eff_bridge_id']
        r['bridge_online'] = eb in drone_hub.BRIDGES or drone_video.bridge_online(eb)
        r['video_online'] = drone_video.bridge_online(eb)
        r['kind_text'] = CAMERA_KINDS.get(r['kind'], r['kind'])
        r.update(drone_video.camera_status(r))
        r['status_text'] = CAMERA_STATUS.get(r['status'], r['status'])
    return rows


def _check_camera(conn, body, cid=None):
    """Doğrulama: ad, köprü/dron var mı, RTSP adresi (kimlik bilgisi URL'de değil ayrı alanda), RTP portu/yük türü/SDP, FPS ve çözünürlük/bitrate."""
    name = _clean(body.name, 80)
    if not name:
        raise HTTPException(400, 'Kamera adı gerekli')
    if conn.execute('SELECT 1 FROM drone_cameras WHERE name = ? COLLATE NOCASE AND id != ?', (name, cid or 0)).fetchone():
        raise HTTPException(400, 'Bu adda kamera var')
    if body.kind not in CAMERA_KINDS:
        raise HTTPException(400, 'Bağlantı türü RTSP ya da RTP olmalı')
    if body.bridge_id and not conn.execute('SELECT 1 FROM drone_bridges WHERE id = ?', (body.bridge_id,)).fetchone():
        raise HTTPException(400, 'Köprü bulunamadı')
    if body.drone_id and not conn.execute('SELECT 1 FROM drone_drones WHERE id = ?', (body.drone_id,)).fetchone():
        raise HTTPException(400, 'Dron bulunamadı')
    if body.fps not in drone_video.FPS_CHOICES:
        raise HTTPException(400, 'FPS 5, 10, 15, 20, 25, 30 ya da kaynak FPS (0) olmalı')
    if (body.width is None) != (body.height is None):
        raise HTTPException(400, 'Çözünürlük için genişlik ve yükseklik birlikte girilmeli')
    if body.width is not None and not (160 <= body.width <= 3840 and 120 <= body.height <= 2160 and body.width % 2 == 0 and body.height % 2 == 0):
        raise HTTPException(400, 'Çözünürlük 160×120 … 3840×2160 arasında ve çift sayı olmalı')
    if body.bitrate_kbps is not None and not (100 <= body.bitrate_kbps <= 20000):
        raise HTTPException(400, 'Bit hızı 100 … 20000 kbit/sn olmalı')
    out = {'name': name, 'url': None, 'transport': 'tcp', 'rtp_port': None, 'codec': 'h264', 'payload_type': None, 'sdp': None,
           'username': _clean(body.username, 120)}
    if body.kind == 'rtsp':
        url = (body.url or '').strip()
        m = _RTSP_URL.match(url)
        if not m:
            if re.match(r'^rtsps?://[^/\s]*@', url):
                raise HTTPException(400, 'Kullanıcı adı ve parolayı adrese değil ayrı alanlara yazın (parola şifreli saklanır)')
            raise HTTPException(400, 'RTSP adresi rtsp://sunucu:port/yol biçiminde olmalı')
        if m.group(3) and not (1 <= int(m.group(3)) <= 65535):
            raise HTTPException(400, 'RTSP portu 1 … 65535 olmalı')
        if len(url) > 500:
            raise HTTPException(400, 'RTSP adresi çok uzun')
        if body.transport not in ('tcp', 'udp'):
            raise HTTPException(400, 'RTSP taşıması TCP ya da UDP olmalı')
        out.update(url=url, transport=body.transport)
    else:
        if body.rtp_port is None or not (1024 <= body.rtp_port <= 65535):
            raise HTTPException(400, 'RTP dinleme portu 1024 … 65535 olmalı')
        if body.codec not in ('h264', 'h265'):
            raise HTTPException(400, 'RTP kodeki H.264 ya da H.265 olmalı')
        pt = body.payload_type if body.payload_type is not None else 96
        if not (96 <= pt <= 127):
            raise HTTPException(400, 'RTP yük türü 96 … 127 olmalı (dinamik)')
        sdp = (body.sdp or '').strip() or None
        if sdp:
            if len(sdp) > 4000:
                raise HTTPException(400, 'SDP metni çok uzun (en çok 4000 karakter)')
            if not sdp.startswith('v=0') or 'm=video' not in sdp:
                raise HTTPException(400, 'SDP metni "v=0" ile başlamalı ve bir "m=video" satırı içermeli')
        if body.bridge_id and body.active and conn.execute(
                'SELECT 1 FROM drone_cameras WHERE bridge_id = ? AND kind = \'rtp\' AND rtp_port = ? AND active = 1 AND id != ?',
                (body.bridge_id, body.rtp_port, cid or 0)).fetchone():
            raise HTTPException(400, 'Bu köprüde aynı RTP portunu dinleyen başka bir kamera var')
        out.update(rtp_port=body.rtp_port, codec=body.codec, payload_type=pt, sdp=sdp, username=None)
    return out


def _camera_or_404(conn, cid):
    r = db.row(conn.execute('SELECT * FROM drone_cameras WHERE id = ?', (cid,)))
    if not r:
        raise HTTPException(404, 'Kamera bulunamadı')
    return r


def _view_user(user=Depends(auth.current_user)):
    if not drone_video.can_view(user):
        raise HTTPException(403, 'Kamera görüntüsü için yetkiniz yok')
    return user


@router.get('/cameras')
def list_cameras(user=Depends(cameras_user), conn=db.DB):
    return _cameras(conn)


@router.get('/cameras/{cid}')
def get_camera(cid: int, user=Depends(cameras_user), conn=db.DB):
    rows = _cameras(conn, 'c.id = ?', (cid,))
    if not rows:
        raise HTTPException(404, 'Kamera bulunamadı')
    return rows[0]


@router.post('/cameras')
def add_camera(body: CameraIn, user=Depends(cameras_user), conn=db.DB):
    v = _check_camera(conn, body)
    pw = body.password if (body.kind == 'rtsp' and body.password) else None
    cur = conn.execute(
        '''INSERT INTO drone_cameras (name, drone_id, bridge_id, kind, url, username, password_enc, transport, rtp_port, codec, payload_type, sdp,
                                      fps, width, height, bitrate_kbps, active, note, created_by, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
        (v['name'], body.drone_id, body.bridge_id, body.kind, v['url'], v['username'], cameras.encrypt(pw[:200]) if pw else None, v['transport'],
         v['rtp_port'], v['codec'], v['payload_type'], v['sdp'], body.fps, body.width, body.height, body.bitrate_kbps, int(body.active),
         _clean(body.note, 1000), user['id'], db.now()))
    db.audit(conn, user['id'], 'Dron kamerası ekledi', 'drone_camera', cur.lastrowid, f"{v['name']} · {CAMERA_KINDS[body.kind]}")
    conn.commit()   # köprüye gönderilecek yapılandırma ayrı bağlantıdan okunur
    drone_video.notify_changed(body.bridge_id)
    return {'id': cur.lastrowid}


@router.put('/cameras/{cid}')
def update_camera(cid: int, body: CameraIn, user=Depends(cameras_user), conn=db.DB):
    old = _camera_or_404(conn, cid)
    v = _check_camera(conn, body, cid)
    pw_enc = old['password_enc']
    if body.kind != 'rtsp' or body.password_clear:
        pw_enc = None
    elif body.password:
        pw_enc = cameras.encrypt(body.password[:200])
    conn.execute(
        '''UPDATE drone_cameras SET name = ?, drone_id = ?, bridge_id = ?, kind = ?, url = ?, username = ?, password_enc = ?, transport = ?, rtp_port = ?,
                  codec = ?, payload_type = ?, sdp = ?, fps = ?, width = ?, height = ?, bitrate_kbps = ?, active = ?, note = ?, updated_at = ? WHERE id = ?''',
        (v['name'], body.drone_id, body.bridge_id, body.kind, v['url'], v['username'], pw_enc, v['transport'], v['rtp_port'], v['codec'],
         v['payload_type'], v['sdp'], body.fps, body.width, body.height, body.bitrate_kbps, int(body.active), _clean(body.note, 1000), db.now(), cid))
    db.audit(conn, user['id'], 'Dron kamerası güncelledi', 'drone_camera', cid, v['name'] + (' · parola değişti' if pw_enc != old['password_enc'] else ''))
    conn.commit()
    drone_video.notify_changed(old['bridge_id'], body.bridge_id)
    return {'ok': True}


@router.post('/cameras/{cid}/active')
def set_camera_active(cid: int, body: CameraActiveIn, user=Depends(cameras_user), conn=db.DB):
    old = _camera_or_404(conn, cid)
    if body.active and old['kind'] == 'rtp' and old['bridge_id'] and conn.execute(
            "SELECT 1 FROM drone_cameras WHERE bridge_id = ? AND kind = 'rtp' AND rtp_port = ? AND active = 1 AND id != ?",
            (old['bridge_id'], old['rtp_port'], cid)).fetchone():
        raise HTTPException(400, 'Bu köprüde aynı RTP portunu dinleyen başka bir kamera etkin')
    conn.execute('UPDATE drone_cameras SET active = ?, updated_at = ? WHERE id = ?', (int(body.active), db.now(), cid))
    db.audit(conn, user['id'], 'Dron kamerasını etkinleştirdi' if body.active else 'Dron kamerasını pasife aldı', 'drone_camera', cid, old['name'])
    conn.commit()
    drone_video.notify_changed(old['bridge_id'])
    return {'ok': True}


@router.delete('/cameras/{cid}')
def delete_camera(cid: int, user=Depends(cameras_user), conn=db.DB):
    old = _camera_or_404(conn, cid)
    conn.execute('DELETE FROM drone_cameras WHERE id = ?', (cid,))
    db.audit(conn, user['id'], 'Dron kamerası sildi', 'drone_camera', cid, old['name'])
    conn.commit()
    drone_video.notify_changed(old['bridge_id'])
    return {'ok': True}


@router.get('/cameras/{cid}/snapshot.jpg')
async def camera_snapshot(cid: int, user=Depends(_view_user)):
    """JPEG anlık görüntü (düşük bant; yayın açık olmasa da köprü tek kare çeker)."""
    def load():
        with db.connect() as conn:
            return db.row(conn.execute(f'SELECT c.id, {drone_video.EFF_BRIDGE} AS bridge_id, c.active FROM drone_cameras c WHERE c.id = ?', (cid,)))
    import asyncio
    cam = await asyncio.to_thread(load)
    if not cam or not cam['active']:
        raise HTTPException(404, 'Kamera bulunamadı ya da pasif')
    limit = await asyncio.to_thread(lambda: drone_video._with_conn(drone_video.video_limit, cid))
    jpg = drone_video.snap_cached(cid, limit)   # uydu video kısıtı: aralık dolmadan uydudan yeni kare çekilmez
    if jpg is None:
        try:
            jpg = await drone_video.snapshot(cid, cam['bridge_id'], small=bool(limit))
        except RuntimeError as e:
            raise HTTPException(503, str(e))
    return Response(jpg, media_type='image/jpeg', headers={'Cache-Control': 'no-store', **({'X-Video-Limit': str(limit)} if limit else {})})


@router.get('/camera-list')
def camera_list(task_id: Optional[int] = None, drone_id: Optional[int] = None, user=Depends(_view_user), conn=db.DB):
    """İzleme penceresi için kısa liste (Canlı Uçuş / dron paneli): görevdeki dronların kameraları ve görevin uçuş köprülerine bağlı kameralar.
    Ayrıntılı alanlar (adres, kullanıcı adı) DÖNMEZ."""
    where, args = ['c.active = 1'], []
    if task_id:
        where.append('''(c.drone_id IN (SELECT drone_id FROM field_flights WHERE task_id = ? AND drone_id IS NOT NULL)
                         OR c.bridge_id IN (SELECT bridge_id FROM field_flights WHERE task_id = ? AND bridge_id IS NOT NULL))''')
        args += [task_id, task_id]
    if drone_id:
        where.append('c.drone_id = ?')
        args.append(drone_id)
    keep = ('id', 'name', 'drone_id', 'drone_code', 'drone_name', 'bridge_id', 'bridge_name', 'kind', 'codec', 'fps', 'status', 'status_text', 'bridge_online')
    return [{k: r.get(k) for k in keep} for r in _cameras(conn, ' AND '.join(where), tuple(args))]


# ---------------- Canlı Uçuş › Kameralar (görev bazında kamera seçimi; tablo field_task_cameras) ----------------
class TaskCameraIn(BaseModel):
    bridge_id: Optional[int] = None    # None = kameranın kayıtlı köprüsü
    drone_id: Optional[int] = None     # HUD telemetrisi; None = kamera kaydındaki dron (uçuştaysa)


def _task_access(conn, user, tid, write=False):
    """Görev üyesi ya da saha yöneticisi + Canlı Uçuş izni (okuma); yazma için field.live yazma izni (require_module yöntemden)."""
    from .field import _member, get_task, is_manager
    t = get_task(conn, tid)
    if not (is_manager(user) or _member(t, user)):
        raise HTTPException(403, 'Bu görevin kameralarını yalnız görev üyeleri ve saha yöneticileri görebilir')
    return t


def task_cameras(conn, tid):
    """Görevin kamera seçimleri + seçilebilecek kameralar/köprüler/dronlar (adres, kullanıcı adı DÖNMEZ)."""
    task, flights = drone_hub.task_live(conn, tid)
    drones = [{'drone_id': f['drone_id'], 'label': f['label'], 'name': f['name'], 'bridge_id': f['bridge_id'] if f['sim_bridge_id'] is None else f['sim_bridge_id'],
               'sysid': f['sysid'] or 1} for f in flights if f['drone_id']]
    task_drones = {d['drone_id'] for d in drones}
    rows = db.rows(conn.execute(
        '''SELECT a.camera_id, a.bridge_id, a.drone_id, a.updated_at, b.name AS bridge_name FROM field_task_cameras a
           LEFT JOIN drone_bridges b ON b.id = a.bridge_id WHERE a.task_id = ? ORDER BY a.id''', (tid,)))
    sel = {r['camera_id']: r for r in rows}
    cams = _cameras(conn, 'c.active = 1')
    keep = ('id', 'name', 'drone_id', 'drone_code', 'drone_name', 'bridge_id', 'bridge_name', 'eff_bridge_id', 'kind', 'codec', 'fps', 'status', 'status_text',
            'bridge_online', 'video_online')
    available = [{k: c.get(k) for k in keep} for c in cams]
    assigned = []
    for c in cams:
        a = sel.get(c['id'])
        if not a:
            continue
        drone_id = a['drone_id'] or (c['drone_id'] if c['drone_id'] in task_drones else None)
        assigned.append({**{k: c.get(k) for k in keep}, 'task_bridge_id': a['bridge_id'], 'task_bridge_name': a['bridge_name'],
                         'hud_drone_id': drone_id, 'hud': next((d for d in drones if d['drone_id'] == drone_id), None)})
    bridges = [{'id': b['id'], 'name': b['name'], 'video': b['video'], 'online': b['online'], 'video_online': b['video_online']}
               for b in _bridges(conn, 'b.active = 1')]
    return {'task': {'id': task['id'], 'code': task['code'], 'status': task['status']} if task else None, 'assigned': assigned,
            'available': available, 'bridges': bridges, 'drones': drones}


@router.get('/tasks/{tid}/cameras')
def get_task_cameras(tid: int, user=Depends(live_user), conn=db.DB):
    _task_access(conn, user, tid)
    out = task_cameras(conn, tid)
    out['can_edit'] = 'field.live' in user.get('write_modules', [])
    return out


@router.put('/tasks/{tid}/cameras/{cid}')
def put_task_camera(tid: int, cid: int, body: TaskCameraIn, user=Depends(live_user), conn=db.DB):
    """Kamerayı göreve ekler / köprüsünü ve HUD dronunu değiştirir (görev açıkken köprü seçimi kameranın kayıtlı köprüsünü ezer)."""
    t = _task_access(conn, user, tid, True)
    cam = _camera_or_404(conn, cid)
    if not cam['active']:
        raise HTTPException(400, 'Kamera pasif')
    old = db.row(conn.execute('SELECT bridge_id, drone_id FROM field_task_cameras WHERE task_id = ? AND camera_id = ?', (tid, cid))) or {}
    given = body.model_fields_set   # gönderilmeyen alan korunur (HUD'dan yalnız dron değişince köprü seçimi silinmesin)
    if 'bridge_id' not in given:
        body.bridge_id = old.get('bridge_id') or cam['bridge_id']
    if 'drone_id' not in given:
        body.drone_id = old.get('drone_id')
    if body.bridge_id and not conn.execute('SELECT 1 FROM drone_bridges WHERE id = ? AND active = 1', (body.bridge_id,)).fetchone():
        raise HTTPException(400, 'Köprü bulunamadı ya da pasif')
    if body.drone_id and not conn.execute('SELECT 1 FROM field_flights WHERE task_id = ? AND drone_id = ?', (tid, body.drone_id)).fetchone():
        raise HTTPException(400, 'Dron bu görevin uçuşlarında yok')
    bridge = body.bridge_id if body.bridge_id != cam['bridge_id'] else None   # kayıtlı köprüyle aynıysa ezme gerekmez
    if bridge and cam['kind'] == 'rtp' and conn.execute(
            f"SELECT 1 FROM drone_cameras c WHERE c.id != ? AND c.active = 1 AND c.kind = 'rtp' AND c.rtp_port = ? AND {drone_video.EFF_BRIDGE} = ?",
            (cid, cam['rtp_port'], bridge)).fetchone():
        raise HTTPException(400, 'Seçilen köprüde aynı RTP portunu dinleyen başka bir kamera var')
    conn.execute('''INSERT INTO field_task_cameras (task_id, camera_id, bridge_id, drone_id, created_by, created_at, updated_at) VALUES (?,?,?,?,?,?,?)
                    ON CONFLICT(task_id, camera_id) DO UPDATE SET bridge_id = excluded.bridge_id, drone_id = excluded.drone_id, updated_at = excluded.updated_at''',
                 (tid, cid, bridge, body.drone_id, user['id'], db.now(), db.now()))
    db.audit(conn, user['id'], 'Canlı uçuşta kamera seçti', 'field_task', tid, f"{t.get('code') or tid} · {cam['name']}")
    conn.commit()
    drone_video.notify_changed()
    return {'ok': True}


@router.delete('/tasks/{tid}/cameras/{cid}')
def delete_task_camera(tid: int, cid: int, user=Depends(live_user), conn=db.DB):
    t = _task_access(conn, user, tid, True)
    n = conn.execute('DELETE FROM field_task_cameras WHERE task_id = ? AND camera_id = ?', (tid, cid)).rowcount
    if not n:
        raise HTTPException(404, 'Kamera bu görevde seçili değil')
    db.audit(conn, user['id'], 'Canlı uçuştan kamerayı kaldırdı', 'field_task', tid, f"{t.get('code') or tid} · #{cid}")
    conn.commit()
    drone_video.notify_changed()
    return {'ok': True}


# ---------------- Canlı uçuş ----------------
@router.get('/live')
def live_state(user=Depends(live_user), conn=db.DB):
    """Anlık durum (WebSocket açılmadan önce / yedek): bağlı köprüler (+ çalışan sanal dronlar) + son bilinen dron durumları + envanter.
    Görev bağlamı (uçuş → köprü/sysid eşlemesi) için GET /api/field/tasks/{id}/live kullanılır."""
    snap = drone_hub.snapshot()
    drones = db.rows(conn.execute('SELECT id, code, name, model, protocol, status FROM drone_drones WHERE active = 1 ORDER BY code'))
    return {**snap, 'drones': drones, 'can_command': drone_hub.can_command(user),
            'sessions': db.rows(conn.execute(
                '''SELECT s.id, s.bridge_id, b.name AS bridge_name, s.started_at, s.packets, s.last_seen
                   FROM drone_bridge_sessions s JOIN drone_bridges b ON b.id = s.bridge_id WHERE s.ended_at IS NULL ORDER BY s.id DESC'''))}


@router.post('/live/cmd')
async def live_cmd(body: CmdIn, user=Depends(live_user)):
    """Tarayıcı WebSocket yerine REST ile komut (aynı yetki: field.live yazma + Pilot/Admin rolü; audit)."""
    try:
        return await drone_hub.send_command(user, body.bridge_id, body.sysid, body.name, body.params)
    except RuntimeError as e:
        raise HTTPException(400, str(e))


@router.get('/sessions')
def list_sessions(limit: int = 100, user=Depends(live_user), conn=db.DB):
    rows = db.rows(conn.execute(
        '''SELECT s.*, b.name AS bridge_name, u.full_name AS started_by_name, d.code AS drone_code FROM drone_bridge_sessions s
           JOIN drone_bridges b ON b.id = s.bridge_id LEFT JOIN users u ON u.id = s.started_by LEFT JOIN drone_drones d ON d.id = s.drone_id
           ORDER BY s.id DESC LIMIT ?''', (max(1, min(limit, 500)),)))
    for r in rows:
        r['status_text'] = SESSION_STATUS.get(r['status'], r['status'])
    return rows


# ---------------- Rota merkezleri ve rotalar ----------------
@router.get('/centers')
def list_centers(user=Depends(routes_user), conn=db.DB):
    return db.rows(conn.execute(
        '''SELECT c.*, loc.name AS location_name, (SELECT COUNT(*) FROM drone_routes r WHERE r.center_id = c.id) AS route_count
           FROM drone_route_centers c LEFT JOIN field_locations loc ON loc.id = c.location_id ORDER BY c.active DESC, c.name COLLATE NOCASE'''))


@router.post('/centers')
def add_center(body: CenterIn, user=Depends(routes_user), conn=db.DB):
    name = _clean(body.name, 120)
    if not name:
        raise HTTPException(400, 'Merkez adı gerekli')
    _latlon(body.lat, body.lon)
    if conn.execute('SELECT 1 FROM drone_route_centers WHERE name = ? COLLATE NOCASE', (name,)).fetchone():
        raise HTTPException(400, 'Bu adda merkez var')
    cur = conn.execute('INSERT INTO drone_route_centers (name, lat, lon, alt, location_id, note, active, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                       (name, body.lat, body.lon, body.alt, body.location_id, _clean(body.note, 1000), int(body.active), user['id'], db.now()))
    db.audit(conn, user['id'], 'Rota merkezi ekledi', 'drone_center', cur.lastrowid, name)
    return {'id': cur.lastrowid}


@router.put('/centers/{cid}')
def update_center(cid: int, body: CenterIn, user=Depends(routes_user), conn=db.DB):
    if not conn.execute('SELECT 1 FROM drone_route_centers WHERE id = ?', (cid,)).fetchone():
        raise HTTPException(404, 'Merkez bulunamadı')
    name = _clean(body.name, 120)
    if not name:
        raise HTTPException(400, 'Merkez adı gerekli')
    _latlon(body.lat, body.lon)
    if conn.execute('SELECT 1 FROM drone_route_centers WHERE name = ? COLLATE NOCASE AND id != ?', (name, cid)).fetchone():
        raise HTTPException(400, 'Bu adda merkez var')
    conn.execute('UPDATE drone_route_centers SET name = ?, lat = ?, lon = ?, alt = ?, location_id = ?, note = ?, active = ? WHERE id = ?',
                 (name, body.lat, body.lon, body.alt, body.location_id, _clean(body.note, 1000), int(body.active), cid))
    db.audit(conn, user['id'], 'Rota merkezi güncelledi', 'drone_center', cid, name)
    return {'ok': True}


@router.delete('/centers/{cid}')
def delete_center(cid: int, user=Depends(routes_user), conn=db.DB):
    old = db.row(conn.execute('SELECT * FROM drone_route_centers WHERE id = ?', (cid,)))
    if not old:
        raise HTTPException(404, 'Merkez bulunamadı')
    conn.execute('DELETE FROM drone_route_centers WHERE id = ?', (cid,))   # rotaların center_id NULL olur
    db.audit(conn, user['id'], 'Rota merkezi sildi', 'drone_center', cid, old['name'])
    return {'ok': True}


def _route_rows(conn, where='1=1', args=()):
    rows = db.rows(conn.execute(
        f'''SELECT r.*, c.name AS center_name, u.full_name AS created_by_name,
                   (SELECT COUNT(*) FROM drone_waypoints w WHERE w.route_id = r.id) AS wp_count
            FROM drone_routes r LEFT JOIN drone_route_centers c ON c.id = r.center_id LEFT JOIN users u ON u.id = r.created_by
            WHERE {where} ORDER BY r.active DESC, r.name COLLATE NOCASE''', args))
    for r in rows:
        r['kind_text'] = ROUTE_KINDS.get(r['kind'], r['kind'])
    return rows


def _waypoints(conn, rid):
    return db.rows(conn.execute('SELECT * FROM drone_waypoints WHERE route_id = ? ORDER BY ord', (rid,)))


def _check_route(conn, body):
    if body.kind not in ROUTE_KINDS:
        raise HTTPException(400, 'Geçersiz rota türü')
    if body.center_id and not conn.execute('SELECT 1 FROM drone_route_centers WHERE id = ?', (body.center_id,)).fetchone():
        raise HTTPException(400, 'Merkez bulunamadı')
    if len(body.waypoints) > 500:
        raise HTTPException(400, 'En çok 500 ara nokta')
    for w in body.waypoints:
        _latlon(w.lat, w.lon)
        if w.action not in WP_ACTIONS:
            raise HTTPException(400, 'Geçersiz ara nokta eylemi')


def _save_waypoints(conn, rid, wps):
    conn.execute('DELETE FROM drone_waypoints WHERE route_id = ?', (rid,))
    conn.executemany('INSERT INTO drone_waypoints (route_id, ord, lat, lon, alt, action, hold_s, note) VALUES (?,?,?,?,?,?,?,?)',
                     [(rid, i + 1, w.lat, w.lon, w.alt, w.action, w.hold_s, _clean(w.note, 200)) for i, w in enumerate(wps)])


@router.get('/routes')
def list_routes(center_id: Optional[int] = None, user=Depends(routes_user), conn=db.DB):
    return _route_rows(conn, 'r.center_id = ?', (center_id,)) if center_id else _route_rows(conn)


@router.get('/routes/{rid}')
def get_route(rid: int, user=Depends(routes_user), conn=db.DB):
    rows = _route_rows(conn, 'r.id = ?', (rid,))
    if not rows:
        raise HTTPException(404, 'Rota bulunamadı')
    r = rows[0]
    r['waypoints'] = _waypoints(conn, rid)
    return r


@router.post('/routes')
def add_route(body: RouteIn, user=Depends(routes_user), conn=db.DB):
    name = _clean(body.name, 120)
    if not name:
        raise HTTPException(400, 'Rota adı gerekli')
    _check_route(conn, body)
    cur = conn.execute(
        '''INSERT INTO drone_routes (center_id, name, kind, cruise_alt, cruise_speed, note, active, created_by, created_at)
           VALUES (?,?,?,?,?,?,?,?,?)''',
        (body.center_id, name, body.kind, body.cruise_alt, body.cruise_speed, _clean(body.note, 1000), int(body.active), user['id'], db.now()))
    _save_waypoints(conn, cur.lastrowid, body.waypoints)
    db.audit(conn, user['id'], 'Rota ekledi', 'drone_route', cur.lastrowid, f'{name} ({len(body.waypoints)} nokta)')
    return {'id': cur.lastrowid}


@router.put('/routes/{rid}')
def update_route(rid: int, body: RouteIn, user=Depends(routes_user), conn=db.DB):
    if not conn.execute('SELECT 1 FROM drone_routes WHERE id = ?', (rid,)).fetchone():
        raise HTTPException(404, 'Rota bulunamadı')
    name = _clean(body.name, 120)
    if not name:
        raise HTTPException(400, 'Rota adı gerekli')
    _check_route(conn, body)
    conn.execute('''UPDATE drone_routes SET center_id = ?, name = ?, kind = ?, cruise_alt = ?, cruise_speed = ?, note = ?, active = ?, updated_at = ?
                    WHERE id = ?''',
                 (body.center_id, name, body.kind, body.cruise_alt, body.cruise_speed, _clean(body.note, 1000), int(body.active), db.now(), rid))
    _save_waypoints(conn, rid, body.waypoints)
    db.audit(conn, user['id'], 'Rota güncelledi', 'drone_route', rid, f'{name} ({len(body.waypoints)} nokta)')
    return {'ok': True}


@router.delete('/routes/{rid}')
def delete_route(rid: int, user=Depends(routes_user), conn=db.DB):
    old = db.row(conn.execute('SELECT * FROM drone_routes WHERE id = ?', (rid,)))
    if not old:
        raise HTTPException(404, 'Rota bulunamadı')
    conn.execute('DELETE FROM drone_routes WHERE id = ?', (rid,))   # ara noktalar CASCADE
    db.audit(conn, user['id'], 'Rota sildi', 'drone_route', rid, old['name'])
    return {'ok': True}


@router.get('/routes/{rid}/mission')
def route_mission(rid: int, user=Depends(routes_user), conn=db.DB):
    """Rotayı MAVLink MISSION_ITEM_INT listesine çevirir (köprüye mission_upload komutunun 'items' parametresi).
    Çerçeve MAV_FRAME_GLOBAL_RELATIVE_ALT_INT (6); 0. öğe ev konumu yerine ilk nokta (ArduPilot ev noktasını kendi ekler)."""
    r = get_route(rid, user, conn)
    cmd = {'waypoint': 16, 'loiter': 19, 'takeoff': 22, 'land': 21, 'rtl': 20}   # MAV_CMD_NAV_*: WAYPOINT, LOITER_TIME, TAKEOFF, LAND, RETURN_TO_LAUNCH
    items = []
    wps = r['waypoints']
    # GÖKTUNGU rota mekanizması: rotanın İLK öğesi TAKEOFF'tur (irtifa = ilk noktanın irtifası, en az 2 m). "Rotayı başlat"
    # ARM + AUTO yapar, kalkışı ArduPilot bu öğeyle kendisi yapar. Kullanıcı ilk noktayı zaten 'takeoff' yaptıysa eklenmez.
    auto_takeoff = bool(wps) and wps[0]['action'] != 'takeoff'
    if auto_takeoff:
        a0 = wps[0]['alt'] if wps[0]['alt'] is not None else (r['cruise_alt'] or 100)
        items.append({'seq': 0, 'frame': 6, 'command': 22, 'current': 1, 'autocontinue': 1, 'param1': 0.0, 'param2': 0.0, 'param3': 0.0,
                      'param4': 0.0, 'x': 0, 'y': 0, 'z': float(max(2.0, a0)), 'mission_type': 0})
    for w in wps:
        i = len(items)
        alt = w['alt'] if w['alt'] is not None else (r['cruise_alt'] or 100)
        items.append({'seq': i, 'frame': 6, 'command': cmd[w['action']], 'current': 1 if i == 0 else 0, 'autocontinue': 1,
                      'param1': float(w['hold_s'] or 0), 'param2': 0.0, 'param3': 0.0, 'param4': 0.0,
                      'x': int(round(w['lat'] * 1e7)), 'y': int(round(w['lon'] * 1e7)), 'z': float(alt), 'mission_type': 0})
    if r['kind'] == 'loop' and len(wps) > 1:   # döngü: son noktadan ilk ROTA noktasına (kalkış öğesine değil) DO_JUMP (177) sonsuz tekrar
        items.append({'seq': len(items), 'frame': 2, 'command': 177, 'current': 0, 'autocontinue': 1,
                      'param1': 1.0 if auto_takeoff else 0.0, 'param2': -1.0, 'param3': 0.0, 'param4': 0.0, 'x': 0, 'y': 0, 'z': 0.0, 'mission_type': 0})
    return {'route_id': rid, 'name': r['name'], 'items': items, 'cruise_speed': r['cruise_speed'], 'auto_takeoff': auto_takeoff}


# ---------------- Canlı Yayın (RTMP alımı → herkese açık izleme linki; app/live_rtmp.py) ----------------
# Yetki: Dron Kameraları ('drone.cameras'). Yayın anahtarı yalnız yazma izni olanlara döner (RTMP adresi içinde).
def _stream_out(r, request, yazabilir):
    from .. import live_rtmp
    host = _req_host(request)
    out = {k: r[k] for k in ('id', 'name', 'drone_id', 'note', 'active', 'last_live_at', 'last_end_at', 'total_seconds', 'total_bytes', 'created_at')}
    out['active'] = bool(out['active'])
    out['drone_name'] = r.get('drone_name')
    out['drone_code'] = r.get('drone_code')
    out['watch_url'] = f"https://{host}/yayin/{r['token']}"
    out['status'] = live_rtmp.durum(r['id'])
    if yazabilir:
        key = live_rtmp.anahtar_coz(r)
        out['rtmp_url'] = live_rtmp.rtmp_adresi(key, host) if key else None
        out['last_ip'] = r.get('last_ip')
    return out


def _stream_rows(conn, where='1=1', args=()):
    return db.rows(conn.execute(f"""SELECT s.*, d.name AS drone_name, d.code AS drone_code FROM drone_streams s
                                    LEFT JOIN drone_drones d ON d.id = s.drone_id WHERE {where} ORDER BY s.active DESC, s.name COLLATE NOCASE, s.id""", args))


def _stream_write(user):
    return 'drone.cameras' in user.get('write_modules', user['modules'])


@router.get('/streams')
def list_streams(request: Request, user=Depends(cameras_user), conn=db.DB):
    from .. import live_rtmp
    yaz = _stream_write(user)
    return {'ingest': {'enabled': live_rtmp.etkin(), 'listening': live_rtmp.dinliyor(), 'host': bool(live_rtmp.HOST), 'ffmpeg': bool(live_rtmp.ffmpeg_yolu())},
            'streams': [_stream_out(r, request, yaz) for r in _stream_rows(conn)]}


def _stream_check(conn, body):
    name = _clean(body.name, 80)
    if not name:
        raise HTTPException(400, 'Yayın adı gerekli')
    if body.drone_id and not conn.execute('SELECT 1 FROM drone_drones WHERE id = ?', (body.drone_id,)).fetchone():
        raise HTTPException(400, 'Dron bulunamadı')
    return name


@router.post('/streams')
def add_stream(body: StreamIn, request: Request, user=Depends(cameras_user), conn=db.DB):
    from .. import cameras, live_rtmp
    name = _stream_check(conn, body)
    if conn.execute('SELECT COUNT(*) FROM drone_streams').fetchone()[0] >= 200:
        raise HTTPException(400, 'En çok 200 yayın kaydı tanımlanabilir')
    key = live_rtmp.yeni_anahtar()
    cur = conn.execute('INSERT INTO drone_streams (name, key_enc, key_hash, token, drone_id, note, active, created_by, created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                       (name, cameras.encrypt(key), live_rtmp.anahtar_ozeti(key), live_rtmp.yeni_belirtec(), body.drone_id, _clean(body.note, 500),
                        int(body.active), user['id'], db.now()))
    db.audit(conn, user['id'], 'Canlı yayın kaydı ekledi', 'drone_stream', cur.lastrowid, name)
    return _stream_out(_stream_rows(conn, 's.id = ?', (cur.lastrowid,))[0], request, True)


@router.put('/streams/{sid}')
async def update_stream(sid: int, body: StreamIn, request: Request, user=Depends(cameras_user), conn=db.DB):
    from .. import live_rtmp
    if not conn.execute('SELECT 1 FROM drone_streams WHERE id = ?', (sid,)).fetchone():
        raise HTTPException(404, 'Yayın kaydı bulunamadı')
    name = _stream_check(conn, body)
    conn.execute('UPDATE drone_streams SET name = ?, drone_id = ?, note = ?, active = ?, updated_at = ? WHERE id = ?',
                 (name, body.drone_id, _clean(body.note, 500), int(body.active), db.now(), sid))
    db.audit(conn, user['id'], 'Canlı yayın kaydını güncelledi', 'drone_stream', sid, name)
    conn.commit()
    live_rtmp.belirtec_unut()
    if not body.active:
        await live_rtmp.yayini_kes(sid)
    return _stream_out(_stream_rows(conn, 's.id = ?', (sid,))[0], request, True)


@router.post('/streams/{sid}/rekey')
async def rekey_stream(sid: int, request: Request, what: str = 'key', user=Depends(cameras_user), conn=db.DB):
    """what=key: yeni yayın anahtarı (kumandadaki RTMP adresi değişir; süren yayın düşer) · what=link: yeni izleme linki (eski link geçersiz)."""
    from .. import cameras, live_rtmp
    r = db.row(conn.execute('SELECT id, name FROM drone_streams WHERE id = ?', (sid,)))
    if not r:
        raise HTTPException(404, 'Yayın kaydı bulunamadı')
    if what == 'link':
        conn.execute('UPDATE drone_streams SET token = ?, updated_at = ? WHERE id = ?', (live_rtmp.yeni_belirtec(), db.now(), sid))
        db.audit(conn, user['id'], 'Canlı yayın izleme linkini yeniledi', 'drone_stream', sid, r['name'])
    else:
        key = live_rtmp.yeni_anahtar()
        conn.execute('UPDATE drone_streams SET key_enc = ?, key_hash = ?, updated_at = ? WHERE id = ?', (cameras.encrypt(key), live_rtmp.anahtar_ozeti(key), db.now(), sid))
        db.audit(conn, user['id'], 'Canlı yayın anahtarını yeniledi', 'drone_stream', sid, r['name'])
    conn.commit()
    live_rtmp.belirtec_unut()
    if what != 'link':
        await live_rtmp.yayini_kes(sid)
    return _stream_out(_stream_rows(conn, 's.id = ?', (sid,))[0], request, True)


@router.delete('/streams/{sid}')
async def delete_stream(sid: int, user=Depends(cameras_user), conn=db.DB):
    from .. import live_rtmp
    r = db.row(conn.execute('SELECT id, name FROM drone_streams WHERE id = ?', (sid,)))
    if not r:
        raise HTTPException(404, 'Yayın kaydı bulunamadı')
    conn.execute('DELETE FROM drone_streams WHERE id = ?', (sid,))
    db.audit(conn, user['id'], 'Canlı yayın kaydını sildi', 'drone_stream', sid, r['name'])
    conn.commit()
    live_rtmp.belirtec_unut()
    await live_rtmp.yayini_kes(sid)
    return {'ok': True}
