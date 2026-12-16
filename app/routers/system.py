"""Alt durum çubuğu (aktif kullanıcı sayısı, sunucu durumu) ve sesle yazdırma (dikte).

Dikte: metin kutusundaki mikrofon düğmesiyle kaydedilen kısa ses bu sunucudaki Whisper ile metne çevrilir
(ses dışarı gönderilmez, kaydedilmez; geçici dosya hemen silinir).
"""
import json
import tempfile
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from typing import Optional
from pydantic import BaseModel

from .. import auth, config, db, document_media, policy, sysstat
from .admin import ONLINE_WINDOW

router = APIRouter(prefix='/api/system')

import re as _re
import subprocess as _sp
import time as _time

_ver = {'v': None, 't': 0.0}
# Yeni sunucu: system-level `hepgo-*` servisleri + cloudflared (eski `caymaz*` --user servisleri değil).
_SVC_RE = _re.compile(r'^(hepgo-[a-z0-9-]+|cloudflared)\.service$')
_RESTARTABLE_RE = _re.compile(r'^hepgo-[a-z0-9-]+\.service$')   # tünel (cloudflared) web'den yeniden başlatılamaz: tüm erişimi düşürür
_SVC_LABELS = {
    'hepgo-caymaz.service': 'Ana Uygulama (GÖKKUBBE)', 'hepgo-turkbey.service': 'Türkbey Uygulaması',
    'hepgo-merkez.service': 'Merkez', 'hepgo-veilox.service': 'Veilox (hepgo.com)',
    'cloudflared.service': 'Cloudflare Tüneli',
}


def _is_sysadmin(user):
    return auth.ADMIN in user['roles'] or user.get('master')


@router.get('/agent')
def agent_status(user=Depends(auth.current_user)):
    """Dağıtık mod durumu: fabrika ajanı bağlı mı + ping gidiş-dönüş. Yalnızca Sistem Yöneticisi / MASTER."""
    if not auth.sys_ok(user):
        raise HTTPException(403, 'Bu bilgi yalnızca sistem yöneticisine açıktır')
    import time
    from .. import config, agent_hub, devices
    out = {'mode': config.AGENT_MODE}
    if config.AGENT_MODE != 'remote':
        out['online'] = True
        out['detail'] = 'Yerel mod: cihazlar bu makinede (ajan gerekmez).'
        return out
    out['online'] = agent_hub.online()
    out['info'] = agent_hub.status()
    if out['online']:
        try:
            t = time.time()
            devices.call_sync('ping', timeout=8)
            out['ping'] = {'ok': True, 'ms': round((time.time() - t) * 1000)}
        except Exception as e:   # noqa: BLE001
            out['ping'] = {'ok': False, 'error': str(e)}
    return out


@router.get('/services')
def services(user=Depends(auth.current_user)):
    """Sistem servisleri (systemd --user) ve durumları. Yalnızca Sistem Yöneticisi / MASTER."""
    if not auth.sys_ok(user):
        raise HTTPException(403, 'Bu bilgi yalnızca sistem yöneticisine açıktır')
    try:
        out = _sp.run(['systemctl', 'list-units', '--type=service', '--all', '--plain', '--no-legend', 'hepgo-*', 'cloudflared.service'],
                      capture_output=True, text=True, timeout=8).stdout
    except Exception as e:
        raise HTTPException(500, f'Servisler okunamadı: {e}')
    rows = []
    for line in out.splitlines():
        p = line.split()
        if not p:
            continue
        name = p[0]
        active = p[2] if len(p) > 2 else '?'
        sub = p[3] if len(p) > 3 else ''
        rows.append({'name': name, 'label': _SVC_LABELS.get(name, name), 'active': active, 'sub': sub,
                     'running': sub in ('running', 'waiting'), 'restartable': False})   # web'den servis yeniden başlatma kapalı
    return rows


@router.get('/security')
def get_security(user=Depends(auth.current_user), conn=db.DB):
    """Güvenlik / şifre kuralları (Program Ayarları → Güvenlik). Yalnızca Sistem Yöneticisi / MASTER."""
    if not auth.sys_ok(user, 'security'):
        raise HTTPException(403, 'Bu ayarlar yalnızca sistem yöneticisine açıktır')
    return {'policy': policy.get(conn), 'defaults': policy.DEFAULTS}


@router.put('/security')
def put_security(body: dict = None, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'security', True):
        raise HTTPException(403, 'Yetkiniz yok')
    saved = policy.save(conn, body or {})
    db.audit(conn, user['id'], 'Güvenlik / şifre kurallarını güncelledi', 'settings', None)
    return {'policy': saved}


@router.get('/ai-usage')
def ai_usage(user=Depends(auth.current_user), conn=db.DB):
    """Yapay zeka (maskot) token kullanımı ve kişiye özel aylık kotalar. Yalnızca Sistem Yöneticisi / MASTER."""
    if not auth.sys_ok(user, 'ai'):
        raise HTTPException(403, 'Bu bilgi yalnızca sistem yöneticisine açıktır')
    from . import assistant
    cfg = assistant._quota_cfg(conn)
    ym = assistant._month()
    rows = db.rows(conn.execute(
        '''SELECT u.id, u.full_name, u.username, u.photo,
                  IFNULL(SUM(CASE WHEN a.ym = ? THEN a.in_tokens + a.out_tokens END), 0) AS used_month,
                  IFNULL(SUM(a.in_tokens + a.out_tokens), 0) AS used_total
           FROM users u LEFT JOIN ai_usage a ON a.user_id = u.id
           WHERE u.deleted_at IS NULL AND u.active = 1
           GROUP BY u.id ORDER BY used_month DESC, u.full_name''', (ym,)))
    for r in rows:
        r['quota'] = assistant._quota_for(cfg, r['id'])
        r['custom'] = str(r['id']) in cfg['users']
    return {'month': ym, 'default': cfg['default'], 'model': config.AI_MODEL, 'enabled': bool(config.AI_API_KEY), 'users': rows}


