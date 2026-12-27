"""Master UI bilgisayar listesi ve iletileri (sshm/cihaz.py): uzun yoklama, hesap ayrımı, çevrimdışı olma, silme, sınırlar.
Çalıştırma (central/sshmaster_server içinde): ../../.venv/bin/python -m tests.test_cihaz"""
import asyncio
import os
import tempfile
import time

D = tempfile.mkdtemp()
os.environ.update(SSHM_DATA_DIR=D, SSHM_ENV_FILE=os.path.join(D, 'yok.env'), VEILOX_ENV_FILE=os.path.join(D, 'yok2.env'), SSHM_MAIL_TEST='1',
                  SSHM_CENTRAL_SECRET='merkez-gizli')

import httpx  # noqa: E402

from sshm import cihaz, db  # noqa: E402
from sshm.main import app, new_session  # noqa: E402

A, B, C = 'a' * 32, 'b' * 32, 'c' * 32


async def main():
    db.init()
    tok = {}
    with db.connect() as conn:
        for i, n in ((1, 'bir'), (2, 'iki')):
            conn.execute("INSERT INTO users (id, email, name, pw_hash, status, kdf_salt, dl_token, created_at) VALUES (?,?,?,'x','AKTIF','x',?,'2026-01-01')",
                         (i, f'{n}@test.com', n, n))
            tok[i] = new_session(conn, i, 'app', n, '1', '1.1.1.1', 'mu')
        tok['sm'] = new_session(conn, 1, 'app', 'x', '1', '1.1.1.1', 'sm')
        conn.commit()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://testserver', timeout=60) as c:
        async def call(ep, who=1, **b):
            return await c.post(f'/api/mu/devices/{ep}', json=b, headers={'Authorization': f'Bearer {tok[who]}'} if who else {})
        # kimlik: oturumsuz, başka uygulamanın oturumu, bozuk gövde
        assert (await call('poll', None, id=A, info='QQ==')).status_code == 401
        assert (await call('poll', 'sm', id=A, info='QQ==')).status_code == 403
        assert (await call('poll', id='kısa', info='QQ==')).status_code == 422
        assert (await call('poll', id=A, info='<b>')).status_code == 422
        r = (await call('poll', id=A, info='QQ==')).json()
        assert [(d['id'], d['online']) for d in r['devices']] == [(A, True)], r
        # bekleyen yoklama yeni bilgisayar gelince hemen döner
        t = time.time()
        w = asyncio.create_task(call('poll', id=A, info='QQ==', sig=r['sig'], wait=True))
        await asyncio.sleep(0.2)
        assert not w.done()
        await call('poll', id=B, info='Qg==')
        r = (await w).json()
        assert {d['id'] for d in r['devices']} == {A, B} and time.time() - t < 2
        # ileti yalnız alıcıya ve bir kez gider
        w = asyncio.create_task(call('poll', id=A, info='QQ==', sig=r['sig'], wait=True))
        await asyncio.sleep(0.1)
        assert (await call('send', id=B, to=A, blob='c2VsYW0=')).status_code == 200
        m = (await w).json()['messages']
        assert m == [{'from': B, 'blob': 'c2VsYW0='}], m
        assert (await call('poll', id=A, info='QQ==')).json()['messages'] == []
        # başka hesap ne görür ne de ileti gönderir
        r2 = (await call('poll', 2, id=C, info='Qw==')).json()
        assert [d['id'] for d in r2['devices']] == [C]
        assert (await call('send', 2, id=C, to=A, blob='QQ==')).status_code == 404
        assert (await call('send', id=B, to=C, blob='QQ==')).status_code == 404
        assert (await call('send', id=B, to=A, blob='A' * 70000)).status_code == 422
        # aynı bilgisayarın yeni yoklaması eskisini bitirir
        w = asyncio.create_task(call('poll', id=A, info='QQ==', sig=r['sig'], wait=True))
        await asyncio.sleep(0.1)
        w2 = asyncio.create_task(call('poll', id=A, info='QQ==', sig=r['sig'], wait=True))
        await asyncio.wait_for(w, 2)
        assert not w2.done()
        # çıkan bilgisayar beklerken bile çevrimdışı görünür
        await call('bye', id=B)
        r = (await asyncio.wait_for(w2, 2)).json()
        assert {d['id']: d['online'] for d in r['devices']} == {A: True, B: False}, r
        assert (await call('send', id=A, to=B, blob='QQ==')).status_code == 404
        w = asyncio.create_task(call('poll', id=B, info='Qg==', sig='', wait=True))
        await w
        r = (await call('poll', id=B, info='Qg==')).json()
        w = asyncio.create_task(call('poll', id=B, info='Qg==', sig=r['sig'], wait=True))
        await asyncio.sleep(0.1)
        await call('bye', id=B)
        await asyncio.wait_for(w, 2)
        assert not [d for d in (await call('poll', id=A, info='QQ==')).json()['devices'] if d['id'] == B][0]['online']
        # sessizce kapanan bilgisayar: süre dolunca bekleyen öğrenir
        cihaz.STEP, cihaz.ONLINE = 0.2, 1
        r = (await call('poll', id=B, info='Qg==')).json()
        r = (await call('poll', id=A, info='QQ==')).json()
        assert all(d['online'] for d in r['devices'])
        r = (await asyncio.wait_for(call('poll', id=A, info='QQ==', sig=r['sig'], wait=True), 4)).json()
        assert {d['id']: d['online'] for d in r['devices']} == {A: True, B: False}
        # yeniden başlatma: liste tablodan gelir; silinen gider; sınır
        cihaz._DEV.clear()
        r = (await call('poll', id=A, info='QQ==')).json()
        assert {d['id'] for d in r['devices']} == {A, B}
        await call('bye', id=B, forget=True)
        cihaz._DEV.clear()
        assert [d['id'] for d in (await call('poll', id=A, info='QQ==')).json()['devices']] == [A]
        cihaz.WAIT = 0.5
        for i in range(cihaz.MAX_DEVICES + 3):
            await call('poll', id=f'{i:032x}', info='QQ==')
        assert len((await call('poll', id=A, info='QQ==')).json()['devices']) == cihaz.MAX_DEVICES
        assert not cihaz._WAIT, cihaz._WAIT
    print('test_cihaz: TAMAM')


if __name__ == '__main__':
    asyncio.run(main())
