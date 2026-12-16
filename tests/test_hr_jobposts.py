"""İK › İlan Yönetimi: ilan + platform kaydı, içeri alma (CV okuma taklit edilir), adayın ilana bağlanması, sayaçlar.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_hr_jobposts"""
import os, tempfile
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test', CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')
from fastapi.testclient import TestClient
from app.main import app
from app import cv_reader
a = TestClient(app).__enter__()
assert a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}).status_code == 200
m = a.get('/api/hr/meta').json()
assert m['job_platforms'][:3] == ['Kariyer.net', 'Eleman Online', 'LinkedIn'] and m['job_statuses']['YAYINDA'] == 'Yayında'
P = lambda **k: a.post('/api/hr/job-posts', json={'title': 'Mekanik Tasarım Mühendisi', **k})
assert P(title=' ').status_code == 400 and P(status='X').status_code == 400
assert P(channels=[{'platform': 'Sahte'}]).status_code == 400
assert P(channels=[{'platform': 'LinkedIn', 'url': 'javascript:alert(1)'}]).status_code == 400
assert P(channels=[{'platform': 'LinkedIn', 'published_at': '2027-02-10', 'expires_at': '2027-02-01'}]).status_code == 400
pid = P(position='Tasarım Mühendisi', channels=[
    {'platform': 'Kariyer.net', 'url': 'https://ornek.test/ilan/1', 'ref_no': 'K-1', 'published_at': '2027-02-01', 'expires_at': '2027-03-01', 'applicants': 5},
    {'platform': 'LinkedIn', 'url': 'https://ornek.test/ilan/2'}]).json()['id']
p = a.get('/api/hr/job-posts').json()[0]
assert p['id'] == pid and [c['platform'] for c in p['channels']] == ['Kariyer.net', 'LinkedIn'] and p['counts']['total'] == 0, p
# güncelleme: bir platform kalır (id ile), biri silinir, biri eklenir
kn = p['channels'][0]
assert a.put(f'/api/hr/job-posts/{pid}', json={'title': 'Mekanik Tasarım Mühendisi', 'position': 'Tasarım Mühendisi', 'status': 'YAYINDA', 'channels': [
    {**{k: kn[k] for k in ('id', 'platform', 'url', 'ref_no', 'published_at', 'expires_at')}, 'applicants': 7}, {'platform': 'Eleman Online'}]}).status_code == 200
p = a.get('/api/hr/job-posts').json()[0]
assert [(c['platform'], c['applicants']) for c in p['channels']] == [('Kariyer.net', 7), ('Eleman Online', None)] and p['channels'][0]['id'] == kn['id'], p['channels']

# içeri al: CV okuma taklit edilir (Claude çağrılmaz)
cv_reader.available = lambda: True
kisi = lambda ad, eposta: {'person': {'first_name': ad, 'last_name': 'Deneme', 'email': eposta, 'phone': None, 'birth_date': None, 'position': 'CV pozisyonu'},
                           'profile': {'headline': 'Başlık', 'summary': 'Özet.'}, 'photo': None, 'warnings': [], 'tokens': {'in': 1, 'out': 1}, 'model': 'test'}
