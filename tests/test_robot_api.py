"""Robot makine API'si (docs/robot-api.md): salt okunur yazıcı uçları + ayrı makine anahtarı.

Sınananlar: anahtarsız / yanlış anahtar 401, kapsam yetersiz 403; oturum çerezi bu uçlarda geçmez, robot anahtarı
başka uçlarda (ve ajan kimliği olarak) geçmez; sunucuda anahtarın düz hali saklanmaz; yanıtta IP / MAC yoktur;
durum, kip, raf yeri ve iş alanları; özet sayılar; yeniden üretim / iptal; anahtar yönetimi yalnız MASTER; yazma ucu yok.

Çalıştırma: .venv/bin/python -m tests.test_robot_api
"""
import os
import tempfile

os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_MASTER_USERNAME='admin@test',
                  CAYMAZ_FORCE_PASSWORD_CHANGE='0', CAYMAZ_FORCE_SECURE_COOKIE='0')

from datetime import datetime  # noqa: E402

from fastapi.testclient import TestClient  # noqa: E402

from app import agentkeys, db, robotkeys  # noqa: E402
from app.main import app  # noqa: E402

BASE = '/api/robot/v1'
PRINTER_KEYS = {'id', 'name', 'model', 'state', 'state_since', 'last_seen', 'progress', 'file_name', 'print_seconds',
                'mode', 'rack', 'job'}
JOB_KEYS = {'order_id', 'order_code', 'part_code', 'part_name', 'part_state', 'started_at', 'printer_done_at'}


def ok(r, c=200):
    assert r.status_code == c, (r.status_code, r.text); return r.json()


def hdr(key):
    return {'Authorization': f'Bearer {key}'}


def aware(s):
    return datetime.fromisoformat(s).tzinfo is not None


