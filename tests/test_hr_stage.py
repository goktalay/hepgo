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
assert S('IDARI').status_code == 400 and S('X').status_code == 400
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
assert S('YONETIM', IV('16:00', [P1])).status_code == 200   # aşama atlanabilir: mülakat tipleri tek tek zorunlu değil
assert S('ONAY').status_code == 200
assert a.post(f'/api/hr/employees/{eid}/interviews', json=IV('17:00', [P1])).status_code == 400   # Onay aşamasında tip seçilmeden mülakat planlanmaz
assert acc().status_code == 200 and S('TEKNIK').status_code == 400

# --- Mülakat Planla: tek mülakat birden çok tipi kapsar (en az 1 tip); aday en ileri tipin aşamasına geçer
import datetime
DUN = (datetime.date.today() - datetime.timedelta(days=1)).isoformat()
N = lambda ad: a.post('/api/hr/applications', json={'first_name': ad, 'last_name': 'Deneme', 'source': 'Doğrudan başvuru'}).json()['id']
e3, e4, e5 = N('Üç'), N('Dört'), N('Beş')
PL = lambda e, st, t='10:00', who=None, gun='2027-04-01': a.post(f'/api/hr/employees/{e}/interviews', json={'start_at': f'{gun}T{t}', 'duration_min': 60, 'attendee_ids': who or [P1, P2], 'stages': st})
assert PL(e3, []).status_code == 400 and PL(e3, ['X']).status_code == 400 and PL(e3, None).status_code == 400   # Başvuru aşamasında tip seçmek zorunlu
r = PL(e3, ['YONETIM', 'TEKNIK', 'IDARI'], gun=DUN)
assert r.status_code == 200 and r.json()['stage'] == 'YONETIM', r.text
d = a.get(f'/api/hr/employees/{e3}').json()
iv3 = d['interviews'][0]
assert d['app_stage'] == 'YONETIM' and iv3['stages'] == ['TEKNIK', 'IDARI', 'YONETIM'] and iv3['stage_label'] == 'Teknik + İdari + Yönetim Mülakatı', iv3
assert PL(e5, ['TEKNIK']).json()['stage'] == 'TEKNIK' and PL(e5, ['IDARI'], '12:00').json()['stage'] == 'IDARI'
assert len(a.get(f'/api/hr/employees/{e5}').json()['interviews']) == 2          # farklı tipteki plan öncekini düşürmez
assert PL(e5, ['TEKNIK', 'IDARI'], '14:00').status_code == 200
assert [x['stage_label'] for x in a.get(f'/api/hr/employees/{e5}').json()['interviews']] == ['Teknik + İdari Mülakatı']   # aynı tipi kapsayan ileri tarihli planların yerini alır
assert a.get(f'/api/hr/employees/{e5}').json()['app_stage'] == 'IDARI'
# --- mülakatsız doğrudan onay
assert S('ONAY', e=e4).status_code == 200
d4 = a.get(f'/api/hr/employees/{e4}').json()
assert d4['app_stage'] == 'ONAY' and any('Mülakatsız doğrudan onay' in (ev['detail'] or '') for ev in d4['events']), d4['events'][:2]
assert a.post(f'/api/hr/employees/{e4}/accept', json={'title': 'T', 'start_date': '2027-01-04'}).status_code == 200

# --- Mülakatlarım: katılımcı yorum + 1–5 puan yazar; sistem puanı; kim ne vermiş ayrıntısı
emp = {x['id']: x for x in a.get('/api/hr/employees').json()}
U2 = P2 if emp[P2]['username'] == 'm2@test' else P1          # m2@test kullanıcısının personel kaydı
assert emp[U2]['username'] == 'm2@test' and emp[P1 if U2 == P2 else P2]['username'] == 'admin@test'
a.post('/api/users', json={'username': 'm3@test', 'full_name': 'Katılmayan Üç', 'roles': ['Saha Personeli'], 'password': 'Deneme-Sifre-9x!'})
m2, m3 = TestClient(app).__enter__(), TestClient(app).__enter__()
for c, u in ((m2, 'm2@test'), (m3, 'm3@test')):
    assert c.post('/api/auth/login', json={'username': u, 'password': 'Deneme-Sifre-9x!'}).status_code == 200
