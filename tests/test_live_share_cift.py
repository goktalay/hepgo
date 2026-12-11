"""İzleme linki › çift haberleşme hattı ve yüklü görev (salt okunur) — sunucu çekirdeği, sahte köprülerle:
  - uçuşun iki hattı izleyiciye takma köprü kimlikleriyle (1 / 2) ayrı ayrı gider; gerçek köprü kimliği / adı çıkmaz
  - drone_state en taze hattı seçer; bir hat susunca öteki kullanılır
  - yüklü görev önbelleği (drone_hub._mission_cache): okuma saklar ve yayınlar, yeni yükleme düşürür
Çalıştırma: .venv/bin/python -m tests.test_live_share_cift
"""
import json
import os
import tempfile
import time
import types

os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0')

from app import drone_hub, live_share  # noqa: E402


def kopru(bid, sysid, **alan):
    st = drone_hub.DroneState(sysid)
    st.d.update(lat=39.9, lon=32.8, type=1, updated=time.time(), last_hb=time.time(), **alan)
    b = types.SimpleNamespace(id=bid, name=f'GİZLİ-KÖPRÜ-{bid}', drones={sysid: st})
    drone_hub.BRIDGES[bid] = b
    return b, st


def main():
    b1, s1 = kopru(71, 7, pkt=100)
    b2, s2 = kopru(72, 7, pkt=40)
    tek = {'key': 1, 'name': 'Tek', '_drone': 1, '_bridge': 71, '_sysid': 7, '_bridge2': None}
    cift = {'key': 2, 'name': 'Çift', '_drone': 2, '_bridge': 71, '_sysid': 7, '_bridge2': 72}
    assert live_share.lines(tek) == [(live_share.PUB_BRIDGE, 71)]
    assert live_share.lines(cift) == [(live_share.PUB_BRIDGE, 71), (live_share.PUB_BRIDGE2, 72)]
    assert live_share.line_state(72, cift)['pkt'] == 40 and live_share.line_state(71, cift)['sysid'] == 2

    # hello: iki takma köprü; gerçek kimlik / ad yok
    h = live_share._hello({'id': 0}, [], [tek, cift])
    assert [b['bridge_id'] for b in h['bridges']] == [1, 2] and [b['name'] for b in h['bridges']] == ['Hat 1', 'Hat 2'], h['bridges']
    assert set(h['bridges'][0]['drones']) == {'1', '2'} and set(h['bridges'][1]['drones']) == {'2'}
    metin = json.dumps(h, ensure_ascii=False)
    assert 'GİZLİ' not in metin and '"bridge_id": 71' not in metin and '"bridge_id": 72' not in metin, metin[:300]
    h1 = live_share._hello({'id': 0}, [], [tek])
    assert [b['bridge_id'] for b in h1['bridges']] == [1] and h1['bridges'][0]['name'] == ''          # tek hatta eski biçim

    # en taze hat seçilir; birinci hat susarsa ikinci
    s1.d['updated'] = s1.d['last_hb'] = time.time() - 60
    st = live_share.drone_state(cift)
    assert st['pkt'] == 40 and st['online'] is True, st
    assert live_share.line_state(71, cift)['online'] is False
    del drone_hub.BRIDGES[71]
    assert live_share.drone_state(cift)['pkt'] == 40 and live_share.drone_state(tek) is None

    # yüklü görev önbelleği
    yayin = []
    eski = drone_hub._broadcast
    drone_hub._broadcast = lambda msg, bid=None: yayin.append((msg, bid))
    try:
        assert live_share.drone_mission(cift) is None
        drone_hub._mission_cache(b2, 7, 'mission_download', {'ok': False, 'error': 'x'})
        assert s2.mission is None and not yayin
        ogeler = [{'seq': 0, 'command': 22, 'x': 0, 'y': 0, 'z': 40}, {'seq': 1, 'command': 16, 'x': 399000000, 'y': 328000000, 'z': 60}]
        drone_hub._mission_cache(b2, 7, 'mission_download', {'ok': True, 'result': {'items': ogeler}})
        assert s2.mission['items'] == ogeler and yayin[-1][0]['t'] == 'mission' and yayin[-1][0]['items'] == ogeler and yayin[-1][1] == 72
        m = live_share.drone_mission(cift)
        assert m and m['items'] == ogeler
        drone_hub._mission_cache(b2, 7, 'arm', {'ok': True})
        assert s2.mission is not None
        drone_hub._mission_cache(b2, 7, 'mission_upload', {'ok': True})
        assert s2.mission is None and yayin[-1][0]['items'] is None and live_share.drone_mission(cift) is None
    finally:
        drone_hub._broadcast = eski
        drone_hub.BRIDGES.pop(72, None)
    print('test_live_share_cift: TAMAM')


if __name__ == '__main__':
    main()
