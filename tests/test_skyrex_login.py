"""Skyrex hesabıyla giriş (firma tarafı) ve Skyrex hesap merkezi için firma özeti.

Bilet Veilox'ta doğrulanır (burada sahte): geçersiz / süresi dolmuş / başka firmanın bileti, tekrar kullanım (firma veritabanındaki işaret),
Veilox'a ulaşılamaması; kullanıcı eşleme (kullanıcı adı → e-posta alanı → Skyrex bağı), olmayan / pasif / silinmiş / destek temsil kaydı /
başka Skyrex hesabına bağlı / belirsiz kullanıcı; oturum çerezi, giriş ve iz kaydı, ilk girişte şifre değiştirme, izin ve askı kapıları;
merkez kipi ve kapalı durumlar; özet ucunun yetkisi (yalnız yerel + iç jeton) ve içeriği (iş verisi yok).

Çalıştırma: .venv/bin/python -m tests.test_skyrex_login
"""
import os
import tempfile
import time

os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_MASTER_USERNAME='boss@test.com',
                  CAYMAZ_ADMIN_USERNAME='boss@test.com', CAYMAZ_ADMIN_PASSWORD='master-sifre-1', CAYMAZ_ADMIN_MUST_CHANGE='0',
                  CAYMAZ_FORCE_PASSWORD_CHANGE='1', CAYMAZ_FORCE_SECURE_COOKIE='0', CAYMAZ_TENANT_SLUG='acme',
                  CAYMAZ_PUBLIC_URL='https://acme.hepgo.com', CAYMAZ_VEILOX_SOCKET='/nonexistent/veilox.sock',
                  CAYMAZ_FEDERATION_CENTRAL='0', CAYMAZ_FEDERATION_URL='', CAYMAZ_WHITE_LABEL='0', CAYMAZ_SKYREX_LOGIN='1')
os.environ.pop('CAYMAZ_SKYREX_GIRIS_URL', None)

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, central_client, config, db  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import skyrex  # noqa: E402
from app.routers.federation import FED_SENTINEL  # noqa: E402

BASE = 'http://acme.hepgo.com'
biletler = {}     # bilet → Veilox'un döneceği kimlik (sahte Veilox bileti YAKMAZ: tekrar kullanımı firmanın kendi işareti durdurmalı)
jetonlar = set()
cagrilar = []
veilox_acik = [True]


def sahte_veilox(path, body, timeout=5):
    cagrilar.append((path, dict(body)))
    if not veilox_acik[0]:
        return None
    if body.get('firma') != 'acme' or body.get('adres') != 'acme.hepgo.com':
        return {'ok': False}
    if path == '/api/skyrex/ic/bilet':
        k = biletler.get(body.get('bilet'))
        return {'ok': True, **k} if k else {'ok': False}
    if path == '/api/skyrex/ic/jeton':
        return {'ok': body.get('jeton') in jetonlar}
    return None


def bilet(email, sid, name='Ad'):
    b = f'bilet-{len(biletler):04d}-' + 'x' * 30
    biletler[b] = {'email': email, 'skyrex_id': sid, 'name': name, 'paket': 'Pro', 'hak': {'sirket': True, 'kullanici': 5}}
    return b


def dene(b, c=None):
    """Biletle giriş dener: (istemci, sonuç kodu | 'ok')."""
    skyrex._deneme.clear()
    c = c or TestClient(app, base_url=BASE)
    r = c.get('/api/auth/skyrex', params={'bilet': b}, follow_redirects=False)
    assert r.status_code == 303 and r.headers['referrer-policy'] == 'no-referrer' and r.headers['cache-control'] == 'no-store', (r.status_code, r.headers)
    loc = r.headers['location']
    assert loc == '/app' or loc.startswith('/api/auth/skyrex/sonuc?d='), loc   # açık yönlendirme yok: yalnız site içi sabit yollar
    if loc == '/app':
        assert 'caymaz_session=' in r.headers['set-cookie'] and 'HttpOnly' in r.headers['set-cookie']
        return c, 'ok'
    assert 'set-cookie' not in r.headers and c.get('/api/auth/me').status_code == 401
    return c, loc.split('=')[1]


def q(sql, *a):
    with db.connect() as conn:
        return conn.execute(sql, a).fetchall()


