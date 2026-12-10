"""Canlı izleme linki (app/live_share.py): link üretme (doğrulama, yetki), dış izleyici sayfası (uygulama kabuğu yok, katı CSP), şifre
girişi (yanlış şifre = geçersiz link, deneme sınırı), linke özel çerezin hesap oturumu OLMAMASI, telemetri kanalında yalnız izinli alanlar
ve yalnız seçilen dron, görüntü kanalında yalnız seçilen kamera + süzülmüş iletiler, iptal / süre / görev kapanışında yayının kesilmesi.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_live_share
"""
import faulthandler
import json
import os
import struct
import tempfile
import time

faulthandler.dump_traceback_later(170, exit=True)

os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DRONE_PKG='1', CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')

from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from app import auth, db, live_share  # noqa: E402
from app.main import app  # noqa: E402

SIFRE = 'Izle-2026'
KAMERA_PAROLA = 'Gizli-Kamera-Parolasi-9'


def ok(r, code=200):
    assert r.status_code == code, (r.request.url, r.status_code, r.text)
    return r.json() if r.text else None


def login(c, u, p):
    ok(c.post('/api/auth/login', json={'username': u, 'password': p}))
    return c.cookies.get(auth.COOKIE)


def close_code(ws):
    try:
        for _ in range(200):
            m = ws.receive()
            if m.get('type') == 'websocket.close':
                return m.get('code')
    except WebSocketDisconnect as e:
        return e.code
    return None


def recv_json(ws, want, limit=40):
    for _ in range(limit):
        m = ws.receive()
        if m.get('text'):
            j = json.loads(m['text'])
            if j.get('t') == want:
                return j
    raise AssertionError(f'{want} gelmedi')


def box(typ, payload=b''):
    return struct.pack('>I4s', 8 + len(payload), typ.encode()) + payload


def fake_init():
    return box('ftyp', b'isom\x00\x00\x02\x00isomiso6avc1mp41') + box('moov', box('trak', box('mdia', box('avcC', bytes([1, 0x64, 0x00, 0x28, 0xFF, 0xE1])))))


def frame(typ, cam_id, payload):
    return bytes([typ]) + struct.pack('>I', cam_id) + payload


def unit_tests():
    share = {'id': 7, 'token': 'tok', 'pw_hash': 'h1', 'expires_at': None, 'kicked': '[]'}
    v, exp = live_share.make_cookie(share, now=1000)
    assert exp == 1000 + live_share.SESSION_S and live_share.cookie_ok(share, v, now=1001)
    assert not live_share.cookie_ok(share, v, now=exp + 1)                       # süresi doldu
    assert not live_share.cookie_ok({**share, 'pw_hash': 'h2'}, v, now=1001)     # şifre değişti
    assert not live_share.cookie_ok({**share, 'id': 8}, v, now=1001)             # başka link
    parts = v.split('.')
    assert not live_share.cookie_ok(share, '.'.join([str(exp + 999)] + parts[1:]), now=1001)   # süre oynanmış
    assert not live_share.cookie_ok(share, '.'.join([parts[0], 'a' * 16] + parts[2:]), now=1001)   # cihaz kimliği oynanmış
    v2, _ = live_share.make_cookie(share, now=1000, vid='ab' * 8, name='  Ayşe \n Yılmaz ')
    assert live_share.cookie_vid(share, v2, now=1001) == 'ab' * 8 and live_share.cookie_name_of(v2) == 'Ayşe Yılmaz'
    assert not live_share.cookie_ok({**share, 'kicked': json.dumps([{'vid': 'ab' * 8}])}, v2, now=1001)   # dışarı çıkarılmış cihaz
    assert live_share._device('Mozilla/5.0 (iPhone; CPU iPhone OS 17_0) Version/17.0 Mobile Safari/604.1') == 'iPhone · Safari'
    for bad in ('', 'x', '1.2', None, 'a.b.c', 'a.b.c.d'):
        assert not live_share.cookie_ok(share, bad, now=1001), bad
    d = {'lat': 39.9, 'lon': 32.8, 'alt_rel': 50, 'volt': 22.2, 'curr': 9, 'prearm': ['x'], 'last_text': 'gizli', 'sensors': 1, 'mode': 'AUTO',
         'updated': time.time(), 'last_hb': time.time(), 'sysid': 3, 'msgs': 10}
    p = live_share.public_state(d)
    assert set(p) == set(live_share.PUBLIC_FIELDS) | {'online'} and p['online'] is True and p['lat'] == 39.9 and p['mode'] == 'AUTO', p
    assert live_share.public_state({**d, 'updated': time.time() - 60, 'last_hb': time.time() - 60})['online'] is False
    from app import drone_video
    t = json.loads(drone_video.public_text(json.dumps({'t': 'hello', 'camera': {'id': 1, 'name': 'Gimbal', 'kind': 'rtsp', 'codec': 'h264'}, 'bridge_online': True,
                                                        'state': 'canli', 'detail': 'rtsp://10.0.0.5 hata', 'mime': 'video/mp4', 'stat': {'kbps': 900}})))
    assert t == {'t': 'hello', 'bridge_online': True, 'state': 'canli', 'mime': 'video/mp4'}, t
    t = json.loads(drone_video.public_text(json.dumps({'t': 'hello', 'bridge_online': False, 'state': 'kopru_cevrimdisi', 'mime': None})))
    assert t == {'t': 'hello', 'bridge_online': True, 'state': 'bekliyor', 'mime': None}, t   # köprü durumu dışarı sızmaz
    assert 'detail' not in drone_video.public_text(json.dumps({'t': 'state', 'state': 'hata', 'detail': 'ffmpeg: 10.0.0.5 reddetti'}))
    assert json.loads(drone_video.public_text(json.dumps({'t': 'stat', 'kbps': 800, 'fps': 25, 'age': 0.2}))) == {'t': 'stat', 'age': 0.2}
    assert drone_video.public_text(json.dumps({'t': 'fts', 'ms': 1})) is None and drone_video.public_text('bozuk') is None
    print('  çerez imzası / telemetri süzgeci / görüntü ileti süzgeci testleri geçti')


