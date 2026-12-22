"""Skyrex hesabıyla giriş (hepgo.com tarafı) ve Skyrex hesap merkezinin özet uçları.

Giriş: state çerezi (__Host-, dönüş adresinin host'unda), kod takası (merkez çağrısı sahte), hedef firma (firma parametresi · tek firma ·
seçim · adres adımı · bekleyen firma), tek kullanımlık bilet ve iç doğrulama ucu (yanlış firma, süre, tekrar, tünelden gelen istek).
Özet: yetki (404 / 429), sözleşme biçimi (merkezin `temizle` işleviyle), bekleyen / onay / firmalar / kayıtlar, erişilemeyen firma (`eksik`).

Çalıştırma (central/veilox_server içinde): ../../.venv/bin/python -m tests.test_skyrex
"""
import io
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

tmp = tempfile.mkdtemp()
os.environ.update(VEILOX_DATA_DIR=tmp, VEILOX_ENV_FILE='/nonexistent', VEILOX_TENANTS='/nonexistent', VEILOX_CF_BASE='hepgo.com',
                  VEILOX_SOCK_DIR=os.path.join(tmp, 'run'), VEILOX_PROVISION_EXEC='0', HEPGO_UYELIK_SECRET='test-gizli-deger')
for k in ('VEILOX_SKYREX_URL', 'VEILOX_SKYREX_DONUS', 'VEILOX_SKYREX_SOCKETS'):
    os.environ.pop(k, None)

from fastapi.testclient import TestClient  # noqa: E402

from veilox import db, skyrex  # noqa: E402
from veilox.main import app  # noqa: E402

H = {'X-Uyelik-Urun': 'hp', 'X-Uyelik-Secret': 'test-gizli-deger'}
KIMLIK = {   # kod → merkezin döndüğü yetki kaydı
    'kod-ali-0001': {'user': {'id': 7, 'email': 'Ali@Acme.com', 'name': 'Ali'}, 'paket': {'key': 'pro', 'name': 'Pro', 'sort': 2},
                     'kaynak': 'abonelik', 'bitis': None, 'haklar': {}, 'hak': {'sirket': True, 'kullanici': 5}},
    'kod-cift-0002': {'user': {'id': 8, 'email': 'cift@x.com', 'name': 'Çift'}, 'paket': {'key': 'u', 'name': 'Ücretsiz', 'sort': 0}, 'hak': {}},
    'kod-calisan-03': {'user': {'id': 9, 'email': 'calisan@x.com', 'name': 'Çalışan'}, 'paket': None, 'hak': {'sirket': False, 'kullanici': 0}},
    'kod-bekleyen-4': {'user': {'id': 10, 'email': 'bekle@x.com', 'name': 'B'}, 'paket': None, 'hak': {}},
    'kod-bozuk-0005': {'user': {'id': 'x', 'email': 'yok'}},
}
istekler = []
T0 = time.time()


class _Yanit(io.BytesIO):
    status = 200

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def sahte_merkez(req, timeout=None):
    istekler.append(req)
    kod = json.loads(req.data)['kod']
    if kod not in KIMLIK:
        raise OSError('400')
    return _Yanit(json.dumps(KIMLIK[kod]).encode())


def firma(conn, slug, email, status='active', url=None, mode='online'):
    conn.execute('INSERT INTO companies (slug, name, url, mode, master_username, status, created_at) VALUES (?,?,?,?,?,?,?)',
                 (slug, slug.title() + ' A.Ş.', url if url is not None else f'https://{slug}.hepgo.com', mode, email, status, '2026-03-01T10:00:00'))


def git(c, kod, firma_adi=''):
    """Düğmeden dönüşe kadar: (dönüş yanıtı, merkeze giden yönlendirme)."""
    r = c.get('/api/skyrex/giris', params={'firma': firma_adi} if firma_adi else None, follow_redirects=False)
    assert r.status_code == 302 and r.headers['location'].startswith('https://hesap.skyrex.com.tr/sso/yetki?'), r.headers.get('location')
    q = parse_qs(urlsplit(r.headers['location']).query)
    assert q['urun'] == ['hp'] and q['donus'] == ['https://www.hepgo.com/api/skyrex/donus'] and len(q['durum'][0]) >= 24
    return c.get('/api/skyrex/donus', params={'kod': kod, 'durum': q['durum'][0]}, follow_redirects=False), r


