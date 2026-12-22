"""Skyrex Hesabım + Yönetim paneli testleri (sshm/panel_api.py, urunler.py, olay.py): eski şemadan göç, olay günlüğü, kullanıcı uçları (yalnız
kendi verisi), yönetim uçları ve koruyucuları, ürün bağlayıcıları (sahte URUN_OPEN — dışarı İSTEK GİTMEZ), sayfa rotaları, yol kaçışı.
Çalıştırma (central/sshmaster_server içinde): ../../.venv/bin/python -m tests.test_panel"""
import base64
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import time
import urllib.parse

D = tempfile.mkdtemp()
os.environ.update(SSHM_DATA_DIR=D, SSHM_ENV_FILE=os.path.join(D, 'yok.env'), VEILOX_ENV_FILE=os.path.join(D, 'yok2.env'), SSHM_MAIL_TEST='1',
                  SSHM_CENTRAL_SECRET='merkez-gizli', MT_PORTAL_LIVE='1', MT_MERKEZ_UDS=os.path.join(D, 'yok.sock'),
                  HURZEKA_UYELIK_SECRET='hz-gizli', HURZEKA_OZET_URL='https://hz.test/api/skyrex', HEPGO_UYELIK_SECRET='hp-gizli',
                  GOKTUNGU_OZET_URL='file:///etc/passwd', GOKTUNGU_UYELIK_SECRET='gt-gizli', SSHM_ADMIN_EMAILS='Yonetici@test.com, bekleyen@test.com')
for _k in ('IYZICO_API_KEY', 'IYZICO_SECRET_KEY', 'HEPGO_OZET_URL'):
    os.environ.pop(_k, None)
HS = {'Host': 'hesap.skyrex.com.tr'}
W = {'X-SSHM': '1', **HS}
MT = {'Host': 'mastertool.download'}
TCKN = '10000000146'
PW = 'Sifre-1234'
ADMIN_SALT = base64.b64encode(b'0123456789abcdef').decode()


def auth_hash(password, kdf):
    pw = password.encode()
    master = hashlib.pbkdf2_hmac('sha256', pw, base64.b64decode(kdf['salt']), kdf['iter'], 32)
    return base64.b64encode(hashlib.pbkdf2_hmac('sha256', master, pw, 1, 32)).decode()


def eski_veritabani():
    """Panel öncesi şema: users tablosunda role / kind yok, events / product_cache / usage_daily tabloları yok. İçinde etkin bir hesap."""
    c = sqlite3.connect(os.path.join(D, 'sshm.db'))
    c.executescript("""CREATE TABLE users (id INTEGER PRIMARY KEY, email TEXT NOT NULL UNIQUE COLLATE NOCASE, name TEXT NOT NULL, pw_hash TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'BEKLIYOR', verified_at TEXT, kdf_salt TEXT NOT NULL, sync_enabled INTEGER NOT NULL DEFAULT 1,
        dl_token TEXT NOT NULL UNIQUE, note TEXT, created_at TEXT NOT NULL, last_login TEXT);""")
    salt = b'tuz-tuz-tuz-tuz-'
    a = auth_hash(PW, {'salt': ADMIN_SALT, 'iter': 310000})
    pw_hash = f"pbkdf2_sha256$240000${salt.hex()}${hashlib.pbkdf2_hmac('sha256', a.encode(), salt, 240000).hex()}"
    c.execute("INSERT INTO users (email, name, pw_hash, status, verified_at, kdf_salt, dl_token, created_at) VALUES (?,?,?,?,?,?,?,?)",
              ('yonetici@test.com', 'Yönetici Bey', pw_hash, 'AKTIF', '2026-01-01T10:00:00', ADMIN_SALT, 'eski-dl-token', '2026-01-01T10:00:00'))
    c.execute("INSERT INTO users (email, name, pw_hash, status, kdf_salt, dl_token, created_at) VALUES (?,?,?,?,?,?,?)",
              ('bekleyen@test.com', 'Bekleyen', pw_hash, 'BEKLIYOR', ADMIN_SALT, 'eski-dl-token-2', '2026-01-02T10:00:00'))
    c.commit()
    c.close()


