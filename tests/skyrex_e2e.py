"""Skyrex ile giriş — yerel uçtan uca sınama (tarayıcısız, GERÇEK iki süreç): Veilox (hepgo.com) + bir test firması, Unix soketleri ve
geçici dizinlerle; Skyrex hesap merkezi yerine 127.0.0.1'de sahte bir merkez. Canlıya, dış ağa ve kurulum (sudo/Cloudflare) yoluna dokunmaz.

Akış: firma giriş ekranı düğmesi → /api/skyrex/giris → (sahte) merkez → /api/skyrex/donus → bilet → firma /api/auth/skyrex → oturum.
Ardından merkezin özet çağrıları (üye özeti, yönetim özeti, kayıtlar) gerçek firma soketine kadar iner.

Çalıştırma (depo kökünde): .venv/bin/python -m tests.skyrex_e2e
"""
import http.server
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import httpx

KOK = Path(__file__).resolve().parents[1]
GIZLI = 'e2e-' + os.urandom(12).hex()
KOD = 'kod-' + os.urandom(12).hex()
merkez_istek = []


class Merkez(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):   # /sso/yetki: oturumu açık üye → kayıtlı dönüş adresine kod + durum
        u = urlsplit(self.path)
        q = parse_qs(u.query)
        merkez_istek.append(('GET', u.path, q))
        if u.path != '/sso/yetki' or q.get('urun') != ['hp']:
            self.send_error(404)
            return
        self.send_response(302)
        self.send_header('Location', q['donus'][0] + '?' + urlencode({'kod': KOD, 'durum': q['durum'][0]}))
        self.end_headers()

    def do_POST(self):   # /api/uyelik/ic/kod: kod takası (tek kullanımlık)
        govde = json.loads(self.rfile.read(int(self.headers.get('Content-Length') or 0)) or b'{}')
        merkez_istek.append(('POST', self.path, dict(self.headers)))
        ok = self.path == '/api/uyelik/ic/kod' and self.headers.get('X-Uyelik-Urun') == 'hp' and self.headers.get('X-Uyelik-Secret') == GIZLI \
            and govde.get('kod') == KOD and not getattr(self.server, 'kullanildi', False)
        if not ok:
            self.send_error(400)
            return
        self.server.kullanildi = True
        veri = json.dumps({'user': {'id': 42, 'email': 'Sahip@Acme.test', 'name': 'Sahip'}, 'paket': {'key': 'pro', 'name': 'Pro', 'sort': 2},
                           'kaynak': 'abonelik', 'bitis': None, 'haklar': {}, 'hak': {'sirket': True, 'kullanici': 5}}).encode()
        self.send_response(200)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(veri)))
        self.end_headers()
        self.wfile.write(veri)


def bekle(sock, surec, ad):
    for _ in range(300):
        if surec.poll() is not None:
            raise SystemExit(f'{ad} başlamadı (çıkış {surec.returncode})')
        if os.path.exists(sock):
            try:
                with httpx.Client(transport=httpx.HTTPTransport(uds=sock)) as c:
                    c.get('http://x/api/health', timeout=2)
                return
            except httpx.HTTPError:
                pass
        time.sleep(0.2)
    raise SystemExit(f'{ad} yanıt vermiyor')


