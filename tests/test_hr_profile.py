"""İK › Aday Özeti: TC'siz iş başvurusu, yapılandırılmış aday özeti (kaydet / temizle), ek dosyalar ve önizleme yetkisi.
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_hr_profile
"""
import faulthandler
import os
import tempfile

faulthandler.dump_traceback_later(120, exit=True)
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0')

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402

PDF = b'%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n'


def ok(r, code=200):
    assert r.status_code == code, (r.request.method, str(r.request.url), r.status_code, r.text[:300])
    return r.json() if r.text and 'json' in r.headers.get('content-type', '') else r


def main():
    a = TestClient(app).__enter__()
    ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
    basvuru = {'first_name': 'Deneme', 'last_name': 'Aday', 'source': 'Doğrudan başvuru', 'email': 'aday@ornek.test', 'position': 'Stajyer'}
    # --- TC isteğe bağlı: boş ve hiç gönderilmemiş başvuru kabul edilir; iki TC'siz kayıt çakışmaz; hatalı TC yine reddedilir ---
    eid = ok(a.post('/api/hr/applications', json=basvuru))['id']
    e2 = ok(a.post('/api/hr/applications', json={**basvuru, 'tc_no': '', 'last_name': 'İkinci', 'email': 'iki@ornek.test'}))['id']
    assert eid != e2
    ok(a.post('/api/hr/applications', json={**basvuru, 'tc_no': '123'}), 400)
    e = ok(a.get(f'/api/hr/employees/{eid}'))
    assert e['tc_no'] in (None, '') and e['status'] == 'BASVURU' and e['profile'] == {} and e['app_files'] == [], e
    # başvuru düzenlenirken de TC zorunlu değil
    ok(a.put(f'/api/hr/employees/{eid}', json={**basvuru, 'tc_no': '', 'phone': '0555 000 00 00'}))

    # --- şema ve profil ---
    S = ok(a.get('/api/hr/profile-schema'))
    assert {'education', 'experience', 'references', 'works'} <= set(S['lists']) and 'birth_date' in S['scalars'], S
    prof = {'headline': 'Elektronik Müh. öğrencisi', 'birth_date': '2003-04-05', 'bilinmeyen': 'x',
            'education': [{'school': 'Deneme Üniversitesi', 'department': 'Elektronik', 'start': '2021', 'end': '2025', 'yok': 1}, {}, 'bozuk'],
            'experience': [{'company': 'Örnek A.Ş.', 'title': 'Stajyer', 'description': 'Kart tasarımı'}],
            'references': [{'name': 'Ref Kişi', 'phone': '0500'}], 'works': [{'title': 'Sunum', 'file': 'sunum.pdf'}],
            'mail': {'from': 'aday@ornek.test', 'subject': 'Başvuru', 'mailbox': 'kutu@ornek.test', 'x': 1}}
    ok(a.put(f'/api/hr/employees/{eid}/profile', json={'profile': prof}))
    p = ok(a.get(f'/api/hr/employees/{eid}'))['profile']
    assert p['headline'] == prof['headline'] and 'bilinmeyen' not in p, p
    assert p['education'] == [{'school': 'Deneme Üniversitesi', 'department': 'Elektronik', 'start': '2021', 'end': '2025'}], p['education']
    assert p['references'][0]['name'] == 'Ref Kişi' and p['mail'] == {'from': 'aday@ornek.test', 'subject': 'Başvuru', 'mailbox': 'kutu@ornek.test'}, p
    satir = next(x for x in ok(a.get('/api/hr/employees')) if x['id'] == eid)
    assert satir['has_profile'] and satir['profile_headline'] == prof['headline'] and 'cv_profile' not in satir, satir
    diger = next(x for x in ok(a.get('/api/hr/employees')) if x['id'] == e2)
    assert not diger['has_profile'] and diger['profile_headline'] == ''

    # --- CV + ek dosya + önizleme ---
    ok(a.post(f'/api/hr/employees/{eid}/cv', files={'file': ('cv.pdf', PDF, 'application/pdf')}))
    ok(a.post(f'/api/hr/employees/{eid}/app-files', files={'file': ('sunum.pdf', PDF, 'application/pdf')}, data={'kind': 'olmayan', 'title': 'x'}), 400)
    f = ok(a.post(f'/api/hr/employees/{eid}/app-files', files={'file': ('sunum.pdf', PDF, 'application/pdf')}, data={'kind': 'work', 'title': 'Sunum'}))
    e = ok(a.get(f'/api/hr/employees/{eid}'))
    assert len(e['app_files']) == 1 and e['app_files'][0]['kind'] == 'work' and e['app_files'][0]['file_name'] == 'sunum.pdf', e['app_files']
    yol = e['app_files'][0]['path']
    r = ok(a.get(f'/api/hr/employees/{eid}/preview', params={'path': yol}))
    assert r.content.startswith(b'%PDF') and 'inline' in r.headers.get('content-disposition', ''), r.headers
    ok(a.get(f'/api/hr/employees/{eid}/preview', params={'path': e['cv_file']}))
    ok(a.get(f'/api/hr/employees/{e2}/preview', params={'path': yol}), 404)            # başka kaydın dosyası
    ok(a.get(f'/api/hr/employees/{eid}/preview', params={'path': '../caymaz.db'}), 404)  # kayda ait olmayan yol
    ok(a.delete(f"/api/hr/employees/{e2}/app-files/{f['id']}"), 404)
    ok(a.delete(f"/api/hr/employees/{eid}/app-files/{f['id']}"))
    assert ok(a.get(f'/api/hr/employees/{eid}'))['app_files'] == []

    # --- yetkisiz kullanıcı ---
    ok(a.post('/api/users', json={'username': 'saha@test', 'full_name': 'Saha Kişi', 'roles': ['Saha Personeli'], 'password': 'Deneme-Sifre-9x!'}))
    k = TestClient(app).__enter__()
    ok(k.post('/api/auth/login', json={'username': 'saha@test', 'password': 'Deneme-Sifre-9x!'}))
    ok(k.put(f'/api/hr/employees/{eid}/profile', json={'profile': {}}), 403)
    ok(k.get(f'/api/hr/employees/{eid}/preview', params={'path': e['cv_file']}), 403)

    # --- aday fotoğrafı: yalnız görsel, aday başına tek, liste ve ayrıntıda yolu ---
    PNG = b'\x89PNG\r\n\x1a\n' + b'0' * 64
    ok(a.post(f'/api/hr/employees/{eid}/app-files', files={'file': ('foto.pdf', PDF, 'application/pdf')}, data={'kind': 'photo', 'title': 'Fotoğraf'}), 400)
    ok(a.post(f'/api/hr/employees/{eid}/app-files', files={'file': ('foto.png', PNG, 'image/png')}, data={'kind': 'photo', 'title': 'Fotoğraf'}))
    p2 = ok(a.post(f'/api/hr/employees/{eid}/app-files', files={'file': ('yeni.png', PNG, 'image/png')}, data={'kind': 'photo', 'title': 'Fotoğraf'}))
    d = ok(a.get(f'/api/hr/employees/{eid}'))
    fotolar = [x for x in d['app_files'] if x['kind'] == 'photo']
    assert len(fotolar) == 1 and fotolar[0]['id'] == p2['id'], fotolar
    assert d['photo_app'] == fotolar[0]['path']
    satir = next(x for x in ok(a.get('/api/hr/employees')) if x['id'] == eid)
    assert satir['photo_app'] == d['photo_app'], satir

    # --- CV Yükle: okuma sonucu aday kaydı + özet + fotoğraf açar; anahtar yoksa 503; okunamayan / mükerrer CV kayıt açmaz ---
    # (Claude çağrısı testte taklit edilir: cv_reader.read yerine sabit sonuç.)
    from app import config, cv_reader
    cv = {'file': ('ozgecmis.pdf', PDF, 'application/pdf')}
    cv_reader.available = lambda: False
    ok(a.post('/api/hr/applications/from-cv', files=cv), 503)
    cv_reader.available = lambda: True
    sayi = lambda: len(list((config.UPLOAD_DIR / 'hr').iterdir()))   # noqa: E731

    def hata(_p):
        raise RuntimeError("CV'de adayın adı ve soyadı okunamadı.")
    cv_reader.read = hata
    n0 = sayi()
    assert 'okunamadı' in ok(a.post('/api/hr/applications/from-cv', files=cv), 422)['detail']
    assert sayi() == n0, 'okunamayan CV dosyası diskte kalmamalı'
    sonuc = {'person': {'first_name': 'Yeni', 'last_name': 'Aday', 'email': 'yeni@ornek.test', 'phone': '+90 555 000 00 00', 'birth_date': None, 'position': 'Tasarım Mühendisi'},
             'profile': {'headline': 'Makine Mühendisi / Mekanik Tasarım', 'summary': 'Özet.', 'bilinmeyen': 'x', 'email': 'yeni@ornek.test'},
             'photo': PNG, 'warnings': ['İkinci sayfa bulanık'], 'tokens': {'in': 1, 'out': 1}, 'model': 'test'}
    cv_reader.read = lambda _p: sonuc
    ok(a.post('/api/hr/applications/from-cv', files=cv, data={'source': 'Yok'}), 400)
    ok(k.post('/api/hr/applications/from-cv', files=cv), 403)
    r = ok(a.post('/api/hr/applications/from-cv', files=cv, data={'source': 'LinkedIn'}))
    assert r['name'] == 'Yeni Aday' and r['photo'] is True, r
    y = ok(a.get(f'/api/hr/employees/{r["id"]}'))
    assert y['status'] == 'BASVURU' and y['source'] == 'LinkedIn' and y['position'] == 'Tasarım Mühendisi' and y['cv_name'] == 'ozgecmis.pdf', y
    assert y['profile']['headline'].startswith('Makine') and 'bilinmeyen' not in y['profile'] and 'bulanık' in y['profile']['notes'], y['profile']
    assert y['photo_app'] and [x['kind'] for x in y['app_files']] == ['photo'], y['app_files']
    n1 = sayi()
    assert 'zaten kayıtlı' in ok(a.post('/api/hr/applications/from-cv', files=cv), 409)['detail']
    assert sayi() == n1, 'mükerrer CV dosyası diskte kalmamalı'
    # okuma yardımcıları: kimlik numarası özete girmez; kişi alanları biçim denetiminden geçer
    assert cv_reader._no_id_numbers({'notes': 'TC 12345678901 yazıyor', 'references': [{'phone': '05551234567'}]}) == {'notes': 'TC  yazıyor', 'references': [{'phone': '05551234567'}]}
    assert cv_reader._person({'first_name': ' A ', 'last_name': 'B', 'email': 'bozuk', 'birth_date': '1999'}) == {
        'first_name': 'A', 'last_name': 'B', 'email': None, 'phone': None, 'birth_date': None, 'position': None}

    # --- temizleme: boş profil kaydı boşaltır ---
    ok(a.put(f'/api/hr/employees/{eid}/profile', json={'profile': {}}))
    assert ok(a.get(f'/api/hr/employees/{eid}'))['profile'] == {}
    print('test_hr_profile: TAMAM', flush=True)
    os._exit(0)


if __name__ == '__main__':
    main()
