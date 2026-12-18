"""İK › aday puanı (AI ile Puanla): ilana bağlılık / özet koşulları, önbellek ve eskime, modele giden bilgi, yetki.
Model çağrısı sahte işlevle değiştirilir (testte Claude API'ye gidilmez)."""
import os
import tempfile

os.environ['CAYMAZ_DATA_DIR'] = tempfile.mkdtemp()
os.environ['CAYMAZ_ADMIN_USERNAME'] = 'admin@test'; os.environ['CAYMAZ_ADMIN_PASSWORD'] = 'admin-sifre-1'
os.environ['CAYMAZ_FORCE_PASSWORD_CHANGE'] = '0'; os.environ['HEPGO_SITL'] = '0'; os.environ['CAYMAZ_PRINTER_POLL'] = '0'
os.environ.pop('CAYMAZ_AI_API_KEY', None); os.environ.pop('ANTHROPIC_API_KEY', None)
from fastapi.testclient import TestClient
from app.main import app
from app import cand_score, config

a = TestClient(app).__enter__()
assert a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}).status_code == 200
a.post('/api/kvkk/accept-terms', json={})
eid = a.post('/api/hr/applications', json={'first_name': 'Deneme', 'last_name': 'Aday', 'source': 'Kariyer.net', 'email': 'd@ornek.test'}).json()['id']
S = lambda **k: a.post(f'/api/hr/employees/{eid}/ai-score', json=k)
L = lambda: next(e for e in a.get('/api/hr/employees').json() if e['id'] == eid)

# ilana bağlı değil → 400
r = S(); assert r.status_code == 400 and 'ilana bağlı' in r.json()['detail']
pid = a.post('/api/hr/job-posts', json={'title': 'Kalite Kontrol Sorumlusu', 'status': 'YAYINDA', 'channels': []}).json()['id']
assert a.post(f'/api/hr/employees/{eid}/job-post', json={'job_post_id': pid}).status_code == 200
# ilan metni boş → 400; özet boş → 400
r = S(); assert r.status_code == 400 and 'İlanın metni' in r.json()['detail']
put = lambda **k: a.put(f'/api/hr/job-posts/{pid}', json={'title': 'Kalite Kontrol Sorumlusu', 'status': 'YAYINDA', 'channels': [], **k})
assert put(description='En az 2 yıl girdi kalite kontrol deneyimi; kumpas, mikrometre; ISO 9001.').status_code == 200
r = S(); assert r.status_code == 400 and 'Aday Özeti boş' in r.json()['detail']
prof = {'headline': 'Kalite Teknisyeni', 'phone': '0555 000 00 00', 'email': 'd@ornek.test', 'birth_date': '1990-01-01', 'marital': 'Evli',
        'salary_expectation': '50.000', 'military': 'Yapıldı',
        'experience': [{'company': 'Örnek A.Ş.', 'title': 'Girdi Kalite Kontrol', 'start': '2021', 'end': 'Halen', 'description': 'Kumpas ve mikrometre ile ölçüm'}],
        'skills': [{'group': 'Ölçüm', 'items': 'Kumpas, Mikrometre'}], 'references': [{'name': 'Referans Kişi', 'phone': '0555 111 11 11'}]}
assert a.put(f'/api/hr/employees/{eid}/profile', json={'profile': prof}).status_code == 200
# anahtar yok → 503
assert S().status_code == 503

calls = []
def fake(post, cand):
    calls.append((post, cand))
    return {'data': cand_score.clean({'score': 60 + len(calls) + 0.4, 'summary': f'Gerekçe #{len(calls)}', 'criteria': [
        {'name': 'En az 2 yıl deneyim', 'met': 'YES', 'note': '2021–Halen'}, {'name': 'ISO 9001', 'met': 'belki', 'note': ''}, {'met': 'no'}] + [{'name': f'k{i}'} for i in range(9)],
        'strengths': ['a'] * 6, 'gaps': ['b'], 'questions': ['s'] * 5, 'fazla': 1}), 'model': 'sahte', 'tokens': {'in': 1, 'out': 1}}