@router.get('/ai-usage/{uid}')
def ai_usage_user(uid: int, user=Depends(auth.current_user), conn=db.DB):
    """Bir kullanıcının token geçmişi: bu ay / toplam, son 30 gün (günlük) ve son 12 ay (aylık)."""
    if not auth.sys_ok(user, 'ai'):
        raise HTTPException(403, 'Bu bilgi yalnızca sistem yöneticisine açıktır')
    from . import assistant
    u = db.row(conn.execute('SELECT id, full_name, username, photo FROM users WHERE id = ?', (uid,)))
    if not u:
        raise HTTPException(404, 'Kullanıcı bulunamadı')
    ym = assistant._month()
    tot = db.row(conn.execute(
        '''SELECT IFNULL(SUM(in_tokens), 0) AS in_total, IFNULL(SUM(out_tokens), 0) AS out_total, COUNT(*) AS calls,
                  IFNULL(SUM(CASE WHEN ym = ? THEN in_tokens + out_tokens END), 0) AS month,
                  IFNULL(SUM(CASE WHEN ym = ? THEN 1 END), 0) AS month_calls,
                  MIN(at) AS first_at, MAX(at) AS last_at
           FROM ai_usage WHERE user_id = ?''', (ym, ym, uid)))
    daily = db.rows(conn.execute(
        '''SELECT substr(at, 1, 10) AS d, SUM(in_tokens) AS i, SUM(out_tokens) AS o, COUNT(*) AS n
           FROM ai_usage WHERE user_id = ? AND at >= date('now', 'localtime', '-29 days')
           GROUP BY d ORDER BY d''', (uid,)))
    monthly = db.rows(conn.execute(
        '''SELECT ym AS d, SUM(in_tokens) AS i, SUM(out_tokens) AS o, COUNT(*) AS n
           FROM ai_usage WHERE user_id = ? GROUP BY ym ORDER BY ym DESC LIMIT 12''', (uid,)))[::-1]
    cfg = assistant._quota_cfg(conn)
    return {'user': u, 'month': ym, 'quota': assistant._quota_for(cfg, uid),
            'total': tot['in_total'] + tot['out_total'], **tot, 'daily': daily, 'monthly': monthly}


@router.get('/integrations')
def get_integrations(user=Depends(auth.current_user), conn=db.DB):
    """Entegrasyon ayarları (Claude API, Mikro ERP, Google, genel). Gizli değerler asla dönmez."""
    if not auth.sys_ok(user, 'integrations'):
        raise HTTPException(403, 'Bu ayarlar yalnızca sistem yöneticisine açıktır')
    from .. import integrations
    return {'groups': integrations.view(conn)}


@router.get('/integrations/catalog')
def get_integrations_catalog(user=Depends(auth.current_user), conn=db.DB):
    """Birleşik entegrasyon kataloğu: konu-bazlı tüm entegrasyonlar + her biri için eklendi/bağlı/indirilebilir/
    lisans durumu. "Entegrasyon Ekle" akışı ve eklenmiş entegrasyon listesi bunu kullanır. Ortak domain de döner."""
    if not auth.sys_ok(user, 'integrations'):
        raise HTTPException(403, 'Bu ayarlar yalnızca sistem yöneticisine açıktır')
    from .. import agent_hub, agentkeys, integrations
    dom = agentkeys.domain(conn)
    return {'topics': [{'key': k, 'label': l} for k, l in integrations.TOPICS],
            'items': integrations.catalog(conn),
            'domain': dom, 'central_url': agentkeys.central_url(dom),
            'agent_online': agent_hub.online(), 'mode': config.AGENT_MODE,
            'master': bool(user.get('master'))}


# ---------- Modül Yönetimi (Program Ayarları › master): seçmeli modülleri aç/kapat ----------
@router.get('/modules')
def get_modules(user=Depends(auth.current_user), conn=db.DB):
    """Firmanın sahip olduğu modüller + tier (zorunlu/seçmeli) + açık/kapalı durumu.
    Merkez-only (central) modüller burada görünmez (onları Veilox yöneticisi açar)."""
    if not _is_sysadmin(user):
        raise HTTPException(403, 'Bu ayarlar yalnızca sistem yöneticisine açıktır')
    from .. import modules_tier
    owned = set(config.MODULES) if config.MODULES is not None else None   # None = tümü (merkez kısıt yok)
    row = conn.execute("SELECT v FROM app_kv WHERE k = 'modules.disabled'").fetchone()
    off = set(json.loads(row[0])) if row and row[0] else set()
    out = []
    for key in sorted(modules_tier.REQUIRED | modules_tier.OPTIONAL):
        if owned is not None and key not in owned:
            continue   # merkez bu modülü firmaya vermemiş → yönetilemez
        t = modules_tier.tier(key)
        out.append({'key': key, 'tier': t, 'enabled': (t == 'required') or (key not in off)})
    return {'modules': out}


class ModulesIn(BaseModel):
    disabled: list = []


@router.put('/modules')
def put_modules(body: ModulesIn, user=Depends(auth.current_user), conn=db.DB):
    """Yalnız SEÇMELİ (optional) modüller kapatılabilir; zorunlu/merkez modüller yok sayılır."""
    if not _is_sysadmin(user):
        raise HTTPException(403, 'Bu ayarlar yalnızca sistem yöneticisine açıktır')
    from .. import modules_tier
    off = sorted({k for k in (body.disabled or []) if modules_tier.tier(k) == 'optional'})
    conn.execute("INSERT OR REPLACE INTO app_kv (k, v) VALUES ('modules.disabled', ?)", (json.dumps(off),))
    conn.commit()
    return {'ok': True, 'disabled': off}


class IntegAddIn(BaseModel):
    integ: str


@router.post('/integrations/add')
def add_integration(body: IntegAddIn, user=Depends(auth.current_user), conn=db.DB):
    """Bir entegrasyonu firmanın listesine ekler (gri / bağlı değil olarak başlar)."""
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import integrations
    try:
        lst = integrations.add_integration(conn, body.integ)
    except ValueError as e:
        raise HTTPException(404, str(e))
    conn.commit()
    db.audit(conn, user['id'], f'Entegrasyon ekledi: {body.integ}', 'settings', None, body.integ)
    return {'added': lst}


@router.post('/integrations/remove')
def remove_integration(body: IntegAddIn, user=Depends(auth.current_user), conn=db.DB):
    """Bir entegrasyonu firmanın listesinden çıkarır (ayarlar/anahtar silinmez; yalnız listeden kaldırılır)."""
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import integrations
    lst = integrations.remove_integration(conn, body.integ)
    conn.commit()
    db.audit(conn, user['id'], f'Entegrasyonu listeden kaldırdı: {body.integ}', 'settings', None, body.integ)
    return {'added': lst}


@router.get('/speech')
def get_speech(user=Depends(auth.current_user), conn=db.DB):
    """Modül Ayarları: konuşma tanımanın modül bazında açık/kapalı durumu (+ entegrasyon çalışıyor mu)."""
    if not (auth.sys_ok(user, 'modules') or auth.sys_ok(user, 'integrations')):
        raise HTTPException(403, 'Bu ayarlar yalnızca sistem yöneticisine açıktır')
    from .. import speech
    return speech.view(conn)


class SpeechIn(BaseModel):
    on: bool


