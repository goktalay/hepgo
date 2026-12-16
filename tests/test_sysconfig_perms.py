"""Program Ayarları yetkisi (Rol Yönetimi › 'sysconfig' düğümleri): bölüm bazında aç / oku / yaz, sunucu denetimleri.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_sysconfig_perms
"""
import faulthandler
import os
import tempfile

faulthandler.dump_traceback_later(120, exit=True)
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')

from fastapi.testclient import TestClient  # noqa: E402

from app import rbac  # noqa: E402
from app.main import app  # noqa: E402

SIFRE = 'Deneme-Sifre-9x!'


def ok(r, code=200):
    assert r.status_code == code, (r.request.method, str(r.request.url), r.status_code, r.text[:300])
    return r.json() if r.text else None


def giris(ad):
    c = TestClient(app).__enter__()
    ok(c.post('/api/auth/login', json={'username': ad, 'password': SIFRE}))
    return c


def izin(a, rol, **dugumler):
    """dugumler: {'security': 'rw' | 'r' | None(miras) | 'x'(yasak)} — 'sysconfig.' öneki eklenir ('_' → kök)."""
    ch = []
    for k, v in dugumler.items():
        node = 'sysconfig' if k == '_' else f'sysconfig.{k}'
        for cap in rbac.CAPS:
            val = None if v is None else False if v == 'x' else (cap != 'write' or 'w' in v)
            ch.append({'node': node, 'cap': cap, 'value': val})
    ok(a.put(f'/api/roles/perms?name={rol}', json={'changes': ch}))


def main():
    a = TestClient(app).__enter__()
    ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))

    # --- katalog: Program Ayarları ve alt bölümleri Rol Yönetimi'nde ---
    kat = {n['key']: n for n in ok(a.get('/api/roles'))['catalog']}
    for k in ('security', 'ai', 'ai_changes', 'modules', 'integrations', 'kvkk', 'roles'):
        assert kat[f'sysconfig.{k}']['parent'] == 'sysconfig' and kat[f'sysconfig.{k}']['group'] == 'Program Ayarları', k
    assert kat['sysconfig']['parent'] is None

    ok(a.post('/api/roles', json={'name': 'Ayar Görevlisi', 'description': 'deneme'}))
    for ad, roller in (('yonetici@test', ['Sistem Yöneticisi']), ('gorevli@test', ['Ayar Görevlisi']), ('sade@test', ['İK Sorumlusu'])):
        r = a.post('/api/users', json={'username': ad, 'full_name': ad.split('@')[0].title(), 'roles': roller, 'password': SIFRE})
        if r.status_code != 200 and roller == ['İK Sorumlusu']:   # rol adı kurulumdan kuruluma değişebilir: rolsüz kullanıcı
            r = a.post('/api/users', json={'username': ad, 'full_name': 'Sade', 'roles': [], 'password': SIFRE})
        ok(r)
    y, g, s = giris('yonetici@test'), giris('gorevli@test'), giris('sade@test')

    # --- Sistem Yöneticisi: eskisi gibi her bölüm (kilitli rol) ---
    ben = ok(y.get('/api/auth/me'))
    assert not ben.get('master') and 'sysconfig.roles' in ben['modules'] and 'sysconfig.security' in ben['write_modules'], ben['modules']
    for yol in ('/api/system/security', '/api/system/integrations', '/api/system/ai-usage', '/api/system/ai-changes', '/api/roles',
                '/api/kvkk/settings', '/api/field/settings', '/api/cleaning/items', '/api/system/speech'):
        ok(y.get(yol))

    # --- yetkisiz kullanıcı: hiçbir bölüm ---
    for c in (g, s):
        ben = ok(c.get('/api/auth/me'))
        assert not [m for m in ben['modules'] if m.startswith('sysconfig')], ben['modules']
        for yol in ('/api/system/security', '/api/system/integrations', '/api/system/ai-usage', '/api/system/ai-changes', '/api/roles',
                    '/api/kvkk/settings', '/api/field/settings', '/api/cleaning/items', '/api/system/speech', '/api/system/agent'):
            ok(c.get(yol), 403)

    # --- yalnız Güvenlik bölümü, salt okuma ---
    izin(a, 'Ayar Görevlisi', security='r')
    ben = ok(g.get('/api/auth/me'))
    assert [m for m in ben['modules'] if m.startswith('sysconfig')] == ['sysconfig.security'], ben['modules']
    assert 'sysconfig.security' not in ben['write_modules']
    sec = ok(g.get('/api/system/security'))
    ok(g.put('/api/system/security', json=sec), 403)                 # yazma yok
    ok(g.get('/api/system/integrations'), 403)                       # başka bölüm yok
    ok(g.get('/api/roles'), 403)
    ok(g.get('/api/system/agent'))                                   # genel durum: herhangi bir bölüm yetkisi yeter
    ok(s.get('/api/system/security'), 403)                           # diğer kullanıcı etkilenmez

    # --- yazma verilince kaydeder ---
    izin(a, 'Ayar Görevlisi', security='rw')
    ok(g.put('/api/system/security', json=sec))

    # --- kök düğümden miras: tüm bölümler; tek bölüm yasaklanabilir ---
    izin(a, 'Ayar Görevlisi', security=None, _='rw', roles='x')
    ben = ok(g.get('/api/auth/me'))
    assert 'sysconfig.integrations' in ben['write_modules'] and 'sysconfig.roles' not in ben['modules'], ben['modules']
    for yol in ('/api/system/security', '/api/system/integrations', '/api/system/ai-usage', '/api/system/ai-changes',
                '/api/kvkk/settings', '/api/field/settings', '/api/cleaning/items', '/api/system/speech', '/api/worktime/schedule'):
        ok(g.get(yol))
    ok(g.get('/api/roles'), 403)
    ok(g.put('/api/roles/perms?name=Ayar Görevlisi', json={'changes': []}), 403)     # kendi yetkisini genişletemez
    ok(g.put('/api/field/settings', json=ok(g.get('/api/field/settings'))))

    # --- Rol Yönetimi: oku → listeler, yaz yoksa değiştiremez ---
    izin(a, 'Ayar Görevlisi', roles='r')
    ok(g.get('/api/roles'))
    ok(g.put('/api/roles/perms?name=Ayar Görevlisi', json={'changes': []}), 403)

    # --- sistem sahibine özel bölümler rol ile açılmaz (Merkez Destek) ---
    ok(g.get('/api/auth/crosslogin/pending'), 403)
    print('test_sysconfig_perms: TAMAM', flush=True)
    os._exit(0)


if __name__ == '__main__':
    main()
