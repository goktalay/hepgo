"""İK › İK Mülakatı aşaması, mülakat iptalinde aşamanın geri alınması, talep edilen maaş aralığı (İK ve mülakat katılımcısı).
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_hr_ivextra"""
import os, tempfile
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test', CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')
from fastapi.testclient import TestClient
from app.main import app
a = TestClient(app).__enter__()
assert a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}).status_code == 200
a.post('/api/kvkk/accept-terms', json={})
for u in ('m2', 'm3'):
    a.post('/api/users', json={'username': f'{u}@test', 'full_name': f'Mülakatçı {u}', 'roles': ['Saha Personeli'], 'password': 'Deneme-Sifre-9x!'})
staff = {x['username']: x['id'] for x in a.get('/api/hr/employees').json() if x['status'] == 'AKTIF'}
P2, P3 = staff['m2@test'], staff['m3@test']
eid = a.post('/api/hr/applications', json={'first_name': 'A', 'last_name': 'B', 'source': 'Doğrudan başvuru'}).json()['id']
IV = lambda t, who, st=None: {'start_at': f'2027-03-01T{t}', 'duration_min': 60, 'attendee_ids': who, **({'stages': st} if st else {})}
S = lambda st, iv=None: a.post(f'/api/hr/employees/{eid}/stage', json={'stage': st, 'interview': iv})
D = lambda: a.get(f'/api/hr/employees/{eid}').json()

# İK Mülakatı: Başvuru'dan sonraki ilk aşama, Teknik'ten önce
st = list(a.get('/api/hr/meta').json()['app_stages'].items())
assert [k for k, _ in st] == ['BASVURU', 'IK', 'TEKNIK', 'IDARI', 'YONETIM', 'ONAY'] and st[1][1] == 'İK Mülakatı', st
assert S('IK').status_code == 400 and S('IK', IV('09:00', [P2])).status_code == 200
d = D(); assert d['app_stage'] == 'IK' and d['interviews'][0]['stage_label'] == 'İK Mülakatı'
ik = d['interviews'][0]['id']
# iptal: aday bu mülakatla geldiği aşamadan Başvuru'ya döner
r = a.delete(f'/api/hr/interviews/{ik}'); assert r.status_code == 200 and r.json()['app_stage'] == 'BASVURU'
d = D(); assert d['app_stage'] == 'BASVURU' and d['interviews'] == []
assert any(ev['action'] == 'Aday aşaması: İK Mülakatı → Başvuru' for ev in d['events']), [ev['action'] for ev in d['events']][:4]
# iki mülakat: sonuncusu iptal edilince kalan planın aşamasına döner; birleşik tip etiketi
assert S('IK', IV('09:00', [P2])).status_code == 200 and S('TEKNIK', IV('11:00', [P3])).status_code == 200
ivs = D()['interviews']; assert [x['stage'] for x in ivs] == ['IK', 'TEKNIK']
assert a.delete(f'/api/hr/interviews/{ivs[1]["id"]}').json()['app_stage'] == 'IK' and D()['app_stage'] == 'IK'
# aday daha ileri bir aşamadayken eski mülakatın iptali aşamayı değiştirmez
assert S('ONAY').status_code == 200
assert a.delete(f'/api/hr/interviews/{ivs[0]["id"]}').json()['app_stage'] == 'ONAY' and D()['app_stage'] == 'ONAY'
assert S('BASVURU').status_code == 200
r = a.post(f'/api/hr/employees/{eid}/interviews', json=IV('13:00', [P2, P3], ['IK', 'TEKNIK'])); assert r.status_code == 200, r.text
d = D(); assert d['app_stage'] == 'TEKNIK' and d['interviews'][0]['stage_label'] == 'İK + Teknik Mülakatı', d['interviews']
iid = d['interviews'][0]['id']

# talep edilen maaş aralığı: İK girer
A = lambda **k: a.put(f'/api/hr/employees/{eid}/salary-ask', json=k)
assert D()['salary_ask'] is None
assert A(min=60000, max=50000).status_code == 400 and A(min=-5).status_code == 400
r = A(min=45000, max=55000, note=' net, aylık '); assert r.status_code == 200
s = r.json()['salary_ask']; assert (s['min'], s['max'], s['note']) == (45000, 55000, 'net, aylık') and s['by_name'] and s['at']
assert D()['salary_ask']['max'] == 55000
assert any(ev['action'] == 'Talep edilen maaş girildi' and '₺45.000 – ₺55.000' in (ev['detail'] or '') for ev in D()['events'])
# katılımcı Mülakatlarım'da görür ve düzeltebilir; diğer katılımcı da yenisini görür
def login(u):
    c = TestClient(app).__enter__()
    assert c.post('/api/auth/login', json={'username': u, 'password': 'Deneme-Sifre-9x!'}).status_code == 200
    c.post('/api/kvkk/accept-terms', json={})
    return c
k2, k3 = login('m2@test'), login('m3@test')
mine = k2.get('/api/me/interviews').json(); assert len(mine) == 1 and mine[0]['salary_ask']['min'] == 45000, mine
assert k2.put(f'/api/hr/employees/{eid}/salary-ask', json={'min': 1}).status_code == 403          # İK ucu katılımcıya kapalı
r = k2.put(f'/api/me/interviews/{iid}/salary-ask', json={'min': 50000, 'max': 60000}); assert r.status_code == 200, r.text
s = k3.get('/api/me/interviews').json()[0]['salary_ask']; assert (s['min'], s['max'], s['note']) == (50000, 60000, None) and s['by_name'] == 'Mülakatçı m2'
assert D()['salary_ask']['min'] == 50000
# katılımcısı olmadığı mülakat üzerinden giremez
a.post('/api/users', json={'username': 'm4@test', 'full_name': 'Dışarıdaki', 'roles': ['Saha Personeli'], 'password': 'Deneme-Sifre-9x!'})
assert login('m4@test').put(f'/api/me/interviews/{iid}/salary-ask', json={'min': 1}).status_code == 404
# yalnız üst sınır / yalnız not olur; boş gönderilince silinir
assert A(max=70000).json()['salary_ask']['min'] is None and A(note='görüşmede konuşulacak').json()['salary_ask']['note'] == 'görüşmede konuşulacak'
assert A().json()['salary_ask'] is None and D()['salary_ask'] is None
print('mülakat ek testi TAMAM', flush=True); os._exit(0)