def bilet_of(r, host):
    u = urlsplit(r.headers['location'] if 'location' in r.headers else r.json()['url'])
    assert (u.scheme, u.netloc, u.path) == ('https', host, '/api/auth/skyrex'), u
    return parse_qs(u.query)['bilet'][0]


def main():
    skyrex.KOD_OPEN = sahte_merkez
    with TestClient(app, base_url='https://www.hepgo.com') as c, TestClient(app, base_url='https://hepgo.com') as kok:
        with db.connect() as conn:
            firma(conn, 'acme', 'ali@acme.com')
            firma(conn, 'beta', 'sahip@beta.com')
            firma(conn, 'cift1', 'Cift@X.com')
            firma(conn, 'cift2', 'cift@x.com')
            firma(conn, 'cift3', 'cift@x.com', status='suspended')
            firma(conn, 'yeni', 'bekle@x.com', status='pending')
            firma(conn, 'ozel', 'sahip@ozel.com', url='https://panel.ozel-firma.com')
            conn.commit()
        assert c.get('/api/public/site').json()['skyrex'] is True and c.get('/giris').status_code == 200

        # --- başlangıç: çerez dönüş adresinin host'unda (www); kök alan adından gelen önce oraya alınır
        r = kok.get('/api/skyrex/giris?firma=acme', follow_redirects=False)
        assert r.status_code == 302 and r.headers['location'] == 'https://www.hepgo.com/api/skyrex/giris?firma=acme&y=1', r.headers['location']
        assert 'set-cookie' not in r.headers
        r = c.get('/api/skyrex/giris', follow_redirects=False)
        ck = r.headers['set-cookie']
        assert ck.startswith('__Host-hp_sso=') and all(x in ck for x in ('HttpOnly', 'Secure', 'SameSite=lax', 'Path=/', 'Max-Age=600')) \
            and 'Domain' not in ck, ck
        assert r.headers['cache-control'] == 'no-store' and r.headers['referrer-policy'] == 'no-referrer'

        # --- dönüş: state yok / yanlış / kod geçersiz → hata (merkez yanlış state'te hiç çağrılmaz)
        n = len(istekler)
        r = TestClient(app, base_url='https://www.hepgo.com').get('/api/skyrex/donus?kod=kod-ali-0001&durum=' + 'x' * 32, follow_redirects=False)
        assert r.headers['location'] == '/giris?skyrex=hata'
        assert c.get('/api/skyrex/donus?kod=kod-ali-0001&durum=' + 'y' * 32, follow_redirects=False).headers['location'] == '/giris?skyrex=hata'
        assert len(istekler) == n
        assert git(c, 'kod-yok-000000')[0].headers['location'] == '/giris?skyrex=hata'
        assert git(c, 'kod-bozuk-0005')[0].headers['location'] == '/giris?skyrex=hata'

        # --- yöneticisi olduğu tek firma → bilet; kod takası doğru başlıklarla, yönlendirme izlenmeden
        r, _ = git(c, 'kod-ali-0001')
        req = istekler[-1]
        assert req.full_url == 'https://hesap.skyrex.com.tr/api/uyelik/ic/kod' and req.get_method() == 'POST'
        assert req.get_header('X-uyelik-urun') == 'hp' and req.get_header('X-uyelik-secret') == 'test-gizli-deger'
        assert r.status_code == 302 and r.headers['set-cookie'].startswith('__Host-hp_sso="";') and 'Max-Age=0' in r.headers['set-cookie'], r.headers['set-cookie']
        b = bilet_of(r, 'acme.hepgo.com')
        assert 'ali' not in r.headers['location'].lower()   # bilet kimlik taşımaz
        # state tek kullanımlık: aynı dönüş yeniden çağrılırsa çerez yok
        assert c.get('/api/skyrex/donus?kod=kod-ali-0001&durum=x', follow_redirects=False).headers['location'] == '/giris?skyrex=hata'
        # iç uç: tünelden gelen istek 404; doğru firma → kimlik; ikinci kullanım → geçersiz
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'acme'}, headers={'CF-Connecting-IP': '1.2.3.4'}).status_code == 404
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'acme'}, headers={'X-Forwarded-For': '1.2.3.4'}).status_code == 404
        v = c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'acme', 'adres': ''}).json()
        assert v == {'ok': True, 'email': 'ali@acme.com', 'skyrex_id': 7, 'name': 'Ali', 'paket': 'Pro', 'hak': {'sirket': True, 'kullanici': 5}}, v
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'acme'}).json() == {'ok': False}
        # yanlış firma sorarsa kimlik dönmez ve bilet yanar
        b = bilet_of(git(c, 'kod-ali-0001')[0], 'acme.hepgo.com')
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'beta', 'adres': 'beta.hepgo.com'}).json() == {'ok': False}
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'acme'}).json() == {'ok': False}
        # süresi dolmuş bilet
        b = bilet_of(git(c, 'kod-ali-0001')[0], 'acme.hepgo.com')
        for k in skyrex._biletler.values():
            k['exp'] = time.time() - 1
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'acme'}).json() == {'ok': False}
        # adresle eşleşme (slug'ı bilmeyen firma kendi adresini bildirir) + bozuk gövde
        b = bilet_of(git(c, 'kod-ali-0001')[0], 'acme.hepgo.com')
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': '', 'adres': 'ACME.hepgo.com'}).json()['ok'] is True
        assert c.post('/api/skyrex/ic/bilet', content=b'x').json() == {'ok': False}
        assert c.post('/api/skyrex/ic/bilet', json={'firma': 'acme'}).json() == {'ok': False}

        # --- firma giriş ekranından (firma=…): o firmaya; kendi alan adındaki firma; olmayan / bekleyen / askıdaki firma
        assert bilet_of(git(c, 'kod-ali-0001', 'beta')[0], 'beta.hepgo.com')
        assert bilet_of(git(c, 'kod-ali-0001', 'beta.hepgo.com')[0], 'beta.hepgo.com')
        b = bilet_of(git(c, 'kod-ali-0001', 'panel.ozel-firma.com')[0], 'panel.ozel-firma.com')
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': '', 'adres': 'panel.ozel-firma.com'}).json()['ok'] is True
        assert git(c, 'kod-ali-0001', 'yok-boyle')[0].headers['location'] == '/giris?skyrex=firma_yok'
        assert git(c, 'kod-ali-0001', 'yeni')[0].headers['location'] == '/giris?skyrex=bekliyor'
        assert git(c, 'kod-ali-0001', 'cift3')[0].headers['location'] == '/giris?skyrex=kullanilamiyor'
        r = c.get('/api/skyrex/giris?firma=https://evil.example/%0d%0a', follow_redirects=False)   # bozuk firma değeri yok sayılır
        assert r.status_code == 302 and r.headers['set-cookie'].split(';')[0].rstrip('"').endswith('|'), r.headers['set-cookie']

        # --- birden çok firmanın yöneticisi → seçim (askıdaki listede yok)
        r, _ = git(c, 'kod-cift-0002')
        assert r.headers['location'] == '/giris?skyrex=sec' and '__Host-hp_sso_k=' in r.headers['set-cookie']
        d = c.get('/api/skyrex/durum').json()
        assert d['adim'] == 'sec' and d['email'] == 'cift@x.com' and [f['slug'] for f in d['firmalar']] == ['cift1', 'cift2'], d
        assert d['firmalar'][0] == {'slug': 'cift1', 'ad': 'Cift1 A.Ş.', 'adres': 'cift1.hepgo.com'}
        assert c.post('/api/skyrex/sec', json={'firma': 'acme'}).status_code == 400       # listede olmayan firma seçilemez
        assert c.post('/api/skyrex/sec', json={'firma': 'cift3'}).status_code == 400
        assert TestClient(app, base_url='https://www.hepgo.com').get('/api/skyrex/durum').status_code == 404   # çerezsiz
        r = c.post('/api/skyrex/sec', json={'firma': 'cift2'})
        b = bilet_of(r, 'cift2.hepgo.com')
        assert c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'cift2'}).json()['email'] == 'cift@x.com'
        assert c.get('/api/skyrex/durum').status_code == 404 and c.post('/api/skyrex/sec', json={'firma': 'cift1'}).status_code == 404

        # --- hiçbir firmanın yöneticisi değil (çalışan) → firma adresi adımı
        r, _ = git(c, 'kod-calisan-03')
        assert r.headers['location'] == '/giris?skyrex=adres'
        d = c.get('/api/skyrex/durum').json()
        assert d == {'adim': 'adres', 'email': 'calisan@x.com', 'firmalar': []}, d
        assert c.post('/api/skyrex/sec', json={'firma': 'yok-boyle'}).status_code == 404
        assert c.post('/api/skyrex/sec', json={'firma': 'yeni'}).status_code == 409
        assert c.post('/api/skyrex/sec', content=b'bozuk').status_code == 404
        b = bilet_of(c.post('/api/skyrex/sec', json={'firma': 'Beta.hepgo.com'}), 'beta.hepgo.com')
        v = c.post('/api/skyrex/ic/bilet', json={'bilet': b, 'firma': 'beta'}).json()
        assert v['ok'] and v['email'] == 'calisan@x.com' and v['hak'] == {'sirket': False, 'kullanici': 0}
        # süresi dolan seçim
        git(c, 'kod-calisan-03')
        for s in skyrex._secimler.values():
            s['exp'] = time.time() - 1
        assert c.get('/api/skyrex/durum').status_code == 404

        # --- yalnız bekleyen başvurusu olan yönetici → bekliyor iletisi
        assert git(c, 'kod-bekleyen-4')[0].headers['location'] == '/giris?skyrex=bekliyor'

        # --- iç jeton ucu (özet çağrısı için): yalnız yerel, tek kullanımlık, firma eşleşmeli
        skyrex._ic['j' * 30] = {'slug': 'acme', 'host': 'acme.hepgo.com', 'exp': time.time() + 20}
        assert c.post('/api/skyrex/ic/jeton', json={'jeton': 'j' * 30, 'firma': 'acme'}, headers={'CF-Ray': 'x'}).status_code == 404
        assert c.post('/api/skyrex/ic/jeton', json={'jeton': 'j' * 30, 'firma': 'acme'}).json() == {'ok': True}
        assert c.post('/api/skyrex/ic/jeton', json={'jeton': 'j' * 30, 'firma': 'acme'}).json() == {'ok': False}
        skyrex._ic['k' * 30] = {'slug': 'acme', 'host': 'acme.hepgo.com', 'exp': time.time() + 20}
        assert c.post('/api/skyrex/ic/jeton', json={'jeton': 'k' * 30, 'firma': 'beta'}).json() == {'ok': False}

        ozet_uclari(c)
    kapali()
    print('Skyrex giriş ve özet testleri geçti.')


