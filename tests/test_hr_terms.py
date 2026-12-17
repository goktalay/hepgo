"""İK › etiket bilgisi (Aday Özeti'nde etikete tıklanınca açılan panel): önbellek, yenileme, yetki, model yanıtının temizlenmesi.
Model çağrısı sahte işlevle değiştirilir (testte Claude API'ye gidilmez)."""
import os
import tempfile

os.environ['CAYMAZ_DATA_DIR'] = tempfile.mkdtemp()
os.environ['CAYMAZ_ADMIN_USERNAME'] = 'admin@test'; os.environ['CAYMAZ_ADMIN_PASSWORD'] = 'admin-sifre-1'
os.environ['CAYMAZ_FORCE_PASSWORD_CHANGE'] = '0'; os.environ['HEPGO_SITL'] = '0'; os.environ['CAYMAZ_PRINTER_POLL'] = '0'
os.environ.pop('CAYMAZ_AI_API_KEY', None); os.environ.pop('ANTHROPIC_API_KEY', None)
from fastapi.testclient import TestClient
from app.main import app
from app import config, term_info

a = TestClient(app).__enter__()
assert a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}).status_code == 200
a.post('/api/kvkk/accept-terms', json={})
T = lambda **k: a.post('/api/hr/term-info', json=k)

# anahtar yokken: 503; çok kısa etiket: 400
assert T(term='EASA Part-145').status_code == 503 and T(term=' x ').status_code == 400

calls = []
def fake(term, group=''):
    calls.append((term, group))
    return {'data': term_info.clean({'kind': 'Mevzuat', 'summary': f'{term} açıklaması #{len(calls)}', 'relevance': 'r', 'questions': ['1', '2', '3', '4'],
                                     'verify': '', 'related': ['a'] * 9, 'fazla': 'atılır'}), 'model': 'sahte', 'tokens': {'in': 1, 'out': 1}}
config.AI_API_KEY = 'test'; term_info.explain = fake

r = T(term='  EASA   Part-145 ', group='Mevzuat & Uyum').json()
assert r['term'] == 'EASA Part-145' and r['group'] == 'Mevzuat & Uyum' and r['cached'] is False and calls == [('EASA Part-145', 'Mevzuat & Uyum')]
d = r['data']
assert d['summary'].endswith('#1') and len(d['questions']) == 3 and len(d['related']) == 5 and 'fazla' not in d and d['unknown'] is False
# ikinci istek (harf/boşluk farkıyla) önbellekten gelir; başlık farklıysa ayrı kayıttır
r = T(term='easa part-145', group='mevzuat & uyum').json()
assert r['cached'] is True and r['data']['summary'].endswith('#1') and len(calls) == 1
assert T(term='EASA Part-145').json()['cached'] is False and len(calls) == 2
# yenile: yeniden üretilir ve kaydın üstüne yazılır
r = T(term='EASA Part-145', group='Mevzuat & Uyum', refresh=True).json()
assert r['cached'] is False and r['data']['summary'].endswith('#3')
assert T(term='EASA Part-145', group='Mevzuat & Uyum').json()['data']['summary'].endswith('#3') and len(calls) == 3
# model hatası kullanıcıya iletilir, kayıt oluşmaz
def boom(term, group=''): raise RuntimeError('Claude API şu anda yoğun')
term_info.explain = boom
r = T(term='Yeni Etiket')
assert r.status_code == 502 and 'yoğun' in r.json()['detail']
term_info.explain = fake
assert T(term='Yeni Etiket').json()['cached'] is False
# temizleme: özet yoksa kullanılmaz; tanınmayan etiket
assert term_info.clean({'kind': 'x'}) is None and term_info.clean('metin') is None
assert term_info.clean({'unknown': True, 'summary': 'Tanınmıyor'})['unknown'] is True
# İK yetkisi olmayan kullanıcı kullanamaz
a.post('/api/users', json={'username': 'saha@test', 'full_name': 'Saha Kişi', 'roles': ['Saha Personeli'], 'password': 'Deneme-Sifre-9x!'})
k = TestClient(app).__enter__()
assert k.post('/api/auth/login', json={'username': 'saha@test', 'password': 'Deneme-Sifre-9x!'}).status_code == 200
assert k.post('/api/hr/term-info', json={'term': 'EASA Part-145'}).status_code == 403
print('etiket bilgisi testi TAMAM', flush=True); os._exit(0)