def main():
    unit_tests()
    live_share.RECHECK_S = 0.4
    with TestClient(app, base_url='https://testserver') as a:
        token = login(a, 'admin@test', 'admin-sifre-1')
        b = ok(a.post('/api/drone/bridges', json={'name': 'Jetson-1', 'platform': 'linux'}))
        key = b['code'].split('/', 1)[1]
        sd = ok(a.post('/api/drone/drones', json={'name': 'Sanal-1', 'protocol': 'sanal'}))
        d2 = ok(a.post('/api/drone/drones', json={'name': 'Gizli-Dron', 'protocol': 'sanal'}))
        cam = ok(a.post('/api/drone/cameras', json={'name': 'Gimbal', 'bridge_id': b['id'], 'drone_id': sd['id'], 'kind': 'rtsp',
                                                     'url': 'rtsp://192.168.144.25:8554/main.264', 'username': 'admin', 'password': KAMERA_PAROLA, 'transport': 'tcp', 'fps': 0}))
        cam_x = ok(a.post('/api/drone/cameras', json={'name': 'Başka kamera', 'bridge_id': b['id'], 'kind': 'rtsp', 'url': 'rtsp://192.168.144.26:8554/x', 'transport': 'tcp', 'fps': 0}))
        pilot = ok(a.post('/api/users', json={'username': 'pilot@test', 'full_name': 'Pilot', 'roles': [auth.PILOT, auth.FIELD_STAFF], 'password': 'Gizli-Parola-77'}))
        lead = ok(a.post('/api/users', json={'username': 'saha@test', 'full_name': 'Saha', 'roles': [auth.FIELD_LEAD], 'password': 'Gizli-Parola-77'}))
        t = ok(a.post('/api/field/tasks', json={'drone_ids': [sd['id'], d2['id']], 'lead_id': lead['id'], 'pilot_id': pilot['id'], 'staff_ids': [pilot['id']]}))
        tid = t['id']
        flights = {f['drone_code']: f for f in ok(a.get(f'/api/field/tasks/{tid}'))['flights']}
        f1, f2 = flights[sd['code']]['id'], flights[d2['code']]['id']

        # --- seçenekler + doğrulama ---
        opt = ok(a.get(f'/api/field/tasks/{tid}/shares'))
        assert opt['shares'] == [] and opt['can_edit'] is True and opt['task']['open'] is True, opt
        assert {x['id'] for x in opt['drones']} == {f1, f2} and [c['id'] for c in opt['cameras']] == [cam['id']], opt   # görevle ilgisiz kamera sunulmaz
        assert KAMERA_PAROLA not in json.dumps(opt) and 'rtsp' not in json.dumps(opt)
        base = {'flight_ids': [f1], 'camera_ids': [cam['id']], 'password': SIFRE, 'title': 'Tanıtım uçuşu', 'hours': 0}
        for body, msg in (({**base, 'flight_ids': []}, 'dron'), ({**base, 'flight_ids': [999999]}, 'görevde yok'), ({**base, 'camera_ids': [999999]}, 'kamera'), ({**base, 'camera_ids': [cam_x['id']]}, 'kamera'),
                          ({**base, 'password': 'abc'}, 'Şifre'), ({**base, 'hours': 99999}, 'Süre')):
            r = a.post(f'/api/field/tasks/{tid}/shares', json=body)
            assert r.status_code == 400 and msg.lower() in r.text.lower(), (body, r.text)
        sh = ok(a.post(f'/api/field/tasks/{tid}/shares', json=base))
        assert sh['path'].startswith('/izle/') and len(sh['path']) > 25 and sh['expires_at'] is None, sh
        tok = sh['path'].split('/')[-1]
        with db.connect() as conn:
            row = db.row(conn.execute('SELECT * FROM field_live_shares WHERE id = ?', (sh['id'],)))
            assert SIFRE not in json.dumps(row) and row['pw_hash'].startswith('pbkdf2_sha256$'), row
            assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action = 'Canlı izleme linki oluşturdu'").fetchone()[0] == 1
        lst = ok(a.get(f'/api/field/tasks/{tid}/shares'))['shares']
        assert len(lst) == 1 and lst[0]['state'] == 'ETKIN' and lst[0]['title'] == 'Tanıtım uçuşu' and lst[0]['cameras'] == ['Gimbal'] and 'pw_hash' not in lst[0], lst
        # yetki: saha modülü olmayan kullanıcı link üretemez / listeleyemez
        other = next(r for r in auth.ROLES if r not in auth.MODULE_ROLES.get('field', []) and r not in auth.MODULE_ROLES.get('drone', []) and r != auth.ADMIN)
        ok(a.post('/api/users', json={'username': 'disari@test', 'full_name': 'Dışarı', 'roles': [other], 'password': 'Gizli-Parola-77'}))
        with TestClient(app, base_url='https://testserver') as o:
            login(o, 'disari@test', 'Gizli-Parola-77')
            assert o.get(f'/api/field/tasks/{tid}/shares').status_code == 403
            assert o.post(f'/api/field/tasks/{tid}/shares', json=base).status_code == 403
            assert o.delete(f"/api/field/shares/{sh['id']}").status_code == 403
        print('  link üretme / doğrulama / yetki testleri geçti')

        # sanal dronlar yalnız görev izlenirken uçar: yetkili kullanıcı Canlı Uçuş'u açık tutar
        with a.websocket_connect('/ws/drone/live', headers={'cookie': f'{auth.COOKIE}={token}'}) as live:
            recv_json(live, 'hello')
            live.send_text(json.dumps({'t': 'watch', 'task_id': tid}))
            recv_json(live, 'hello')

            # --- dış izleyici: hesap oturumu YOK ---
            with TestClient(app, base_url='https://testserver') as p:
                page = p.get(f'/izle/{tok}')
                assert page.status_code == 200 and 'izle.js' in page.text and 'app.js' not in page.text and '/sv/' not in page.text, page.text[:300]
                csp = page.headers['content-security-policy']
                assert "default-src 'none'" in csp and "script-src 'self'" in csp and "frame-ancestors 'none'" in csp and 'unsafe-eval' not in csp, csp
                assert page.headers['cache-control'] == 'no-store' and 'noindex' in page.headers['x-robots-tag']
                assert p.get('/izle/olmayan-link').text == page.text              # geçersiz link de aynı sayfa (varlık sızmaz)
                assert ok(p.get(f'/api/pub/izle/{tok}')) == {'auth': False}
                assert ok(p.get('/api/pub/izle/olmayan-link')) == {'auth': False}
                assert p.get(f'/api/pub/izle/{tok}/live').status_code == 403
                assert p.get(f'/api/pub/izle/{tok}/snapshot/{cam["id"]}.jpg').status_code == 404   # oturumsuz: varlık sızmaz
                assert p.get(f'/api/pub/izle/{tok}/tile/3/1/1').status_code == 404   # karo vekili kaldırıldı
                with p.websocket_connect(f'/ws/pub/izle/{tok}') as w:
                    assert json.loads(w.receive_text()) == {'t': 'error', 'error': 'auth'} and close_code(w) == 4403
                with p.websocket_connect(f'/ws/pub/izle/{tok}/video?camera_id={cam["id"]}') as w:
                    assert json.loads(w.receive_text())['error'] == 'auth' and close_code(w) == 4403
                r1 = p.post(f'/api/pub/izle/{tok}/login', json={'password': 'yanlis'})
                r2 = p.post('/api/pub/izle/olmayan-link/login', json={'password': SIFRE, 'name': 'Ayşe Yılmaz'})
                assert r1.status_code == r2.status_code == 403 and r1.json() == r2.json(), (r1.text, r2.text)
                info = ok(p.post(f'/api/pub/izle/{tok}/login', json={'password': SIFRE, 'name': 'Ayşe Yılmaz'}))
                assert info['auth'] is True and info['title'] == 'Tanıtım uçuşu' and info['live'] is True, info
                assert info['drones'] == [{'key': 1, 'name': 'Sanal-1'}] and info['cameras'] == [{'id': cam['id'], 'name': 'Gimbal', 'hud': 1}], info   # takma dron kimliği
                blob = json.dumps(info, ensure_ascii=False)
                for gizli in ('Gizli-Dron', 'Jetson', t['code'], sd['code'], 'Pilot', 'Saha', 'rtsp', KAMERA_PAROLA, 'Başka kamera', 'bridge'):
                    assert gizli not in blob, (gizli, blob)
                ck = [c for c in p.cookies.jar if c.name.startswith('izle_')]
                assert len(ck) == 1 and auth.COOKIE not in [c.name for c in p.cookies.jar], [c.name for c in p.cookies.jar]
                sc = [h for h in p.post(f'/api/pub/izle/{tok}/login', json={'password': SIFRE, 'name': 'Ayşe Yılmaz'}).headers.get_list('set-cookie') if h.startswith('izle_')][0].lower()
                assert 'httponly' in sc and 'samesite=lax' in sc, sc
                assert ok(p.get(f'/api/pub/izle/{tok}'))['auth'] is True
                # link çerezi uygulamanın HİÇBİR ucunda geçmez
                for url in ('/api/auth/me', '/api/field/tasks', f'/api/field/tasks/{tid}', '/api/drone/bridges', '/api/drone/cameras', f'/api/drone/cameras/{cam["id"]}/snapshot.jpg',
                            f'/api/field/tasks/{tid}/shares', '/api/drone/live'):
                    assert p.get(url).status_code in (401, 403), (url, p.get(url).status_code)
                assert p.post('/api/drone/live/cmd', json={'bridge_id': -sd['id'], 'sysid': 1, 'name': 'arm', 'params': {}}).status_code in (401, 403)
                hdr = {'cookie': '; '.join(f'{c.name}={c.value}' for c in ck)}
                with p.websocket_connect('/ws/drone/live', headers=hdr) as w:
                    assert json.loads(w.receive_text())['error'] == 'auth' and close_code(w) == 4403
                with p.websocket_connect(f'/ws/drone/video/watch?camera_id={cam["id"]}', headers=hdr) as w:
                    assert json.loads(w.receive_text())['error'] == 'auth' and close_code(w) == 4403
                print('  dış izleyici sayfası / şifre / çerez yalıtımı testleri geçti')

                # --- telemetri: yalnız seçilen dron, yalnız izinli alanlar; kanal tek yönlü ---
                with p.websocket_connect(f'/ws/pub/izle/{tok}', headers=hdr) as w:
                    h = json.loads(w.receive_text())
                    assert h['t'] == 'hello' and h['me'] == {'id': None, 'name': '', 'can_command': False} and h['caps'] == [], h
                    assert h['task']['id'] == 0 and h['task']['code'] == 'Tanıtım uçuşu' and [(f['id'], f['sysid'], f['bridge_id'], f['label']) for f in h['flights']] == [(1, 1, live_share.PUB_BRIDGE, 'Sanal-1')], h
                    assert [b['bridge_id'] for b in h['bridges']] == [live_share.PUB_BRIDGE] and set(h['bridges'][0]['drones']) <= {'1'}, h
                    hb = json.dumps(h, ensure_ascii=False)
                    for gizli in ('Gizli-Dron', 'Jetson', t['code'], sd['code'], 'Pilot', 'Saha', 'rtsp', KAMERA_PAROLA):
                        assert gizli not in hb, (gizli, hb)
                    st = None
                    for _ in range(60):
                        m = recv_json(w, 'status')
                        assert set(m) == {'t', 'bridge_id', 'sysid', 'state'} and m['bridge_id'] == live_share.PUB_BRIDGE and m['sysid'] == 1, m
                        st = m['state']
                        if st and st['lat'] is not None:
                            break
                    assert st and set(st) == set(live_share.PUBLIC_FIELDS) | {'online', 'sysid'} and st['sysid'] == 1 and st['online'] is True and abs(st['lat']) > 1, st
                    w.send_text(json.dumps({'t': 'cmd', 'rid': 'x', 'bridge_id': -sd['id'], 'sysid': 1, 'name': 'arm', 'params': {}}))   # yok sayılır
                    w.send_text(json.dumps({'t': 'cmd', 'rid': 'y', 'bridge_id': live_share.PUB_BRIDGE, 'sysid': 1, 'name': 'arm', 'params': {}}))
                    w.send_text(json.dumps({'t': 'watch', 'task_id': tid}))
                    for _ in range(8):
                        m = json.loads(w.receive_text())
                        assert m['t'] == 'status' and m['sysid'] == 1, m
                    lv = ok(p.get(f'/api/pub/izle/{tok}/live'))
                    assert lv['can_command'] is False and lv['task']['id'] == 0 and [f['id'] for f in lv['flights']] == [1], lv
                    for gizli in ('Gizli-Dron', 'Jetson', t['code'], sd['code'], 'Pilot', 'Saha', 'rtsp', KAMERA_PAROLA):
                        assert gizli not in json.dumps(lv, ensure_ascii=False), (gizli, lv)
                    assert p.get(f'/api/pub/izle/{tok}/snapshot/{cam_x["id"]}.jpg').status_code == 404   # linkte olmayan kamera
                    assert ok(a.get(f'/api/field/tasks/{tid}/shares'))['shares'][0]['watching'] == 1
                    # --- izleyen sayısı (izleyiciye yalnız sayı) + yöneticiye ayrıntı + dışarı çıkarma ---
                    lst = ok(a.get(f'/api/field/tasks/{tid}/shares'))
                    vw = lst['shares'][0]['viewers']
                    assert lst['can_kick'] is True and len(vw) == 1 and vw[0]['name'] == 'Ayşe Yılmaz' and vw[0]['tabs'] == 1 and set(vw[0]) == {'vid', 'name', 'ip', 'device', 'since', 'tabs'}, lst
                    with p.websocket_connect(f'/ws/pub/izle/{tok}', headers=hdr) as w2:   # aynı cihazın ikinci sekmesi: kişi sayısı değişmez
                        assert recv_json(w2, 'viewers') == {'t': 'viewers', 'n': 1}
                        assert ok(a.get(f'/api/field/tasks/{tid}/shares'))['shares'][0]['viewers'][0]['tabs'] == 2
                    assert a.post(f"/api/field/shares/{sh['id']}/kick", json={'vid': 'zz'}).status_code == 422
                    ok(a.post(f"/api/field/shares/{sh['id']}/kick", json={'vid': vw[0]['vid']}))
                    assert recv_json(w, 'kicked', limit=60) == {'t': 'kicked'} and close_code(w) == 4411
                assert ok(p.get(f'/api/pub/izle/{tok}')) == {'auth': False} and p.get(f'/api/pub/izle/{tok}/live').status_code == 403
                with p.websocket_connect(f'/ws/pub/izle/{tok}', headers=hdr) as w:
                    assert json.loads(w.receive_text())['error'] == 'auth' and close_code(w) == 4403
                r = p.post(f'/api/pub/izle/{tok}/login', json={'password': SIFRE, 'name': 'Başka İsim'})   # aynı cihaz, şifre doğru: yine giremez
                assert r.status_code == 403 and r.json()['detail'] == 'kicked', r.text
                assert p.post(f'/api/pub/izle/{tok}/login', json={'password': 'yanlis', 'name': 'Başka İsim'}).json()['detail'] != 'kicked'
                bl = ok(a.get(f'/api/field/tasks/{tid}/shares'))['shares'][0]
                assert bl['watching'] == 0 and [b['name'] for b in bl['blocked']] == ['Ayşe Yılmaz'], bl
                with TestClient(app, base_url='https://testserver') as px:   # başka cihaz etkilenmez; ad soyad zorunlu
                    r = px.post(f'/api/pub/izle/{tok}/login', json={'password': SIFRE, 'name': ' A '})
                    assert r.status_code == 422 and r.json()['detail'] == 'name', r.text
                    assert px.post(f'/api/pub/izle/{tok}/login', json={'password': SIFRE}).status_code == 422
                    ok(px.post(f'/api/pub/izle/{tok}/login', json={'password': SIFRE, 'name': 'Mehmet Demir'}))
                ok(a.post(f"/api/field/shares/{sh['id']}/unblock", json={'vid': vw[0]['vid']}))
                assert ok(p.get(f'/api/pub/izle/{tok}'))['auth'] is True   # engel kalkınca eski oturum yeniden geçerli
                with db.connect() as conn:
                    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action LIKE '%izleyici çıkardı%' AND detail LIKE '%Ayşe Yılmaz%'").fetchone()[0] == 1
                with db.connect() as conn:
                    assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action LIKE '%komut%' AND detail LIKE '%arm%'").fetchone()[0] == 0
                print('  telemetri kanalı (alan süzgeci, tek yön) testleri geçti')

                # --- görüntü: yalnız seçilen kamera, süzülmüş iletiler ---
                with p.websocket_connect(f'/ws/pub/izle/{tok}/video?camera_id={cam_x["id"]}', headers=hdr) as w:
                    assert json.loads(w.receive_text())['t'] == 'error' and close_code(w) == 4404
                with a.websocket_connect('/ws/drone/video') as br:
                    br.send_text(json.dumps({'v': 1, 't': 'auth', 'key': key, 'host': 'jetson', 'platform': 'linux', 'bridge_ver': '1.1.8', 'caps': ['video']}))
                    assert json.loads(br.receive_text())['t'] == 'auth_ok'
                    with p.websocket_connect(f'/ws/pub/izle/{tok}/video?camera_id={cam["id"]}', headers=hdr) as w:
                        hello = json.loads(w.receive_text())
                        assert set(hello) == {'t', 'bridge_online', 'state', 'mime'} and hello['bridge_online'] is True, hello
                        assert recv_json(br, 'want') == {'t': 'want', 'camera_id': cam['id'], 'on': True}
                        br.send_text(json.dumps({'t': 'vstate', 'camera_id': cam['id'], 'state': 'canli', 'detail': 'rtsp://192.168.144.25 Yayında', 'mime': 'video/mp4; codecs="avc1.640028"'}))
                        s = recv_json(w, 'state')
                        assert s == {'t': 'state', 'state': 'canli', 'mime': 'video/mp4; codecs="avc1.640028"'}, s
                        init = fake_init()
                        br.send_bytes(frame(1, cam['id'], init))
                        got = None
                        for _ in range(10):
                            m = w.receive()
                            if m.get('bytes'):
                                got = m['bytes']
                                break
                            assert '192.168' not in (m.get('text') or '') and 'kbps' not in (m.get('text') or ''), m
                        assert got == bytes([1]) + init
                        w.send_text('{"t":"ping","c":1}')
                        assert set(recv_json(w, 'pong')) == {'t', 'pong', 'age', 'ms', 'c'} - {'pong'}
                        # link iptal edilince görüntü ve telemetri kesilir
                        with p.websocket_connect(f'/ws/pub/izle/{tok}', headers=hdr) as wt:
                            recv_json(wt, 'hello')
                            ok(a.delete(f"/api/field/shares/{sh['id']}"))
                            assert recv_json(wt, 'ended', limit=200) == {'t': 'ended'} and close_code(wt) == 4410
                        assert close_code(w) == 4410
                assert ok(p.get(f'/api/pub/izle/{tok}')) == {'auth': False}
                assert p.post(f'/api/pub/izle/{tok}/login', json={'password': SIFRE, 'name': 'Ayşe Yılmaz'}).status_code == 403
                assert p.get(f'/api/pub/izle/{tok}/live').status_code == 403
                assert ok(a.get(f'/api/field/tasks/{tid}/shares'))['shares'][0]['state'] == 'IPTAL'
                print('  görüntü kanalı / iptal testleri geçti')

            # --- süre + görev kapanışı + deneme sınırı ---
            sh2 = ok(a.post(f'/api/field/tasks/{tid}/shares', json={**base, 'camera_ids': [], 'title': None, 'hours': 2}))
            tok2 = sh2['path'].split('/')[-1]
            assert sh2['expires_at'] and ok(a.get(f'/api/field/tasks/{tid}/shares'))['shares'][0]['cameras'] == []
            with TestClient(app, base_url='https://testserver') as p2:
                info = ok(p2.post(f'/api/pub/izle/{tok2}/login', json={'password': SIFRE, 'name': 'Ayşe Yılmaz'}))
                assert info['title'] == 'Sanal-1' and info['cameras'] == [], info
                hdr2 = {'cookie': '; '.join(f'{c.name}={c.value}' for c in p2.cookies.jar)}
                with db.connect() as conn:   # süre doldu
                    conn.execute("UPDATE field_live_shares SET expires_at = '2020-01-01T00:00:00' WHERE id = ?", (sh2['id'],)); conn.commit()
                assert ok(p2.get(f'/api/pub/izle/{tok2}')) == {'auth': False}
                with p2.websocket_connect(f'/ws/pub/izle/{tok2}', headers=hdr2) as w:
                    assert json.loads(w.receive_text())['error'] == 'auth' and close_code(w) == 4403
                assert ok(a.get(f'/api/field/tasks/{tid}/shares'))['shares'][0]['state'] == 'SURESI_DOLDU'
            sh3 = ok(a.post(f'/api/field/tasks/{tid}/shares', json={**base, 'camera_ids': []}))
            tok3 = sh3['path'].split('/')[-1]
            with TestClient(app, base_url='https://testserver') as p3:
                for _ in range(live_share.FAIL_MAX):
                    assert p3.post(f'/api/pub/izle/{tok3}/login', json={'password': 'yanlis-sifre'}).status_code == 403
                assert p3.post(f'/api/pub/izle/{tok3}/login', json={'password': SIFRE, 'name': 'Ayşe Yılmaz'}).status_code == 429   # doğru şifre de beklemeli
                live_share._fails.clear()
                ok(p3.post(f'/api/pub/izle/{tok3}/login', json={'password': SIFRE, 'name': 'Ayşe Yılmaz'}))
                hdr3 = {'cookie': '; '.join(f'{c.name}={c.value}' for c in p3.cookies.jar)}
                with p3.websocket_connect(f'/ws/pub/izle/{tok3}', headers=hdr3) as w:
                    recv_json(w, 'hello')
                    ok(a.post(f'/api/field/tasks/{tid}/cancel'))                 # görev kapandı → yayın biter
                    assert recv_json(w, 'ended', limit=200) == {'t': 'ended'} and close_code(w) == 4410
                assert ok(p3.get(f'/api/pub/izle/{tok3}'))['live'] is False
            r = a.post(f'/api/field/tasks/{tid}/shares', json=base)
            assert r.status_code == 400 and 'açık' in r.text, r.text
            print('  süre / deneme sınırı / görev kapanışı testleri geçti')
    print('test_live_share: TÜM TESTLER GEÇTİ')


if __name__ == '__main__':
    main()