config.AI_API_KEY = 'test'; cand_score.evaluate = fake

r = S().json()
assert r['score'] == 61 and r['cached'] is False and len(calls) == 1
d = r['data']
assert len(d['criteria']) == 7 and d['criteria'][0]['met'] == 'yes' and d['criteria'][1]['met'] == 'unknown' and len(d['strengths']) == 4 and len(d['questions']) == 3 and 'fazla' not in d
# modele giden aday bilgisi: mesleki alanlar var; kişiyi tanıtan alanlar yok
post, cand = calls[0]
txt = str(cand)
assert cand['headline'] == 'Kalite Teknisyeni' and cand['experience'][0]['company'] == 'Örnek A.Ş.' and cand['military'] == 'Yapıldı'
for gizli in ('Deneme', '0555', 'ornek.test', '1990', 'Evli', '50.000', 'Referans'):
    assert gizli not in txt, gizli
assert post['title'] == 'Kalite Kontrol Sorumlusu'
# listede ve ayrıntıda görünür
assert L()['ai_score'] == 61 and L()['ai_score_at']
e = a.get(f'/api/hr/employees/{eid}').json()
assert e['ai']['score'] == 61 and e['ai']['stale'] is False and e['ai']['post_title'] == 'Kalite Kontrol Sorumlusu' and e['ai']['data']['summary'] == 'Gerekçe #1'
# değişiklik yokken yeniden istenirse önbellekten; refresh zorlar
assert S().json()['cached'] is True and len(calls) == 1
assert S(refresh=True).json()['score'] == 62 and len(calls) == 2
# ilan metni değişince puan eskir; yeniden puanlanır
assert put(description='En az 5 yıl deneyim; AS9100.').status_code == 200
assert a.get(f'/api/hr/employees/{eid}').json()['ai']['stale'] is True
assert S().json()['cached'] is False and len(calls) == 3 and a.get(f'/api/hr/employees/{eid}').json()['ai']['stale'] is False
# özet değişince de eskir (iletişim bilgisi değişikliği eskitmez)
assert a.put(f'/api/hr/employees/{eid}/profile', json={'profile': {**prof, 'phone': '0555 999 99 99'}}).status_code == 200
assert a.get(f'/api/hr/employees/{eid}').json()['ai']['stale'] is False
assert a.put(f'/api/hr/employees/{eid}/profile', json={'profile': {**prof, 'headline': 'Kalite Uzmanı'}}).status_code == 200
assert a.get(f'/api/hr/employees/{eid}').json()['ai']['stale'] is True
# model hatası iletilir; eski puan durur
def boom(post, cand): raise RuntimeError('Claude API şu anda yoğun')
cand_score.evaluate = boom
r = S(); assert r.status_code == 502 and 'yoğun' in r.json()['detail'] and L()['ai_score'] == 63
cand_score.evaluate = fake
# ilan bağı kalkınca puan listede görünmez; başka ilana bağlanınca o ilanın puanı ayrı tutulur
a.post(f'/api/hr/employees/{eid}/job-post', json={'job_post_id': None})
assert L()['ai_score'] is None and a.get(f'/api/hr/employees/{eid}').json()['ai'] is None
a.post(f'/api/hr/employees/{eid}/job-post', json={'job_post_id': pid}); assert L()['ai_score'] == 63
# temizleme
assert cand_score.clean({'score': 'x', 'summary': 'a'}) is None and cand_score.clean({'score': 250, 'summary': 'a'})['score'] == 100 and cand_score.clean({'score': 50}) is None
# İK yetkisi olmayan kullanıcı kullanamaz
a.post('/api/users', json={'username': 'saha@test', 'full_name': 'Saha Kişi', 'roles': ['Saha Personeli'], 'password': 'Deneme-Sifre-9x!'})
k = TestClient(app).__enter__()
assert k.post('/api/auth/login', json={'username': 'saha@test', 'password': 'Deneme-Sifre-9x!'}).status_code == 200
assert k.post(f'/api/hr/employees/{eid}/ai-score', json={}).status_code == 403
print('aday puanı testi TAMAM', flush=True); os._exit(0)
