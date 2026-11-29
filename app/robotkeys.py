"""Robot (makine) erişim anahtarı deposu — /api/robot/v1 uçlarının kimliği (docs/robot-api.md).

Fabrikada gezen robot (ROBODİ) kullanıcı oturumu AÇMAZ; isteklerine `Authorization: Bearer <anahtar>` koyar.
Anahtar yalnız bu uçlarda geçerlidir: oturum çerezi yerine kullanılamaz, ajan (/ws/agent) kimliği de DEĞİLDİR —
bu yüzden ajan anahtarlarının deposundan (app/agentkeys.py) ayrı tutulur.

Depo app_kv['robot_keys'] içinde JSON:
    {"robot": {"sha256": "<anahtarın özeti>", "scopes": ["robot:read"], "created_at": "...", "last_used_at": "..."}}

Anahtarın KENDİSİ saklanmaz (yalnız SHA-256 özeti): veritabanı ya da yedeği ele geçse anahtar çıkarılamaz. Düz
metin yalnız üretildiği anda bir kez döner. Anahtar 256 bit rastgele olduğundan özet için tuz / yavaş işlev gerekmez.
"""
import hashlib
import hmac
import json
import secrets
from datetime import datetime

from . import db

KV_KEY = 'robot_keys'
SLOT = 'robot'            # şimdilik tek robot kimliği
PREFIX = 'hgr_'           # anahtar öneki: günlükte / ayarda türü ayırt edilsin
SCOPE_READ = 'robot:read'
# Kapsamlar. robot:write (tabla değişimi onayı, sıradaki işi başlatma) BİLEREK yok: robota kol takılana dek açılmaz.
SCOPES = (SCOPE_READ,)
_TOUCH_SECONDS = 60       # last_used_at en sık bu aralıkla yazılır (robot 15 sn'de bir yoklar)


def _digest(key):
    return hashlib.sha256((key or '').encode()).hexdigest()


def _load(conn):
    row = conn.execute('SELECT v FROM app_kv WHERE k = ?', (KV_KEY,)).fetchone()
    try:
        data = json.loads(row[0]) if row else {}
    except (ValueError, TypeError):
        data = {}
    return data if isinstance(data, dict) else {}


def _save(conn, data):
    conn.execute('INSERT OR REPLACE INTO app_kv (k, v) VALUES (?, ?)', (KV_KEY, json.dumps(data)))


def status(conn):
    """Panel için durum; anahtar ya da özeti asla dönmez."""
    it = _load(conn).get(SLOT) or {}
    return {'key_set': bool(it.get('sha256')), 'scopes': list(it.get('scopes') or []),
            'created_at': it.get('created_at'), 'last_used_at': it.get('last_used_at')}


def gen_key(conn):
    """Yeni anahtar üretir, yalnız özetini saklar ve DÜZ metni döndürür (bir kez gösterilir). Eski anahtar geçersiz olur."""
    key = PREFIX + secrets.token_urlsafe(32)
    data = _load(conn)
    data[SLOT] = {'sha256': _digest(key), 'scopes': list(SCOPES), 'created_at': db.now(), 'last_used_at': None}
    _save(conn, data)
    return key


def revoke(conn):
    """Anahtarı iptal eder; True = iptal edilecek anahtar vardı."""
    data = _load(conn)
    had = bool((data.get(SLOT) or {}).get('sha256'))
    data.pop(SLOT, None)
    _save(conn, data)
    return had


def verify(conn, key):
    """Anahtar geçerliyse kapsam listesi, değilse None. Karşılaştırma sabit zamanlıdır."""
    it = _load(conn).get(SLOT) or {}
    if not key or not it.get('sha256') or not hmac.compare_digest(_digest(key), it['sha256']):
        return None
    return [s for s in (it.get('scopes') or []) if s in SCOPES]


def touch(conn):
    """Son kullanım zamanını yazar (en sık _TOUCH_SECONDS'ta bir; her yoklamada veritabanına yazılmaz)."""
    data = _load(conn)
    it = data.get(SLOT)
    if not it:
        return
    now = db.now()
    try:
        fresh = it.get('last_used_at') and \
            (datetime.fromisoformat(now) - datetime.fromisoformat(it['last_used_at'])).total_seconds() < _TOUCH_SECONDS
    except ValueError:
        fresh = False
    if not fresh:
        it['last_used_at'] = now
        _save(conn, data)
