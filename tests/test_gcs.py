"""Yer Kontrol (app/gcs.py): dron / kamera kayıtları, gizli köprü, bağlantı geçmişi, ekran WebSocket'i, köprü programı yükleme.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_gcs
"""
import faulthandler
import json
import os
import tempfile
import time

faulthandler.dump_traceback_later(120, exit=True)
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DRONE_PKG='1', CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0', HEPGO_YERKONTROL_DIR=tempfile.mkdtemp())

from fastapi.testclient import TestClient  # noqa: E402

from app import drone_hub, gcs  # noqa: E402
from app.main import app  # noqa: E402


def ok(r, code=200):
    assert r.status_code == code, (r.request.url, r.status_code, r.text)
    return r.json() if r.text else None


def heartbeat(sysid=1, armed=False):
    from pymavlink.dialects.v20 import ardupilotmega as mav
    m = mav.MAVLink(None, srcSystem=sysid, srcComponent=1)
    return m.heartbeat_encode(2, 3, 128 if armed else 0, 5, 4).pack(m) + m.global_position_int_encode(0, 399000000, 327000000, 900000, 12000, 0, 0, 0, 9000).pack(m)


def main():
    a = TestClient(app).__enter__()
    ok(a.get('/api/gcs/drones'), 401)
    ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
    m = ok(a.get('/api/gcs/meta'))
    assert m['vehicles'] == {'plane': 'Sabit Kanat', 'copter': 'Multikopter'} and set(m['links']) == {'udp', 'tcp', 'udpci', 'serial'} and m['write']['drones'], m
    assert ok(a.get('/api/gcs/drones')) == [] and ok(a.get('/api/gcs/cameras')) == []

    # --- dron: doğrulama + kayıt ---
    for kotu in ({'name': '', 'link': {'type': 'udp'}}, {'name': 'x', 'vehicle': 'roket', 'link': {'type': 'udp'}}, {'name': 'x', 'link': {'type': 'ftp'}},
                 {'name': 'x', 'link': {'type': 'serial', 'serial': ''}}, {'name': 'x', 'link': {'type': 'tcp', 'host': '', 'port': 5760}},
                 {'name': 'x', 'link': {'type': 'udp', 'port': 70000}}):
        ok(a.post('/api/gcs/drones', json=kotu), 400)
    d = ok(a.post('/api/gcs/drones', json={'name': 'MKE-01', 'color': '#FF8800', 'vehicle': 'plane', 'software': 'mavlink',
                                           'link': {'type': 'serial', 'serial': 'COM5', 'baud': 57600}}))
    assert d['name'] == 'MKE-01' and d['color'] == '#ff8800' and d['vehicle_text'] == 'Sabit Kanat' and d['link_text'] == 'Serial · COM5 · 57600', d
    assert not d['online'] and d['sessions'] == 0 and d['drops'] == 0 and d['total_s'] == 0 and 'key' not in json.dumps(d)
    # gizli köprü Dron Yönetimi'nde görünmez
    assert ok(a.get('/api/drone/bridges')) == []
    k = ok(a.get('/api/gcs/drones/{}/key'.format(d['id'])))
    assert len(k['key']) > 30 and k['link'] == {'type': 'serial', 'serial': 'COM5', 'baud': 57600}

    # --- ekran WS: çevrimdışı ---
    ws = a.websocket_connect('/ws/gcs/drone/{}'.format(d['id'])).__enter__()
    h = json.loads(ws.receive_text())
    assert h['t'] == 'hello' and h['drone']['name'] == 'MKE-01' and h['trail'] == [] and h['can_command'], h
    s = json.loads(ws.receive_text())
    assert s['t'] == 's' and not s['online'] and s['d'] is None, s

    # --- köprü bağlanır (köprü programının yaptığı): çevrimiçi + telemetri + oturum ---
    kb = a.websocket_connect('/ws/drone/bridge').__enter__()
    kb.send_text(json.dumps({'v': 1, 't': 'auth', 'key': k['key'], 'host': 'yer-pc', 'platform': 'windows', 'bridge_ver': '1.0.0'}))
    assert json.loads(kb.receive_text())['t'] == 'auth_ok'
    kb.send_bytes(heartbeat())
    son = time.time() + 10
    while time.time() < son:
        s = json.loads(ws.receive_text())
        if s.get('t') == 's' and s['online'] and s['d']:
            break
    assert s['online'] and s['telemetry'] and s['d']['mode'] and abs(s['d']['lat'] - 39.9) < 1e-6 and s['d']['alt_rel'] == 12.0 and s['connected_at'], s
    r = ok(a.get('/api/gcs/drones'))[0]
    assert r['online'] and r['telemetry'] and r['sessions'] == 1 and r['drops'] == 0 and r['host'] == 'yer-pc' and r['connected_at'] and r['sysid'] == 1, r
    assert ok(a.get('/api/drone/bridges')) == []
    # ARM + irtifa → uçuş kaydı (kalkış zamanı)
    kb.send_bytes(heartbeat(armed=True))
    son = time.time() + 10
    while time.time() < son:
        s = json.loads(ws.receive_text())
        if s.get('t') == 's' and s.get('flight') and s['flight']['takeoff_at']:
            break
    assert s['flight']['armed_at'] and s['flight']['takeoff_at'] and not s['flight']['land_at'], s
    assert gcs.IZ[d['id']], 'iz boş'
    # köprü kopar → çevrimdışı, kayıt listede kalır, geçmişte KOPTU
    kb.close()
    son = time.time() + 10
    while time.time() < son:
        r = ok(a.get('/api/gcs/drones'))[0]
        if not r['online'] and r['drops'] == 1:
            break
        time.sleep(0.2)
    assert not r['online'] and r['sessions'] == 1 and r['drops'] == 1 and r['last_seen'], r
    g = ok(a.get('/api/gcs/drones/{}/sessions'.format(d['id'])))
    assert len(g['sessions']) == 1 and g['sessions'][0]['status'] == 'KOPTU' and not g['sessions'][0]['open'] and len(g['flights']) == 1, g
    ws.close()

    d2 = ok(a.put('/api/gcs/drones/{}'.format(d['id']), json={'name': 'MKE-01B', 'vehicle': 'copter', 'link': {'type': 'udpci', 'host': '10.0.0.5', 'port': 14550}}))
    assert d2['name'] == 'MKE-01B' and d2['link_text'] == 'UDPCI · 10.0.0.5:14550' and d2['sessions'] == 1, d2

    # --- kamera ---
    ok(a.post('/api/gcs/cameras', json={'name': 'Gimbal', 'kind': 'rtsp', 'url': 'http://x'}), 400)
    ok(a.post('/api/gcs/cameras', json={'name': 'Gimbal', 'kind': 'usb', 'url': ''}), 400)
    c = ok(a.post('/api/gcs/cameras', json={'name': 'Gimbal', 'kind': 'rtsp', 'url': 'rtsp://192.168.144.25:8554/main.264', 'resolution': '720p', 'fps': 15,
                                            'username': 'admin', 'password': 'gizli-parola'}))
    assert c['kind_text'] == 'RTSP' and c['resolution'] == '720p' and c['has_password'] and not c['online'] and c['camera_id'] and 'gizli-parola' not in json.dumps(c), c
    assert ok(a.get('/api/drone/cameras')) == [], 'Yer Kontrol kamerası Dron Kameraları listesinde görünmemeli'
    ck = ok(a.get('/api/gcs/cameras/{}/key'.format(c['id'])))
    assert len(ck['key']) > 30 and ck['camera_id'] == c['camera_id']
    c2 = ok(a.post('/api/gcs/cameras', json={'name': 'USB Kamera', 'kind': 'usb', 'url': 'Integrated Webcam'}))
    c3 = ok(a.post('/api/gcs/cameras', json={'name': 'RTP', 'kind': 'rtp', 'rtp_port': 5600}))
    assert c3['rtp_port'] == 5600 and c2['url'] == 'Integrated Webcam'
    assert len(ok(a.get('/api/gcs/cameras'))) == 3
    assert ok(a.get('/api/gcs/cameras/{}/sessions'.format(c['id']))) == {'sessions': []}

    # --- köprü programı: yükleme + indirme ---
    assert ok(a.get('/api/gcs/app')) == {'version': None, 'files': []}
    ok(a.post('/api/gcs/app', data={'version': '1.0.0'}, files={'file': ('YerKontrol.exe', b'PK' + b'x' * 200000)}), 400)
    ok(a.post('/api/gcs/app', data={'version': 'abc'}, files={'file': ('YerKontrol.exe', b'MZ' + b'x' * 200000)}), 400)
    ok(a.post('/api/gcs/app', data={'version': '1.0.0'}, files={'file': ('HepgoYerKontrol-1.0.0-kur.exe', b'MZ' + b'x' * 200000)}))
    ap = ok(a.get('/api/gcs/app'))
    assert ap['version'] == '1.0.0' and ap['files'][0]['size'] == 200002 and ap['files'][0]['sha256'], ap
    assert a.get(ap['files'][0]['url']).content[:2] == b'MZ'

    # --- silme: gizli köprü ve kamera satırı da gider ---
    # --- Mission Planner aktarımı: IP kilidini reddedilmiş adrese devretme / kaldırma (Telemetri ekranı) ---
    from types import SimpleNamespace
    from app import drone_mprelay
    olay = []
    sahte = SimpleNamespace(locked_ip='1.1.1.1', peer=('1.1.1.1', 5), connected_at=1.0, rejected_ips={'2.2.2.2'}, dropped_ip=3, closed=False,
                            _tcp_drop_all=lambda: olay.append('kopar'), _event=lambda *x, **k: olay.append('olay'), _audit=lambda *x: olay.append(x[0]))
    drone_mprelay.RELAYS[-d['id']] = sahte
    kul, g0 = {'id': 1}, {'id': d['id']}
    assert gcs.mp_kilit(kul, g0, False, {'t': 'mp_reset'}, None)['ok'] is False and sahte.locked_ip == '1.1.1.1'        # yazma yetkisi yok
    y = gcs.mp_kilit(kul, g0, True, {'t': 'mp_allow', 'ip': '9.9.9.9'}, None)
    assert y['ok'] is False and 'reddedilenler' in y['error'] and sahte.locked_ip == '1.1.1.1', y                       # denememiş adres seçilemez
    sahte.info = lambda: {'host': 'h', 'port': 1, 'connected': False, 'peer': None, 'locked_ip': sahte.locked_ip, 'transport': None, 'rx_packets': 0,
                          'tx_packets': 0, 'closes_in_s': 9, 'opened_by': 'x', 'open_mode': False, 'clients': []}
    sahte.opened_at = 1.0
    y = gcs.mp_kilit(kul, g0, True, {'t': 'mp_allow', 'ip': '2.2.2.2'}, None)
    assert y['ok'] and y['mp']['locked_ip'] == '2.2.2.2' and y['mp']['rejected'] == [] and sahte.peer is None and 'kopar' in olay, (y, olay)
    assert 'Mission Planner aktarımı: IP kilidi devredildi' in olay
    y = gcs.mp_kilit(kul, g0, True, {'t': 'mp_reset'}, None)
    assert y['ok'] and y['mp']['locked_ip'] is None, y
    del drone_mprelay.RELAYS[-d['id']]
    assert gcs.mp_kilit(kul, g0, True, {'t': 'mp_reset'}, None)['error'] == 'Aktarım açık değil'

    # --- uzaktan yönetim: köprü programı yoklaması + komut kuyruğu ---
    inst = 'x' * 24
    ok(a.post('/api/gcs/program/poll', json={'inst': 'kisa'}), 400)
    assert ok(a.get('/api/gcs/programs')) == {'programs': [], 'can_exit': True}
    ok(a.post('/api/gcs/drones/{}/remote'.format(d['id']), json={'cmd': 'start'}), 409)          # açık program yok
    assert ok(a.post('/api/gcs/program/poll', json={'inst': inst, 'host': 'PC-1', 'ver': '1.1.0', 'running': []})) == {'cmds': [], 'interval': 3}
    pr = ok(a.get('/api/gcs/programs'))['programs']
    assert len(pr) == 1 and pr[0]['host'] == 'PC-1' and pr[0]['running'] == 0 and inst not in json.dumps(pr), pr
    ok(a.post('/api/gcs/drones/{}/remote'.format(d['id']), json={'cmd': 'ucur'}), 400)
    ok(a.post('/api/gcs/drones/{}/remote'.format(d['id']), json={'cmd': 'stop'}), 409)           # çalışmıyor
    n = ok(a.post('/api/gcs/drones/{}/remote'.format(d['id']), json={'cmd': 'start'}))['n']
    ok(a.post('/api/gcs/drones/{}/remote'.format(d['id']), json={'cmd': 'start'}), 409)          # bekleyen komut var
    r = ok(a.get('/api/gcs/drones'))[0]
    assert r['programs'] == 1 and r['program'] is None and r['remote']['state'] == 'bekliyor' and r['remote']['cmd'] == 'start', r
    y = ok(a.post('/api/gcs/program/poll', json={'inst': inst, 'host': 'PC-1', 'ver': '1.1.0', 'running': []}))
    assert y['cmds'] == [{'n': n, 'tur': 'dron', 'id': d['id'], 'cmd': 'start'}], y
    y = ok(a.post('/api/gcs/program/poll', json={'inst': inst, 'host': 'PC-1', 'ver': '1.1.0', 'running': [{'tur': 'dron', 'id': d['id']}], 'results': [{'n': n, 'ok': True}]}))
    assert y['cmds'] == [], y
    r = ok(a.get('/api/gcs/drones'))[0]
    assert r['program']['host'] == 'PC-1' and r['remote']['state'] == 'tamam', r
    ok(a.post('/api/gcs/drones/{}/remote'.format(d['id']), json={'cmd': 'start'}), 409)          # zaten çalışıyor
    n2 = ok(a.post('/api/gcs/drones/{}/remote'.format(d['id']), json={'cmd': 'stop'}))['n']
    ok(a.post('/api/gcs/program/poll', json={'inst': inst, 'running': [{'tur': 'dron', 'id': d['id']}], 'results': [{'n': n2, 'ok': False, 'error': 'port meşgul'}]}))
    r = ok(a.get('/api/gcs/drones'))[0]
    assert r['remote']['state'] == 'hata' and r['remote']['error'] == 'port meşgul', r
    n3 = ok(a.post('/api/gcs/cameras/{}/remote'.format(c['id']), json={'cmd': 'start'}))['n']
    ok(a.post('/api/gcs/programs/{}/exit'.format('yok')), 404)
    ok(a.post('/api/gcs/programs/{}/exit'.format(pr[0]['id'])))
    y = ok(a.post('/api/gcs/program/poll', json={'inst': inst, 'running': []}))
    assert [x['cmd'] for x in y['cmds']] == ['start', 'exit'] and y['cmds'][0]['n'] == n3, y
    ok(a.post('/api/gcs/program/poll', json={'inst': inst, 'running': [], 'bye': True}))         # program kapanırken veda eder
    assert ok(a.get('/api/gcs/programs'))['programs'] == []
    r = ok(a.get('/api/gcs/cameras'))
    r = next(x for x in r if x['id'] == c['id'])
    assert r['remote']['state'] == 'hata' and 'kapandı' in r['remote']['error'] and r['programs'] == 0, r
    # yoklamayı kesen program bir süre sonra çevrimdışı sayılır
    ok(a.post('/api/gcs/program/poll', json={'inst': inst, 'running': []}))
    gcs.PROGRAMLAR[inst]['last'] -= gcs.PROG_CANLI_SN + 1
    assert ok(a.get('/api/gcs/programs'))['programs'] == []

    ok(a.delete('/api/gcs/drones/{}'.format(d['id'])))
    ok(a.delete('/api/gcs/cameras/{}'.format(c['id'])))
    assert ok(a.get('/api/gcs/drones')) == [] and len(ok(a.get('/api/gcs/cameras'))) == 2
    from app import db
    with db.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM drone_bridges WHERE scope = 'gcs'").fetchone()[0] == 2
        assert conn.execute('SELECT COUNT(*) FROM drone_cameras').fetchone()[0] == 2
    assert drone_hub.BRIDGES == {}
    print('test_gcs: TAMAM', flush=True)
    os._exit(0)


if __name__ == '__main__':
    try:
        main()
    except BaseException:
        import traceback
        traceback.print_exc()
        os._exit(1)
