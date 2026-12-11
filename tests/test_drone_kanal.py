"""Çok hatlı köprü (Hepgo Köprü Servisi): tek köprü koduyla ek hatlar → sunucuda alt köprü kayıtları.
  - auth {channel: N} (2..8) → '<ad> · Hat N' alt kaydı oluşur / yeniden kullanılır; ana hat düşmez (4409 yok)
  - geçersiz hat no / pasif alt kayıt / eşleştirme koduyla ek hat → 4403
  - alt kayıt için eşleştir / kod yenile → 400; ana köprü adı değişince alt adlar izler; ana köprü silinince alt kayıtlar da silinir
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_drone_kanal
"""
import faulthandler
import json
import os
import tempfile

faulthandler.dump_traceback_later(120, exit=True)
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DRONE_PKG='1', CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')

from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from app import drone_hub  # noqa: E402
from app.main import app  # noqa: E402


def ok(r, code=200):
    assert r.status_code == code, (r.request.url, r.status_code, r.text)
    return r.json() if r.text else None


def kapanis(ws):
    try:
        ws.receive_text()
    except WebSocketDisconnect as e:
        return e.code
    return None


ACIK = []


def baglan(a, key, **ek):
    ws = a.websocket_connect('/ws/drone/bridge').__enter__()
    ACIK.append(ws)
    ws.send_text(json.dumps({'v': 1, 't': 'auth', 'key': key, 'host': 'servis-pc', 'platform': 'windows', 'bridge_ver': '2.0.0', **ek}))
    return ws, json.loads(ws.receive_text())


def main():
    a = TestClient(app).__enter__()   # kapanış beklenmez (açık köprü bağlantıları); süreç os._exit ile biter
    if True:
        ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
        b = ok(a.post('/api/drone/bridges', json={'name': 'Yer İstasyonu', 'platform': 'windows'}))
        key = b['code'].split('/', 1)[1]

        ana, m = baglan(a, key)
        assert m['t'] == 'auth_ok' and m['bridge_id'] == b['id'] and m['channel'] == 1 and m['channels_max'] == drone_hub.MAX_CHANNELS, m

        # ek hat: alt kayıt oluşur, ana hat bağlı kalır
        h2, m2 = baglan(a, key, channel=2)
        assert m2['t'] == 'auth_ok' and m2['channel'] == 2 and m2['bridge_id'] != b['id'] and m2['name'] == 'Yer İstasyonu · Hat 2', m2
        assert b['id'] in drone_hub.BRIDGES and m2['bridge_id'] in drone_hub.BRIDGES
        rows = {r['id']: r for r in ok(a.get('/api/drone/bridges'))}
        alt = rows[m2['bridge_id']]
        assert alt['parent_id'] == b['id'] and alt['channel'] == 2 and alt['online'] and not alt['has_key'], alt
        assert rows[b['id']]['parent_id'] is None and rows[b['id']]['online']

        # aynı hat yeniden bağlanınca AYNI alt kayıt (yenisi oluşmaz); eski bağlantı 4409 ile kapanır
        h2b, m2b = baglan(a, key, channel=2)
        assert m2b['bridge_id'] == m2['bridge_id'], m2b
        assert kapanis(h2) == 4409
        assert len(ok(a.get('/api/drone/bridges'))) == 2

        # geçersiz hat numaraları → 4403 (ana hat etkilenmez)
        for ch in (0, -3, 9, 'x'):
            ws, me = baglan(a, key, channel=ch)
            if ch == 0:   # 0 / boş = ana hat sayılır: ana hattın yerine geçer
                assert me['t'] == 'auth_ok' and me['channel'] == 1, me
                assert kapanis(ana) == 4409
                ana = ws
                continue
            assert me['t'] == 'auth_err' and me['code'] == 4403, (ch, me)
            assert kapanis(ws) == 4403
        assert b['id'] in drone_hub.BRIDGES

        # eşleştirme koduyla ek hat açılmaz
        pc = ok(a.post(f"/api/drone/bridges/{b['id']}/pair"))
        ws = a.websocket_connect('/ws/drone/bridge').__enter__()
        ws.send_text(json.dumps({'v': 1, 't': 'pair', 'code': pc['code'], 'channel': 3}))
        assert json.loads(ws.receive_text())['t'] == 'auth_err'
        assert len(ok(a.get('/api/drone/bridges'))) == 2

        # alt kayıt: eşleştir / kod yenile yok
        assert a.post(f"/api/drone/bridges/{alt['id']}/pair").status_code == 400
        assert a.post(f"/api/drone/bridges/{alt['id']}/rekey").status_code == 400

        assert drone_hub._task_allowed is not None

        # ana köprü adı değişince alt ad izler
        ok(a.put(f"/api/drone/bridges/{b['id']}", json={'name': 'GCS-1', 'platform': 'windows', 'owner_id': None, 'active': True}))
        rows = {r['id']: r for r in ok(a.get('/api/drone/bridges'))}
        assert rows[alt['id']]['name'] == 'GCS-1 · Hat 2', rows[alt['id']]

        # alt kayıt pasifleştirilirse o hat açılamaz
        ok(a.post(f"/api/drone/bridges/{alt['id']}/disconnect"))
        ok(a.put(f"/api/drone/bridges/{alt['id']}", json={'name': 'GCS-1 · Hat 2', 'platform': 'windows', 'active': False}))
        ws, me = baglan(a, key, channel=2)
        assert me['t'] == 'auth_err', me
        ok(a.put(f"/api/drone/bridges/{alt['id']}", json={'name': 'GCS-1 · Hat 2', 'platform': 'windows', 'active': True}))
        h2c, m2c = baglan(a, key, channel=2)
        assert m2c['t'] == 'auth_ok' and m2c['bridge_id'] == alt['id'], (m2c, alt['id'])

        # kod yenilenince ana + ek hat düşer; eski anahtar ek hat için de geçersiz
        yeni = ok(a.post(f"/api/drone/bridges/{b['id']}/rekey"))
        ws, me = baglan(a, key, channel=2)
        assert me['t'] == 'auth_err', me
        yeni_key = yeni['code'].split('/', 1)[1]
        ws, me = baglan(a, yeni_key, channel=4)
        assert me['t'] == 'auth_ok' and me['name'] == 'GCS-1 · Hat 4', me
        ws.close()

        # ana köprü bağlıyken / ek hattı bağlıyken silinmez; hepsi kapanınca alt kayıtlarla birlikte silinir
        for ws in ACIK:   # istemci uçlarını kapat (TestClient'ta sunucu kapanışı istemci okuyana dek işlenmez)
            try:
                ws.close()
            except Exception:   # noqa: BLE001
                pass
        import time
        for _ in range(50):
            if not drone_hub.BRIDGES:
                break
            time.sleep(0.05)
        assert not drone_hub.BRIDGES, list(drone_hub.BRIDGES)
        ok(a.delete(f"/api/drone/bridges/{b['id']}"))
        assert ok(a.get('/api/drone/bridges')) == []
    print('test_drone_kanal: TAMAM', flush=True)
    os._exit(0)


if __name__ == '__main__':
    try:
        main()
    except BaseException:   # açık WebSocket'ler TestClient kapanışını bekletir: hatayı yaz ve hemen çık
        import traceback
        traceback.print_exc()
        os._exit(1)