def sahte_firma_ozet(c, params):
    """Firma uygulamasının /api/skyrex/firma-ozet yanıtı (beta yanıt vermez)."""
    if c['slug'] in ('beta', 'ozel'):
        return None
    gun = skyrex._gunler()
    n = {'acme': 3, 'cift1': 1, 'cift2': 2}[c['slug']]
    now = T0
    giris = [{'id': i, 'at': now - i * 3600 - n, 'kullanici': f'u{i}@{c["slug"]}.com', 'basarili': i % 3 != 0, 'ip': '10.0.0.%d' % i,
              'cihaz': 'Web App', 'yol': 'skyrex' if i == 1 else ''} for i in range(1, 6)]
    if params.get('sonra'):
        giris = [g for g in giris if g['at'] > params['sonra']]
    out = {'firma': c['slug'], 'ad': c['name'], 'kullanici': {'aktif': n, 'toplam': n + 1}, 'son_giris': now - 3600 * n,
           'seri': {'gun': gun, 'giris': [0] * 88 + [n, 2 * n], 'giris_hatali': [0] * 89 + [1]},
           'girisler': giris[:params.get('limit', 50)], 'moduller': [{'k': 'fatura', 'ad': 'Fatura', 'deger': 10 * n}, {'k': 'urun', 'ad': 'Ürün', 'deger': 0}],
           'veri_boyut': 1000 * n}
    if params.get('email'):
        out['uye'] = {'var': True, 'aktif': True, 'rol': 'yonetici', 'roller': ['MASTER'], 'son_giris': now - 60, 'girisler': giris[:2]}
    return out