def uid(username):
    return q('SELECT id FROM users WHERE username = ?', username)[0][0]


def main():
    skyrex._veilox = sahte_veilox
    with TestClient(app, base_url=BASE) as a:
        assert a.post('/api/auth/login', json={'username': 'boss@test.com', 'password': 'master-sifre-1'}).status_code == 200
        for un, ad in (('ayse@acme.com', 'Ayşe'), ('personel1', 'Personel Bir'), ('pasif@acme.com', 'Pasif'), ('silinen@acme.com', 'Silinen'),
                       ('cift1', 'Çift 1'), ('cift2', 'Çift 2')):
            r = a.post('/api/users', json={'username': un, 'full_name': ad, 'roles': ['Saha Personeli'], 'password': 'Gecici-Sifre-123'})
            assert r.status_code == 200, r.text
        with db.connect() as conn:
            conn.execute("UPDATE users SET email = 'P1@Posta.com' WHERE username = 'personel1'")
            conn.execute("UPDATE users SET email = 'ortak@posta.com' WHERE username IN ('cift1', 'cift2')")
            conn.execute("UPDATE users SET active = 0 WHERE username = 'pasif@acme.com'")
            conn.execute("UPDATE users SET deleted_at = ?, active = 0 WHERE username = 'silinen@acme.com'", (db.now(),))
            conn.execute("INSERT INTO users (username, full_name, password_hash, active, created_at) VALUES ('destek@veilox.app', 'Destek', ?, 1, ?)",
                         (FED_SENTINEL, db.now()))
            conn.commit()
        kullanici_sayisi = q('SELECT COUNT(*) FROM users')[0][0]

        # --- düğme adresi: yalnız firmanın kendi adresinde; geçitte (app.hepgo.com) ve beyaz etikette yok
        assert a.get('/api/meta').json()['skyrex_login'] == 'https://www.hepgo.com/api/skyrex/giris?firma=acme'
        assert a.get('/api/meta', headers={'Host': 'app.hepgo.com'}).json()['skyrex_login'] is None
        config.WHITE_LABEL = True
        assert a.get('/api/meta').json()['skyrex_login'] is None
        config.WHITE_LABEL = False

        # --- geçersiz biletler: boş, kısa, Veilox'un tanımadığı (imzasız / süresi dolmuş / başka firmanın), Veilox yok
        for b in ('', 'kisa', 'y' * 300):
            n = len(cagrilar)
            assert dene(b)[1] == 'gecersiz' and len(cagrilar) == n   # Veilox'a hiç sorulmaz
        assert dene('taninmayan-bilet-' + 'z' * 30)[1] == 'gecersiz'
        assert cagrilar[-1] == ('/api/skyrex/ic/bilet', {'bilet': 'taninmayan-bilet-' + 'z' * 30, 'firma': 'acme', 'adres': 'acme.hepgo.com'})
        veilox_acik[0] = False
        b = bilet('boss@test.com', 7)
        assert dene(b)[1] == 'ulasilamadi'
        veilox_acik[0] = True
        assert dene(b)[1] == 'gecersiz'   # doğrulanamayan deneme de bileti yakar (yeniden kullanılamaz)
        assert q('SELECT COUNT(*) FROM sessions')[0][0] == 1 and q("SELECT COUNT(*) FROM login_logs WHERE via = 'skyrex'")[0][0] == 0

        # --- başarılı giriş: sistem sahibi (kullanıcı adı = e-posta, büyük/küçük harf duyarsız)
        b = bilet('boss@test.com', 7)
        c, s = dene(b)
        assert s == 'ok'
        me = c.get('/api/auth/me').json()
        assert me['username'] == 'boss@test.com' and me['master'] is True and me['must_change_password'] is False
        assert c.get('/api/people').status_code == 200
        log = q("SELECT user_id, username, success, via, ip FROM login_logs WHERE via = 'skyrex'")
        assert [tuple(r) for r in log] == [(uid('boss@test.com'), 'boss@test.com', 1, 'skyrex', 'testclient')], [tuple(r) for r in log]
        iz = q("SELECT user_id, detail FROM audit_logs WHERE action = 'Sisteme Skyrex hesabıyla giriş yaptı'")
        assert len(iz) == 1 and iz[0][0] == uid('boss@test.com') and iz[0][1].endswith('skyrex:7')
        assert q("SELECT skyrex_id FROM users WHERE username = 'boss@test.com'")[0][0] == 7   # ilk girişte bağlandı
        # tekrar kullanım: Veilox aynı bileti yeniden onaylasa bile firma veritabanındaki işaret durdurur
        n = len(cagrilar)
        assert dene(b)[1] == 'gecersiz' and len(cagrilar) == n
        assert q('SELECT COUNT(*) FROM skyrex_bilet')[0][0] >= 2
        # başka Skyrex hesabı aynı e-postayla gelirse: bağlı kullanıcı reddedilir
        assert dene(bilet('BOSS@test.com', 8))[1] == 'baska_hesap'
        # bağ kalıcı: Skyrex'teki e-posta değişse de aynı Skyrex hesabı aynı kullanıcıya girer
        c, s = dene(bilet('yeni-adres@test.com', 7))
        assert s == 'ok' and c.get('/api/auth/me').json()['username'] == 'boss@test.com'

        # --- hesap otomatik açılmaz
        assert dene(bilet('kimse@yok.com', 20))[1] == 'kullanici_yok'
        assert q('SELECT COUNT(*) FROM users')[0][0] == kullanici_sayisi
        r = q("SELECT user_id, username, success FROM login_logs WHERE via = 'skyrex' ORDER BY id DESC LIMIT 1")[0]
        assert tuple(r) == (None, 'kimse@yok.com', 0)
        assert q("SELECT detail FROM audit_logs WHERE action = 'Skyrex girişi reddedildi' ORDER BY id DESC LIMIT 1")[0][0].startswith('kimse@yok.com · kullanici_yok')
        # pasif, silinmiş, merkez destek temsil kaydı
        assert dene(bilet('pasif@acme.com', 21))[1] == 'pasif'
        assert dene(bilet('silinen@acme.com', 22))[1] == 'kullanici_yok'
        assert dene(bilet('destek@veilox.app', 23))[1] == 'kullanici_yok'
        assert q("SELECT COUNT(*) FROM users WHERE skyrex_id IN (20, 21, 22, 23)")[0][0] == 0
        # e-posta alanı iki kullanıcıda → belirsiz
        assert dene(bilet('ortak@posta.com', 24))[1] == 'belirsiz'

        # --- e-posta alanıyla eşleşen personel: oturum açılır ama ilk girişte şifre değiştirme kapısı ATLANMAZ
        c, s = dene(bilet('p1@posta.com', 30))
        assert s == 'ok'
        me = c.get('/api/auth/me').json()
        assert me['username'] == 'personel1' and me['master'] is False and me['must_change_password'] is True
        assert c.get('/api/people').status_code == 428
        assert q("SELECT skyrex_id FROM users WHERE username = 'personel1'")[0][0] == 30
        # kullanıcı adı e-posta olan personel
        c, s = dene(bilet('AYSE@acme.com', 31))
        assert s == 'ok' and c.get('/api/auth/me').json()['username'] == 'ayse@acme.com'
        # sonradan pasife alınan bağlı kullanıcı giremez; silinen kullanıcının bağı yeni kullanıcıyı tıkamaz
        with db.connect() as conn:
            conn.execute("UPDATE users SET active = 0 WHERE username = 'ayse@acme.com'")
            conn.commit()
        assert dene(bilet('ayse@acme.com', 31))[1] == 'pasif'
        with db.connect() as conn:
            conn.execute("UPDATE users SET deleted_at = ?, username = 'ayse@acme.com#silindi' WHERE username = 'ayse@acme.com'", (db.now(),))
            conn.execute("INSERT INTO users (username, full_name, password_hash, active, created_at) VALUES ('ayse@acme.com', 'Ayşe 2', 'x', 1, ?)", (db.now(),))
            conn.commit()
        c, s = dene(bilet('ayse@acme.com', 31))
        assert s == 'ok' and c.get('/api/auth/me').json()['full_name'] == 'Ayşe 2'
        assert [tuple(r) for r in q('SELECT username FROM users WHERE skyrex_id = 31')] == [('ayse@acme.com',)]

        # --- şifreli girişle aynı kapılar: izin / rapor ve merkezin askısı (sistem sahibi hariç)
        gercek_izin, gercek_aski = auth.absence, central_client.suspension
        auth.absence = lambda conn, user_id, day=None: {'kind': 'IZIN', 'until': '2099-01-01', 'label': 'İzinli'}
        try:
            n = q('SELECT COUNT(*) FROM sessions')[0][0]
            assert dene(bilet('p1@posta.com', 30))[1] == 'izinli' and q('SELECT COUNT(*) FROM sessions')[0][0] == n
            assert dene(bilet('boss@test.com', 7))[1] == 'ok'
        finally:
            auth.absence = gercek_izin
        central_client.suspension = lambda: {'suspended': True, 'reason': 'ödeme'}
        try:
            assert dene(bilet('p1@posta.com', 30))[1] == 'askida'
            assert q("SELECT COUNT(*) FROM audit_logs WHERE action = 'Skyrex girişi engellendi'")[0][0] == 2
        finally:
            central_client.suspension = gercek_aski
        auth._absence_cache.clear()

        # --- açıklama sayfası: sabit metin, betik yok, istekten yansıma yok
        r = a.get('/api/auth/skyrex/sonuc?d=kullanici_yok')
        assert r.status_code == 200 and 'otomatik açılmaz' in r.text and '<script' not in r.text and "default-src 'none'" in r.headers['content-security-policy']
        r = a.get('/api/auth/skyrex/sonuc?d=<script>alert(1)</script>')
        assert r.status_code == 200 and 'alert' not in r.text and 'geçersiz' in r.text

        # --- deneme sınırı (IP başına)
        skyrex._deneme.clear()
        t = TestClient(app, base_url=BASE)
        kodlar = [t.get('/api/auth/skyrex?bilet=kisa', follow_redirects=False).headers['location'].split('=')[1] for _ in range(31)]
        assert kodlar == ['gecersiz'] * 30 + ['cok'], kodlar
        skyrex._deneme.clear()

        ozet(a)

        # --- kapalı durumlar: merkez kipi, kapatma ayarı, firma kimliği yok → düğme yok, uçlar 404
        b = bilet('boss@test.com', 7)
        jetonlar.add('j' * 32)
        for ayar, deger in (('FEDERATION_CENTRAL', True), ('SKYREX_LOGIN', False)):
            eski = getattr(config, ayar)
            setattr(config, ayar, deger)
            try:
                assert a.get('/api/meta').json()['skyrex_login'] is None
                assert a.get('/api/auth/skyrex', params={'bilet': b}, follow_redirects=False).status_code == 404
                assert a.get('/api/auth/skyrex/sonuc?d=pasif').status_code == 404
                assert a.get('/api/skyrex/firma-ozet', headers={'X-Hepgo-Ic': 'j' * 32}).status_code == 404
            finally:
                setattr(config, ayar, eski)
        config.TENANT_SLUG, config.PUBLIC_URL = '', ''
        try:
            assert a.get('/api/meta').json()['skyrex_login'] is None
            assert a.get('/api/auth/skyrex', params={'bilet': b}, follow_redirects=False).status_code == 404
        finally:
            config.TENANT_SLUG, config.PUBLIC_URL = 'acme', 'https://acme.hepgo.com'
        assert dene(b)[1] == 'ok'   # kapalıyken bilet yanmadı
    print('Skyrex ile giriş (firma) testleri geçti.')