class Yanit:
    def __init__(self, body, status=200):
        self.status, self._b = status, body if isinstance(body, bytes) else json.dumps(body).encode()

    def read(self, n=-1):
        return self._b if n is None or n < 0 else self._b[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class SahteUrun:
    """Hürzeka'nın özet uçları (SOZLESME §2). fail=True iken bağlantı hatası verir."""
    def __init__(self, gunler):
        self.calls, self.fail, self.kararlar, self.gunler, self.ham = [], False, [], gunler, None

    def __call__(self, req, timeout=None):
        u = urllib.parse.urlsplit(req.full_url)
        q = dict(urllib.parse.parse_qsl(u.query))
        hd = {k.lower(): v for k, v in req.header_items()}
        assert req.full_url.startswith('https://hz.test/api/skyrex/') and timeout == 6, req.full_url          # adres yalnız ayardan
        assert hd['x-uyelik-urun'] == 'hz' and hd['x-uyelik-secret'] == 'hz-gizli', hd
        self.calls.append((req.get_method(), u.path, q))
        if self.fail:
            raise OSError('bağlantı yok')
        if self.ham is not None:
            return Yanit(self.ham)
        yol = u.path[len('/api/skyrex'):]
        if yol == '/ozet':
            if q['email'] != 'ayse@test.com':
                return Yanit({'bagli': False})
            return Yanit({'bagli': True, 'hesap': {'olusturma': 1730000000, 'son_gorulme': 1734600000, 'durum': 'aktif', 'rol': 'uye'},
                          'kota': {'ad': 'Günlük token', 'kullanilan': 12000, 'sinir': 30000, 'yenilenme': 1734650000},
                          'sayaclar': [{'k': f's{i}', 'ad': f'Sayaç {i}', 'deger': i * 10, 'birim': 'token'} for i in range(5)],
                          'seri': {'gun': self.gunler, 'diziler': [{'k': 'token', 'ad': 'Token', 'birim': 'token', 'veri': [100, 200, 300]},
                                                                   {'k': 'KÖTÜ anahtar', 'ad': 'x', 'veri': [1, 2, 3]}]},
                          'olaylar': [{'at': 1734600000, 'tur': 'giris', 'ip': '1.2.3.4', 'cihaz': 'Chrome · Windows', 'ayrinti': ''}],
                          'ogeler': [{'grup': 'Cihazlar', 'baslik': 'Masaüstü', 'alt': 'son kullanım', 'at': 1734600000}],
                          'baglantilar': [{'ad': 'Sohbeti aç', 'url': 'https://hurzeka.com/sohbet'}, {'ad': 'Kötü', 'url': 'javascript:alert(1)'}],
                          'gizli_alan': 'sızmamalı'})
        if yol == '/yonetim/ozet':
            return Yanit({'uye': 42, 'aktif_24s': 7, 'bekleyen': 2, 'sayaclar': [{'k': 'token', 'ad': 'Token', 'deger': 5, 'birim': 'token'}],
                          'seri': {'gun': self.gunler, 'diziler': [{'k': 'token', 'ad': 'Token', 'veri': [1, 2, 3]}]}})
        if yol == '/yonetim/bekleyen':
            return Yanit({'bekleyen': [{'id': 'ekip-9', 'email': 'yeni@firma.com', 'ad': 'Yeni Firma', 'at': 1734600000, 'ayrinti': 'ekip başvurusu'}]})
        if yol == '/yonetim/onay':
            self.kararlar.append(json.loads(req.data))
            return Yanit({'ok': True})
        if yol == '/yonetim/firmalar':
            return Yanit({'firmalar': [{'id': 'ekip-1', 'ad': 'Ayşe Ltd', 'tur': 'kurumsal', 'durum': 'aktif', 'kullanici': 4, 'paket': 'Gold',
                                        'olusturma': 1730000000, 'son_gorulme': 1734600000, 'yonetici_email': 'Ayse@Test.com'},
                                       {'id': 'ekip-2', 'ad': 'Başka AŞ', 'tur': 'kurumsal', 'durum': 'aktif', 'kullanici': 2, 'paket': 'Silver',
                                        'olusturma': 1730000000, 'son_gorulme': None, 'yonetici_email': 'yok@baska.com'}]})
        if yol == '/yonetim/kayitlar':
            return Yanit({'kayitlar': [{'at': 1734600000, 'email': 'ayse@test.com', 'tur': 'giris', 'ip': '1.2.3.4', 'cihaz': 'Chrome', 'ayrinti': 'sohbet'},
                                       {'at': 1734600500, 'email': 'yok@baska.com', 'tur': 'onay', 'ip': '5.6.7.8', 'cihaz': 'Edge', 'ayrinti': ''}]})
        return Yanit({'hata': 'yok'}, 404)


def main():
    eski_veritabani()
    from fastapi.testclient import TestClient
    from sshm import main as m
    from sshm import mailer, merkez, olay, panel_api, settings, urunler
    from sshm.main import app
    from tools import yonetici as arac
    __import__('logging').getLogger('sshm').setLevel(100)   # beklenen hata günlükleri (sahte ürün hatası, bozuk olay yazımı) çıktıyı kirletmesin
    hz = SahteUrun(olay.gunler(3))
    urunler.URUN_OPEN = hz
    merkez.call = lambda method, path, json=None, params=None: [{'id': 1, 'status': 'acik'}, {'id': 2, 'status': 'kapali'}]
    gorulen = []   # tüm yanıt gövdeleri: içinde gizli değer aranır

    def db():
        c = sqlite3.connect(os.path.join(D, 'sshm.db')); c.row_factory = sqlite3.Row
        return c

    def olaylar(kind, **w):
        q = 'SELECT * FROM events WHERE kind = ?' + ''.join(f' AND {k} IS ?' for k in w) + ' ORDER BY id'
        return [dict(r) | {'detail': json.loads(r['detail'] or '{}')} for r in db().execute(q, (kind, *w.values()))]

    def uid(email):
        return db().execute('SELECT id FROM users WHERE email = ?', (email,)).fetchone()[0]

    def kayit(cl, email, name, dogrula=True):
        k = cl.post('/api/mt/auth/prelogin', json={'email': email}, headers=HS).json()['kdf']
        r = cl.post('/api/mt/auth/register', json={'name': name, 'email': email, 'auth_hash': auth_hash(PW, k), 'brand': 'hs'}, headers=HS)
        assert r.status_code == 200, r.text
        if dogrula:
            tok = re.search(r'/dogrula/([\w-]+)', mailer.OUTBOX[-1]['text']).group(1)
            assert cl.get(f'/dogrula/{tok}', headers=HS).status_code == 303 and cl.cookies.get('sm_session')
        return k

    def j(cl, method, path, headers=None, **kw):
        r = cl.request(method, path, headers=HS if headers is None else headers, **kw)
        gorulen.append(r.text)
        return r

    def yeni():
        return TestClient(app, base_url='https://hesap.skyrex.com.tr', follow_redirects=False)

    with TestClient(app, base_url='https://hesap.skyrex.com.tr', follow_redirects=False) as a:
        # ---- göç: eski şema yerinde taşındı; var olan hesap üye/bireysel; SSHM_ADMIN_EMAILS yalnız AKTIF hesabı yönetici yaptı
        cols = {r[1] for r in db().execute('PRAGMA table_info(users)')}
        assert {'role', 'kind'} <= cols, cols
        tabs = {r[0] for r in db().execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        assert {'events', 'product_cache', 'usage_daily'} <= tabs, tabs
        u1 = dict(db().execute("SELECT * FROM users WHERE email = 'yonetici@test.com'").fetchone())
        assert u1['role'] == 'yonetici' and u1['kind'] == 'bireysel' and u1['dl_token'] == 'eski-dl-token', u1
        assert db().execute("SELECT role FROM users WHERE email = 'bekleyen@test.com'").fetchone()[0] == 'uye'   # doğrulanmamış hesaba rol verilmez
        from sshm import db as sdb
        sdb.init(); sdb.init()   # göç yinelenebilir
        assert settings.PRODUCTS['gt']['ozet_url'] == '' and settings.ADMIN_EMAILS == ('yonetici@test.com', 'bekleyen@test.com')   # file:// adresi kabul edilmez

        # ---- kayıt / doğrulama / giriş / başarısız giriş / çıkış olayları
        c, b = yeni(), yeni()
        k_ayse = kayit(c, 'ayse@test.com', 'Ayşe Yılmaz')
        kayit(b, 'bora@test.com', 'Bora Kaya')
        A, B, Y = uid('ayse@test.com'), uid('bora@test.com'), uid('yonetici@test.com')
        assert len(olaylar('kayit', user_id=A)) == 1 and len(olaylar('dogrulama', user_id=A)) == 1
        g = olaylar('giris', user_id=A)
        assert len(g) == 1 and g[0]['product'] == 'hs' and g[0]['detail']['yol'] == 'dogrulama' and g[0]['email'] == 'ayse@test.com', g
        yanlis = auth_hash('yanlis-sifre', k_ayse)
        ua = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36' + 'x' * 400, **HS}
        r = yeni().post('/api/mt/auth/login', json={'email': 'ayse@test.com', 'auth_hash': yanlis, 'client': 'web'}, headers=ua)
        assert r.status_code == 401 and r.json()['code'] == 'bad_credentials'
        r = yeni().post('/api/mt/auth/login', json={'email': 'hic-yok@test.com', 'auth_hash': yanlis, 'client': 'web'}, headers=HS)
        assert r.status_code == 401
        e = olaylar('giris_hatali', user_id=A)
        assert len(e) == 1 and e[0]['detail'] == {'neden': 'hatali'} and e[0]['device'] == 'Chrome · Windows' and len(e[0]['ua']) == 300 and e[0]['ip'], e
        e = olaylar('giris_hatali', user_id=None)
        assert len(e) == 1 and e[0]['email'] == 'hic-yok@test.com' and e[0]['detail'] == {'neden': 'bilinmeyen'}, e
        r = yeni().post('/api/mt/auth/login', json={'email': 'bekleyen@test.com', 'auth_hash': auth_hash(PW, {'salt': ADMIN_SALT, 'iter': 310000}),
                                                    'client': 'web'}, headers=HS)
        assert r.json()['code'] == 'unverified' and olaylar('giris_hatali', user_id=uid('bekleyen@test.com'))[0]['detail'] == {'neden': 'dogrulanmamis'}
        # yönetici girişi (eski şemadan gelen hesap) ve ayrı bir oturumla çıkış
        ah = auth_hash(PW, a.post('/api/mt/auth/prelogin', json={'email': 'yonetici@test.com'}, headers=HS).json()['kdf'])
        r = a.post('/api/mt/auth/login', json={'email': 'yonetici@test.com', 'auth_hash': ah, 'client': 'web'}, headers=HS)
        assert r.status_code == 200 and a.cookies.get('sm_session'), r.text
        g = olaylar('giris', user_id=Y)
        assert len(g) == 1 and g[0]['detail']['tur'] == 'web' and g[0]['product'] == 'hs', g
        x = yeni()
        assert x.post('/api/mt/auth/login', json={'email': 'yonetici@test.com', 'auth_hash': ah, 'device': 'PC-7', 'app_version': '2.1.0'}, headers=HS).status_code == 200
        tok = x.post('/api/sm/auth/login', json={'email': 'yonetici@test.com', 'auth_hash': ah, 'device': 'PC-7', 'app_version': '2.1.0'}, headers=HS).json()['token']
        g = olaylar('giris', user_id=Y)[-1]
        assert g['product'] == 'sm' and g['device'] == 'PC-7' and g['detail'] == {'tur': 'app', 'surum': '2.1.0'}, g
        assert yeni().post('/api/sm/auth/logout', headers={'Authorization': f'Bearer {tok}', **HS}).json()['ok'] is True
        e = olaylar('cikis', user_id=Y)
        assert len(e) == 1 and e[0]['product'] == 'sm' and e[0]['detail'] == {'tur': 'app'}, e
        # olay günlüğünde parola özeti / belirteç yok; olay yazımı bozulsa da istek bozulmaz
        tum = ' '.join(str(dict(r)) for r in db().execute('SELECT * FROM events'))
        assert yanlis not in tum and ah not in tum and tok not in tum and a.cookies.get('sm_session') not in tum
        assert olay.yaz(None, 'uydurma_tur') is False and olay.yaz(None, 'giris', detail={'auth_hash': 'x', 'parola': 'y', 'tur': 'web'}) is True
        assert olaylar('giris', user_id=None)[-1]['detail'] == {'tur': 'web'}   # gizli adlı alanlar atılır
        asil, olay._insert = olay._insert, lambda conn, row: (_ for _ in ()).throw(RuntimeError('bozuk'))
        try:
            r = yeni().post('/api/mt/auth/login', json={'email': 'yonetici@test.com', 'auth_hash': ah, 'client': 'web'}, headers=HS)
            assert r.status_code == 200, r.text
        finally:
            olay._insert = asil
        m._RATE.clear()

        # ---- indirme ve tek giriş olayları
        (settings.RELEASE_DIR / '1.0.0').mkdir(parents=True, exist_ok=True)
        (settings.RELEASE_DIR / '1.0.0' / 'kur.exe').write_bytes(b'MZ' + b'0' * 64)
        conn = db()
        conn.execute("INSERT INTO releases (app, version, setup_file, setup_size, setup_sha256, created_at) VALUES ('sm', '1.0.0', 'kur.exe', 66, 'ab', ?)",
                     (time.strftime('%Y-%m-%dT%H:%M:%S'),))
        conn.commit()
        dl = db().execute('SELECT dl_token FROM users WHERE id = ?', (A,)).fetchone()[0]
        assert c.get(f'/indir/{dl}', headers=HS).status_code == 200
        assert b.get(f'/indir/{dl}', headers=HS).status_code == 403          # başkasının bağlantısı
        e = olaylar('indirme', user_id=A)
        assert len(e) == 1 and e[0]['product'] == 'sm' and e[0]['detail'] == {'surum': '1.0.0', 'tur': 'setup', 'yol': 'web'} and not olaylar('indirme', user_id=B), e
        r = c.get('/sso/yetki?' + urllib.parse.urlencode({'urun': 'hz', 'donus': 'https://hurzeka.com/api/skyrex/donus', 'durum': 'd1'}), headers=HS)
        kod = urllib.parse.parse_qs(urllib.parse.urlsplit(r.headers['location']).query)['kod'][0]
        e = olaylar('urun_giris', user_id=A)
        assert r.status_code == 302 and len(e) == 1 and e[0]['product'] == 'hz' and kod not in json.dumps(e), e
        # /sso/git: hedef yalnız ayardan (açık yönlendirme yok); oturum yoksa girişe
        r = c.get('/sso/git/hz?next=https://kotu.example&donus=https://kotu.example', headers=HS)
        assert r.status_code == 303 and r.headers['location'] == 'https://hurzeka.com/api/skyrex/giris', r.headers
        assert c.get('/sso/git/mt', headers=HS).headers['location'] == 'https://mastertool.download'
        assert c.get('/sso/git/gt', headers=HS).headers['location'] == 'https://goktungu.com'
        assert c.get('/sso/git/xx', headers=HS).status_code == 404 and c.get('/sso/git/hz', headers=MT).status_code == 404
        assert yeni().get('/sso/git/hz', headers=HS).headers['location'] == '/giris?next=%2Fsso%2Fgit%2Fhz'

        # ---- kullanıcı API'si: özet, bağlayıcı (başarılı / önbellek / bayat / başarısız), kullanım
        r = j(c, 'GET', '/api/panel/ozet')
        o = r.json()
        assert r.status_code == 200 and r.headers['cache-control'] == 'private, no-store', r.text
        assert o['user'] == {'id': A, 'email': 'ayse@test.com', 'name': 'Ayşe Yılmaz', 'kind': 'bireysel', 'role': 'uye', 'verified': True,
                             'created_at': o['user']['created_at'], 'last_login': o['user']['last_login']} and abs(o['user']['created_at'] - time.time()) < 300, o['user']
        assert o['paket'] == {'key': 'ucretsiz', 'name': o['paket']['name'], 'kaynak': 'ucretsiz', 'bitis': None, 'period': None, 'status': None}, o['paket']
        assert [x['k'] for x in o['urunler']] == ['hz', 'hp', 'gt', 'mt'], o['urunler']
        h0, hp, gt, mt = o['urunler']
        assert h0['bagli'] is True and h0['bayat'] is False and h0['kota']['sinir'] == 30000 and len(h0['sayaclar']) == 3 and h0['son_gorulme'] == 1734600000, h0
        assert h0['giris'] == '/sso/git/hz' and h0['site'] == 'https://hurzeka.com' and 'token' in h0['hak_metin'] and h0['hak'], h0
        assert hp['bagli'] is False and hp['neden'] == 'hazir_degil' and gt['bagli'] is False and gt['neden'] == 'hazir_degil', (hp, gt)   # adres yok / geçersiz
        assert mt['bagli'] is True and {s['k']: s['deger'] for s in mt['sayaclar']} == {'uygulama': 1, 'indirme': 1, 'esitleme': 0}, mt
        assert o['sayilar'] == {'oturum': 1, 'indirme': 1, 'giris_30g': 1, 'urun_giris_30g': 1, 'destek_acik': 1}, o['sayilar']
        assert len(o['seri']['gun']) == 30 and [d['k'] for d in o['seri']['diziler']] == ['giris', 'indirme', 'hz.token'], o['seri']['diziler']
        assert o['seri']['diziler'][0]['veri'][-1] == 1 and o['seri']['diziler'][2]['veri'][-3:] == [100, 200, 300] and o['seri']['diziler'][2]['ad'] == 'Hürzeka · Token'
        assert o['son_olaylar'] and all(set(x) == {'id', 'at', 'kind', 'product', 'ip', 'ua', 'device', 'detail'} for x in o['son_olaylar']), o['son_olaylar']
        assert hz.calls == [('GET', '/api/skyrex/ozet', {'skyrex_id': str(A), 'email': 'ayse@test.com'})], hz.calls
        assert [tuple(r) for r in db().execute('SELECT product, metric, value FROM usage_daily WHERE user_id = ? ORDER BY day', (A,))] == [
            ('hz', 'token', 100.0), ('hz', 'token', 200.0), ('hz', 'token', 300.0)]
        r = j(c, 'GET', '/api/panel/urun/hz').json()
        assert len(hz.calls) == 1 and r['bayat'] is False and r['ozet']['bagli'] is True and len(r['ozet']['sayaclar']) == 5, r      # 5 dk önbellek
        assert r['ozet']['baglantilar'] == [{'ad': 'Sohbeti aç', 'url': 'https://hurzeka.com/sohbet'}] and 'gizli_alan' not in r['ozet'], r['ozet']   # javascript: atılır
        assert [d['k'] for d in r['ozet']['seri']['diziler']] == ['token'] and r['urun']['k'] == 'hz' and r['guncelleme'], r
        assert len(j(c, 'GET', '/api/panel/urun/hz?yenile=1').json()['ozet']['olaylar']) == 1 and len(hz.calls) == 2                  # yenile: önbelleği atlar
        j(c, 'GET', '/api/panel/urun/hz?yenile=1')
        assert len(hz.calls) == 2                                                                                                      # 30 sn'de bir
        hz.fail = True                                                                                                                 # ürün kapalı: bayat önbellek
        conn = db(); conn.execute('UPDATE product_cache SET fetched_at = fetched_at - 3600'); conn.commit()
        r = j(c, 'GET', '/api/panel/urun/hz').json()
        assert r['bayat'] is True and r['ozet']['kota']['kullanilan'] == 12000 and len(hz.calls) == 3, r
        o2 = j(c, 'GET', '/api/panel/ozet').json()['urunler'][0]
        assert o2['bagli'] is True and o2['bayat'] is True and o2['neden'] == 'hata' and len(hz.calls) == 3, o2                          # hata sonrası hemen yeniden denenmez
        r = j(b, 'GET', '/api/panel/urun/hz').json()                                                                                   # önbellek de yok
        assert r['ozet'] == {'bagli': False, 'neden': 'hata'} and r['bayat'] is True and r['guncelleme'] is None, r
        urunler._hata.clear()
        hz.fail, hz.ham = False, b'<html>json degil</html>'                                                                            # bozuk yanıt = hata
        assert j(b, 'GET', '/api/panel/urun/hz').json()['ozet'] == {'bagli': False, 'neden': 'hata'}
        urunler._hata.clear()
        hz.ham = None
        assert j(b, 'GET', '/api/panel/urun/hz').json()['ozet'] == {'bagli': False} and j(b, 'GET', '/api/panel/urun/hp').json()['ozet']['neden'] == 'hazir_degil'
        assert j(c, 'GET', '/api/panel/urun/xx').status_code == 404
        r = j(c, 'GET', '/api/panel/urun/mt').json()['ozet']
        assert r['bagli'] is True and r['kota'] is None and len(r['seri']['gun']) == 90 and r['seri']['diziler'][0]['veri'][-1] == 1 and r['hesap']['rol'] == 'uye', r
        assert {x['grup'] for x in r['ogeler']} == {'Cihazlar', 'İndirilen uygulamalar'} and {x['tur'] for x in r['olaylar']} == {'giris', 'indirme'}, r
        assert urunler._Yonlenme().redirect_request(None, None, 302, '', {}, 'https://kotu.example') is None                            # yönlendirme izlenmez
        r = j(c, 'GET', '/api/panel/kullanim?gun=90').json()
        assert len(r['gun']) == 90 and [d['k'] for d in r['diziler']] == ['giris', 'indirme', 'urun_giris', 'hz.token'], r['diziler']
        assert {t['k']: t['deger'] for t in r['toplamlar']} == {'giris': 1, 'indirme': 1, 'urun_giris': 1, 'hz.token': 600} and r['diziler'][3]['birim'] == 'token', r['toplamlar']
        assert len(j(c, 'GET', '/api/panel/kullanim?gun=7').json()['gun']) == 30 and len(j(c, 'GET', '/api/panel/kullanim?gun=365').json()['gun']) == 365
        r = j(c, 'GET', '/api/panel/indirmeler').json()
        assert r['indirmeler'][0]['app'] == 'sm' and r['indirmeler'][0]['ad'] == 'SSH Master' and r['indirmeler'][0]['version'] == '1.0.0', r
        assert r['uygulamalar'] == [{'app': 'sm', 'ad': 'SSH Master', 'adet': 1}] and r['seri']['diziler'][0]['veri'][-1] == 1 and len(r['seri']['gun']) == 90

        # ---- kullanıcı yalnız kendi kayıtlarını görür (istekle başka kimlik verilemez)
        r = j(c, 'GET', '/api/panel/kayitlar').json()
        kendi = {x['id'] for x in db().execute('SELECT id FROM events WHERE user_id = ?', (A,))}
        assert r['toplam'] == len(kendi) and {x['id'] for x in r['kayitlar']} == kendi and r['sayfa'] == 1 and r['adet'] == 50, r
        for q in (f'?user_id={A}', f'?hesap={A}', f'?id={A}', f'?email=ayse@test.com&uid={A}'):
            rb = j(b, 'GET', '/api/panel/kayitlar' + q).json()
            assert rb['toplam'] == db().execute('SELECT COUNT(*) FROM events WHERE user_id = ?', (B,)).fetchone()[0], q
            assert not ({x['id'] for x in rb['kayitlar']} & kendi) and 'ayse@test.com' not in json.dumps(rb), q
        assert j(b, 'GET', '/api/panel/ozet').json()['user']['email'] == 'bora@test.com' and j(b, 'GET', '/api/panel/indirmeler').json()['indirmeler'] == []
        r = j(c, 'GET', '/api/panel/kayitlar?tur=giris_hatali&adet=1').json()
        assert r['toplam'] == 1 and r['adet'] == 1 and r['kayitlar'][0]['kind'] == 'giris_hatali', r
        assert j(c, 'GET', '/api/panel/kayitlar?urun=hz').json()['toplam'] == 1 and j(c, 'GET', '/api/panel/kayitlar?adet=99999&sayfa=-3').json()['adet'] == 200
        # kendi adını değiştirme: yalnız ad; rol / tür / e-posta gövdeden alınmaz; X-SSHM zorunlu
        assert j(b, 'PUT', '/api/panel/profil', json={'name': 'Bora K.'}).json()['code'] == 'csrf'
        r = j(b, 'PUT', '/api/panel/profil', headers=W, json={'name': '  Bora   K. ', 'role': 'yonetici', 'kind': 'kurumsal', 'email': 'x@y.com', 'id': A})
        assert r.status_code == 200 and r.json()['user'] == j(b, 'GET', '/api/panel/ozet').json()['user'] and r.json()['user']['name'] == 'Bora K.', r.text
        assert r.json()['user']['role'] == 'uye' and r.json()['user']['kind'] == 'bireysel' and r.json()['user']['email'] == 'bora@test.com'
        assert db().execute('SELECT name FROM users WHERE id = ?', (A,)).fetchone()[0] == 'Ayşe Yılmaz' and olaylar('hesap', user_id=B)[0]['detail'] == {'islem': 'ad'}
        assert j(b, 'PUT', '/api/panel/profil', headers=W, json={'name': 'x'}).status_code == 422 and yeni().put('/api/panel/profil', headers=W, json={'name': 'Kim'}).status_code == 401
        sid_a = db().execute('SELECT id FROM sessions WHERE user_id = ?', (A,)).fetchone()[0]
        assert b.delete(f'/api/mt/sessions/{sid_a}', headers=W).json() == {'ok': True}                       # başkasının oturumu: etkisiz
        assert db().execute('SELECT 1 FROM sessions WHERE id = ?', (sid_a,)).fetchone() and not olaylar('oturum_kapat')
        for path in ('/api/panel/ozet', '/api/panel/kayitlar', '/api/panel/urun/hz', '/api/panel/kullanim', '/api/panel/indirmeler'):
            assert yeni().get(path, headers=HS).status_code == 401, path                                     # oturumsuz
            assert c.get(path, headers=MT).status_code == 404, path                                          # panel yalnız hs hostunda

        # ---- yönetim: üye, oturumsuz ve başka host 404 alır (yazma uçları dahil; X-SSHM olsa da olmasa da)
        oku = ['/api/yonetim/ozet', '/api/yonetim/hesaplar', f'/api/yonetim/hesaplar/{A}', '/api/yonetim/firmalar', '/api/yonetim/onaylar',
               '/api/yonetim/kayitlar', '/api/yonetim/paketler', '/api/yonetim/abonelikler', '/api/yonetim/odemeler']
        yaz = [('PUT', f'/api/yonetim/hesaplar/{A}', {'role': 'yonetici'}), ('PUT', f'/api/yonetim/hesaplar/{B}', {'role': 'yonetici'}),
               ('POST', f'/api/yonetim/hesaplar/{A}/oturum-kapat', None), ('POST', f'/api/yonetim/hesaplar/{A}/sifirlama-postasi', None),
               ('POST', f'/api/yonetim/hesaplar/{A}/dogrulama-postasi', None), ('POST', f'/api/yonetim/hesaplar/{B}/hediye', {'plan': 'gold', 'gun': 30}),
               ('DELETE', f'/api/yonetim/hesaplar/{B}/hediye/1', None), ('DELETE', f'/api/yonetim/hesaplar/{A}', {'email': 'ayse@test.com'}),
               ('POST', '/api/yonetim/onaylar', {'urun': 'skyrex', 'id': str(A), 'karar': 'ret'}), ('PUT', '/api/yonetim/paketler/gold', {'monthly': 1}),
               ('PUT', f'/api/yonetim/hesaplar/{A}', None)]
        once = db().execute('SELECT COUNT(*) FROM events').fetchone()[0]
        for cl in (b, yeni()):
            for path in oku:
                r = j(cl, 'GET', path)
                assert r.status_code == 404 and r.json()['code'] == 'not_found', (path, r.text)
            for method, path, govde in yaz:
                for hd in (W, HS):
                    r = j(cl, method, path, headers=hd, json=govde)
                    assert r.status_code == 404 and r.json()['code'] == 'not_found', (method, path, r.text)
        for path in oku:
            assert a.get(path, headers=MT).status_code == 404, path
        assert db().execute("SELECT role FROM users WHERE id = ?", (B,)).fetchone()[0] == 'uye' and uid('ayse@test.com') == A
        assert db().execute('SELECT COUNT(*) FROM events').fetchone()[0] == once and not olaylar('yonetim')
        # yönetici, X-SSHM olmadan yazamaz (CSRF)
        for method, path, govde in yaz[:-1]:
            r = j(a, method, path, json=govde)
            assert r.status_code == 403 and r.json()['code'] == 'csrf', (method, path, r.text)
        assert not olaylar('yonetim') and db().execute('SELECT role FROM users WHERE id = ?', (A,)).fetchone()[0] == 'uye'

        # ---- yönetici: her uç çalışır; her yazma işlemi 'yonetim' olayı bırakır
        def iz(islem, n=1):
            e = [x for x in olaylar('yonetim') if x['detail'].get('islem') == islem]
            assert len(e) == n and all(x['actor_id'] for x in e), (islem, e)
            return e[-1]

        conn = db()
        conn.execute("INSERT INTO billing (user_id, name, surname, gsm, identity, address, city, company, updated_at) VALUES (?,?,?,?,?,?,?,?,?)",
                     (A, 'Ayşe', 'Yılmaz', '+905321112233', TCKN, 'Atatürk Cad. No: 1', 'Ankara', 'Ayşe %100 Ltd', '2026-12-01T10:00:00'))
        conn.execute("INSERT INTO pay_sessions (user_id, plan, period, amount, token, form, status, consent_at, created_at, updated_at) "
                     "VALUES (?, 'silver', 'aylik', 249, 'odeme-belirteci-gizli', '<script>form-gizli</script>', 'tamam', 'x', ?, ?)",
                     (A, '2026-12-01T10:00:00', '2026-12-01T10:00:00'))
        conn.execute("INSERT INTO pay_events (user_id, kind, ref, body, at) VALUES (?, 'subscription.order.success', 'r1', ?, '2026-12-01T10:00:00')",
                     (A, json.dumps({'iyziEventType': 'subscription.order.success', 'customerReferenceCode': 'musteri-gizli', 'status': 'SUCCESS'})))
        conn.commit()
        r = j(a, 'GET', '/api/yonetim/ozet')
        o = r.json()
        assert r.status_code == 200 and r.headers['cache-control'] == 'private, no-store', r.text
        s = o['sayilar']
        assert s['hesap'] == 4 and s['aktif'] == 3 and s['bekleyen'] == 1 and s['askida'] == 0 and s['abone'] == 0 and s['aylik_gelir'] == 0, s
        assert s['hatali_giris_24s'] == 3 and s['giris_24s'] >= 4 and s['indirme_30g'] == 1 and s['onay_bekleyen'] == 3 and s['kurumsal'] == 0, s
        assert len(o['seri']['gun']) == 90 and [d['k'] for d in o['seri']['diziler']] == ['kayit', 'giris', 'giris_hatali', 'indirme', 'urun_giris'], o['seri']
        assert [d['veri'][-1] for d in o['seri']['diziler']][2:] == [3, 1, 1], o['seri']['diziler']
        assert {p['key']: p['adet'] for p in o['paket_dagilim']} == {'ucretsiz': 4, 'silver': 0, 'gold': 0}, o['paket_dagilim']
        uo = {x['k']: x for x in o['urunler']}
        assert list(uo) == ['hz', 'hp', 'gt', 'mt'] and uo['hz']['uye'] == 42 and uo['hz']['bekleyen'] == 2 and uo['hz']['bagli'] is True, uo['hz']
        assert uo['hp']['bagli'] is False and uo['hp']['neden'] == 'hazir_degil' and uo['mt']['bagli'] is True and uo['mt']['sayaclar'][0]['deger'] == 1, uo
        assert 10 <= len(o['son_olaylar']) <= 20 and {'kaynak', 'email', 'user_id', 'actor_email'} <= set(o['son_olaylar'][0]), o['son_olaylar'][0]
        hz.fail = True   # ürün yanıt vermezse yönetim özeti yine döner (bellekteki son yanıt bayat olarak)
        urunler._yonetim = {k: (0, v) for k, (_, v) in urunler._yonetim.items()}
        uo = {x['k']: x for x in j(a, 'GET', '/api/yonetim/ozet').json()['urunler']}
        assert uo['hz']['bayat'] is True and uo['hz']['uye'] == 42 and uo['hz']['neden'] == 'hata', uo['hz']
        hz.fail = False
        urunler._hata.clear()

        r = j(a, 'GET', '/api/yonetim/hesaplar').json()
        assert r['toplam'] == 4 and [x['email'] for x in r['hesaplar']] == ['bora@test.com', 'ayse@test.com', 'bekleyen@test.com', 'yonetici@test.com'], r
        x = r['hesaplar'][1]
        assert x == {'id': A, 'email': 'ayse@test.com', 'name': 'Ayşe Yılmaz', 'kind': 'bireysel', 'role': 'uye', 'status': 'AKTIF', 'created_at': x['created_at'],
                     'last_login': x['last_login'], 'paket': {'key': 'ucretsiz', 'name': x['paket']['name'], 'kaynak': 'ucretsiz'}, 'oturum': 1, 'indirme': 1,
                     'company': 'Ayşe %100 Ltd'}, x
        say = lambda q: j(a, 'GET', '/api/yonetim/hesaplar?' + q).json()   # noqa: E731
        assert say('ara=AYSE')['toplam'] == 1 and say('ara=%25')['toplam'] == 1 and say('ara=_')['toplam'] == 0 and say('ara=%25100')['toplam'] == 1   # LIKE kaçışı
        assert say(f'ara={B}')['hesaplar'][0]['email'] == 'bora@test.com' and say('ara=' + urllib.parse.quote("' OR 1=1 --"))['toplam'] == 0
        assert say('durum=bekliyor')['toplam'] == 1 and say('rol=yonetici')['toplam'] == 1 and say('tur=kurumsal')['toplam'] == 0 and say('paket=gold')['toplam'] == 0
        assert say('paket=ucretsiz')['toplam'] == 4 and say('adet=1&sayfa=2')['hesaplar'][0]['email'] == 'ayse@test.com' and say('adet=5000')['adet'] == 200
        assert [x['email'] for x in say('sirala=email')['hesaplar']][0] == 'ayse@test.com' and [x['id'] for x in say('sirala=eski')['hesaplar']][0] == Y
        assert say('sirala=' + urllib.parse.quote('id; DROP TABLE users'))['toplam'] == 4 and say('sirala=pw_hash')['hesaplar'][0]['email'] == 'bora@test.com'

        r = j(a, 'GET', f'/api/yonetim/hesaplar/{A}')
        d = r.json()
        assert set(d) == {'user', 'paket', 'subscription', 'grants', 'billing', 'sessions', 'indirmeler', 'kayitlar', 'urunler', 'seri'}, set(d)
        assert d['user']['status'] == 'AKTIF' and d['user']['note'] == '' and d['billing']['identity_mask'] == '********146' and TCKN not in r.text, d['billing']
        assert 'pw_hash' not in r.text and 'dl_token' not in r.text and 'kdf_salt' not in r.text and dl not in r.text
        assert d['sessions'][0]['ip'] and d['indirmeler'][0]['app'] == 'sm' and d['urunler'][0]['bagli'] is True and len(d['seri']['gun']) == 30, d['sessions']
        assert {x['kind'] for x in d['kayitlar']} >= {'giris', 'giris_hatali', 'indirme', 'urun_giris'} and all(x['user_id'] == A for x in d['kayitlar'])
        assert j(a, 'GET', '/api/yonetim/hesaplar/99999').status_code == 404

        r = j(a, 'PUT', f'/api/yonetim/hesaplar/{A}', headers=W, json={'kind': 'kurumsal', 'note': 'özel not metni', 'name': '  Ayşe "<b>  Yılmaz '})
        assert r.status_code == 200 and r.json()['degisen'] == ['kind', 'name', 'note'] and r.json()['user']['name'] == 'Ayşe "<b> Yılmaz', r.text
        e = iz('hesap_guncelle')
        assert e['user_id'] == A and e['actor_id'] == Y and e['detail']['degisen'] == {'kind': 'kurumsal', 'name': 'Ayşe "<b> Yılmaz', 'note': True}, e
        assert 'özel not metni' not in json.dumps(olaylar('yonetim'), ensure_ascii=False)
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{A}', headers=W, json={'kind': 'kurumsal'}).json()['degisen'] == [] and iz('hesap_guncelle')   # değişiklik yoksa iz yok
        for govde in ({'status': 'SILINDI'}, {'role': 'kral'}, {'kind': 'dev'}, {'name': 'x'}):
            assert j(a, 'PUT', f'/api/yonetim/hesaplar/{A}', headers=W, json=govde).status_code == 422, govde
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{A}', headers=W, content=b'bozuk').status_code == 422
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{B}', headers=W, json={'status': 'ASKIDA'}).status_code == 200            # askı: oturumlar düşer
        assert not db().execute('SELECT 1 FROM sessions WHERE user_id = ?', (B,)).fetchone() and j(b, 'GET', '/api/panel/ozet').status_code == 401
        assert olaylar('hesap', user_id=B)[1]['detail'] == {'islem': 'aski', 'kaynak': 'yonetim'} and olaylar('hesap', user_id=B)[1]['ip'] is None
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{B}', headers=W, json={'status': 'AKTIF'}).status_code == 200 and iz('hesap_guncelle', 3)
        r = b.post('/api/mt/auth/login', json={'email': 'bora@test.com', 'auth_hash': auth_hash(PW, b.post('/api/mt/auth/prelogin', json={'email': 'bora@test.com'},
                                                                                                           headers=HS).json()['kdf']), 'client': 'web'}, headers=HS)
        assert r.status_code == 200
        rb = j(b, 'GET', '/api/panel/kayitlar').json()   # üye, kendi hesabındaki yönetici işleminin izini (yöneticinin IP'si) görmez; 'hesap' kaydını görür
        assert 'yonetim' not in {x['kind'] for x in rb['kayitlar']} and 'hesap' in {x['kind'] for x in rb['kayitlar']}, rb

        r = j(a, 'POST', f'/api/yonetim/hesaplar/{A}/oturum-kapat', headers=W)
        assert r.json() == {'ok': True, 'kapatilan': 1} and j(c, 'GET', '/api/panel/ozet').status_code == 401 and iz('oturum_kapat')['detail']['adet'] == 1
        assert j(a, 'POST', f'/api/yonetim/hesaplar/{Y}/oturum-kapat', headers=W).json()['kapatilan'] >= 1 and j(a, 'GET', '/api/yonetim/ozet').status_code == 200   # kendi oturumu kalır
        n = len(mailer.OUTBOX)
        assert j(a, 'POST', f'/api/yonetim/hesaplar/{A}/sifirlama-postasi', headers=W).json() == {'ok': True} and iz('sifirlama_postasi')
        assert len(mailer.OUTBOX) == n + 1 and mailer.OUTBOX[-1]['to'] == 'ayse@test.com' and 'https://hesap.skyrex.com.tr/sifre-sifirla/' in mailer.OUTBOX[-1]['text']
        assert j(a, 'POST', f'/api/yonetim/hesaplar/{A}/dogrulama-postasi', headers=W).json()['code'] == 'already_verified'
        P = uid('bekleyen@test.com')
        assert j(a, 'POST', f'/api/yonetim/hesaplar/{P}/dogrulama-postasi', headers=W).json() == {'ok': True} and iz('dogrulama_postasi')
        assert mailer.OUTBOX[-1]['to'] == 'bekleyen@test.com' and '/dogrula/' in mailer.OUTBOX[-1]['text']
        tum = json.dumps(olaylar('yonetim'))
        assert not [t for t in re.findall(r'/(?:dogrula|sifre-sifirla)/([\w-]+)', ' '.join(x['text'] for x in mailer.OUTBOX)) if t in tum]   # bağlantı belirteci günlükte yok

        r = j(a, 'POST', f'/api/yonetim/hesaplar/{A}/hediye', headers=W, json={'plan': 'gold', 'gun': 30, 'neden': 'tanıtım'})
        gid = r.json()['id']
        assert r.status_code == 200 and iz('hediye_ver')['detail'] == {'islem': 'hediye_ver', 'hedef': A, 'plan': 'gold', 'gun': 30, 'hediye': gid}, r.text
        assert olaylar('paket', user_id=A)[0]['detail'] == {'islem': 'paket_verildi', 'plan': 'gold', 'days': 30}
        assert j(a, 'POST', f'/api/yonetim/hesaplar/{A}/hediye', headers=W, json={'plan': 'yok', 'gun': 30}).status_code == 422
        assert j(a, 'POST', f'/api/yonetim/hesaplar/{A}/hediye', headers=W, json={'plan': 'gold', 'gun': 0}).status_code == 422 and iz('hediye_ver')
        d = j(a, 'GET', f'/api/yonetim/hesaplar/{A}').json()
        assert d['paket']['key'] == 'gold' and d['paket']['kaynak'] == 'hediye' and d['grants'][0]['id'] == gid and d['grants'][0]['aktif'] is True, d['paket']
        assert say('paket=gold')['toplam'] == 1 and say('paket=ucretsiz')['toplam'] == 3 and say('tur=kurumsal')['toplam'] == 1
        assert {p['key']: p['adet'] for p in j(a, 'GET', '/api/yonetim/ozet').json()['paket_dagilim']} == {'ucretsiz': 3, 'silver': 0, 'gold': 1}
        assert j(a, 'DELETE', f'/api/yonetim/hesaplar/{B}/hediye/{gid}', headers=W).status_code == 404                        # başka hesabın hediyesi
        assert j(a, 'DELETE', f'/api/yonetim/hesaplar/{A}/hediye/{gid}', headers=W).json() == {'ok': True} and iz('hediye_sil')['detail']['plan'] == 'gold'
        assert j(a, 'GET', f'/api/yonetim/hesaplar/{A}').json()['paket']['key'] == 'ucretsiz'

        r = j(a, 'GET', '/api/yonetim/firmalar').json()
        f = {(x['urun'], x['id']): x for x in r['firmalar']}
        assert set(f) == {('skyrex', str(A)), ('hz', 'ekip-1'), ('hz', 'ekip-2')}, f
        assert f[('skyrex', str(A))]['ad'] == 'Ayşe %100 Ltd' and f[('skyrex', str(A))]['hesap_id'] == A and f[('hz', 'ekip-1')]['hesap_id'] == A, f
        assert f[('hz', 'ekip-2')]['hesap_id'] is None and f[('hz', 'ekip-1')]['kullanici'] == 4, f
        assert r['kaynaklar'] == [{'urun': 'hz', 'bagli': True, 'bayat': False, 'neden': None}, {'urun': 'hp', 'bagli': False, 'bayat': False, 'neden': 'hazir_degil'},
                                  {'urun': 'gt', 'bagli': False, 'bayat': False, 'neden': 'hazir_degil'}], r['kaynaklar']
        assert len(j(a, 'GET', '/api/yonetim/firmalar?urun=hz&ara=baska').json()['firmalar']) == 1

        kayit(yeni(), 'cem@test.com', 'Cem Demir', dogrula=False)
        kayit(yeni(), 'deniz@test.com', 'Deniz Ak', dogrula=False)
        Cm, Dn = uid('cem@test.com'), uid('deniz@test.com')
        r = j(a, 'GET', '/api/yonetim/onaylar').json()
        assert {(x['urun'], x['id']) for x in r['onaylar']} == {('skyrex', str(P)), ('skyrex', str(Cm)), ('skyrex', str(Dn)), ('hz', 'ekip-9')}, r['onaylar']
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{Cm}', headers=W, json={'role': 'yonetici'}).json()['code'] == 'not_active'   # doğrulanmamış hesaba rol yok
        assert j(a, 'POST', '/api/yonetim/onaylar', headers=W, json={'urun': 'skyrex', 'id': str(Cm), 'karar': 'onay'}).json() == {'ok': True}
        assert db().execute('SELECT status, verified_at FROM users WHERE id = ?', (Cm,)).fetchone()[0] == 'AKTIF' and iz('onay')['user_id'] == Cm
        assert j(a, 'POST', '/api/yonetim/onaylar', headers=W, json={'urun': 'skyrex', 'id': Cm, 'karar': 'ret'}).json()['code'] == 'not_pending'
        assert j(a, 'POST', '/api/yonetim/onaylar', headers=W, json={'urun': 'skyrex', 'id': str(Dn), 'karar': 'ret'}).json() == {'ok': True}
        e = iz('onay_ret')
        assert not db().execute('SELECT 1 FROM users WHERE id = ?', (Dn,)).fetchone() and e['email'] == 'deniz@test.com' and e['user_id'] is None, e
        assert j(a, 'POST', '/api/yonetim/onaylar', headers=W, json={'urun': 'hz', 'id': 'ekip-9', 'karar': 'onay'}).json() == {'ok': True}
        assert hz.kararlar == [{'id': 'ekip-9', 'karar': 'onay'}] and iz('onay', 2)['product'] == 'hz'
        assert j(a, 'POST', '/api/yonetim/onaylar', headers=W, json={'urun': 'hp', 'id': 'x', 'karar': 'onay'}).json()['code'] == 'product_not_ready'
        for govde in ({'urun': 'https://kotu.example', 'id': '1', 'karar': 'onay'}, {'urun': 'hz', 'id': '1', 'karar': 'sil'}, {'urun': 'hz', 'karar': 'onay'}):
            assert j(a, 'POST', '/api/yonetim/onaylar', headers=W, json=govde).status_code == 422, govde
        hz.fail = True
        r = j(a, 'POST', '/api/yonetim/onaylar', headers=W, json={'urun': 'hz', 'id': 'ekip-9', 'karar': 'ret'})
        assert r.status_code == 502 and r.json()['code'] == 'product_error' and 'hz.test' not in r.text and 'bağlantı yok' not in r.text, r.text   # ayrıntı sızmaz
        hz.fail = False
        urunler._hata.clear()

        r = j(a, 'GET', '/api/yonetim/kayitlar').json()
        assert r['toplam'] == db().execute('SELECT COUNT(*) FROM events').fetchone()[0] and len(r['kayitlar']) == min(50, r['toplam']) and r['kayitlar'][0]['kaynak'] == 'skyrex', r['toplam']
        yk = lambda q: j(a, 'GET', '/api/yonetim/kayitlar?' + q).json()   # noqa: E731
        assert yk('tur=yonetim&adet=200')['kayitlar'][0]['actor_email'] == 'yonetici@test.com' and yk('tur=giris_hatali')['toplam'] == 3
        assert yk('ara=hic-yok')['toplam'] == 1 and yk('ara=%25')['toplam'] == 0 and yk(f'hesap={A}&tur=indirme')['toplam'] == 1 and yk('urun=hz&tur=urun_giris')['toplam'] == 1
        r = yk('kaynak=hz')
        assert r['toplam'] == 2 and r['kayitlar'][0] == {'kaynak': 'hz', 'id': None, 'at': 1734600500, 'email': 'yok@baska.com', 'user_id': None, 'kind': 'onay',
                                                        'product': 'hz', 'ip': '5.6.7.8', 'ua': '', 'device': 'Edge', 'detail': {'ayrinti': ''}, 'actor_email': None}, r
        assert r['kayitlar'][1]['user_id'] == A and yk('kaynak=hz&ara=sohbet')['toplam'] == 1 and yk('kaynak=hp')['kaynaklar'][0]['neden'] == 'hazir_degil'
        assert j(a, 'GET', '/api/yonetim/kayitlar?kaynak=' + urllib.parse.quote('https://kotu.example')).status_code == 422

        r = j(a, 'GET', '/api/yonetim/paketler').json()
        assert [p['key'] for p in r['plans']] == ['ucretsiz', 'silver', 'gold'] and r['payment']['enabled'] is False and r['products']['hz'] == 'Hürzeka', r
        r = j(a, 'PUT', '/api/yonetim/paketler/gold', headers=W, json={'monthly': 1190})
        assert r.json()['monthly'] == 1190 and iz('paket_guncelle')['detail'] == {'islem': 'paket_guncelle', 'paket': 'gold', 'alanlar': ['monthly']}, r.text
        assert j(a, 'PUT', '/api/yonetim/paketler/ucretsiz', headers=W, json={'monthly': 5}).status_code == 422 and j(a, 'PUT', '/api/yonetim/paketler/yok', headers=W, json={}).status_code == 404
        assert iz('paket_guncelle')
        conn = db()
        conn.execute("INSERT INTO subscriptions (user_id, plan, period, status, iyz_ref, started_at, period_end, updated_at) VALUES (?, 'gold', 'aylik', 'ACTIVE', 'abn-1', ?, ?, ?)",
                     (Cm, '2026-12-01T10:00:00', time.time() + 86400, '2026-12-01T10:00:00'))
        conn.commit()
        r = j(a, 'GET', '/api/yonetim/abonelikler').json()
        assert r['abonelikler'][0]['email'] == 'cem@test.com' and isinstance(r['abonelikler'][0]['started_at'], float) and r['hediyeler'] == [], r
        s = j(a, 'GET', '/api/yonetim/ozet').json()['sayilar']
        assert s['abone'] == 1 and s['aylik_gelir'] == 1190, s
        r = j(a, 'GET', '/api/yonetim/odemeler?sayfa=1')
        d = r.json()
        assert d['toplam'] == 1 and d['odemeler'][0]['amount'] == 249 and d['odemeler'][0]['email'] == 'ayse@test.com' and d['sayfa'] == 1, d
        assert d['olaylar'][-1]['detail'] == {'status': 'SUCCESS', 'iyziEventType': 'subscription.order.success'}, d['olaylar']
        assert 'odeme-belirteci-gizli' not in r.text and 'form-gizli' not in r.text and 'musteri-gizli' not in r.text

        # ---- koruyucular: kendi rolü / son yönetici / yönetici hesabı silinemez / e-posta ile onay / etkin abonelik
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{Y}', headers=W, json={'role': 'uye'}).json()['code'] == 'self_change'
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{Y}', headers=W, json={'status': 'ASKIDA'}).json()['code'] == 'self_change'
        r = j(a, 'DELETE', f'/api/yonetim/hesaplar/{Y}', headers=W, json={'email': 'yonetici@test.com'})
        assert r.status_code == 409 and r.json()['code'] == 'admin_account'
        assert db().execute('SELECT role, status FROM users WHERE id = ?', (Y,)).fetchone()[:] == ('yonetici', 'AKTIF')
        assert arac.main(['yonetici@test.com', '--kaldir']) == 1 and arac.main(['yok@test.com']) == 1 and arac.main(['bekleyen@test.com']) == 1   # son yönetici / yok / etkin değil
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{B}', headers=W, json={'role': 'yonetici'}).status_code == 200 and iz('hesap_guncelle', 4)
        assert j(b, 'GET', '/api/yonetim/ozet').status_code == 200                                                   # yeni yönetici
        assert j(b, 'DELETE', f'/api/yonetim/hesaplar/{Y}', headers=W, json={'email': 'yonetici@test.com'}).json()['code'] == 'admin_account'
        assert j(b, 'PUT', f'/api/yonetim/hesaplar/{B}', headers=W, json={'role': 'uye'}).json()['code'] == 'self_change'
        assert j(a, 'PUT', f'/api/yonetim/hesaplar/{B}', headers=W, json={'role': 'uye'}).status_code == 200          # başka yönetici varken düşürülebilir
        assert j(b, 'GET', '/api/yonetim/ozet').status_code == 404 and j(b, 'PUT', f'/api/yonetim/hesaplar/{B}', headers=W, json={'role': 'yonetici'}).status_code == 404
        from sshm import db as sdb2
        with sdb2.connect() as k2:
            assert panel_api._baska_yonetici(k2, Y) is False and panel_api._baska_yonetici(k2, B) is True
        assert arac.main(['bora@test.com']) == 0 and arac.main(['bora@test.com', '--kaldir']) == 0 and olaylar('yonetim')[-1]['detail']['kaynak'] == 'komut'
        assert j(a, 'DELETE', f'/api/yonetim/hesaplar/{A}', headers=W, json={'email': 'bora@test.com'}).json()['code'] == 'confirm_email'
        assert j(a, 'DELETE', f'/api/yonetim/hesaplar/{A}', headers=W).json()['code'] == 'confirm_email' and uid('ayse@test.com') == A
        r = j(a, 'DELETE', f'/api/yonetim/hesaplar/{Cm}', headers=W, json={'email': 'cem@test.com'})   # etkin abonelik iptal edilemedi (ödeme altyapısı kapalı) → silinmez
        assert r.status_code == 503 and uid('cem@test.com') == Cm, r.text
        conn = db(); conn.execute("UPDATE subscriptions SET status = 'CANCELED' WHERE user_id = ?", (Cm,)); conn.commit()
        assert j(a, 'DELETE', f'/api/yonetim/hesaplar/{Cm}', headers=W, json={'email': 'CEM@test.com'}).json() == {'ok': True}
        e = iz('hesap_sil')
        assert e['email'] == 'cem@test.com' and e['user_id'] is None and not db().execute('SELECT 1 FROM users WHERE id = ?', (Cm,)).fetchone(), e
        assert db().execute("SELECT COUNT(*) FROM events WHERE email = 'cem@test.com'").fetchone()[0] >= 3                 # günlük e-postayla kalır
        assert not db().execute('SELECT 1 FROM subscriptions WHERE user_id = ?', (Cm,)).fetchone()

        # ---- sayfalar: kabuk yokken eski davranış; varken panel; yönetim yalnız yöneticiye; yol kaçışı
        c = yeni()
        r = c.post('/api/mt/auth/login', json={'email': 'ayse@test.com', 'auth_hash': auth_hash(PW, k_ayse), 'client': 'web'}, headers=HS)
        assert r.status_code == 200
        bos = tempfile.mkdtemp()
        asil_dizin, panel_api.PANEL_DIR = panel_api.PANEL_DIR, __import__('pathlib').Path(bos)
        try:
            r = c.get('/hesabim', headers=HS)
            assert r.status_code == 200 and 'src="/hesap.js"' in r.text and 'data-site="hs"' in r.text                      # kabuk yok: eski Hesabım
            r = c.get('/hesabim/uyelik?paket=gold', headers=HS)
            assert r.status_code == 200 and 'src="/uyelik.js"' in r.text                                                   # eski Üyeliğim
            assert c.get('/hesabim/kullanim', headers=HS).headers['location'] == '/hesabim'
            assert c.get('/panel/panel.js', headers=HS).status_code == 404 and a.get('/yonetim', headers=HS).status_code == 503
            assert c.get('/yonetim', headers=HS).status_code == 404
            for ad, icerik in (('panel.html', '<body data-name="{{NAME}}" data-role="{{ROLE}}" data-email="{{EMAIL}}">HESAP-KABUGU'),
                               ('yonetim.html', '<body data-name="{{NAME}}" data-role="{{ROLE}}">YONETIM-KABUGU'), ('panel.js', '// js'), ('panel.css', 'b{}'),
                               ('.gizli.js', 'x'), ('gizli.txt', 'x'), ('a..js', 'x')):
                open(os.path.join(bos, ad), 'w', encoding='utf-8').write(icerik)
            os.mkdir(os.path.join(bos, 'alt'))
            open(os.path.join(bos, 'alt', 'x.js'), 'w').write('x')
            os.symlink(os.path.join(D, 'sshm.db'), os.path.join(bos, 'bag.json'))
            for path in ('/hesabim', '/hesabim/', '/hesabim/genel', '/hesabim/urun/hz', '/hesabim/guvenlik?x=1', '/hesabim?durum=dogrulandi'):
                r = c.get(path, headers=HS)
                assert r.status_code == 200 and 'HESAP-KABUGU' in r.text and "script-src 'self'" in r.headers['content-security-policy'], (path, r.status_code)
            assert 'data-name="Ayşe &quot;&lt;b&gt; Yılmaz" data-role="uye" data-email="ayse@test.com"' in r.text and 'no-cache' in r.headers['cache-control'], r.text
            for path in ('/hesabim/A_B', '/hesabim/a/b/c/d', '/hesabim/..%2f..%2fetc', '/hesabim/a%20b', '/hesabim/<script>'):
                assert c.get(path, headers=HS).status_code == 404, path
            an = yeni()
            assert an.get('/hesabim', headers=HS).headers['location'] == '/giris?next=%2Fhesabim'
            r = an.get('/hesabim/guvenlik?x=1', headers=HS)
            assert r.status_code == 303 and r.headers['location'] == '/giris?next=%2Fhesabim%2Fguvenlik%3Fx%3D1', r.headers
            assert an.get('/hesabim/urun/hz?' + 'x' * 600, headers=HS).headers['location'] == '/giris?next=%2Fhesabim'      # aşırı uzun hedef taşınmaz
            for kotu in ('https://kotu.example', '//kotu.example', '/\\kotu.example', 'javascript:alert(1)'):               # next yalnız site içi yol
                assert 'data-next=""' in an.get('/giris?next=' + urllib.parse.quote(kotu, safe=''), headers=HS).text, kotu
            assert 'data-next="/hesabim/uyelik?paket=gold"' in an.get('/giris?next=%2Fhesabim%2Fuyelik%3Fpaket%3Dgold', headers=HS).text
            assert c.get('/uyelik?odeme=ok', headers=HS).headers['location'] == '/hesabim/uyelik?odeme=ok' and c.get('/uyelik', headers=MT).status_code == 404
            # yönetim kabuğu: yalnız hs + yönetici
            r = a.get('/yonetim', headers=HS)
            assert r.status_code == 200 and 'YONETIM-KABUGU' in r.text and 'data-role="yonetici"' in r.text, r.text
            assert a.get('/yonetim/hesaplar/12', headers=HS).status_code == 200 and a.get('/yonetim/', headers=HS).status_code == 200
            for cl, hd in ((c, HS), (an, HS), (a, MT), (a, {'Host': 'sshmasters.com'})):
                for path in ('/yonetim', '/yonetim/hesaplar'):
                    r = cl.get(path, headers=hd)
                    assert r.status_code == 404 and 'YONETIM-KABUGU' not in r.text, (path, hd)
            assert a.get('/yonetim/..%2fx', headers=HS).status_code == 404
            # hs dışı sitelerde Hesabım eski sayfa (portalda yerinde, ürün sitesinde portala), alt yol ve panel dosyaları yok
            r = an.get('/hesabim', headers=MT)
            assert r.status_code == 200 and 'src="/hesap.js"' in r.text and 'HESAP-KABUGU' not in r.text and 'data-site="mt"' in r.text
            r = an.get('/hesabim', headers={'Host': 'sshmasters.com'})
            assert r.status_code == 302 and r.headers['location'].startswith('https://mastertool.download/hesabim'), r.headers
            assert an.get('/hesabim/genel', headers=MT).status_code == 404 and an.get('/hesabim/', headers=MT).headers['location'] == '/hesabim'
            assert an.get('/panel/panel.js', headers=MT).status_code == 404
            # /panel/{ad}: yalnız düz ad + izinli uzantı
            r = an.get('/panel/panel.js', headers=HS)
            assert r.status_code == 200 and r.text == '// js' and r.headers['cache-control'] == 'no-cache' and r.headers['content-type'].startswith('text/javascript'), r.headers
            assert an.get('/panel/panel.css', headers=HS).headers['content-type'].startswith('text/css')
            for path in ('/panel/panel.html', '/panel/yonetim.html', '/panel/.gizli.js', '/panel/gizli.txt', '/panel/yok.js', '/panel/alt/x.js', '/panel/alt%2Fx.js',
                         '/panel/..%2Fhesap.js', '/panel/%2e%2e%2fhesap.js', '/panel/..%2F..%2Fsshm%2Fmain.py', '/panel/%2e%2e/hesap.js', '/panel/../hesap.js',
                         '/panel/..', '/panel/bag.json', '/panel/a..js', '/panel/PANEL.JS', '/panel/panel.js%00.png', '/panel/'):
                r = an.get(path, headers=HS)
                # istemcinin kendisi '..' parçasını çözerse istek /panel dışına gider (ör. /hesap.js, /): o zaman panel rotası hiç çalışmamıştır
                assert r.status_code == 404 or not r.url.path.startswith('/panel') or (path == '/panel/' and r.headers['location'].endswith('/panel')), (path, r.status_code)
                assert 'CREATE TABLE' not in r.text and 'SQLite format' not in r.text, path
        finally:
            panel_api.PANEL_DIR = asil_dizin

        # ---- saklama: 400 günden eski olaylar silinir
        conn = db()
        conn.execute("INSERT INTO events (email, at, kind) VALUES ('eski@test.com', ?, 'giris')", (time.time() - 401 * 86400,))
        conn.execute("INSERT INTO events (email, at, kind) VALUES ('yeni@test.com', ?, 'giris')", (time.time() - 399 * 86400,))
        conn.commit()
        olay.temizle(force=True)
        assert not db().execute("SELECT 1 FROM events WHERE email = 'eski@test.com'").fetchone() and db().execute("SELECT 1 FROM events WHERE email = 'yeni@test.com'").fetchone()

        # ---- hiçbir yanıtta gizli değer / iç adres yok; bağlayıcı yalnız ayardaki adrese gitti; HEPGO'nun iç anahtarlı uçları yerinde
        tum = '\n'.join(gorulen)
        for gizli in ('hz-gizli', 'hp-gizli', 'gt-gizli', 'merkez-gizli', 'hz.test', 'pbkdf2_sha256', TCKN, 'eski-dl-token', '/etc/passwd'):
            assert gizli not in tum, gizli
        assert all(p.startswith('/api/skyrex/') for _, p, _ in hz.calls) and {p for _, p, _ in hz.calls} <= {
            '/api/skyrex/ozet', '/api/skyrex/yonetim/ozet', '/api/skyrex/yonetim/bekleyen', '/api/skyrex/yonetim/onay', '/api/skyrex/yonetim/firmalar',
            '/api/skyrex/yonetim/kayitlar'}, hz.calls
        r = a.get('/api/sm/admin/users', headers={'X-Central-Secret': 'merkez-gizli'})
        assert r.status_code == 200 and r.json()['stats']['users'] == 4 and a.get('/api/sm/admin/users', headers=HS).status_code == 403
    print('test_panel: TAMAM')


if __name__ == '__main__':
    main()
