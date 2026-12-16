"""İK › aday aşamaları: sırayla geçiş, aşama atlamama, yalnız Onay aşamasında kabul.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_hr_stage"""
import os, tempfile
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test', CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')
from fastapi.testclient import TestClient
from app.main import app
a = TestClient(app).__enter__()
assert a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}).status_code == 200
emps = [x for x in a.get('/api/hr/employees').json() if x['status'] == 'AKTIF']
a.post('/api/users', json={'username': 'm2@test', 'full_name': 'Mülakatçı İki', 'roles': ['Saha Personeli'], 'password': 'Deneme-Sifre-9x!'})
emps = [x['id'] for x in a.get('/api/hr/employees').json() if x['status'] == 'AKTIF']
assert len(emps) >= 2, emps
P1, P2 = emps[:2]
eid = a.post('/api/hr/applications', json={'first_name': 'A', 'last_name': 'B', 'source': 'Doğrudan başvuru'}).json()['id']
e2 = a.post('/api/hr/applications', json={'first_name': 'C', 'last_name': 'D', 'source': 'Doğrudan başvuru'}).json()['id']
IV = lambda t, who, dur=60: {'start_at': f'2027-03-01T{t}', 'duration_min': dur, 'attendee_ids': who}
S = lambda st, iv=None, e=None: a.post(f'/api/hr/employees/{e or eid}/stage', json={'stage': st, 'note': 'n', 'interview': iv})
acc = lambda: a.post(f'/api/hr/employees/{eid}/accept', json={'title': 'T', 'start_date': '2027-01-04'})
assert a.get('/api/hr/meta').json()['app_stages']['ONAY'] == 'Onay'
assert acc().status_code == 400 and 'Onay' in acc().json()['detail']
assert S('IDARI').status_code == 400 and S('ONAY').status_code == 400 and S('X').status_code == 400
# mülakat aşamasına geçiş: tarih/saat + katılımcı zorunlu
assert S('TEKNIK').status_code == 400
assert S('TEKNIK', IV('10:00', [])).status_code == 400
assert S('TEKNIK', IV('25:00', [P1])).status_code == 400
assert S('TEKNIK', IV('10:00', [eid])).status_code == 400            # aday katılımcı olamaz (aktif personel değil)
assert S('TEKNIK', IV('10:00', [P1, P2])).status_code == 200
d = a.get(f'/api/hr/employees/{eid}').json()
assert d['app_stage'] == 'TEKNIK' and len(d['interviews']) == 1 and len(d['interviews'][0]['attendees']) == 2 and d['interviews'][0]['end_at'].endswith('11:00'), d['interviews']
# çakışma: aynı katılımcı kesişen saatte ikinci adaya verilemez; farklı katılımcı ya da bitişik saat olur
assert S('TEKNIK', IV('10:30', [P1]), e2).status_code == 409
assert S('TEKNIK', IV('11:00', [P1]), e2).status_code == 200
cal = a.get('/api/hr/interviews', params={'start': '2027-03-01', 'end': '2027-03-02'}).json()
assert [x['start_at'][11:] for x in cal] == ['10:00', '11:00'] and cal[0]['candidate'] == 'A B' and cal[0]['stage_label'] == 'Teknik Mülakat', cal
assert a.get('/api/hr/interviews', params={'start': '2027-03-02', 'end': '2027-03-03'}).json() == []
row = next(x for x in a.get('/api/hr/employees').json() if x['id'] == eid); assert row['interview_at'] == '2027-03-01T10:00', row['interview_at']
# yeniden planlama (kendi saatiyle çakışmaz), başkasıyla çakışırsa 409; iptal
iid = cal[0]['id']
assert a.put(f'/api/hr/interviews/{iid}', json=IV('10:30', [P2], 30)).status_code == 200
assert a.put(f'/api/hr/interviews/{iid}', json=IV('11:30', [P1])).status_code == 409
assert a.post(f'/api/hr/employees/{eid}/interviews', json=IV('14:00', [P2])).status_code == 200   # aynı aşamada yeni plan eskisinin yerini alır
assert [x['start_at'][11:] for x in a.get(f'/api/hr/employees/{eid}').json()['interviews']] == ['14:00']
assert a.delete(f'/api/hr/interviews/{cal[1]["id"]}').status_code == 200 and a.delete(f'/api/hr/interviews/{cal[1]["id"]}').status_code == 404
assert S('IDARI', IV('15:00', [P1])).status_code == 200 and S('YONETIM', IV('16:00', [P1])).status_code == 200
assert acc().status_code == 400
assert S('TEKNIK').status_code == 200          # geri alma mülakat istemez; sonraki aşamaların planları düşer
assert [x['stage'] for x in a.get(f'/api/hr/employees/{eid}').json()['interviews']] == ['TEKNIK']
assert S('YONETIM', IV('16:00', [P1])).status_code == 400
assert S('IDARI', IV('15:00', [P1])).status_code == 200 and S('YONETIM', IV('16:00', [P1])).status_code == 200 and S('ONAY').status_code == 200
assert a.post(f'/api/hr/employees/{eid}/interviews', json=IV('17:00', [P1])).status_code == 400   # Onay aşamasında mülakat planlanmaz
assert acc().status_code == 200 and S('TEKNIK').status_code == 400
print('aşama testi TAMAM', flush=True); os._exit(0)