def ozet(a):
    u = '/api/skyrex/firma-ozet'
    jeton = 'j' * 32
    jetonlar.add(jeton)
    h = {'X-Hepgo-Ic': jeton}
    # --- yetki: jetonsuz / kısa / Veilox'un tanımadığı jeton / tünelden gelen istek / oturum çerezi tek başına → 404
    n = len(cagrilar)
    assert a.get(u).status_code == 404 and a.get(u, headers={'X-Hepgo-Ic': 'kisa'}).status_code == 404 and len(cagrilar) == n
    assert a.get(u, headers={'X-Hepgo-Ic': 'bilinmeyen-jeton-' + 'q' * 20}).status_code == 404
    for baslik in ('CF-Connecting-IP', 'CF-Ray', 'X-Forwarded-For', 'X-Forwarded-Proto'):
        n = len(cagrilar)
        assert a.get(u, headers={**h, baslik: '1.2.3.4'}).status_code == 404 and len(cagrilar) == n, baslik
    veilox_acik[0] = False
    assert a.get(u, headers=h).status_code == 404
    veilox_acik[0] = True

    r = a.get(u, headers=h)
    assert r.status_code == 200, r.text
    assert cagrilar[-1] == ('/api/skyrex/ic/jeton', {'jeton': jeton, 'firma': 'acme', 'adres': 'acme.hepgo.com'})
    o = r.json()
    assert set(o) == {'firma', 'ad', 'kullanici', 'son_giris', 'seri', 'girisler', 'moduller', 'veri_boyut'}, set(o)
    aktif, toplam = q('SELECT SUM(active), COUNT(*) FROM users WHERE deleted_at IS NULL AND password_hash != ?', FED_SENTINEL)[0]
    assert o['firma'] == 'acme' and o['kullanici'] == {'aktif': aktif, 'toplam': toplam} and toplam == aktif + 1   # pasif sayılır, silinen ve destek kaydı sayılmaz
    assert abs(o['son_giris'] - time.time()) < 300 and o['veri_boyut'] > 0
    assert len(o['seri']['gun']) == 90 and o['seri']['gun'][-1] == time.strftime('%Y-%m-%d') and o['seri']['gun'] == sorted(o['seri']['gun'])
    basarili = q("SELECT COUNT(*) FROM login_logs WHERE success = 1")[0][0]
    hatali = q("SELECT COUNT(*) FROM login_logs WHERE success = 0")[0][0]
    assert sum(o['seri']['giris']) == o['seri']['giris'][-1] == basarili and sum(o['seri']['giris_hatali']) == hatali and hatali >= 5
    g = o['girisler']
    assert set(g[0]) == {'id', 'at', 'kullanici', 'basarili', 'ip', 'cihaz', 'yol'} and len(g) == min(50, basarili + hatali)
    assert [x['id'] for x in g] == sorted((x['id'] for x in g), reverse=True)
    assert any(x['yol'] == 'skyrex' and x['basarili'] and x['kullanici'] == 'personel1' for x in g) and any(x['yol'] == '' for x in a.get(u + '?limit=500', headers=h).json()['girisler'])
    assert {m['k'] for m in o['moduller']} <= {'cari', 'fatura', 'finans', 'urun', 'personel', 'is_emri', 'evrak'} and all(isinstance(m['deger'], int) for m in o['moduller'])
    # sayfalama: limit ve sonra (o andan sonraki en eski kayıtlar, yeniden eskiye)
    assert len(a.get(u + '?limit=3', headers=h).json()['girisler']) == 3
    assert a.get(u + '?limit=3', headers=h).json()['girisler'] == a.get(u + '?limit=500', headers=h).json()['girisler'][:3]
    assert a.get(u + f'?sonra={time.time() + 60}', headers=h).json()['girisler'] == []
    s = a.get(u + '?sonra=1000&limit=2', headers=h).json()['girisler']
    assert [x['id'] for x in s] == [2, 1]
    # üyenin kendi kayıtları ve rolü
    o = a.get(u + '?email=BOSS@test.com', headers=h).json()
    assert o['uye']['var'] is True and o['uye']['rol'] == 'yonetici' and o['uye']['aktif'] is True and o['uye']['skyrex_bagli'] is True and 'MASTER' in o['uye']['roller']
    assert o['uye']['girisler'] and all(x['kullanici'] == 'boss@test.com' for x in o['uye']['girisler']) and abs(o['uye']['son_giris'] - time.time()) < 300
    o = a.get(u + '?email=p1@posta.com', headers=h).json()
    assert o['uye']['rol'] == 'uye' and o['uye']['roller'] == ['Saha Personeli'] and all(x['kullanici'] == 'personel1' for x in o['uye']['girisler'])
    assert a.get(u + '?email=kimse@yok.com', headers=h).json()['uye'] == {'var': False}
    assert a.get(u + '?email=ortak@posta.com', headers=h).json()['uye'] == {'var': False}   # belirsiz eşleşme dönmez
    assert 'password' not in r.text and 'Gecici' not in r.text


if __name__ == '__main__':
    main()
