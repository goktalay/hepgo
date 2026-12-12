"""Yer Kontrol misafir erişimi (app/gcs_guest.py): hesap yönetimi, giriş / kilit, izin sınırı, ekran WebSocket'inde salt izleme.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_gcs_guest
"""
import faulthandler
import json
import os
import tempfile

faulthandler.dump_traceback_later(120, exit=True)
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DRONE_PKG='1', CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0', HEPGO_YERKONTROL_DIR=tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from app import db, gcs_guest  # noqa: E402
from app.main import app  # noqa: E402


def ok(r, code=200):
    assert r.status_code == code, (r.request.url, r.status_code, r.text)
    return r.json() if r.text else None


def ws_kapandi(c, yol, kod):
    try:
        with c.websocket_connect(yol) as ws:
            ws.receive_text()
    except WebSocketDisconnect as e:
        assert e.code == kod, (yol, e.code)
        return
    raise AssertionError('kapanmadı: ' + yol)


def main():
    a = TestClient(app).__enter__()          # yönetici (Hepgo kullanıcısı)
    m = TestClient(app).__enter__()          # misafir (ayrı çerez kabı)
    ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
    assert ok(a.get('/api/gcs/meta'))['guests'] is True
    d1 = ok(a.post('/api/gcs/drones', json={'name': 'DEMO-1', 'vehicle': 'plane', 'link': {'type': 'udpci', 'host': '10.9.8.7', 'port': 14550}}))
    d2 = ok(a.post('/api/gcs/drones', json={'name': 'GİZLİ-2', 'vehicle': 'copter', 'link': {'type': 'udp', 'port': 14551}}))
    k1 = ok(a.post('/api/gcs/cameras', json={'name': 'Gimbal', 'kind': 'rtp', 'rtp_port': 5600}))
    k2 = ok(a.post('/api/gcs/cameras', json={'name': 'Gizli kamera', 'kind': 'rtp', 'rtp_port': 5601}))

    # --- yönetim: oturumsuz / misafir erişemez; doğrulama ---
    ok(m.get('/api/gcs/guests'), 401)
    assert ok(a.get('/api/gcs/guests')) == {'guests': [], 'path': '/yer-kontrol', 'min_password': 8}
    taban = {'email': 'General@Kurum.gov.tr', 'name': 'Ali Veli', 'org': 'Kurum', 'drone_ids': [d1['id']], 'camera_ids': [k1['id']], 'days': 7}
    ok(a.post('/api/gcs/guests', json={**taban, 'email': 'gecersiz'}), 400)
    ok(a.post('/api/gcs/guests', json={**taban, 'name': ' '}), 400)
    ok(a.post('/api/gcs/guests', json={**taban, 'drone_ids': [], 'camera_ids': []}), 400)
    ok(a.post('/api/gcs/guests', json={**taban, 'drone_ids': [9999], 'camera_ids': []}), 400)      # olmayan kayıt sayılmaz
    ok(a.post('/api/gcs/guests', json={**taban, 'password': 'kisa'}), 400)
    g = ok(a.post('/api/gcs/guests', json=taban))
    sifre = g['password']
    assert g['email'] == 'general@kurum.gov.tr' and len(sifre) == 12 and g['drone_ids'] == [d1['id']] and g['expires_at'] and g['active'] and not g['expired'], g
    ok(a.post('/api/gcs/guests', json=taban), 409)
    liste = ok(a.get('/api/gcs/guests'))['guests']
    assert len(liste) == 1 and 'password' not in json.dumps(liste) and liste[0]['logins'] == 0, liste
    with db.connect() as conn:               # şifre ve oturum tokenı açık saklanmaz
        ozet = conn.execute('SELECT password_hash FROM gcs_guests').fetchone()[0]
    assert sifre not in ozet and ozet.startswith('pbkdf2_sha256$')

    # --- giriş ---
    ok(m.get('/api/gcs/guest/me'), 401)
    assert 'Giriş' in m.get('/yer-kontrol').text
    assert ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': 'yanlis-sifre'}), 401)['detail'] == 'E-posta ya da şifre hatalı'
    assert ok(m.post('/api/gcs/guest/login', json={'email': 'yok@kurum.gov.tr', 'password': sifre}), 401)['detail'] == 'E-posta ya da şifre hatalı'
    ok(m.post('/api/gcs/guest/login', json={'email': ' GENERAL@kurum.gov.tr ', 'password': sifre}))
    cerez = m.cookies.get(gcs_guest.COOKIE)
    with db.connect() as conn:
        assert conn.execute('SELECT count(*) FROM gcs_guest_sessions WHERE token_hash = ?', (cerez,)).fetchone()[0] == 0     # yalnız özet saklanır
        assert conn.execute('SELECT count(*) FROM gcs_guest_sessions').fetchone()[0] == 1
    me = ok(m.get('/api/gcs/guest/me'))
    assert me['guest']['name'] == 'Ali Veli' and [x['name'] for x in me['drones']] == ['DEMO-1'] and [x['name'] for x in me['cameras']] == ['Gimbal'], me
    assert '10.9.8.7' not in json.dumps(me) and 'link' not in me['drones'][0] and 'url' not in me['cameras'][0], me      # bağlantı ayrıntısı sızmaz
    assert [x['id'] for x in ok(m.get('/api/gcs/guest/cameras'))] == [k1['id']]
    ok(m.get('/api/gcs/guest/cameras/{}/snapshot.jpg'.format(k2['id'])), 404)

    # --- misafir Hepgo'nun hiçbir yerine giremez ---
    for yol in ('/api/gcs/meta', '/api/gcs/drones', '/api/gcs/cameras', '/api/gcs/guests', '/api/gcs/programs', '/api/auth/me', '/api/gcs/drones/{}/key'.format(d1['id'])):
        ok(m.get(yol), 401)
    ok(m.post('/api/gcs/drones/{}/remote'.format(d1['id']), json={'cmd': 'stop'}), 401)

    # --- ekran WebSocket'i: yalnız izinli dron, yalnız izleme ---
    ws_kapandi(m, '/ws/gcs/drone/{}'.format(d2['id']), 4403)
    ws_kapandi(m, '/ws/gcs/guest/video?k={}'.format(k2['id']), 4404)
    with m.websocket_connect('/ws/gcs/drone/{}'.format(d1['id'])) as ws:
        h = json.loads(ws.receive_text())
        assert h['t'] == 'hello' and h['drone']['name'] == 'DEMO-1' and h['can_command'] is False and h['guest'] is True and h['drone']['link_text'] == '', h
        s = json.loads(ws.receive_text())
        assert s['t'] == 's' and s['mp'] == {'active': False}, s
        for istek, yanit in (({'t': 'cmd', 'name': 'arm', 'rid': 'r1'}, 'cmd_res'), ({'t': 'scr', 'op': 'status', 'rid': 'r2'}, 'scr_res'), ({'t': 'ask', 'what': 'params', 'rid': 'r3'}, 'ask_res'),
                             ({'t': 'mission_read'}, 'mission_res'), ({'t': 'mp_start'}, 'mp_res')):
            ws.send_text(json.dumps(istek))
            while True:
                y = json.loads(ws.receive_text())
                if y['t'] == yanit:
                    break
            assert y['ok'] is False and 'yalnız izleyebilir' in y['error'], y
    # Hepgo kullanıcısı aynı kanalda etkilenmez
    with a.websocket_connect('/ws/gcs/drone/{}'.format(d1['id'])) as ws:
        h = json.loads(ws.receive_text())
        assert h['can_command'] is True and h['guest'] is False and '10.9.8.7' in h['drone']['link_text'], h

    # --- yönetim: liste girişi gösterir; izin değişince misafir de değişir ---
    r = ok(a.get('/api/gcs/guests'))['guests'][0]
    assert r['logins'] == 1 and r['last_login'] and r['online'] == 1, r
    ok(a.put('/api/gcs/guests/{}'.format(g['id']), json={**taban, 'drone_ids': [d2['id']], 'camera_ids': [], 'days': None}))
    me = ok(m.get('/api/gcs/guest/me'))
    assert [x['name'] for x in me['drones']] == ['GİZLİ-2'] and me['cameras'] == [] and me['guest']['expires_at'] == g['expires_at'], me
    ws_kapandi(m, '/ws/gcs/drone/{}'.format(d1['id']), 4403)

    # --- şifre yenileme: eski şifre ve açık oturum düşer ---
    yeni = ok(a.post('/api/gcs/guests/{}/password'.format(g['id'])))['password']
    assert yeni != sifre
    ok(m.get('/api/gcs/guest/me'), 401)
    ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': sifre}), 401)
    ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': yeni}))
    # hesap kapatılınca oturum düşer; doğru şifreyle nedeni söylenir
    ok(a.put('/api/gcs/guests/{}'.format(g['id']), json={**taban, 'days': None, 'active': False}))
    ok(m.get('/api/gcs/guest/me'), 401)
    assert 'kapatılmış' in ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': yeni}), 403)['detail']
    ok(a.put('/api/gcs/guests/{}'.format(g['id']), json={**taban, 'days': None, 'active': True, 'password': 'Elle-Verilen-9'}))
    ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': 'Elle-Verilen-9'}))
    # süre dolunca: oturum geçersiz, giriş reddedilir
    with db.connect() as conn:
        conn.execute("UPDATE gcs_guests SET expires_at = '2020-01-01T00:00:00'")
        conn.commit()
    ok(m.get('/api/gcs/guest/me'), 401)
    assert 'süresi dolmuş' in ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': 'Elle-Verilen-9'}), 403)['detail']
    assert ok(a.get('/api/gcs/guests'))['guests'][0]['expired'] is True
    ok(a.put('/api/gcs/guests/{}'.format(g['id']), json={**taban, 'days': 0}))          # süresiz
    assert ok(a.get('/api/gcs/guests'))['guests'][0]['expires_at'] is None

    # --- kaba kuvvet kilidi ---
    with db.connect() as conn:
        conn.execute('DELETE FROM gcs_guest_fails')
        conn.commit()
    for _ in range(gcs_guest.KILIT_HESAP):
        ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': 'x'}), 401)
    ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': 'Elle-Verilen-9'}), 429)      # doğru şifre de bekler
    with db.connect() as conn:
        conn.execute('DELETE FROM gcs_guest_fails')
        conn.commit()
    ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': 'Elle-Verilen-9'}))

    # --- çıkış / silme ---
    ok(m.post('/api/gcs/guest/logout'))
    ok(m.get('/api/gcs/guest/me'), 401)
    ok(m.post('/api/gcs/guest/login', json={'email': 'general@kurum.gov.tr', 'password': 'Elle-Verilen-9'}))
    ok(a.delete('/api/gcs/guests/{}'.format(g['id'])))
    ok(m.get('/api/gcs/guest/me'), 401)
    ok(a.delete('/api/gcs/guests/{}'.format(g['id'])), 404)
    print('test_gcs_guest: TAMAM', flush=True)
    os._exit(0)


if __name__ == '__main__':
    main()
