"""Canlı Uçuş › Mission paneli (static/ops/js/hepgo_mission.js) sunucu tarafı:
  - görev okuma ilerlemesi: MISSION_COUNT / MISSION_ITEM_INT → durum paketinde mis_dl = [alınan, toplam]
  - mission_jump: araç sırasındaki adıma atlar; köprünün sıra kaydırması (ev öğesi) telemetriden doğrulanıp öğrenilir
  - mission_run: ARM ise yalnız AUTO
SITL ile uçtan uca (yükle → oku → AUTO ile kalkış → adım atla) deneme elle yapılır.
Çalıştırma: .venv/bin/python -m tests.test_drone_mission
"""
import asyncio
import os
import tempfile
import types

os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DRONE_PKG='1', CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0')

from pymavlink.dialects.v20 import ardupilotmega as mavd  # noqa: E402

from app import drone_hub  # noqa: E402

SID = 4


def ilerleme():
    st = drone_hub.DroneState(SID)
    mav = mavd.MAVLink(None, srcSystem=SID, srcComponent=1)
    assert st.d['mis_dl'] is None
    st.feed(mav.mission_item_int_encode(255, 190, 0, 3, 16, 0, 1, 0, 0, 0, 0, 0, 0, 0))   # sayım gelmeden öğe: yok sayılır
    assert st.d['mis_dl'] is None
    st.feed(mav.mission_count_encode(255, 190, 5, 1))        # çit (mission_type 1): görev değil
    assert st.d['mis_dl'] is None
    st.feed(mav.mission_count_encode(255, 190, 5, 0))
    assert st.d['mis_dl'] == [0, 5], st.d['mis_dl']
    for seq in (0, 1, 1, 2):                                 # yinelenen öğe ilerlemeyi geri almaz
        st.feed(mav.mission_item_int_encode(255, 190, seq, 3, 16, 0, 1, 0, 0, 0, 0, 0, 0, 0))
    assert st.d['mis_dl'] == [3, 5], st.d['mis_dl']
    st.feed(mav.mission_item_int_encode(255, 190, 9, 3, 16, 0, 1, 0, 0, 0, 0, 0, 0, 0))
    assert st.d['mis_dl'] == [5, 5], st.d['mis_dl']         # toplamı aşmaz
    st.feed(mav.mission_count_encode(255, 190, 2, 0))        # yeni okuma sıfırdan
    assert st.d['mis_dl'] == [0, 2], st.d['mis_dl']


class SahteKopru:
    """mission_set_current'ta HEPGO sırası bekleyip kendi kaydırmasını ekleyen köprü (kopru_core mis_off) + mod komutu."""

    def __init__(self, kaydirma):
        self.id, self.caps, self.kaydirma, self.komutlar = 11, ['mission_set_current'], kaydirma, []
        self.drones = {SID: types.SimpleNamespace(d={'armed': True, 'mode': 'LOITER', 'mission_seq': 1, 'mission_count': 8})}


async def atlama():
    drone_hub.console_line = lambda *a, **k: None
    drone_hub.global_line = lambda *a, **k: None

    async def dispatch(b, sim, sysid, name, params, viewer_ws=None, rid=None):
        b.komutlar.append((name, dict(params)))
        d = b.drones[int(sysid)].d
        if name == 'mission_set_current':
            if params['seq'] < 0:
                return {'ok': False, 'error': 'Geçersiz seq'}
            d['mission_seq'] = params['seq'] + b.kaydirma
        elif name == 'set_mode':
            d['mode'] = params['mode']
        return {'ok': True, 'result': None, 'error': ''}
    drone_hub._dispatch = dispatch

    for kaydirma in (1, 2, 0):   # olağan; hız öğeli yükleme; ev öğesi eklemeyen sanal dron
        b = SahteKopru(kaydirma)
        d = b.drones[SID].d
        drone_hub._MIS_OFF.pop((b.id, SID), None)
        r = await drone_hub._mission_jump(b, False, SID, {'seq': 5, 'auto': True}, None)
        assert r['ok'] and r['result'] == {'seq': 5} and d['mission_seq'] == 5 and d['mode'] == 'AUTO', (kaydirma, r, d)
        assert drone_hub._MIS_OFF[(b.id, SID)] == kaydirma, drone_hub._MIS_OFF
        b.komutlar.clear()
        r = await drone_hub._mission_jump(b, False, SID, {'seq': 3, 'auto': True}, None)   # öğrenilen kaydırmayla tek komut; zaten AUTO
        assert r['ok'] and d['mission_seq'] == 3 and b.komutlar == [('mission_set_current', {'seq': 3 - kaydirma})], (kaydirma, b.komutlar)

    b = SahteKopru(1)
    d = b.drones[SID].d
    drone_hub._MIS_OFF.pop((b.id, SID), None)
    d.update(armed=False, mode='STABILIZE')
    r = await drone_hub._mission_jump(b, False, SID, {'seq': 4, 'auto': True}, None)       # ARM değil: yalnız adım seçilir
    assert r['ok'] and d['mission_seq'] == 4 and d['mode'] == 'STABILIZE', (r, d)
    for kotu in (0, -2, 'x', None):
        r = await drone_hub._mission_jump(b, False, SID, {'seq': kotu}, None)
        assert not r['ok'], (kotu, r)
    b.kaydirma = 7                                                                          # hiç tutmayan sıra: hata, kaydırma öğrenilmez
    drone_hub._MIS_OFF.pop((b.id, SID), None)
    r = await drone_hub._mission_jump(b, False, SID, {'seq': 2}, None)
    assert not r['ok'] and (b.id, SID) not in drone_hub._MIS_OFF, r

    d.update(armed=True, mode='LOITER')                                                     # mission_run: ARM → yalnız AUTO
    b.komutlar.clear()
    r = await drone_hub._mission_run(b, False, SID, {}, None)
    assert r['ok'] and d['mode'] == 'AUTO' and b.komutlar == [('set_mode', {'mode': 'AUTO'})], (r, b.komutlar)
    assert {'mission_jump', 'mission_run'} <= drone_hub.SEQ_CMDS and {'mission_jump', 'mission_run'} <= drone_hub.CMD_NAMES


def main():
    ilerleme()
    asyncio.run(atlama())
    print('test_drone_mission: TAMAM')


if __name__ == '__main__':
    main()
