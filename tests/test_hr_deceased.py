"""İK › Vefat işlemi: sessiz süreç — kayıt kapanır, hesap kapatılır, bekleyen izin iptal olur; HİÇBİR tabloda bildirim / haber /
olay satırı oluşmaz, yalnız işlem kaydı (audit_logs). Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_hr_deceased
"""
import faulthandler
import os
import tempfile

faulthandler.dump_traceback_later(120, exit=True)
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')

from fastapi.testclient import TestClient  # noqa: E402

from app import db  # noqa: E402
from app.main import app  # noqa: E402

SIFRE = 'Deneme-Sifre-9x!'


def ok(r, code=200):
    assert r.status_code == code, (r.request.method, str(r.request.url), r.status_code, r.text[:300])
    return r.json() if r.text else None


def sayim():
    with db.connect() as conn:
        tablolar = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        return {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tablolar}


def main():
    a = TestClient(app).__enter__()
    ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
    ok(a.post('/api/users', json={'username': 'kisi@test', 'full_name': 'Deneme Kişi', 'roles': ['Saha Personeli'], 'password': SIFRE}))
    emp = next(e for e in ok(a.get('/api/hr/employees')) if e.get('name') == 'Deneme Kişi')
    eid, uid = emp['id'], emp['user_id']
    assert emp['status'] == 'AKTIF' and not emp['deceased'], emp
    k = TestClient(app).__enter__()
    ok(k.post('/api/auth/login', json={'username': 'kisi@test', 'password': SIFRE}))
    ok(k.get('/api/auth/me'))
    with db.connect() as conn:   # bekleyen izin talebi + anlık bildirim aboneliği
        conn.execute("""INSERT INTO leave_requests (employee_id, requested_by, kind, req_start, req_end, status, created_at)
                        VALUES (?, ?, 'YILLIK', '2030-01-02', '2030-01-05', 'BEKLIYOR', ?)""", (eid, uid, db.now()))
        conn.execute("INSERT INTO push_subs (user_id, endpoint, p256dh, auth, ua, created_at) VALUES (?, 'https://x/1', 'a', 'b', 't', ?)", (uid, db.now()))
        conn.commit()

    # --- önizleme ve doğrulamalar ---
    pv = ok(a.get(f'/api/hr/employees/{eid}/deceased'))
    assert pv['open']['pending_leaves'] == 1 and pv['open']['has_user'] and pv['deceased_at'] is None, pv
    ok(a.post(f'/api/hr/employees/{eid}/deceased', json={'date': '2999-01-01'}), 400)      # ileri tarih
    ok(a.post(f'/api/hr/employees/{eid}/deceased', json={'date': ''}), 400)
    ok(k.post(f'/api/hr/employees/{eid}/deceased', json={'date': '2026-12-10'}), 403)      # İK yetkisi yok
    kendi = next(e for e in ok(a.get('/api/hr/employees')) if e.get('user_id') and e['user_id'] != uid)
    ok(a.post(f"/api/hr/employees/{kendi['id']}/deceased", json={'date': '2026-12-10'}), 400)   # kendi kaydı

    # --- işlem: yalnız beklenen tablolar değişir; bildirim / haber / olay yok ---
    once = sayim()
    r = ok(a.post(f'/api/hr/employees/{eid}/deceased', json={'date': '2026-12-10'}))
    assert r['ok'] and r['open']['pending_leaves'] == 0, r
    sonra = sayim()
    fark = {t: sonra[t] - once[t] for t in once if sonra[t] != once[t]}
    assert fark.pop('audit_logs') == 1, fark
    assert fark.pop('sessions') == -1 and fark.pop('push_subs') == -1 and fark.pop('trusted_devices', -1) == -1, fark
    assert not fark, f'beklenmeyen tablo değişikliği (bildirim / haber olmamalı): {fark}'
    with db.connect() as conn:
        e = db.row(conn.execute('SELECT status, end_date, end_reason, deceased_at FROM employees WHERE id = ?', (eid,)))
        assert e == {'status': 'AYRILDI', 'end_date': '2026-12-10', 'end_reason': 'Vefat', 'deceased_at': '2026-12-10'}, e
        assert conn.execute('SELECT active FROM users WHERE id = ?', (uid,)).fetchone()[0] == 0
        assert conn.execute("SELECT status FROM leave_requests WHERE employee_id = ?", (eid,)).fetchone()[0] == 'IPTAL'
        log = db.row(conn.execute('SELECT * FROM audit_logs ORDER BY id DESC LIMIT 1'))
        assert log['action'] == 'Vefat işlemi uygulandı' and 'Deneme Kişi' in (log.get('detail') or ''), log
    ok(k.get('/api/auth/me'), 401)                                                       # oturumu kapandı
    ok(k.post('/api/auth/login', json={'username': 'kisi@test', 'password': SIFRE}), 401)  # yeniden giremez
    emp = ok(a.get(f'/api/hr/employees/{eid}'))
    assert emp['deceased'] and emp['status_label'] == 'Vefat etti', emp['status_label']
    ok(a.post(f'/api/hr/employees/{eid}/deceased', json={'date': '2026-12-10'}), 400)      # ikinci kez olmaz
    ok(a.post(f'/api/hr/employees/{eid}/rehire'), 400)                                   # yeniden işe alınamaz

    # --- geri alma (yanlış kişi): yine yalnız işlem kaydı ---
    once = sayim()
    ok(a.post(f'/api/hr/employees/{eid}/deceased/undo'))
    sonra = sayim()
    assert {t: sonra[t] - once[t] for t in once if sonra[t] != once[t]} == {'audit_logs': 1}
    emp = ok(a.get(f'/api/hr/employees/{eid}'))
    assert emp['status'] == 'AKTIF' and not emp['deceased'] and emp['end_date'] is None, emp
    ok(k.post('/api/auth/login', json={'username': 'kisi@test', 'password': SIFRE}))
    ok(a.post(f'/api/hr/employees/{eid}/deceased/undo'), 400)
    print('test_hr_deceased: TAMAM', flush=True)
    os._exit(0)


if __name__ == '__main__':
    main()