def main():
    tmp = Path(tempfile.mkdtemp(prefix='hpe2e-'))
    run = tmp / 'run'
    run.mkdir()
    merkez = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Merkez)
    threading.Thread(target=merkez.serve_forever, daemon=True).start()
    merkez_url = f'http://127.0.0.1:{merkez.server_address[1]}'
    vsock, fsock = str(run / 'veilox.sock'), str(run / 'acme.sock')
    temel = {k: v for k, v in os.environ.items() if not k.startswith(('CAYMAZ_', 'VEILOX_', 'HEPGO_'))}
    venv = dict(temel, VEILOX_DATA_DIR=str(tmp / 'veilox'), VEILOX_ENV_FILE='/nonexistent', VEILOX_TENANTS='/nonexistent', VEILOX_CF_BASE='hepgo.test',
                VEILOX_SOCK_DIR=str(run), VEILOX_PROVISION_EXEC='0', HEPGO_UYELIK_SECRET=GIZLI, VEILOX_SKYREX_URL=merkez_url,
                VEILOX_SKYREX_DONUS='http://www.hepgo.test/api/skyrex/donus')
    fenv = dict(temel, CAYMAZ_DATA_DIR=str(tmp / 'acme'), CAYMAZ_PRINTER_POLL='0', CAYMAZ_MASTER_USERNAME='sahip@acme.test',
                CAYMAZ_ADMIN_USERNAME='sahip@acme.test', CAYMAZ_ADMIN_PASSWORD='e2e-' + os.urandom(8).hex(), CAYMAZ_ADMIN_MUST_CHANGE='0',
                CAYMAZ_FORCE_SECURE_COOKIE='0', CAYMAZ_TENANT_SLUG='acme', CAYMAZ_PUBLIC_URL='http://acme.hepgo.test', CAYMAZ_VEILOX_SOCKET=vsock,
                CAYMAZ_SKYREX_GIRIS_URL='http://www.hepgo.test/api/skyrex/giris', CAYMAZ_FEDERATION_CENTRAL='0', CAYMAZ_FEDERATION_URL='')
    surecler = []
    try:
        gunluk = open(tmp / 'veilox.log', 'w')
        v = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'veilox.main:app', '--uds', vsock, '--log-level', 'warning'],
                             cwd=KOK / 'central' / 'veilox_server', env=venv, stdout=gunluk, stderr=subprocess.STDOUT)
        surecler.append(v)
        gunluk2 = open(tmp / 'acme.log', 'w')
        f = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'app.main:app', '--uds', fsock, '--log-level', 'warning'],
                             cwd=KOK, env=fenv, stdout=gunluk2, stderr=subprocess.STDOUT)
        surecler.append(f)
        bekle(vsock, v, 'veilox')
        bekle(fsock, f, 'firma')
        with sqlite3.connect(tmp / 'veilox' / 'central.db') as conn:   # etkin bir firma kaydı (kurulum yolu çalıştırılmaz)
            conn.execute("INSERT INTO companies (slug, name, url, mode, master_username, status, created_at) VALUES "
                         "('acme', 'Acme A.Ş.', 'http://acme.hepgo.test', 'online', 'sahip@acme.test', 'active', '2026-03-01T10:00:00')")
            conn.commit()

        V = httpx.Client(transport=httpx.HTTPTransport(uds=vsock), base_url='http://www.hepgo.test', timeout=20)
        F = httpx.Client(transport=httpx.HTTPTransport(uds=fsock), base_url='http://acme.hepgo.test', timeout=20)

        # 1) firma giriş ekranı: düğme adresi
        dugme = F.get('/api/meta').json()['skyrex_login']
        assert dugme == 'http://www.hepgo.test/api/skyrex/giris?firma=acme', dugme
        assert V.get('/api/public/site').json()['skyrex'] is True
        # 2) hepgo.com: state çerezi + merkeze yönlendirme
        r = V.get(dugme.replace('http://www.hepgo.test', ''))
        assert r.status_code == 302 and r.headers['location'].startswith(merkez_url + '/sso/yetki?'), r.headers
        assert 'hp_sso' in V.cookies
        # 3) (sahte) merkez: dönüş adresine kod + durum
        with httpx.Client(timeout=10) as m:
            r = m.get(r.headers['location'])
        assert r.status_code == 302 and r.headers['location'].startswith('http://www.hepgo.test/api/skyrex/donus?')
        # 4) dönüş: kod takası → bilet → firma adresi
        r = V.get(r.headers['location'].replace('http://www.hepgo.test', ''))
        assert r.status_code == 302 and r.headers['location'].startswith('http://acme.hepgo.test/api/auth/skyrex?bilet='), r.headers.get('location')
        bilet_yolu = r.headers['location'].replace('http://acme.hepgo.test', '')
        # 5) firma: bileti gerçek Veilox soketinde doğrular → oturum
        r = F.get(bilet_yolu)
        assert r.status_code == 303 and r.headers['location'] == '/app' and 'caymaz_session' in F.cookies, (r.status_code, r.headers)
        me = F.get('/api/auth/me').json()
        assert me['username'] == 'sahip@acme.test' and me['master'] is True, me
        # bilet tek kullanımlık (başka bir tarayıcı aynı adresle giremez)
        F2 = httpx.Client(transport=httpx.HTTPTransport(uds=fsock), base_url='http://acme.hepgo.test', timeout=20)
        r = F2.get(bilet_yolu)
        assert r.status_code == 303 and r.headers['location'].endswith('sonuc?d=gecersiz') and 'caymaz_session' not in F2.cookies
        assert F2.get('/api/auth/skyrex?bilet=' + 'u' * 43).headers['location'].endswith('sonuc?d=gecersiz')
        # iç uçlar ve firma özeti dışarıdan (tünel başlığıyla) ya da jetonsuz çağrılamaz
        assert V.post('/api/skyrex/ic/bilet', json={'bilet': 'x', 'firma': 'acme'}, headers={'CF-Connecting-IP': '1.1.1.1'}).status_code == 404
        assert F2.get('/api/skyrex/firma-ozet').status_code == 404
        assert F2.get('/api/skyrex/firma-ozet', headers={'X-Hepgo-Ic': 'z' * 32}).status_code == 404

        # 6) merkezin özet çağrıları: Veilox → firma soketi (iç jeton geri doğrulamasıyla)
        H = {'X-Uyelik-Urun': 'hp', 'X-Uyelik-Secret': GIZLI}
        assert V.get('/api/skyrex/ozet?skyrex_id=42').status_code == 404
        o = V.get('/api/skyrex/ozet?skyrex_id=42&email=sahip@acme.test', headers=H).json()
        assert o['bagli'] is True and o['eksik'] == [] and o['kota'] == {'ad': 'Kullanıcı', 'kullanilan': 1, 'sinir': 5, 'yenilenme': None}, o
        assert [x['tur'] for x in o['olaylar']] == ['giris'] and o['olaylar'][0]['ayrinti'].endswith('Skyrex ile'), o['olaylar']
        assert o['baglantilar'] == [{'ad': 'Acme A.Ş.', 'url': 'http://acme.hepgo.test/app'}]
        y = V.get('/api/skyrex/yonetim/ozet', headers=H).json()
        assert y['uye'] == 1 and y['aktif_24s'] == 1 and y['eksik'] == [] and y['seri']['diziler'][0]['veri'][-1] == 1, y
        k = V.get('/api/skyrex/yonetim/kayitlar', headers=H).json()
        assert len(k['kayitlar']) == 1 and k['kayitlar'][0]['email'] == 'sahip@acme.test' and k['kayitlar'][0]['id'].startswith('acme:'), k
        fl = V.get('/api/skyrex/yonetim/firmalar', headers=H).json()
        assert fl['firmalar'][0]['kullanici'] == 1 and fl['firmalar'][0]['son_gorulme'] and fl['eksik'] == []
        # firma kapanınca: atlanır ve eksik listesinde bildirilir (önbellek süresi dolduktan sonra)
        f.terminate()
        f.wait(15)
        k = V.get('/api/skyrex/yonetim/kayitlar?limit=7', headers=H).json()
        assert k == {'kayitlar': [], 'eksik': ['acme']}, k
        kodlar = [m for m in merkez_istek if m[0] == 'POST']
        assert len(kodlar) == 1
        print('Skyrex uçtan uca (veilox + firma + sahte merkez) sınaması geçti.')
    finally:
        for p in surecler:
            if p.poll() is None:
                p.terminate()
                try:
                    p.wait(15)
                except subprocess.TimeoutExpired:
                    p.kill()
        merkez.shutdown()
        if os.environ.get('HP_E2E_TUT') != '1':
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == '__main__':
    main()
