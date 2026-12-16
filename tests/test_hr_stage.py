"""İK › aday aşamaları: sırayla geçiş, aşama atlamama, yalnız Onay aşamasında kabul.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_hr_stage"""
import os, tempfile
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test', CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')
from fastapi.testclient import TestClient
from app.main import app
a = TestClient(app).__enter__()
assert a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}).status_code == 200
eid = a.post('/api/hr/applications', json={'first_name': 'A', 'last_name': 'B', 'source': 'Doğrudan başvuru'}).json()['id']
S = lambda st: a.post(f'/api/hr/employees/{eid}/stage', json={'stage': st, 'note': 'n'})
acc = lambda: a.post(f'/api/hr/employees/{eid}/accept', json={'title': 'T', 'start_date': '2027-01-04'})
assert a.get('/api/hr/meta').json()['app_stages']['ONAY'] == 'Onay'
assert a.get(f'/api/hr/employees/{eid}').json()['app_stage'] == 'BASVURU'
assert acc().status_code == 400 and 'Onay' in acc().json()['detail']
assert S('IDARI').status_code == 400 and S('ONAY').status_code == 400 and S('X').status_code == 400
for st in ('TEKNIK', 'IDARI', 'YONETIM'): assert S(st).status_code == 200
assert acc().status_code == 400
assert S('TEKNIK').status_code == 200 and S('YONETIM').status_code == 400
for st in ('IDARI', 'YONETIM', 'ONAY'): assert S(st).status_code == 200
row = next(x for x in a.get('/api/hr/employees').json() if x['id'] == eid); assert row['app_stage'] == 'ONAY'
assert acc().status_code == 200 and S('TEKNIK').status_code == 400
print('aşama testi TAMAM', flush=True); os._exit(0)