@router.put('/speech/{feature}')
def put_speech(feature: str, body: SpeechIn, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'modules', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import speech
    try:
        speech.set_flag(conn, feature, body.on)
    except KeyError:
        raise HTTPException(404, 'Bilinmeyen özellik')
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.audit(conn, user['id'], f"Konuşma tanıma {'açtı' if body.on else 'kapattı'}", 'speech', None, feature)
    conn.commit()
    return speech.view(conn)


class IntegrationIn(BaseModel):
    values: dict = {}
    clear: list = []


@router.put('/integrations/{group}')
def put_integrations(group: str, body: IntegrationIn, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import integrations
    try:
        changed = integrations.save(conn, group, body.values, body.clear)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if changed:   # değerler loglanmaz, yalnızca hangi alanların değiştiği
        db.audit(conn, user['id'], f'Entegrasyon ayarlarını güncelledi: {integrations.GROUPS[group]["title"]} ({", ".join(changed)})', 'settings', None)
    if group == 'nvr':
        conn.commit()
        _push_face_config(conn)   # NVR kimlik bilgilerini fabrika yüz-tanıma servisine aktar
    return {'groups': integrations.view(conn), 'changed': changed}


# --- Firma Kimliği: logo (tenant'a özel; UPLOAD_DIR'de saklanır, /api/system/brand/logo ile sunulur) ---
# Logo /static'e YAZILMAZ (üç tenant /static'i paylaşır); her tenant'ın kendi UPLOAD_DIR'ine yüklenir.
BRAND_KV = 'brand'
_BRAND_LOGO_EXT = {'.png', '.jpg', '.jpeg', '.webp', '.svg', '.gif'}


def _brand(conn):
    row = conn.execute('SELECT v FROM app_kv WHERE k = ?', (BRAND_KV,)).fetchone()
    try:
        return json.loads(row[0]) if row else {}
    except (ValueError, TypeError):
        return {}


def brand_logo_url(conn):
    """/api/meta için: saklı firma logosu varsa önbellek-kırıcılı URL, yoksa None (istemci varsayılana düşer).
    Yüklü logo (app_kv) yoksa kurulumda konan firma logosuna (BRAND_DIR/img/logo.png) düşer."""
    b = _brand(conn)
    if b.get('logo'):
        return f"/api/system/brand/logo?v={b.get('ts', 0)}"
    if config.BRAND_DIR:
        p = config.BRAND_DIR / 'img' / 'logo.png'
        if p.is_file():
            return f"/api/system/brand/logo?v={int(p.stat().st_mtime)}"
    return None


@router.get('/brand/logo')
def get_brand_logo(conn=db.DB):
    """Firma logosu — giriş ekranı dahil her yerde kullanıldığı için herkese açık (oturum gerekmez)."""
    from fastapi.responses import FileResponse
    from .. import files
    rel = _brand(conn).get('logo')
    if rel and '..' not in rel:
        path = config.UPLOAD_DIR / rel
        if path.is_file():
            return FileResponse(path, headers=files._headers(path))
    if config.BRAND_DIR:   # kurulumda konan firma logosu (BRAND_DIR/img/logo.png)
        p = config.BRAND_DIR / 'img' / 'logo.png'
        if p.is_file():
            return FileResponse(p, headers=files._headers(p))
    raise HTTPException(404)


_og_cache = {}   # kaynak anahtarı → PNG bayt


def _og_sources(conn):
    """Önizleme görseli için aday logo dosyaları (öncelik sırasıyla): yüklenen firma logosu, kurulum logosu, beyaz etikette depo logosu, HEPGO simgesi."""
    out = []
    rel = _brand(conn).get('logo')
    if rel and '..' not in rel and (config.UPLOAD_DIR / rel).is_file():
        out.append(config.UPLOAD_DIR / rel)
    if config.BRAND_DIR and (config.BRAND_DIR / 'img' / 'logo.png').is_file():
        out.append(config.BRAND_DIR / 'img' / 'logo.png')
    if config.WHITE_LABEL and (config.STATIC_DIR / 'img' / 'logo.png').is_file():
        out.append(config.STATIC_DIR / 'img' / 'logo.png')
    out.append(config.STATIC_DIR / 'icons' / 'icon-512.png')
    return out


def og_image_bytes(conn, size=640):
    """Bağlantı önizlemesi (WhatsApp / iMessage / Slack og:image) için kare PNG: beyaz zemin, firma logosu ortada.
    SVG logo yalnız cairosvg varsa çevrilir; yoksa sıradaki PNG kaynağa düşülür (önizleme araçları SVG göstermez)."""
    import io
    from PIL import Image
    for src in _og_sources(conn):
        key = (str(src), src.stat().st_mtime_ns, size)
        if key in _og_cache:
            return _og_cache[key]
        try:
            if src.suffix.lower() == '.svg' or src.read_bytes()[:5].lstrip().lower().startswith(b'<svg') or b'<svg' in src.read_bytes()[:400]:
                try:
                    import cairosvg
                    raw = cairosvg.svg2png(url=str(src), output_width=size * 2)
                    logo = Image.open(io.BytesIO(raw)).convert('RGBA')
                except Exception:   # noqa: BLE001 — cairosvg yok ya da SVG çevrilemedi → sıradaki kaynak
                    continue
            else:
                logo = Image.open(src).convert('RGBA')
        except Exception:   # noqa: BLE001
            continue
        canvas = Image.new('RGBA', (size, size), (255, 255, 255, 255))
        box = int(size * 0.72)
        logo.thumbnail((box, box), Image.LANCZOS)
        canvas.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
        buf = io.BytesIO()
        canvas.convert('RGB').save(buf, 'PNG', optimize=True)
        _og_cache.clear(); _og_cache[key] = buf.getvalue()
        return _og_cache[key]
    return None


@router.get('/brand/og.png')
def get_brand_og(conn=db.DB):
    """Bağlantı önizleme görseli (herkese açık): firma logosu beyaz kare zeminde PNG."""
    from fastapi.responses import Response
    data = og_image_bytes(conn)
    if not data:
        raise HTTPException(404)
    return Response(data, media_type='image/png', headers={'Cache-Control': 'public, max-age=3600'})


@router.post('/brand/logo')
async def upload_brand_logo(file: UploadFile, user=Depends(auth.current_user), conn=db.DB):
    """Firma logosu yükle (yalnızca Sistem Yöneticisi / MASTER). Tenant'ın UPLOAD_DIR'ine yazılır."""
    if not _is_sysadmin(user):
        raise HTTPException(403, 'Bu ayar yalnızca sistem yöneticisine açıktır')
    from .. import files
    ext = Path(file.filename or '').suffix.lower()
    if ext not in _BRAND_LOGO_EXT:
        raise HTTPException(400, 'Logo PNG, JPG, WEBP, SVG veya GIF olmalı')
    ctype = (file.content_type or '').lower()
    if ctype and not (ctype.startswith('image/') or ctype == 'application/octet-stream'):
        raise HTTPException(400, 'Geçersiz dosya türü (resim olmalı)')
    path = await files.save_upload('brand', file)   # 'brand/<rastgele>.<ext>'
    ts = int(_time.time())
    old = _brand(conn).get('logo')

    def write():
        conn.execute('INSERT OR REPLACE INTO app_kv (k, v) VALUES (?, ?)',
                     (BRAND_KV, json.dumps({'logo': path, 'ts': ts})))
        db.audit(conn, user['id'], 'Firma logosunu güncelledi', 'settings', None)
        conn.commit()
        if old and old != path and '..' not in old:   # eski logo dosyasını temizle
            (config.UPLOAD_DIR / old).unlink(missing_ok=True)
    await run_in_threadpool(write)
    return {'logo_url': f'/api/system/brand/logo?v={ts}'}


@router.delete('/brand/logo')
def delete_brand_logo(user=Depends(auth.current_user), conn=db.DB):
    """Yüklenen firma logosunu kaldır; arayüz varsayılan logoya döner."""
    if not _is_sysadmin(user):
        raise HTTPException(403, 'Yetkiniz yok')
    old = _brand(conn).get('logo')
    conn.execute('DELETE FROM app_kv WHERE k = ?', (BRAND_KV,))
    db.audit(conn, user['id'], 'Firma logosunu kaldırdı', 'settings', None)
    conn.commit()
    if old and '..' not in old:
        (config.UPLOAD_DIR / old).unlink(missing_ok=True)
    return {'logo_url': None}


@router.get('/sync')
def sync_status(user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'integrations'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import sync
    return {'sync': sync.status(conn)}


class SyncCfgIn(BaseModel):
    enabled: Optional[bool] = None
    interval: Optional[int] = None


@router.put('/sync/{group}')
def set_sync(group: str, body: SyncCfgIn, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import sync
    try:
        sync.set_config(conn, group, body.enabled, body.interval)
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.audit(conn, user['id'], f'Otomatik senkronizasyon ayarı: {group}', 'settings', None,
             f"açık={body.enabled} aralık={body.interval}")
    return {'sync': sync.status(conn)}


@router.post('/sync/{group}/run')
async def run_sync(group: str, user=Depends(auth.current_user)):
    from fastapi.concurrency import run_in_threadpool
    from .. import sync
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    if group not in sync.JOBS:
        raise HTTPException(404, 'Bilinmeyen entegrasyon')
    ok, msg = await run_in_threadpool(sync.run, group)
    return {'ok': ok, 'message': msg}


def _push_face_config(conn):
    """NVR/kanal/vardiya/eğitim ayarını fabrika yüz-tanıma servisine aktarır (en iyi çaba; fabrika kapalıysa sessiz)."""
    try:
        from .. import facebridge
        facebridge.push(conn)
    except Exception:   # noqa: BLE001 — fabrika çevrimdışıysa istek yine de başarılı
        pass


@router.post('/integrations/{group}/test')
def test_integration(group: str, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    import time as _t
    from .. import integration_health, integrations
    t0 = _t.monotonic()
    ok, msg = integrations.test(group)
    latency = int((_t.monotonic() - t0) * 1000)
    if group in integration_health.CHECKED:   # elle deneme de sağlık durumunu (gecikme + geçmiş dahil) günceller
        if any(g['key'] == group and g['configured'] for g in integrations.view(conn)):
            integration_health.record(conn, group, ok, msg, latency_ms=latency)
        else:
            integration_health.forget(conn, group)
    return {'ok': ok, 'message': msg, 'latency_ms': latency}


@router.get('/integration-load')
def integration_load(user=Depends(auth.current_user)):
    """Firmaya ÖZEL kaynak kullanımı: entegrasyon süreçlerinin (camera_service/agent/…) CPU/GPU/RAM payı.
    Paylaşımlı makinede makinenin tamamı DEĞİL, yalnız firmanın kendi yükü. Uzak modda fabrika ajanından gelir."""
    if not auth.sys_ok(user, 'integrations'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import config, sysstat
    if config.AGENT_MODE == 'remote':
        from .. import devices
        try:
            return devices.call_sync('firmstat', timeout=8)
        except Exception as e:   # noqa: BLE001
            return {'unavailable': str(e)}
    return sysstat.firm_load()


class EnabledIn(BaseModel):
    enabled: bool


@router.put('/integrations/{group}/enabled')
def put_integration_enabled(group: str, body: EnabledIn, user=Depends(auth.current_user), conn=db.DB):
    """Entegrasyonu AÇ/KAPAT. Kapalıyken denetlenmez (çevrimdışı uyarısı vermez), uygulama kullanmaz ve
    ajan-bağımlı olanlarda (ör. kameralar) ilgili worker işi bırakır."""
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import integrations, integration_health
    if group not in {g[0] if isinstance(g, tuple) else g for g in integrations.CATALOG_KEYS}:
        raise HTTPException(404, 'Bilinmeyen entegrasyon')
    on = integrations.set_enabled(conn, group, body.enabled)
    if not on:
        integration_health.forget(conn, group)   # kapalı → eski durum/uyarı hemen temizlensin
    db.audit(conn, user['id'], f'Entegrasyon {"açıldı" if on else "kapatıldı"}: {group}', 'settings', None, None)
    conn.commit()
    return {'enabled': on}


class IntervalIn(BaseModel):
    seconds: int


@router.put('/integrations/{group}/interval')
def put_integration_interval(group: str, body: IntervalIn, user=Depends(auth.current_user), conn=db.DB):
    """Entegrasyonun ne sıklıkla denetleneceği (varsayılan 5 dk, en az 30 sn)."""
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import integration_health
    try:
        integration_health.set_interval(conn, group, body.seconds)
    except KeyError:
        raise HTTPException(404, 'Bu entegrasyon denetlenmiyor')
    except ValueError as e:
        raise HTTPException(400, str(e))
    db.audit(conn, user['id'], f'Entegrasyon denetim aralığı: {group}', 'settings', None, f'{body.seconds} sn')
    conn.commit()
    return {'interval': body.seconds}


# --- Ajan-tabanlı (indirilebilir) ürünler: anahtar + lisans + indirme. Her entegrasyonun detayından kullanılır. YALNIZCA MASTER ---
# Her ajan-tabanlı entegrasyon ayrı bir üründür: kendi API anahtarı, kendi lisansı ve kendi kurulum dosyası.
# Depo app_kv['agent_integrations']'tedir (app/agentkeys.py). agent_hub kimlik/op yönlendirmesi DEĞİŞMEZ (Aşama 2).
_AGENT_PLATFORMS = {'windows': 'exe', 'linux': 'sh'}


def _agent_item(conn, integ):
    for it in agentkeys_all(conn)['items']:
        if it['integ'] == integ:
            return it
    return None


def agentkeys_all(conn):
    from .. import agentkeys
    return agentkeys.get_all(conn)


def _agent_dist_path(integ, platform):
    ext = _AGENT_PLATFORMS[platform]
    return config.BASE_DIR / 'agent-dist' / integ / f'hepgo-{integ}-setup-{platform}.{ext}'


@router.get('/integrations/agent')
def agent_integrations(user=Depends(auth.current_user), conn=db.DB):
    """Ajan-tabanlı entegrasyonların durumu: ortak domain, merkez adresi, ajan bağlı mı + her ürün için
    lisans/anahtar/indirme durumu. Yalnızca sistem sahibine (MASTER)."""
    if not user.get('master'):
        raise HTTPException(403, 'Bu bilgi yalnızca sistem sahibine (MASTER) açıktır')
    from .. import agent_hub, agentkeys
    data = agentkeys.get_all(conn)
    items = []
    for it in data['items']:
        integ = it['integ']
        items.append({**it, 'central_url': data['central_url'],
                      'downloads': {p: f'/api/system/integrations/agent/{integ}/download/{p}' for p in _AGENT_PLATFORMS},
                      'has_installer': {p: _agent_dist_path(integ, p).is_file() for p in _AGENT_PLATFORMS}})
    return {'domain': data['domain'], 'central_url': data['central_url'],
            'agent_online': agent_hub.online(), 'mode': config.AGENT_MODE, 'items': items}


@router.post('/integrations/agent/{integ}/genkey')
def agent_genkey(integ: str, user=Depends(auth.current_user), conn=db.DB):
    """Entegrasyon için yeni gizli anahtar üretir ve DÜZ metni bir kez döndürür (bir daha gösterilmez)."""
    if not user.get('master'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import agentkeys
    try:
        key = agentkeys.gen_key(conn, integ)
    except ValueError as e:
        raise HTTPException(404, str(e))
    db.audit(conn, user['id'], f'Fabrika entegrasyonu için API anahtarı üretti: {agentkeys.INTEGRATIONS[integ]["title"]}', 'settings', None, integ)
    return {'integ': integ, 'key': key, 'central_url': agentkeys.central_url(agentkeys.domain(conn))}


class AgentLicenseIn(BaseModel):
    enabled: bool


@router.post('/integrations/agent/{integ}/license')
def agent_license(integ: str, body: AgentLicenseIn, user=Depends(auth.current_user), conn=db.DB):
    """Lisans (satış / etkinleştirme) bayrağını açar/kapatır."""
    if not user.get('master'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import agentkeys
    try:
        enabled = agentkeys.set_enabled(conn, integ, body.enabled)
    except ValueError as e:
        raise HTTPException(404, str(e))
    db.audit(conn, user['id'],
             f'Fabrika entegrasyonu lisansını {"açtı" if enabled else "kapattı"}: {agentkeys.INTEGRATIONS[integ]["title"]}',
             'settings', None, integ)
    return {'integ': integ, 'licensed': enabled}


class AgentDomainIn(BaseModel):
    domain: str = ''


@router.put('/integrations/agent/domain')
def agent_domain(body: AgentDomainIn, user=Depends(auth.current_user), conn=db.DB):
    """Ortak domaini saklar (şema ayıklanır); merkez WebSocket adresi bundan türetilir."""
    if not user.get('master'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import agentkeys
    dom = agentkeys.set_domain(conn, body.domain)
    db.audit(conn, user['id'], 'Fabrika entegrasyonları domainini güncelledi', 'settings', None, dom)
    return {'domain': dom, 'central_url': agentkeys.central_url(dom)}


@router.get('/integrations/agent/{integ}/download/{platform}')
def agent_download(integ: str, platform: str, user=Depends(auth.current_user), conn=db.DB):
    """Entegrasyonun kurulum dosyasını indirir. Anahtar üretilmiş olmalı (key_set) + MASTER.
    Kurulum dosyaları Aşama 3'te üretilir; henüz yoksa 404."""
    from fastapi.responses import FileResponse
    if not user.get('master'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import agentkeys
    if integ not in agentkeys.INTEGRATIONS:
        raise HTTPException(404, 'Bilinmeyen entegrasyon')
    if platform not in _AGENT_PLATFORMS:
        raise HTTPException(404, 'Bilinmeyen platform')
    it = _agent_item(conn, integ)
    if not it or not it['key_set']:
        raise HTTPException(400, 'Önce bu entegrasyon için bir API anahtarı üretin')
    path = _agent_dist_path(integ, platform)
    if not path.is_file():
        raise HTTPException(404, 'Kurulum dosyası henüz hazır değil')
    return FileResponse(path, filename=path.name, media_type='application/octet-stream')


# --- NVR: kanal listesi + yüz tanıma ayarı + GPU kapasitesi + canlı grafik ---
@router.get('/nvr/channels')
def nvr_channels(user=Depends(auth.current_user), conn=db.DB):
    """NVR kanalları (yüz-tanıma ayarıyla) + GPU kapasitesi + vardiya. Yalnızca sistem yöneticisine."""
    if not auth.sys_ok(user, 'integrations'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import nvr, shifts
    cfg = nvr.channel_config(conn)
    return {'channels': cfg['channels'], 'ok': cfg['ok'], 'error': cfg.get('error'),
            'gpu': nvr.gpu_capacity(conn), 'shift': shifts.get(conn)}


class NvrChannelsIn(BaseModel):
    channels: list = []


@router.put('/nvr/channels')
def put_nvr_channels(body: NvrChannelsIn, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import nvr
    try:
        n = nvr.save_channel_config(conn, body.channels)
        nvr.sync_cameras(conn)   # yüz tanıma açık kanalları kamera listesine köprüle
    except (ValueError, KeyError, TypeError) as e:
        raise HTTPException(400, f'Geçersiz kanal ayarı: {e}')
    conn.commit()
    _push_face_config(conn)   # ayarları fabrika yüz-tanıma servisine aktar
    active = len(nvr.active_channels(conn))
    db.audit(conn, user['id'], f'NVR kanal yüz-tanıma ayarı güncellendi ({active} kanal açık)', 'settings', None)
    return {'saved': n, 'active': active, 'gpu': nvr.gpu_capacity(conn)}


class NvrCapacityIn(BaseModel):
    manual_max: Optional[int] = None


@router.put('/nvr/capacity')
def put_nvr_capacity(body: NvrCapacityIn, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import nvr
    cap = nvr.save_capacity(conn, body.manual_max)
    conn.commit()
    return {'gpu': cap}


@router.get('/nvr/facerec')
def get_facerec(user=Depends(auth.current_user), conn=db.DB):
    """Yüz tanıma hassasiyeti (eşik + en küçük yüz). Düşük eşik = daha çok yüz yakalar (daha çok yanlış olabilir)."""
    if not auth.sys_ok(user, 'integrations'):
        raise HTTPException(403, 'Yetkiniz yok')
    row = conn.execute("SELECT v FROM app_kv WHERE k = 'facerec_config'").fetchone()
    cfg = json.loads(row[0]) if row else {}
    return {'score': cfg.get('score', 0.6), 'min_face': cfg.get('min_face', 36)}


class FacerecIn(BaseModel):
    score: float = 0.6
    min_face: int = 36


@router.put('/nvr/facerec')
def put_facerec(body: FacerecIn, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    score = round(max(0.1, min(0.99, body.score)), 2)
    min_face = max(16, min(240, body.min_face))
    conn.execute("INSERT OR REPLACE INTO app_kv (k, v) VALUES ('facerec_config', ?)",
                 (json.dumps({'score': score, 'min_face': min_face}),))
    conn.commit()
    _push_face_config(conn)   # fabrika tanıma servisine aktar (anında geçerli)
    db.audit(conn, user['id'], 'Yüz tanıma hassasiyeti güncellendi', 'settings', None, f'eşik={score} min={min_face}')
    return {'score': score, 'min_face': min_face}


# ---- Canlı Sistem (Yönetim › Canlı Sistem): merkez sunucu + fabrika (ASUS GX10) CPU / RAM / GPU / ağ, saniyelik tarih
_live_factory_cache = {'t': 0.0, 'snap': None}


@router.get('/live')
def live_system(since: int = 0, factory_since: int = 0, user=Depends(auth.current_user)):
    """Yalnız Sistem Yöneticisi. central: bu sunucu (sysstat); factory: ajanın sysstat'ı (uzak modda; 2 sn önbellek,
    ajan yoksa 'unavailable'). since/factory_since: bu zamandan (epoch sn) sonraki tarih noktaları."""
    if not auth.sys_ok(user):
        raise HTTPException(403, 'Yetkiniz yok')
    import time as _t
    central = sysstat.snapshot()
    central['history'] = [p for p in central.get('history', []) if p.get('t', 0) > since]
    factory = None
    if config.AGENT_MODE == 'remote':
        now = _t.monotonic()
        if _live_factory_cache['snap'] is None or now - _live_factory_cache['t'] > 2:
            from .. import devices
            try:
                snap = devices.call_sync('sysstat', timeout=4)
            except Exception as e:   # noqa: BLE001
                snap = {'history': [], 'unavailable': str(e)}
            _live_factory_cache.update(t=now, snap=snap)
        factory = dict(_live_factory_cache['snap'])
        factory['history'] = [p for p in factory.get('history', []) if p.get('t', 0) > factory_since]
    return {'at': _t.time(), 'central': central, 'factory': factory, 'remote': config.AGENT_MODE == 'remote'}


@router.get('/nvr/stat')
def nvr_stat(user=Depends(auth.current_user)):
    """NVR'ın çalıştığı fabrika makinesinin canlı CPU/GPU/RAM grafiği (yüz-tanıma yükü)."""
    if not auth.sys_ok(user, 'integrations'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import devices
    if config.AGENT_MODE == 'remote':
        try:
            snap = devices.call_sync('sysstat', timeout=8)
            snap['host'] = 'factory'
        except Exception as e:   # noqa: BLE001
            return {'history': [], 'unavailable': str(e)}
    else:
        snap = sysstat.snapshot()
    return snap


@router.get('/nvr/snapshot/{channel}')
def nvr_snapshot(channel: int, sub: int = 1, user=Depends(auth.current_user)):
    """Bir NVR kanalından anlık canlı kare (JPEG). Tarayıcı bunu kısa aralıklarla yenileyerek canlı izler."""
    if not auth.sys_ok(user, 'integrations'):
        raise HTTPException(403, 'Yetkiniz yok')
    from fastapi import Response
    from .. import nvr
    try:
        r = nvr.snapshot(channel, sub=bool(sub))
    except Exception as e:   # noqa: BLE001
        raise HTTPException(503, f'Kamera karesi alınamadı: {e}')
    if not r.get('ok'):
        raise HTTPException(503, r.get('error') or 'Kare alınamadı')
    import base64 as _b64
    return Response(content=_b64.b64decode(r['jpg']), media_type='image/jpeg',
                    headers={'Cache-Control': 'no-store'})


@router.get('/shift')
def get_shift(user=Depends(auth.current_user), conn=db.DB):
    """Fabrika vardiyası (gündüz/gece saatleri, 24s). Genel ayar."""
    from .. import shifts
    return {'shift': shifts.get(conn)}


class ShiftIn(BaseModel):
    day: Optional[list] = None
    night: Optional[list] = None


@router.put('/shift')
def put_shift(body: ShiftIn, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'integrations', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import shifts
    try:
        cur = shifts.save(conn, body.day, body.night)
    except ValueError as e:
        raise HTTPException(400, str(e))
    conn.commit()
    _push_face_config(conn)   # vardiyayı fabrika yüz-tanıma servisine aktar
    db.audit(conn, user['id'], 'Fabrika vardiya ayarı güncellendi', 'settings', None,
             f"gündüz={cur['day']} gece={cur['night']}")
    return {'shift': cur}


class AiQuotaIn(BaseModel):
    default: int = 0
    users: dict = {}


@router.put('/ai-quota')
def set_ai_quota(body: AiQuotaIn, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'ai', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from . import assistant
    users = {}
    for k, v in (body.users or {}).items():
        try:
            n = max(0, int(v))
        except (TypeError, ValueError):
            continue
        if n > 0:   # 0/boş = kişiye özel kota yok (varsayılana döner)
            users[str(int(k))] = n
    data = {'default': max(0, int(body.default or 0)), 'users': users}
    conn.execute('INSERT OR REPLACE INTO app_kv (k, v) VALUES (?, ?)', (assistant.QUOTA_KEY, json.dumps(data)))
    db.audit(conn, user['id'], 'Yapay zeka kotalarını güncelledi', 'settings', None)
    return {'ok': True, **data}


@router.get('/ai-changes')
def ai_changes(user=Depends(auth.current_user), conn=db.DB):
    """Yapay zekanın önerdiği kayıt değişiklikleri (onay bekleyen + son kararlar). Yalnızca Sistem Yöneticisi / MASTER."""
    if not auth.sys_ok(user, 'ai_changes'):
        raise HTTPException(403, 'Bu bilgi yalnızca sistem yöneticisine açıktır')
    rows = db.rows(conn.execute(
        '''SELECT r.id, r.user_id, u.full_name AS user_name, r.summary, r.sql, r.status, r.created_at,
                  r.decided_at, r.note, r.affected, r.preview, du.full_name AS decided_by_name
           FROM ai_change_requests r JOIN users u ON u.id = r.user_id
           LEFT JOIN users du ON du.id = r.decided_by
           ORDER BY (r.status = 'BEKLIYOR') DESC, r.id DESC LIMIT 100'''))
    return {'items': rows, 'pending': sum(1 for r in rows if r['status'] == 'BEKLIYOR')}


def _requester(conn, uid):
    """İsteği yapan kullanıcının yetki bağlamı (yazma bu kullanıcının tablo yetkisiyle sınırlanır)."""
    u = db.row(conn.execute('SELECT id, username FROM users WHERE id = ?', (uid,)))
    if not u:
        return None
    roles = auth.user_roles(conn, uid)
    u['roles'] = roles
    u['master'] = auth.is_master(u['username'])
    u['modules'] = [*auth.MODULE_ROLES.keys()] if u['master'] else auth.allowed_modules(roles)
    return u


class DecideIn(BaseModel):
    note: str = ''


@router.post('/ai-changes/{cid}/approve')
def approve_change(cid: int, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'ai_changes', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import ai_query
    r = db.row(conn.execute("SELECT * FROM ai_change_requests WHERE id = ? AND status = 'BEKLIYOR'", (cid,)))
    if not r:
        raise HTTPException(404, 'Bekleyen talep bulunamadı')
    req = _requester(conn, r['user_id'])
    if not req:
        raise HTTPException(400, 'Talebi yapan kullanıcı bulunamadı')
    res = ai_query.run_write(req, r['sql'])
    now = db.now()
    if res.get('ok'):
        conn.execute("UPDATE ai_change_requests SET status = 'ONAYLANDI', decided_by = ?, decided_at = ?, affected = ? WHERE id = ?",
                     (user['id'], now, res['affected'], cid))
        db.audit(conn, user['id'], 'Yapay zeka değişikliğini onayladı ve uyguladı', 'ai_change', cid, r['summary'][:200])
        out = {'ok': True, 'affected': res['affected']}
    else:
        note = 'Yetki reddedildi (kullanıcının tablo yetkisi yok).' if res.get('denied') else res.get('error', 'Bilinmeyen hata')
        conn.execute("UPDATE ai_change_requests SET status = 'HATA', decided_by = ?, decided_at = ?, note = ? WHERE id = ?",
                     (user['id'], now, note, cid))
        out = {'ok': False, 'error': note}
    conn.commit()
    return out


@router.post('/ai-changes/{cid}/preview')
def preview_change(cid: int, user=Depends(auth.current_user), conn=db.DB):
    """Onaydan önce ön deneme: SQL çalıştırılıp geri alınır; kaç satır etkileneceği ya da hata döner."""
    if not auth.sys_ok(user, 'ai_changes', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import ai_query
    r = db.row(conn.execute('SELECT * FROM ai_change_requests WHERE id = ?', (cid,)))
    if not r:
        raise HTTPException(404, 'Talep bulunamadı')
    req = _requester(conn, r['user_id'])
    if not req:
        raise HTTPException(400, 'Talebi yapan kullanıcı bulunamadı')
    res = ai_query.run_write(req, r['sql'], dry_run=True)
    if res.get('ok'):
        return {'ok': True, 'affected': res['affected'], 'each': res['each']}
    return {'ok': False, 'error': 'Yetki reddedildi (kullanıcının tablo yetkisi yok).' if res.get('denied') else res.get('error')}


class EditSqlIn(BaseModel):
    sql: str


@router.put('/ai-changes/{cid}')
def edit_change(cid: int, body: EditSqlIn, user=Depends(auth.current_user), conn=db.DB):
    """Yönetici bekleyen ya da hata almış talebin SQL'ini düzeltir; ön denemeden geçerse yeniden onay bekler."""
    if not auth.sys_ok(user, 'ai_changes', True):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import ai_query
    r = db.row(conn.execute("SELECT * FROM ai_change_requests WHERE id = ? AND status IN ('BEKLIYOR', 'HATA')", (cid,)))
    if not r:
        raise HTTPException(404, 'Düzenlenebilir talep bulunamadı')
    req = _requester(conn, r['user_id'])
    sql = (body.sql or '').strip()[:8000]
    res = ai_query.run_write(req, sql, dry_run=True)
    if not res.get('ok'):
        raise HTTPException(400, 'Ön deneme başarısız: ' + ('yetki reddedildi' if res.get('denied') else res.get('error', 'hata')))
    conn.execute("UPDATE ai_change_requests SET sql = ?, status = 'BEKLIYOR', note = NULL, decided_by = NULL, decided_at = NULL, "
                 "preview = ? WHERE id = ?", (sql, json.dumps({'affected': res['affected'], 'each': res['each']}), cid))
    db.audit(conn, user['id'], 'Yapay zeka talebinin SQL\'ini düzenledi', 'ai_change', cid, r['summary'][:200])
    return {'ok': True, 'affected': res['affected']}


@router.post('/ai-changes/{cid}/reject')
def reject_change(cid: int, body: DecideIn = None, user=Depends(auth.current_user), conn=db.DB):
    if not auth.sys_ok(user, 'ai_changes', True):
        raise HTTPException(403, 'Yetkiniz yok')
    r = conn.execute("SELECT user_id, summary FROM ai_change_requests WHERE id = ? AND status = 'BEKLIYOR'", (cid,)).fetchone()
    if not r:
        raise HTTPException(404, 'Bekleyen talep bulunamadı')
    conn.execute("UPDATE ai_change_requests SET status = 'RED', decided_by = ?, decided_at = ?, note = ? WHERE id = ?",
                 (user['id'], db.now(), (body.note if body else '') or 'Reddedildi', cid))
    db.audit(conn, user['id'], 'Yapay zeka değişikliğini reddetti', 'ai_change', cid, r[1][:200])
    return {'ok': True}


@router.post('/services/{name}/restart')
def restart_service(name: str, user=Depends(auth.current_user)):
    # Web'den servis yeniden başlatma KAPALI (kullanıcı kararı): servisler ssh/root ile yönetilir.
    raise HTTPException(403, 'Servis yeniden başlatma bu arayüzden kapalıdır; sunucu yöneticisi tarafından yapılır')


def app_version():
    """İstemci arayüz sürümü: static (js/css) dosyalarının en yeni değişiklik zamanı. Değişince istemci 'yeni sürüm' uyarısı gösterir."""
    now = _time.time()
    if _ver['v'] is None or now - _ver['t'] > 15:
        latest = 0.0
        for sub in ('js', 'css'):
            d = config.BASE_DIR / 'static' / sub
            if d.exists():
                for p in d.rglob('*'):
                    if p.is_file():
                        latest = max(latest, p.stat().st_mtime)
        _ver['v'] = str(int(latest))
        _ver['t'] = now
    return _ver['v']
DICTATE_MAX = 30 * 1024 * 1024   # ~ 10 dk sıkıştırılmış ses
DICTATE_EXT = {'.webm', '.ogg', '.oga', '.opus', '.mp4', '.m4a', '.mp3', '.wav', '.aac'}


@router.post('/dictate')
async def dictate(file: UploadFile, lang: str = 'tr', user=Depends(auth.current_user)):
    """Sesle yazdırma: kayıt → düz metin (varsayılan dil Türkçe)."""
    from .. import speech
    if not speech.enabled('dictation'):
        raise HTTPException(503, 'Sesle yazdırma kapalı (Program Ayarları › Entegrasyonlar / Modül Ayarları › Sesle Yazdırma)')
    ext = Path(file.filename or 'a.webm').suffix.lower() or '.webm'
    if ext not in DICTATE_EXT:
        raise HTTPException(400, 'Desteklenmeyen ses biçimi')
    if lang not in ('tr', 'en', 'de', 'fr', 'es', 'ar', 'ru', 'auto'):
        raise HTTPException(400, 'Geçersiz dil')
    data = await file.read(DICTATE_MAX + 1)
    if len(data) > DICTATE_MAX:
        raise HTTPException(400, 'Kayıt çok uzun')
    if not data:
        raise HTTPException(400, 'Kayıt boş')

    def run():
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f'dikte{ext}'
            path.write_bytes(data)
            try:
                return document_media.transcribe(path, lang=lang, stamps=False)
            except Exception as exc:
                raise HTTPException(400, 'Ses çözülemedi; kaydı yeniden deneyin') from exc

    text, seconds = await run_in_threadpool(run)
    return {'text': text, 'seconds': round(seconds or 0, 1)}


@router.get('/status')
def status(since: int = 0, user=Depends(auth.current_user), conn=db.DB):
    now = datetime.now()
    rows = conn.execute(
        '''SELECT id, IFNULL(json_extract(prefs, '$.settings.privacy.hide_online'), 0) FROM users WHERE active = 1 AND last_seen >= ? AND EXISTS (
               SELECT 1 FROM sessions s WHERE s.user_id = users.id AND s.expires_at > ?)''',
        ((now - ONLINE_WINDOW).isoformat(timespec='seconds'), now.isoformat(timespec='seconds'))).fetchall()
    active = len(rows)
    admin = auth.ADMIN in user['roles']
    # Çevrimiçi olan / ayrılan kullanıcı sesi için kimlikler (kendisi ve çevrimiçi durumunu gizleyenler hariç; yönetici hepsini görür)
    online_ids = sorted(r[0] for r in rows if r[0] != user['id'] and (admin or not r[1]))
    from .. import changelog, config
    out = {'active_users': active, 'online_ids': online_ids, 'build': app_version(), 'version': changelog.VERSION}
    # Sunucu grafikleri (CPU/GPU/RAM/disk) YALNIZCA sistem yöneticisine. Merkez sunucu bilgisi sıradan kullanıcıya gösterilmez.
    # Uzak modda (merkez bulutta) merkez sunucu DEĞİL, entegrasyonun çalıştığı FABRİKA makinesinin grafikleri gösterilir.
    if auth.sys_ok(user):
        if config.AGENT_MODE == 'remote':
            from .. import devices
            try:
                snap = devices.call_sync('sysstat', timeout=8)
                snap['host'] = 'factory'
            except Exception as e:   # noqa: BLE001
                snap = {'history': [], 'unavailable': str(e)}
        else:
            snap = sysstat.snapshot()
        snap['history'] = [p for p in snap.get('history', []) if p.get('t', 0) > since]
        out.update(snap)
    return out


# --- Transfer İzleme (canlı yükleme / indirme) — YALNIZCA MASTER ---
# Toplu bir aktarım geçmişte yukarı bağlantıyı doyurup fabrika ajanını çevrimdışı bırakmıştı; MASTER buradan
# tüm kullanıcıların anlık aktarımlarını görür ve kaçak bir YÜKLEMEYİ durdurabilir (indirmeler durdurulamaz).
# Kapsam: bu işlem (tenant) — her tenant kendi işleminde kendi aktarımlarını izler.
@router.get('/transfers')
def transfers_snapshot(user=Depends(auth.current_user)):
    if not user.get('master'):
        raise HTTPException(403, 'Bu bilgi yalnızca sistem sahibine (MASTER) açıktır')
    from .. import transfers
    return transfers.snapshot()


@router.post('/transfers/{tid}/stop')
def transfers_stop(tid: str, user=Depends(auth.current_user)):
    if not user.get('master'):
        raise HTTPException(403, 'Yetkiniz yok')
    from .. import transfers
    effective = transfers.cancel(tid)
    with db.connect() as conn:
        db.audit(conn, user['id'], 'Transfer durdurdu (Transfer İzleme)', 'transfer', None, tid)
    return {'ok': True, 'stopped': effective,
            'note': None if effective else 'Bu aktarım durdurulamaz (indirme ya da tek-istek yükleme) ya da zaten bitti'}


@router.get('/about')
def about(user=Depends(auth.current_user)):
    """Program Hakkında: sürüm numarası herkese; değişiklik notları (sürüm tarihçesi) yalnızca MASTER'a."""
    from .. import changelog
    return {'version': changelog.VERSION, 'entries': changelog.CHANGELOG if user.get('master') else []}


@router.get('/details')
def details(what: str, user=Depends(auth.current_user), conn=db.DB):
    """Durum çubuğu ayrıntı kutucukları: çevrimiçi kullanıcılar, disk ve sunucu. Sayfa ve dosya dökümü yalnızca yöneticiye."""
    admin = auth.ADMIN in user['roles']
    now = datetime.now()
    if what == 'users':
        rows = db.rows(conn.execute(
            '''SELECT id, full_name, photo, last_seen FROM users u WHERE active = 1 AND last_seen >= ? AND EXISTS (
                   SELECT 1 FROM sessions s WHERE s.user_id = u.id AND s.expires_at > ?)
                   AND (? OR u.id = ? OR IFNULL(json_extract(u.prefs, '$.settings.privacy.hide_online'), 0) = 0)
               ORDER BY full_name''',   # çevrimiçi durumunu gizleyen yalnızca yöneticiye görünür
            ((now - ONLINE_WINDOW).isoformat(timespec='seconds'), now.isoformat(timespec='seconds'), admin, user['id'])))
        for u in rows:
            u['roles'] = auth.user_roles(conn, u['id'])
            u['seconds_ago'] = int((now - datetime.fromisoformat(u['last_seen'])).total_seconds())
            if admin:
                r = conn.execute("SELECT detail FROM audit_logs WHERE user_id = ? AND action = 'Sayfaya girdi' ORDER BY id DESC LIMIT 1",
                                 (u['id'],)).fetchone()
                u['page'] = r[0] if r else None
        today = now.date().isoformat()
        return {'me': user['id'], 'users': rows, 'logins_today': conn.execute('SELECT COUNT(DISTINCT user_id) FROM login_logs WHERE success = 1 AND at >= ?',
                                                             (today,)).fetchone()[0]}
    if what == 'disk':
        snap = sysstat.snapshot()
        out = {k: snap.get(k) for k in ('disk_total', 'disk_used', 'disk_free')}
        if admin:
            from .admin import _cached, _storage
            dbp = Path(config.DB_PATH)
            out.update(_cached('storage', 60, _storage))
            out['db_size'] = dbp.stat().st_size if dbp.exists() else 0
        return out
    if what == 'server':
        import os
        snap = sysstat.snapshot()
        try:
            uptime = float(Path('/proc/uptime').read_text().split()[0])
        except Exception:
            uptime = None
        return {**snap, 'cpus': os.cpu_count(), 'load': os.getloadavg(), 'uptime_s': uptime}
    raise HTTPException(400, 'Geçersiz istek')