cv = lambda: {'file': ('cv.pdf', b'%PDF-1.4\n%t\n', 'application/pdf')}
cv_reader.read = lambda _p: kisi('Bir', 'bir@ornek.test')
assert a.post('/api/hr/applications/from-cv', files=cv(), data={'source': 'Kariyer.net', 'job_post_id': 9999}).status_code == 404
r = a.post('/api/hr/applications/from-cv', files=cv(), data={'source': 'Kariyer.net', 'job_post_id': pid})
assert r.status_code == 200, r.text
e1 = a.get(f'/api/hr/employees/{r.json()["id"]}').json()
assert e1['job_post_id'] == pid and e1['position'] == 'Tasarım Mühendisi' and e1['source'] == 'Kariyer.net', e1   # pozisyon ilandan gelir
# ilansız eklenmiş aday yeniden içeri alınırsa mükerrer açılmaz, ilana bağlanır
cv_reader.read = lambda _p: kisi('İki', 'iki@ornek.test')
e2 = a.post('/api/hr/applications/from-cv', files=cv()).json()['id']
assert a.get(f'/api/hr/employees/{e2}').json()['job_post_id'] is None
d = a.post('/api/hr/applications/from-cv', files=cv(), data={'source': 'Kariyer.net', 'job_post_id': pid})
assert d.status_code == 409 and 'ilana bağlandı' in d.json()['detail'], d.text
assert a.get(f'/api/hr/employees/{e2}').json()['job_post_id'] == pid
p = a.get('/api/hr/job-posts').json()[0]
assert p['counts']['total'] == 2 and p['counts']['waiting'] == 2 and p['counts']['stages'] == {'BASVURU': 2} and p['counts']['sources']['Kariyer.net'] == 1, p['counts']
assert p['channels'][0]['imported'] == 1 and p['channels'][0]['last_import_at'], p['channels'][0]
# elle bağlama / bağı kaldırma; reddedilen sayacı
assert a.post(f'/api/hr/employees/{e2}/job-post', json={'job_post_id': None}).status_code == 200
assert a.post(f'/api/hr/employees/{e2}/job-post', json={'job_post_id': 9999}).status_code == 404
assert a.post(f'/api/hr/employees/{e2}/job-post', json={'job_post_id': pid}).status_code == 200
assert a.post(f'/api/hr/employees/{e2}/reject', json={'reason': 'uygun değil'}).status_code == 200
c = a.get('/api/hr/job-posts').json()[0]['counts']
assert (c['total'], c['waiting'], c['rejected']) == (2, 1, 1), c
assert next(x for x in a.get('/api/hr/employees').json() if x['id'] == e2)['job_post_id'] == pid
# adayı olan ilan silinmez; kapatılır. Adaysız ilan silinir.
assert a.delete(f'/api/hr/job-posts/{pid}').status_code == 400
assert a.put(f'/api/hr/job-posts/{pid}', json={'title': 'Mekanik Tasarım Mühendisi', 'status': 'KAPALI', 'channels': []}).status_code == 200
p = a.get('/api/hr/job-posts').json()[0]
assert p['status'] == 'KAPALI' and p['closed_at'] and p['channels'] == []
p2 = P(status='TASLAK').json()['id']
assert a.get('/api/hr/job-posts').json()[0]['id'] == p2   # yayında/taslak olanlar kapalıdan önce
assert a.delete(f'/api/hr/job-posts/{p2}').status_code == 200 and a.delete(f'/api/hr/job-posts/{p2}').status_code == 404
# İK yetkisi olmayan göremez
a.post('/api/users', json={'username': 'saha@test', 'full_name': 'Saha Kişi', 'roles': ['Saha Personeli'], 'password': 'Deneme-Sifre-9x!'})
k = TestClient(app).__enter__()
assert k.post('/api/auth/login', json={'username': 'saha@test', 'password': 'Deneme-Sifre-9x!'}).status_code == 200
assert k.get('/api/hr/job-posts').status_code == 403 and k.post('/api/hr/job-posts', json={'title': 'x'}).status_code == 403
# maaş: serbest metin, 120 karakterle sınırlı; gönderilmezse boşalır
ps = a.post('/api/hr/job-posts', json={'title': 'Maaşlı İlan', 'salary': '  ₺40.000 - ₺50.000 (net, aylık) ', 'channels': []}).json()['id']
assert next(x for x in a.get('/api/hr/job-posts').json() if x['id'] == ps)['salary'] == '₺40.000 - ₺50.000 (net, aylık)'
assert a.put(f'/api/hr/job-posts/{ps}', json={'title': 'Maaşlı İlan', 'salary': 'x' * 300, 'status': 'YAYINDA', 'channels': []}).status_code == 200
assert len(next(x for x in a.get('/api/hr/job-posts').json() if x['id'] == ps)['salary']) == 120
assert a.put(f'/api/hr/job-posts/{ps}', json={'title': 'Maaşlı İlan', 'status': 'YAYINDA', 'channels': []}).status_code == 200
assert next(x for x in a.get('/api/hr/job-posts').json() if x['id'] == ps)['salary'] is None
print('ilan testi TAMAM', flush=True); os._exit(0)