def ozet_uclari(c):
    skyrex._firma_cagir = sahte_firma_ozet
    uclar = ('/api/skyrex/ozet?email=ali@acme.com', '/api/skyrex/yonetim/ozet', '/api/skyrex/yonetim/bekleyen', '/api/skyrex/yonetim/firmalar',
             '/api/skyrex/yonetim/kayitlar')
    # --- yetki: başlıksız / yanlış ürün / yanlış gizli → 404; çok yanlış deneme → o IP doğru gizliyle de 429
    for u in uclar:
        assert c.get(u).status_code == 404, u
        assert c.get(u, headers={'X-Uyelik-Urun': 'hz', 'X-Uyelik-Secret': 'test-gizli-deger'}).status_code == 404
        assert c.get(u, headers={'X-Uyelik-Urun': 'hp', 'X-Uyelik-Secret': 'yanlis'}).status_code == 404
        assert c.get(u, headers=H).status_code == 200, (u, c.get(u, headers=H).text)
    assert c.post('/api/skyrex/yonetim/onay', json={'id': 'yeni', 'karar': 'onay'}).status_code == 404
    kotu = {'CF-Connecting-IP': '9.9.9.9', 'X-Uyelik-Urun': 'hp', 'X-Uyelik-Secret': 'yanlis'}
    assert [c.get(uclar[1], headers=kotu).status_code for _ in range(21)] == [404] * 20 + [429]
    assert c.get(uclar[1], headers={**H, 'CF-Connecting-IP': '9.9.9.9'}).status_code == 429
    assert c.get(uclar[1], headers=H).status_code == 200   # başka IP etkilenmez

    # --- üye özeti: sözleşme biçimi (merkezin temizle() işlevinden geçince alanlar aynen kalmalı)
    assert c.get('/api/skyrex/ozet', headers=H).json() == {'bagli': False}
    assert c.get('/api/skyrex/ozet?email=kimse@x.com&skyrex_id=99', headers=H).json() == {'bagli': False}
    o = c.get('/api/skyrex/ozet?skyrex_id=7&email=baska@x.com', headers=H).json()   # bağ varsa bağdaki e-posta esas
    assert o['bagli'] is True and o['hesap']['rol'] == 'yonetici' and o['hesap']['durum'] == 'aktif' and o['hesap']['olusturma'] > 1.7e9
    assert o['kota'] == {'ad': 'Kullanıcı', 'kullanilan': 3, 'sinir': 5, 'yenilenme': None}, o['kota']
    say = {s['k']: s['deger'] for s in o['sayaclar']}
    assert say == {'sirket': 1, 'kullanici': 3, 'giris_30g': 9, 'giris_hatali_30g': 1, 'kayit': 30, 'veri_boyut': 3000}, say
    assert len(o['seri']['gun']) == 90 and [d['k'] for d in o['seri']['diziler']] == ['giris', 'giris_hatali'] and o['seri']['diziler'][0]['veri'][-2:] == [3, 6]
    assert [x['tur'] for x in o['olaylar']] == ['giris', 'giris'] and o['olaylar'][0]['ayrinti'] == 'Acme A.Ş. · Skyrex ile' and o['olaylar'][0]['ip'] == '10.0.0.1'
    assert o['ogeler'][0] == {'grup': 'Şirketler', 'baslik': 'Acme A.Ş.', 'alt': 'acme.hepgo.com · Aktif · 3 aktif kullanıcı', 'at': o['hesap']['olusturma']}
    assert {'grup': 'Kayıt sayıları', 'baslik': 'Fatura', 'alt': '30 kayıt · Acme A.Ş.', 'at': None} in o['ogeler'] and len(o['ogeler']) == 2
    assert o['baglantilar'] == [{'ad': 'Acme A.Ş.', 'url': 'https://acme.hepgo.com/app'}] and o['eksik'] == []
    ham = json.dumps(o, ensure_ascii=False)
    assert 'u2@acme.com' not in ham   # üye özetinde başka kullanıcıların kayıtları yok
    try:
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'sshmaster_server'))
        os.environ.setdefault('SSHM_DATA_DIR', tempfile.mkdtemp())
        from sshm import urunler
    except Exception as e:   # noqa: BLE001 — merkez paketi içe aktarılamıyorsa biçim denetimi atlanır
        print('  (merkez temizle() denetimi atlandı:', type(e).__name__, ')')
    else:
        t = urunler.temizle(o)
        assert t['bagli'] is True and t['kota'] == o['kota'] and t['sayaclar'] == o['sayaclar'] and t['seri'] == o['seri'] and t['ogeler'] == o['ogeler'] \
            and t['olaylar'] == o['olaylar'] and t['baglantilar'] == o['baglantilar'] and t['hesap'] == o['hesap'], 'sözleşme biçimi'
        y = c.get('/api/skyrex/yonetim/ozet', headers=H).json()
        yt = urunler.yonetim_ozet_temiz(y)
        assert yt['seri'] == y['seri'] and yt['sayaclar'] == y['sayaclar'] and yt['uye'] == y['uye']
    # birden çok firma + askıdaki firma; erişilemeyen firma eksik listesinde, paket sınırı bilinmiyorsa kota yok
    o = c.get('/api/skyrex/ozet?email=CIFT@x.com', headers=H).json()
    assert [x['baslik'] for x in o['ogeler'] if x['grup'] == 'Şirketler'] == ['Cift1 A.Ş.', 'Cift2 A.Ş.', 'Cift3 A.Ş.'] and o['kota'] is None
    assert 'Askıda' in o['ogeler'][-1]['alt'] and len(o['baglantilar']) == 2 and {s['k']: s['deger'] for s in o['sayaclar']}['kullanici'] == 3
    o = c.get('/api/skyrex/ozet?email=sahip@beta.com', headers=H).json()
    assert o['bagli'] is True and o['eksik'] == ['beta'] and o['olaylar'] == [] and o['ogeler'][0]['alt'] == 'beta.hepgo.com · Aktif'
    o = c.get('/api/skyrex/ozet?email=bekle@x.com', headers=H).json()
    assert o['hesap']['durum'] == 'bekliyor' and o['baglantilar'] == [] and o['eksik'] == []

    # --- yönetim özeti
    y = c.get('/api/skyrex/yonetim/ozet', headers=H).json()
    assert y['uye'] == 5 and y['aktif_24s'] == 3 and y['bekleyen'] == 1 and y['eksik'] == ['beta', 'ozel'], y
    say = {s['k']: s['deger'] for s in y['sayaclar']}
    assert say == {'firma': 5, 'kullanici': 6, 'giris_bugun': 12, 'giris_hatali_bugun': 3, 'veri_boyut': 6000}, say
    assert [d['k'] for d in y['seri']['diziler']] == ['giris', 'giris_hatali', 'yeni_firma'] and all(len(d['veri']) == 90 for d in y['seri']['diziler'])

    # --- firmalar: tüm firmalar (bekleyen / askıdaki dahil), sözleşme alanları
    f = c.get('/api/skyrex/yonetim/firmalar', headers=H).json()
    by = {x['id']: x for x in f['firmalar']}
    assert set(by) == {'acme', 'beta', 'cift1', 'cift2', 'cift3', 'yeni', 'ozel'} and f['eksik'] == ['beta', 'ozel']
    assert set(by['acme']) == {'id', 'ad', 'tur', 'durum', 'kullanici', 'paket', 'olusturma', 'son_gorulme', 'yonetici_email', 'adres'}
    assert by['acme']['kullanici'] == 3 and by['acme']['durum'] == 'aktif' and by['acme']['tur'] == 'kurumsal' and by['acme']['yonetici_email'] == 'ali@acme.com'
    assert by['acme']['son_gorulme'] > time.time() - 86400 and by['beta']['son_gorulme'] is None and by['beta']['kullanici'] == 0
    assert by['yeni']['durum'] == 'bekliyor' and by['cift3']['durum'] == 'askida' and by['ozel']['adres'] == 'panel.ozel-firma.com'
    assert 'master_password_hash' not in json.dumps(f) and 'master_secret' not in json.dumps(f)

    # --- kayıtlar: yeniden eskiye, limit, sonra (ileri sayfalama), eksik firmalar
    k = c.get('/api/skyrex/yonetim/kayitlar', headers=H).json()
    assert len(k['kayitlar']) == 15 and k['eksik'] == ['beta', 'ozel']
    ats = [x['at'] for x in k['kayitlar']]
    assert ats == sorted(ats, reverse=True)
    assert set(k['kayitlar'][0]) == {'id', 'email', 'at', 'tur', 'ip', 'cihaz', 'ayrinti'} and k['kayitlar'][0]['id'].split(':')[0] in ('acme', 'cift1', 'cift2')
    assert {x['tur'] for x in k['kayitlar']} == {'giris', 'giris_hatali'}
    assert len(c.get('/api/skyrex/yonetim/kayitlar?limit=4', headers=H).json()['kayitlar']) == 4
    assert c.get('/api/skyrex/yonetim/kayitlar?limit=4', headers=H).json()['kayitlar'] == k['kayitlar'][:4]
    sonra = ats[5]
    s = c.get(f'/api/skyrex/yonetim/kayitlar?sonra={sonra}&limit=3', headers=H).json()['kayitlar']
    assert len(s) == 3 and all(x['at'] > int(sonra) for x in s) and [x['at'] for x in s] == sorted((x['at'] for x in s), reverse=True)
    assert c.get('/api/skyrex/yonetim/kayitlar?limit=abc', headers=H).status_code == 422

    # --- bekleyen + onay (yalnız durum 'approved' olur; kurulum tetiklenmez), ret desteklenmez
    b = c.get('/api/skyrex/yonetim/bekleyen', headers=H).json()['bekleyen']
    assert len(b) == 1 and b[0]['id'] == 'yeni' and b[0]['email'] == 'bekle@x.com' and b[0]['ad'] == 'Yeni A.Ş.' and b[0]['at'] > 1.7e9 and 'yeni.hepgo.com' in b[0]['ayrinti']
    assert c.post('/api/skyrex/yonetim/onay', json={'id': 'yeni', 'karar': 'ret'}, headers=H).status_code == 501
    assert c.post('/api/skyrex/yonetim/onay', json={'id': 'yeni', 'karar': 'belki'}, headers=H).status_code == 422
    assert c.post('/api/skyrex/yonetim/onay', json={'id': 'acme', 'karar': 'onay'}, headers=H).status_code == 404   # bekleyen değil
    assert c.post('/api/skyrex/yonetim/onay', json={'id': 'yeni', 'karar': 'onay'}, headers=H).json() == {'ok': True}
    with db.connect() as conn:
        assert conn.execute("SELECT status, port, socket, provisioned_at FROM companies WHERE slug='yeni'").fetchone()[:] == ('approved', None, None, None)
    assert c.get('/api/skyrex/yonetim/bekleyen', headers=H).json() == {'bekleyen': []}
    assert c.post('/api/skyrex/yonetim/onay', json={'id': 'yeni', 'karar': 'onay'}, headers=H).status_code == 404


def kapali():
    """Gizli tanımsız: düğme yok, giriş kapalı, özet uçları doğru başlıkla bile 404."""
    skyrex.SECRET = ''
    try:
        with TestClient(app, base_url='https://www.hepgo.com') as c:
            assert c.get('/api/public/site').json()['skyrex'] is False
            assert c.get('/api/skyrex/giris', follow_redirects=False).headers['location'] == '/giris?skyrex=kapali'
            assert c.get('/api/skyrex/donus?kod=kod-ali-0001&durum=x', follow_redirects=False).headers['location'] == '/giris?skyrex=kapali'
            assert c.get('/api/skyrex/yonetim/ozet', headers={'X-Uyelik-Urun': 'hp', 'X-Uyelik-Secret': ''}).status_code == 404
            assert c.get('/api/skyrex/ozet?email=ali@acme.com', headers=H).status_code == 404
    finally:
        skyrex.SECRET = 'test-gizli-deger'


if __name__ == '__main__':
    main()
