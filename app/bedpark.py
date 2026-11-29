"""Baskı sonu tabla konumu (docs/robot-api.md §7): robot tablayı her yazıcıdan AYNI yükseklikte alabilsin.

K2 Plus'ta Z ekseni tabladır (Z büyüdükçe tabla aşağı iner, kafa yukarıda sabittir). Baskı bitince tablayı yazıcının
END_PRINT makrosu bırakır ve yer parçaya göre değişir: alçak parçada Z ≈ 175 mm, yüksek parçada son katmanın birkaç
mm altı. Bu modül açıkken HEPGO, yazıcıya gönderdiği G-code'un SONUNA (END_PRINT'ten sonra) tek bir mutlak tabla
hareketi ekler; sunucudaki dosya ve yazıcının makroları değişmez, süren baskılar etkilenmez.

Kural (tabla hiçbir zaman parçayı kafaya doğru kaldırmaz):
    parça yüksekliği + CLEARANCE <= park_z  → tabla park_z'ye gider (robot alabilir)
    değilse, parça yüksekliği <= bottom_z    → tabla bottom_z'ye (en alta) iner (robot alamaz, insan alır)
    yükseklik bilinmiyor / dosya K2 Plus için dilimlenmemiş / ayar kapalı / yazıcı listede değil → ek YAPILMAZ

Ayar app_kv['bed_park'] içinde JSON: {"enabled": false, "park_z": 310, "bottom_z": 350, "printer_ids": []}.
VARSAYILAN KAPALIDIR: üretimdeki yazıcıların fiziksel davranışını değiştirdiği için yalnız MASTER açar; printer_ids
doluysa yalnız o yazıcılara uygulanır (önce tek yazıcıda denemek için), boşsa tümüne.
"""
import json

from . import db

KV_KEY = 'bed_park'
MODEL = 'K2 Plus'      # Z sınırları bu modele göredir; başka model için dilimlenmiş dosyaya ek yapılmaz
Z_LIMIT = 360.0        # yazıcının yazılım hareket sınırı ([stepper_z] position_max)
Z_PRINT_MAX = 350.0    # basılabilir yükseklik; END_PRINT makrosunun kullandığı üst sınır
PARK_MIN = 50.0
CLEARANCE = 5.0        # mm: park konumunda parçanın üstü ile kafa arasında kalması gereken en az boşluk
FEED = 600             # mm/dk — makronun kendi Z hızıyla aynı
DEFAULTS = {'enabled': False, 'park_z': 310.0, 'bottom_z': Z_PRINT_MAX, 'printer_ids': []}


def load(conn):
    row = conn.execute('SELECT v FROM app_kv WHERE k = ?', (KV_KEY,)).fetchone()
    try:
        data = json.loads(row[0]) if row else {}
    except (ValueError, TypeError):
        data = {}
    cfg = dict(DEFAULTS)
    if isinstance(data, dict):
        cfg.update({k: data[k] for k in DEFAULTS if k in data})
    return cfg


def save(conn, enabled, park_z, bottom_z, printer_ids):
    """Doğrulayıp kaydeder; geçersiz değerde ValueError (iletisi kullanıcıya gösterilir)."""
    try:
        park_z, bottom_z = round(float(park_z), 1), round(float(bottom_z), 1)
    except (TypeError, ValueError):
        raise ValueError('Tabla konumları sayı olmalıdır (mm)') from None
    if not PARK_MIN <= park_z <= bottom_z:
        raise ValueError(f'Hedef konum {PARK_MIN:g} mm ile en alt konum arasında olmalıdır')
    if bottom_z > Z_LIMIT:
        raise ValueError(f'En alt konum yazıcının hareket sınırını ({Z_LIMIT:g} mm) aşamaz')
    cfg = {'enabled': bool(enabled), 'park_z': park_z, 'bottom_z': bottom_z,
           'printer_ids': sorted({int(i) for i in printer_ids or []})}
    conn.execute('INSERT OR REPLACE INTO app_kv (k, v) VALUES (?, ?)', (KV_KEY, json.dumps(cfg)))
    return cfg


def plan(cfg, printer_id, meta):
    """Bu gönderimde tablanın bırakılacağı yer: {'z': mm, 'robot_ok': bool} ya da None (ek yapılmaz).
    meta: gcode.parse() sonucu — 'max_z' parça yüksekliği, 'printer' dosyanın dilimlendiği model."""
    if not cfg.get('enabled'):
        return None
    if cfg.get('printer_ids') and printer_id not in cfg['printer_ids']:
        return None
    if MODEL not in (meta.get('printer') or ''):
        return None
    height = meta.get('max_z')
    if not height or height <= 0:
        return None   # yükseklik bilinmiyor: tablayı parçaya doğru kaldırma riski alınmaz
    if height + CLEARANCE <= cfg['park_z']:
        return {'z': cfg['park_z'], 'robot_ok': True}
    if height <= cfg['bottom_z']:
        return {'z': cfg['bottom_z'], 'robot_ok': False}
    return None


def tail(p):
    """Dosyanın sonuna eklenecek G-code (bayt). Baştaki satır sonu, son satırı yeni satırla bitmeyen dosya içindir."""
    if not p:
        return b''
    why = 'robot alabilir' if p['robot_ok'] else 'parça yüksek: en alt, insan alır'
    return (f'\n; HEPGO: baskı sonu tabla konumu ({why})\nG90\nG1 Z{p["z"]:g} F{FEED}\n').encode()


def for_send(printer_id, path):
    """Gönderim anında karar: (plan ya da None, eklenecek baytlar)."""
    from . import gcode
    with db.connect() as conn:
        cfg = load(conn)
    if not cfg['enabled']:
        return None, b''
    p = plan(cfg, printer_id, gcode.parse(path)[0])
    return p, tail(p)