def main():
    with TestClient(app) as a:
        ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
        robot = TestClient(app)   # çerezsiz istemci: robot

        # --- Anahtar yokken: uçlar kapalı (oturum çerezi de açmaz) ---
        for path in ('/printers', '/summary'):
            r = robot.get(BASE + path)
            assert r.status_code == 401 and r.headers.get('www-authenticate') == 'Bearer', (r.status_code, r.headers)
            assert a.get(BASE + path).status_code == 401, 'oturum çerezi robot ucunu açmamalı'
            assert robot.get(BASE + path, headers=hdr('hgr_uydurma')).status_code == 401
        assert ok(a.get('/api/system/robot-access')) == {
            'key_set': False, 'scopes': [], 'created_at': None, 'last_used_at': None, 'base_path': BASE, 'poll_seconds': 15}

        # --- Anahtar üretimi: düz metin bir kez döner, sunucuda yalnız özeti durur ---
        g = ok(a.post('/api/system/robot-access/genkey'))
        key = g['key']
        assert key.startswith('hgr_') and len(key) > 40 and g['key_set'] and g['scopes'] == ['robot:read']
        st = ok(a.get('/api/system/robot-access'))
        assert st['key_set'] and 'key' not in st and st['last_used_at'] is None
        with db.connect() as conn:
            stored = conn.execute("SELECT v FROM app_kv WHERE k = 'robot_keys'").fetchone()[0]
            assert key not in stored and key[4:] not in stored and 'sha256' in stored, 'düz anahtar saklanmamalı'
            assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action = 'Robot erişim anahtarı üretti'").fetchone()[0] == 1
            assert conn.execute('SELECT COUNT(*) FROM audit_logs WHERE detail LIKE ? OR action LIKE ?',
                                (f'%{key}%', f'%{key}%')).fetchone()[0] == 0, 'anahtar denetim kaydına yazılmamalı'

        # --- Yanlış biçim / yanlış anahtar ---
        assert robot.get(BASE + '/printers', headers={'Authorization': key}).status_code == 401          # şemasız
        assert robot.get(BASE + '/printers', headers={'Authorization': f'Basic {key}'}).status_code == 401
        assert robot.get(BASE + '/printers', headers=hdr(key + 'x')).status_code == 401
        assert robot.get(BASE + '/printers', headers=hdr('')).status_code == 401
        assert robot.get(BASE + '/printers', params={'key': key}).status_code == 401, 'anahtar sorgu dizgisinden okunmamalı'

        # --- Veri: üç yazıcı, bir sipariş ---
        p1 = ok(a.post('/api/printers', json={'name': 'K2-01', 'ip': '10.0.0.1', 'mac': 'FC:EE:28:00:00:01'}))['id']
        p2 = ok(a.post('/api/printers', json={'name': 'K2-02', 'ip': '10.0.0.2', 'mac': 'FC:EE:28:00:00:02'}))['id']
        p3 = ok(a.post('/api/printers', json={'name': 'K2-10', 'ip': '10.0.0.10'}))['id']
        cyz = next(p for p in ok(a.get('/api/products')) if p['code'] == 'CYZ')
        order = ok(a.post('/api/orders', json={'product_id': cyz['id'], 'quantity': 1}))[0]
        oid = order['id']
        parts = ok(a.get(f'/api/orders/{oid}'))['parts']
        part = parts[0]['part_id']
        ok(a.post(f'/api/orders/{oid}/parts/{part}/start', json={'printer_id': p1}))
        ok(a.post(f'/api/printers/{p2}/maintenance', json={'on': True}))
        with db.connect() as conn:
            conn.execute('''UPDATE printers SET live_state = 'TAMAMLANDI', live_progress = 100, live_file = 'parca_ABS_6h12m.gcode',
                            live_since = '2026-11-29T10:00:00', last_seen = '2026-11-29T10:05:00', live_print_s = 22320,
                            model = 'Creality K2 Plus', hw_id = 'K2Plus-AB12', rack_side = 'L', rack_level = 2, rack_slot = 3
                            WHERE id = ?''', (p1,))
            conn.execute('''UPDATE printers SET live_state = 'YAZDIRIYOR', live_progress = 41.26, live_since = '2026-11-29T09:00:00',
                            last_seen = '2026-11-29T10:05:00', rack_side = 'R', rack_level = 1, rack_slot = 12, arge_since = '2026-11-01T08:00:00'
                            WHERE id = ?''', (p2,))
            # p3: çevrimdışı; son bilinen canlı durumun başlangıcı (live_since) çevrimdışı süresi DEĞİLDİR
            conn.execute('''UPDATE printers SET live_state = 'CEVRIMDISI', live_since = '2026-11-20T09:00:00',
                            last_seen = '2026-11-20T09:30:00', rack_side = NULL, rack_level = NULL, rack_slot = NULL
                            WHERE id = ?''', (p3,))
            part_name = conn.execute('SELECT name FROM products WHERE schema = ?', (f'part-{part}',)).fetchone()[0]
            conn.commit()

        # --- /printers ---
        r = robot.get(BASE + '/printers', headers=hdr(key))
        d = ok(r)
        assert r.headers.get('cache-control') == 'no-store'
        assert set(d) == {'generated_at', 'poll_seconds', 'printers'} and aware(d['generated_at']) and d['poll_seconds'] == 15
        assert [p['name'] for p in d['printers']] == ['K2-01', 'K2-02', 'K2-10'], 'ada göre (numara) sıralı olmalı'
        assert all(set(p) == PRINTER_KEYS for p in d['printers']), [sorted(p) for p in d['printers']]
        for leak in ('10.0.0.', 'FC:EE', 'fc:ee', 'K2Plus-AB12', '"ip"', '"mac"', 'hw_id'):
            assert leak not in r.text, f'ağ bilgisi sızdı: {leak}'
        a1, a2, a3 = d['printers']
        assert a1['id'] == p1 and a1['state'] == 'TAMAMLANDI' and a1['progress'] == 100.0 and a1['mode'] == 'URETIM'
        assert a1['model'] == 'Creality K2 Plus' and a1['file_name'] == 'parca_ABS_6h12m.gcode' and a1['print_seconds'] == 22320
        assert a1['rack'] == {'side': 'L', 'level': 2, 'row': 3}
        assert aware(a1['state_since']) and a1['state_since'].startswith('2026-11-29T10:00:00')
        assert aware(a1['last_seen']) and a1['last_seen'].startswith('2026-11-29T10:05:00')
        assert set(a1['job']) == JOB_KEYS, a1['job']
        assert a1['job']['order_id'] == oid and a1['job']['order_code'] == order['code'] and a1['job']['part_code'] == part
        assert a1['job']['part_name'] == part_name and a1['job']['part_state'] == 'URETIMDE'
        assert a2['state'] == 'YAZDIRIYOR' and a2['progress'] == 41.3 and a2['mode'] == 'BAKIM', 'bakım, Ar-Ge kipinden önce gelir'
        assert a2['rack'] == {'side': 'R', 'level': 1, 'row': 12} and a2['job'] is None and a2['file_name'] is None
        assert a3['state'] == 'CEVRIMDISI' and a3['state_since'] is None and a3['last_seen'].startswith('2026-11-20T09:30:00')
        assert a3['rack'] is None and a3['model'] is None and a3['mode'] == 'URETIM'

        # --- /summary ---
        s = ok(robot.get(BASE + '/summary', headers=hdr(key)))
        assert set(s) == {'generated_at', 'poll_seconds', 'printers', 'parts'}
        assert s['printers'] == {
            'total': 3,
            'by_state': {'HAZIR': 0, 'YAZDIRIYOR': 1, 'DURAKLADI': 0, 'TAMAMLANDI': 1, 'HATA': 0, 'CEVRIMDISI': 1},
            'by_mode': {'URETIM': 2, 'BAKIM': 1, 'ARGE': 0}, 'done_waiting_pickup': 1}, s['printers']
        assert s['parts'] == {'waiting': len(parts) - 1, 'in_production': 1}, s['parts']
        # Ar-Ge kipi (bakım kapalıyken) ve hiç yoklanmamış yazıcı
        ok(a.post(f'/api/printers/{p2}/maintenance', json={'on': False}))
        with db.connect() as conn:
            conn.execute('UPDATE printers SET live_state = NULL WHERE id = ?', (p3,))
            conn.commit()
        d = ok(robot.get(BASE + '/printers', headers=hdr(key)))
        assert d['printers'][1]['mode'] == 'ARGE' and d['printers'][2]['state'] == 'CEVRIMDISI'
        assert ok(robot.get(BASE + '/summary', headers=hdr(key)))['printers']['by_mode'] == {'URETIM': 2, 'BAKIM': 0, 'ARGE': 1}

        # --- Son kullanım izi ---
        st = ok(a.get('/api/system/robot-access'))
        assert st['last_used_at'] and 'key' not in st

        # --- Robot anahtarı başka hiçbir yerde geçmez ---
        for path in ('/api/printers', '/api/orders', '/api/auth/me', '/api/system/robot-access'):
            assert robot.get(path, headers=hdr(key)).status_code == 401, path
        assert robot.post('/api/system/robot-access/genkey', headers=hdr(key)).status_code == 401
        assert agentkeys.integ_for_key(key) is None, 'robot anahtarı ajan kimliği olmamalı'

        # --- Yazma ucu yok (Aşama 2 açılmadı) ---
        assert robot.post(BASE + '/printers', headers=hdr(key)).status_code == 405
        assert robot.post(f'{BASE}/printers/{p1}/bed-swapped', headers=hdr(key), json={}).status_code == 404
        assert robot.post(f'{BASE}/printers/{p1}/start-next', headers=hdr(key), json={}).status_code == 404
        assert robotkeys.SCOPES == ('robot:read',)

        # --- Kapsam yetersiz: 403 ---
        with db.connect() as conn:
            data = robotkeys._load(conn)
            data['robot']['scopes'] = ['robot:write']   # tanınmayan kapsam okuma yetkisi vermez
            robotkeys._save(conn, data)
            conn.commit()
        assert robot.get(BASE + '/printers', headers=hdr(key)).status_code == 403
        assert robot.get(BASE + '/summary', headers=hdr(key)).status_code == 403

        # --- Yeniden üretim eskisini geçersiz kılar; iptal erişimi keser ---
        key2 = ok(a.post('/api/system/robot-access/genkey'))['key']
        assert key2 != key
        assert robot.get(BASE + '/printers', headers=hdr(key)).status_code == 401
        ok(robot.get(BASE + '/printers', headers=hdr(key2)))
        assert ok(a.delete('/api/system/robot-access'))['key_set'] is False
        assert robot.get(BASE + '/printers', headers=hdr(key2)).status_code == 401
        ok(a.delete('/api/system/robot-access'))   # iptal edilecek anahtar yokken de hata vermez
        with db.connect() as conn:
            assert conn.execute("SELECT COUNT(*) FROM audit_logs WHERE action = 'Robot erişim anahtarını iptal etti'").fetchone()[0] == 1

        # --- Anahtar yönetimi yalnız MASTER (Sistem Yöneticisi rolü yetmez) ---
        ok(a.post('/api/users', json={'username': 'yonetici@test', 'full_name': 'Yönetici Bir', 'roles': ['Sistem Yöneticisi'],
                                      'password': 'ikinci-parola-73'}))
        b = TestClient(app)
        ok(b.post('/api/auth/login', json={'username': 'yonetici@test', 'password': 'ikinci-parola-73'}))
        assert b.get('/api/system/robot-access').status_code == 403
        assert b.post('/api/system/robot-access/genkey').status_code == 403
        assert b.delete('/api/system/robot-access').status_code == 403
        assert ok(a.get('/api/system/robot-access'))['key_set'] is False
    print('Robot makine API testleri geçti.')


if __name__ == '__main__':
    main()
