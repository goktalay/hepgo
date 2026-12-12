"""Yer Kontrol › Mission Planner aktarımı KİLİTSİZ kip (drone_mprelay open_mode): IP kilidi yok, her adres doğrudan bağlanır, birden çok
yer istasyonu aynı anda (UDP iki ayrı IP + TCP) — dron verisi hepsine gider, hepsinin gönderdiği köprüye iletilir.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_gcs_mprelay
"""
import json
import os
import socket
import time

from tests.test_drone_mprelay import app, drone_hb, gcs_hb, ok, recv_raw_up, recv_udp, wait, udp_sock  # noqa: E402 — ortamı da kurar
from fastapi.testclient import TestClient  # noqa: E402

from app import drone_hub, drone_mprelay  # noqa: E402


def ws_bekle(ws, tur):
    while True:
        m = json.loads(ws.receive_text())
        if m.get('t') == tur:
            return m


def main():
    a = TestClient(app).__enter__()
    ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
    d = ok(a.post('/api/gcs/drones', json={'name': 'KARAPINAR', 'vehicle': 'plane', 'link': {'type': 'udp', 'port': 14550}}))
    key = ok(a.get('/api/gcs/drones/{}/key'.format(d['id'])))['key']
    with a.websocket_connect('/ws/drone/bridge') as kopru, a.websocket_connect('/ws/gcs/drone/{}'.format(d['id'])) as ekran:
        kopru.send_text(json.dumps({'v': 1, 't': 'auth', 'key': key, 'host': 'pc', 'platform': 'windows', 'bridge_ver': '1.1.0', 'caps': ['link', 'mp_relay']}))
        assert json.loads(kopru.receive_text())['t'] == 'auth_ok'
        kopru.send_bytes(drone_hb(1))
        assert wait(lambda: any(1 in b.drones for b in drone_hub.BRIDGES.values()))
        ekran.send_text(json.dumps({'t': 'mp_start'}))
        y = ws_bekle(ekran, 'mp_res')
        assert y['ok'] and y['mp']['active'] and y['mp']['open'] is True and y['mp']['clients'] == [] and y['mp']['locked_ip'] is None, y
        port, r = y['mp']['port'], drone_mprelay.get_gcs(d['id'])
        assert r.open_mode

        # çöp / dron kalp atışı yer istasyonu yapmaz
        mp1, mp2 = udp_sock(), udp_sock('127.0.0.2')
        mp1.sendto(drone_hb(1), ('127.0.0.1', port))
        mp1.sendto(b'\x00selam', ('127.0.0.1', port))
        assert wait(lambda: r.dropped_invalid >= 2) and not r.clients

        # 1. yer istasyonu (UDP 127.0.0.1) doğrudan bağlanır
        hb = gcs_hb(255)
        mp1.sendto(hb, ('127.0.0.1', port))
        assert recv_raw_up(kopru) == bytes([drone_mprelay.RAW_UP]) + hb
        # 2. yer istasyonu BAŞKA IP'den (127.0.0.2): reddedilmez, o da bağlanır
        hb2 = gcs_hb(254)
        mp2.sendto(hb2, ('127.0.0.1', port))
        assert recv_raw_up(kopru) == bytes([drone_mprelay.RAW_UP]) + hb2
        assert len(r.clients) == 2 and r.locked_ip is None and not r.rejected_ips and r.dropped_ip == 0, r.clients
        # 3. yer istasyonu TCP ile
        tcp = socket.create_connection(('127.0.0.1', port), timeout=5)
        hb3 = gcs_hb(253)
        tcp.sendall(hb3)
        assert recv_raw_up(kopru) == bytes([drone_mprelay.RAW_UP]) + hb3
        assert wait(lambda: len(r.clients) == 3)

        # dron → hepsi
        dhb = drone_hb(1)
        kopru.send_bytes(dhb)
        assert recv_udp(mp1) == dhb and recv_udp(mp2) == dhb
        tcp.settimeout(5)
        assert tcp.recv(4096) == dhb
        # ilk bağlanan hâlâ komut gönderebilir (kilit / sıra yok)
        mp1.sendto(hb, ('127.0.0.1', port))
        assert recv_raw_up(kopru) == bytes([drone_mprelay.RAW_UP]) + hb
        i = r.info()
        assert i['connected'] and len(i['clients']) == 3 and i['open_mode'], i

        # TCP kapanınca listeden düşer, diğerleri sürer
        tcp.close()
        assert wait(lambda: len(r.clients) == 2)
        kopru.send_bytes(dhb)
        assert recv_udp(mp1) == dhb and recv_udp(mp2) == dhb
        # sessiz kalan UDP adresi süre sonunda düşer
        for c in r.clients.values():
            if c['addr'][0] == '127.0.0.2':
                c['last'] -= drone_mprelay.UDP_PEER_S + 1
        kopru.send_bytes(dhb)
        assert recv_udp(mp1) == dhb and wait(lambda: len(r.clients) == 1)

        ekran.send_text(json.dumps({'t': 'mp_stop'}))
        assert ws_bekle(ekran, 'mp_res')['mp']['active'] is False
    print('test_gcs_mprelay: TAMAM', flush=True)
    os._exit(0)


if __name__ == '__main__':
    main()