mine = m2.get('/api/me/interviews').json()
assert {x['candidate'] for x in mine} >= {'Üç Deneme', 'Beş Deneme'} and all('employee_id' not in x for x in mine), mine
x3 = next(x for x in mine if x['candidate'] == 'Üç Deneme'); x5 = next(x for x in mine if x['candidate'] == 'Beş Deneme')
assert x3['id'] == iv3['id'] and x3['started'] and x3['pending'] and not x5['started']
assert m3.get('/api/me/interviews').json() == []
F = lambda c, iid, score, comment='Teknik bilgisi iyi.\nİletişimi güçlü.': c.post(f'/api/me/interviews/{iid}/feedback', json={'score': score, 'comment': comment})
assert F(m2, x3['id'], 6).status_code == 400 and F(m2, x3['id'], 0).status_code == 400 and F(m2, x3['id'], 4, ' ').status_code == 400
assert F(m3, x3['id'], 4).status_code == 404                      # katılımcı olmayan yazamaz
assert F(m2, x5['id'], 4).status_code == 400                      # mülakat saati gelmeden yazılmaz
assert F(m2, x3['id'], 4).status_code == 200 and F(m2, x3['id'], 2, 'İkinci yorum: deneyimi sınırlı.').status_code == 200
f_admin = F(a, x3['id'], 5, 'Yönetim açısından uygun.'); assert f_admin.status_code == 200
assert not next(x for x in m2.get('/api/me/interviews').json() if x['id'] == x3['id'])['pending']
assert len(next(x for x in m2.get('/api/me/interviews').json() if x['id'] == x3['id'])['my_feedback']) == 2   # yalnız kendi yorumlarım
ev = a.get(f'/api/hr/employees/{e3}/evaluation').json()
assert (ev['score'], ev['count'], ev['evaluators']) == (4.0, 3, 2), ev          # (4+2)/2 = 3 ve 5 → 4.0
ppl = {p['name']: p for p in ev['interviews'][0]['people']}
assert ppl['Mülakatçı İki']['avg'] == 3.0 and [c['score'] for c in ppl['Mülakatçı İki']['comments']] == [4, 2] and 'İletişimi' in ppl['Mülakatçı İki']['comments'][0]['comment'], ppl
row = next(x for x in a.get('/api/hr/employees').json() if x['id'] == e3); assert row['iv_score'] == 4.0 and row['iv_score_n'] == 3, row['iv_score']
assert a.get(f'/api/hr/employees/{e3}').json()['evaluation']['score'] == 4.0
assert m3.get(f'/api/hr/employees/{e3}/evaluation').status_code == 403
assert m2.delete(f'/api/me/interviews/{x3["id"]}/feedback/{f_admin.json()["id"]}').status_code == 404   # başkasının yorumu silinmez
assert a.delete(f'/api/me/interviews/{x3["id"]}/feedback/{f_admin.json()["id"]}').status_code == 200
assert a.get(f'/api/hr/employees/{e3}/evaluation').json()['score'] == 3.0
cal = a.get('/api/hr/interviews', params={'start': DUN, 'end': datetime.date.today().isoformat()}).json()
assert cal[0]['feedback_count'] == 2 and cal[0]['score'] == 3.0 and len(cal[0]['waiting']) == 1, cal[0]
from app import db as _db, notifications
with _db.connect() as c:
    u = dict(c.execute("SELECT * FROM users WHERE username = 'm2@test'").fetchone())
    n = notifications.interview_pending(c, u)
    assert [r['candidate'] for r in n['rows']] == ['Beş Deneme'], n['rows']   # değerlendirdiğim düşer, yaklaşan kalır
print('aşama testi TAMAM', flush=True); os._exit(0)
