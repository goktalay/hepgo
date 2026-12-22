"""İnsan Kaynakları: personel kayıtları, iş başvuruları, özlük dosyaları, sözleşmeler ve izinler.

Her kullanıcı aynı zamanda bir personeldir (employees.user_id); kullanıcısı olmayan personel iş başvurusuyla açılır.
Ayırt edici alan TC Kimlik Numarasıdır. Başvuru (BASVURU) personel ve kullanıcı listelerinde görünmez; İK kabul
edince (görev, maaş, resmi işe başlama tarihi) AKTIF personel olur, reddederken sebep girilir.
Zorunlu özlük dosyaları ve sözleşmelerden eksiği olan aktif personel kırmızı çerçeveyle gösterilir.
İzin: personel Kişisel › İzinlerim'den ücretli / ücretsiz izin ister; İK onaylarken tarihleri değiştirebilir,
istenen ve verilen tarihler ayrı saklanır.
"""
import json
import re
from datetime import date
from pathlib import Path
from typing import List, Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel

from .. import auth, config, db, exitpass, person_emails
from ..files import FILE_GUARDS, save_upload

router = APIRouter(prefix='/api/hr')
me_router = APIRouter(prefix='/api/me/leaves')
iv_me_router = APIRouter(prefix='/api/me/interviews')   # Kişisel › Mülakatlarım
duties_me_router = APIRouter(prefix='/api/me/duties')   # Kişisel › Görevlerim
duties_router = APIRouter(prefix='/api/duties')          # onaylayan yönetici / İK yüzeyi
hr_user = auth.require_module('hr')


def upcoming_birthdays(conn, days=30, limit=100):
    """Yaklaşan personel doğum günleri (aktif personel). [{name, date, days, age, today, user_id, photo}]."""
    rows = db.rows(conn.execute(
        '''SELECT e.first_name || ' ' || e.last_name AS name, e.birth_date, e.user_id, u.photo
           FROM employees e LEFT JOIN users u ON u.id = e.user_id
           WHERE e.status = 'AKTIF' AND e.birth_date IS NOT NULL AND e.birth_date != '' '''))
    today = date.today()
    out = []
    for r in rows:
        bd = (r['birth_date'] or '').strip()
        if len(bd) < 10:
            continue
        try:
            yr, mo, dy = int(bd[0:4]), int(bd[5:7]), int(bd[8:10])
            try:
                nxt = date(today.year, mo, dy)
            except ValueError:            # 29 Şubat → 28'ine denk getir
                nxt = date(today.year, mo, 28)
            if nxt < today:
                nxt = nxt.replace(year=today.year + 1)
            delta = (nxt - today).days
            if delta <= days:
                out.append({'name': r['name'], 'date': nxt.isoformat(), 'days': delta,
                            'age': nxt.year - yr, 'today': delta == 0, 'user_id': r['user_id'], 'photo': r['photo']})
        except (ValueError, TypeError):
            continue
    out.sort(key=lambda x: (x['days'], x['name']))
    return out[:limit]


@router.get('/birthdays')
def birthdays(days: int = 30, user=Depends(auth.current_user), conn=db.DB):
    """Yaklaşan doğum günleri — herkese açık (iş arkadaşlarının doğum günleri panoda/takvimde görünür)."""
    return {'items': upcoming_birthdays(conn, days=max(1, min(days, 366)), limit=100)}

SOURCES = ['Kariyer.net', 'Eleman Online', 'LinkedIn', 'Referans', 'İŞKUR', 'Şirket web sitesi', 'Doğrudan başvuru', 'Diğer']
# Zorunlu özlük dosyaları (askerlik yalnızca erkek personelde) ve sözleşmeler
PERSONNEL_FILES = {
    'ADLI_SICIL': 'Adli Sicil Belgesi',
    'SAGLIK': 'Sağlık Raporu',
    'ASKERLIK': 'Askerlik Durum Belgesi',
    'MEZUNIYET': 'Mezuniyet Belgesi',
    'HIZMET_DOKUMU': '4A Hizmet Dökümü',
    'VESIKALIK': 'Vesikalık Fotoğraf',
    # İsteğe bağlı (eksik sayılmaz)
    'BANKA': 'Banka Hesap Bilgi Dokümanı',
    'KIMLIK': 'Kimlik Kartı / Nüfus Cüzdanı',
    'IKAMETGAH': 'Yerleşim Yeri (İkametgâh) Belgesi',
    'SGK_GIRIS': 'SGK İşe Giriş Bildirgesi',
    'BASVURU': 'İş Başvuru Formu',
    'EHLIYET': 'Sürücü Belgesi (Ehliyet)',
    'SERTIFIKA': 'Sertifika / Yeterlilik Belgesi',
    'PASAPORT': 'Pasaport',
    'CALISMA_IZNI': 'Çalışma İzni',
    'VIZE': 'Vize',
    'IZIN_BELGESI': 'İzin Belgesi',
    'ISTIFA': 'İstifa Dilekçesi',
    'DIGER': 'Diğer Belge',
}
CONTRACTS = {
    'GIZLILIK': 'Gizlilik Sözleşmesi',
    'IS_SOZLESMESI': 'Belirsiz Süreli İş Sözleşmesi',
    # İsteğe bağlı (eksik sayılmaz, uyarıya girmez)
    'ARAC': 'Araç Kullanım Sözleşmesi',   # 12 Ekim 2026: zorunlu statüsünden çıkarıldı (yalnız araç kullanan personel)
    'TADIL': 'İş Sözleşmesi Tadil Protokolü',
    'KVKK': 'KVKK Aydınlatma Metni',
}
FILE_KINDS = {**PERSONNEL_FILES, **CONTRACTS}
REQUIRED_KINDS = ('ADLI_SICIL', 'SAGLIK', 'ASKERLIK', 'MEZUNIYET', 'HIZMET_DOKUMU', 'VESIKALIK', 'GIZLILIK', 'IS_SOZLESMESI')
# Görev tanımı maddelerinin gizlilik dereceleri. Genel ve Kurum İçi maddeler başka belgelerde (ör. saha görev raporu)
# kullanılabilir; Gizli ve Çok Gizli maddeler yalnızca İK ekranında görünür.
DUTY_LEVELS = {'GENEL': 'Genel', 'KURUM_ICI': 'Kurum İçi', 'GIZLI': 'Gizli', 'COK_GIZLI': 'Çok Gizli'}
# Görev tanımı bölümleri (İSG görev tanımı belgesindeki sırayla)
DUTY_SECTIONS = {'AMAC': 'Görevin Amacı', 'POZISYON': 'Uçuş Ekibi Pozisyonuna Özgü Görevler', 'ROL': 'Rollere Göre Görev ve Sorumluluklar',
                 'YETKI': 'Yetki ve Sınırlar', 'DIGER': 'Diğer'}
SHAREABLE_LEVELS = ('GENEL', 'KURUM_ICI')
ADDRESS_LABELS = ['Ev', 'İkametgâh', 'Tebligat', 'Acil durum', 'Diğer']
LEAVE_KINDS = {'UCRETLI': 'Ücretli izin', 'UCRETSIZ': 'Ücretsiz izin'}
STATUSES = {'BASVURU': 'İş başvurusu', 'REDDEDILDI': 'Reddedildi', 'AKTIF': 'Aktif', 'AYRILDI': 'Ayrıldı'}
# Aday aşamaları (sıralı). Aday aşamaları tek tek geçer; yalnız son aşamadaki (Onay) aday kabul edilip personel olur.
APP_STAGES = {'BASVURU': 'Başvuru', 'IK': 'İK Mülakatı', 'TEKNIK': 'Teknik Mülakat', 'IDARI': 'İdari Mülakat', 'YONETIM': 'Yönetim Mülakatı', 'ONAY': 'Onay'}
STAGE_ORDER = list(APP_STAGES)


def _hr_file_guard(user, name):
    if 'hr' in user['modules']:
        return True
    with db.connect() as conn:   # personel kendi yüklediği / kendi özlük dosyasını görebilir (Evraklarım)
        return bool(conn.execute('''SELECT 1 FROM employee_files f JOIN employees e ON e.id = f.employee_id
                                    WHERE f.path = ? AND e.user_id = ?''', (f'hr/{name}', user['id'])).fetchone())


FILE_GUARDS['hr'] = _hr_file_guard


# ---------- Yardımcılar

def valid_tc(tc):
    """TC Kimlik No: 11 hane, ilk hane 0 değil, 10. ve 11. hane kontrol basamakları."""
    if not re.fullmatch(r'[1-9]\d{10}', tc or ''):
        return False
    d = [int(c) for c in tc]
    return (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10 == d[9] and sum(d[:10]) % 10 == d[10]


def split_name(full):
    parts = (full or '').strip().split()
    if len(parts) < 2:
        return (parts[0] if parts else '—'), ''
    return ' '.join(parts[:-1]), parts[-1]


def _norm(s):
    return ' '.join((s or '').casefold().split())


def sync_users(conn):
    """Her (silinmemiş) kullanıcının bir personel kaydı olur: adı aynı olan, kullanıcısı olmayan aktif personele
    bağlanır; yoksa aktif personel olarak açılır (TC ve özlük bilgileri İK tarafından tamamlanır)."""
    missing = db.rows(conn.execute(
        '''SELECT id, full_name, phone, username, created_at FROM users
           WHERE deleted_at IS NULL AND id NOT IN (SELECT user_id FROM employees WHERE user_id IS NOT NULL)
             AND id NOT IN (SELECT user_id FROM company_people WHERE user_id IS NOT NULL)'''))   # dış firma personeli personel değildir
    if not missing:
        return
    free = {}
    for e in db.rows(conn.execute("SELECT id, first_name, last_name FROM employees WHERE user_id IS NULL AND status = 'AKTIF'")):
        free.setdefault(_norm(f'{e["first_name"]} {e["last_name"]}'), e['id'])
    for u in missing:
        eid = free.pop(_norm(u['full_name']), None)
        if eid:
            conn.execute('UPDATE employees SET user_id = ? WHERE id = ?', (u['id'], eid))
            continue
        first, last = split_name(u['full_name'])
        email = u['username'] if '@' in (u['username'] or '') else None
        conn.execute('''INSERT INTO employees (user_id, first_name, last_name, phone, email, status, created_at)
                        VALUES (?,?,?,?,?,'AKTIF',?)''', (u['id'], first, last, u['phone'], email, db.now()))


def event(conn, eid, user_id, action, detail=None):
    conn.execute('INSERT INTO employee_events (employee_id, user_id, action, detail, created_at) VALUES (?,?,?,?,?)',
                 (eid, user_id, action, detail, db.now()))


def _is_intern(conn, user_id):
    """Kullanıcı 'Stajer' rolünde mi? (stajerlerde zorunlu evrak istenmez)"""
    if not user_id:
        return False
    return conn.execute('SELECT 1 FROM user_roles WHERE user_id = ? AND role = ?', (user_id, auth.INTERN)).fetchone() is not None


def required_kinds(e):
    """Bu personel için zorunlu dosya türleri (askerlik belgesi yalnızca erkekte; cinsiyet girilmemişse istenir).
    STAJER (is_intern) ve ŞİRKET DIŞI (is_external) personelde zorunlu özlük evrakı YOKTUR → boş liste."""
    if e.get('is_external') or e.get('is_intern'):
        return []
    need = [k for k in REQUIRED_KINDS if not (k == 'ASKERLIK' and e.get('gender') == 'K')]
    if e.get('is_foreign'):   # yabancı uyruklu personel: askerlik yerine pasaport ve çalışma izni
        need = [k for k in need if k != 'ASKERLIK'] + ['PASAPORT', 'CALISMA_IZNI']
    return need


def current_files(conn, eid):
    """Tür başına en son yüklenen dosya."""
    out = {}
    for f in db.rows(conn.execute(
            '''SELECT f.*, u.full_name AS uploaded_by_name FROM employee_files f LEFT JOIN users u ON u.id = f.uploaded_by
               WHERE f.employee_id = ? ORDER BY f.id''', (eid,))):
        out[f['kind']] = f
    return out


def leave_days(a, b):
    try:
        return (date.fromisoformat(b) - date.fromisoformat(a)).days + 1
    except (TypeError, ValueError):
        return None


def _enrich(conn, e, files=None):
    files = files if files is not None else current_files(conn, e['id'])
    e['name'] = f'{e["first_name"]} {e["last_name"]}'.strip()
    e['app_stage'] = e.get('app_stage') if e.get('app_stage') in APP_STAGES else 'BASVURU'
    e['is_intern'] = _is_intern(conn, e.get('user_id'))   # stajer → zorunlu evrak muaf
    need = required_kinds(e)
    e['missing'] = [FILE_KINDS[k] for k in need if k not in files] if e['status'] == 'AKTIF' else []
    e['missing_personnel'] = sum(1 for k in need if k in PERSONNEL_FILES and k not in files)
    e['missing_contracts'] = sum(1 for k in need if k in CONTRACTS and k not in files)
    e['pending_files'] = sum(1 for f in files.values() if not f.get('approved', 1))   # personelin yüklediği, onay bekleyen evrak sayısı
    e['photo_file'] = files.get('VESIKALIK', {}).get('path')
    e['deceased'] = bool(e.get('deceased_at'))
    e['status_label'] = 'Vefat etti' if e['deceased'] else STATUSES.get(e['status'], e['status'])
    return e


def _get(conn, eid):
    e = db.row(conn.execute(
        '''SELECT e.*, u.username, u.photo AS user_photo, u.active AS user_active, u.deleted_at AS user_deleted,
                  d.full_name AS decided_by_name, c.full_name AS created_by_name
           FROM employees e LEFT JOIN users u ON u.id = e.user_id LEFT JOIN users d ON d.id = e.decided_by
           LEFT JOIN users c ON c.id = e.created_by WHERE e.id = ?''', (eid,)))
    if not e:
        raise HTTPException(404, 'Personel bulunamadı')
    return e


def _date(v, label, required=False):
    v = (v or '').strip()
    if not v:
        if required:
            raise HTTPException(400, f'{label} zorunlu')
        return None
    try:
        date.fromisoformat(v)
    except ValueError:
        raise HTTPException(400, f'{label} geçersiz')
    return v


class PersonIn(BaseModel):
    tc_no: Optional[str] = None       # iş başvurusunda isteğe bağlı; personel kaydında zorunlu
    first_name: str
    last_name: str
    gender: Optional[str] = None
    birth_date: Optional[str] = None
    is_foreign: bool = False          # yabancı uyruklu (TC yerine yabancı kimlik no; pasaport ve çalışma izni zorunlu)
    is_external: bool = False          # şirket dışı personel (taşeron/kiralık): zorunlu özlük evrakı istenmez
    nationality: Optional[str] = None
    security_code: Optional[str] = None   # Kişi Güvenlik Kodu (MSB Tesis Güvenlik Belgesi)
    phone: Optional[str] = None
    email: Optional[str] = None
    emails: Optional[List[str]] = None   # birden çok adres: ilki birincil (verilirse email alanının yerine geçer)
    address: Optional[str] = None
    position: Optional[str] = None
    source: Optional[str] = None
    source_note: Optional[str] = None
    applied_at: Optional[str] = None
    note: Optional[str] = None
    # personel (kabul edilmiş) bilgileri
    title: Optional[str] = None
    department: Optional[str] = None
    salary: Optional[float] = None
    start_date: Optional[str] = None


class RejectIn(BaseModel):
    reason: str




class AcceptIn(BaseModel):
    title: str
    department: Optional[str] = None
    salary: Optional[float] = None
    start_date: str


class LeaveJobIn(BaseModel):
    end_date: str
    reason: Optional[str] = None


class LinkIn(BaseModel):
    user_id: Optional[int] = None


def _set_emails(conn, eid, body):
    """emails verildiyse personelin tüm adresleri (ilki birincil); verilmediyse yalnız birincil (email) güncellenmiş olur."""
    if body.emails is None:
        return
    try:
        person_emails.set_all(conn, 'employee', eid, body.emails, db.now())
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


def _person_fields(conn, body, eid=None, tc_optional=False):
    tc = re.sub(r'\D', '', body.tc_no or '') or None
    if not (tc_optional and tc is None) and not valid_tc(tc or ''):
        raise HTTPException(400, 'Geçerli bir TC Kimlik Numarası girin (11 hane)')
    other = tc and db.row(conn.execute('SELECT id, first_name, last_name, status FROM employees WHERE tc_no = ? AND id IS NOT ?', (tc, eid)))
    if other:
        raise HTTPException(409, f'Bu TC Kimlik Numarasıyla kayıt var: {other["first_name"]} {other["last_name"]} '
                                 f'({STATUSES.get(other["status"], other["status"])}) #{other["id"]}')
    first, last = body.first_name.strip(), body.last_name.strip()
    if not first or not last:
        raise HTTPException(400, 'Ad ve soyad zorunlu')
    if body.gender not in (None, '', 'E', 'K'):
        raise HTTPException(400, 'Cinsiyet geçersiz')
    if body.source and body.source not in SOURCES:
        raise HTTPException(400, 'Başvuru kaynağı geçersiz')
    if body.salary is not None and not 0 <= body.salary <= 100_000_000:
        raise HTTPException(400, 'Maaş geçersiz')
    clean = lambda v, n=200: (v or '').strip()[:n] or None   # noqa: E731
    return {'tc_no': tc, 'first_name': first[:80], 'last_name': last[:80], 'gender': body.gender or None,
            'birth_date': _date(body.birth_date, 'Doğum tarihi'), 'phone': clean(body.phone, 40), 'email': clean(body.email, 120),
            'position': clean(body.position), 'source': body.source or None,
            'source_note': clean(body.source_note), 'applied_at': _date(body.applied_at, 'Başvuru tarihi'),
            'note': clean(body.note, 2000), 'is_foreign': 1 if body.is_foreign else 0, 'is_external': 1 if body.is_external else 0,
            'nationality': clean(body.nationality, 60) if body.is_foreign else None,
            'security_code': clean(body.security_code, 60)}


# ---------- Personel ve başvurular

@router.get('/meta')
def meta(user=Depends(hr_user)):
    return {'address_labels': ADDRESS_LABELS, 'sources': SOURCES, 'app_stages': APP_STAGES, 'job_platforms': JOB_PLATFORMS, 'job_statuses': JOB_STATUSES, 'personnel_files': PERSONNEL_FILES, 'contracts': CONTRACTS, 'leave_kinds': LEAVE_KINDS, 'statuses': STATUSES, 'duty_levels': DUTY_LEVELS,
            'duty_sections': DUTY_SECTIONS}


@router.get('/employees')
def list_employees(user=Depends(hr_user), conn=db.DB):
    sync_users(conn)
    rows = db.rows(conn.execute(
        '''SELECT e.*, u.username, u.photo AS user_photo, u.active AS user_active, u.deleted_at AS user_deleted
           FROM employees e LEFT JOIN users u ON u.id = e.user_id ORDER BY e.first_name, e.last_name'''))
    files = {}
    for f in db.rows(conn.execute('SELECT employee_id, kind, path FROM employee_files ORDER BY id')):
        files.setdefault(f['employee_id'], {})[f['kind']] = f
    today = date.today().isoformat()
    on_leave = {r[0] for r in conn.execute(
        "SELECT employee_id FROM leave_requests WHERE status = 'ONAYLANDI' AND start_date <= ? AND end_date >= ? AND (ended_at IS NULL OR substr(ended_at, 1, 10) > ?)", (today, today, today))}
    unsigned = dict(conn.execute(
        "SELECT employee_id, COUNT(*) FROM leave_requests WHERE status = 'ONAYLANDI' AND signed_file IS NULL GROUP BY employee_id").fetchall())
    on_report = {r[0] for r in conn.execute(
        'SELECT employee_id FROM employee_health_reports WHERE start_date <= ? AND end_date >= ?', (today, today))}
    app_photos = dict(conn.execute("SELECT employee_id, path FROM employee_app_files WHERE kind = 'photo' ORDER BY id").fetchall())
    now_iv, next_iv = _iv_now(), {}   # adayın sıradaki (yoksa son) planlı mülakatı
    for r in conn.execute("SELECT employee_id, start_at FROM hr_interviews WHERE status = 'PLANLANDI' ORDER BY start_at"):
        if r[0] not in next_iv or next_iv[r[0]] < now_iv:
            next_iv[r[0]] = r[1]
    scores = {}   # aday → [(değerlendirici, puan)]
    for r in conn.execute("SELECT i.employee_id, f.employee_id, f.score FROM hr_interview_feedback f JOIN hr_interviews i ON i.id = f.interview_id WHERE i.status = 'PLANLANDI'"):
        scores.setdefault(r[0], []).append((r[1], r[2]))
    app_extras = dict(conn.execute("SELECT employee_id, COUNT(*) FROM employee_app_files WHERE kind != 'photo' GROUP BY employee_id").fetchall())
    ai = {(r[0], r[1]): (r[2], r[3]) for r in conn.execute('SELECT employee_id, job_post_id, score, created_at FROM hr_ai_scores')}
    out = []
    for e in rows:
        _enrich(conn, e, files.get(e['id'], {}))
        e['photo_app'] = app_photos.get(e['id'])   # adayın fotoğrafı (CV'den / elle yüklenen)
        e['app_extra_count'] = app_extras.get(e['id'], 0)   # CV ve fotoğraf dışındaki başvuru ekleri
        e['interview_at'] = next_iv.get(e['id'])
        e['iv_score'] = _score(scores.get(e['id'], []))   # mülakat değerlendirmelerinden 1–5 sistem puanı
        e['iv_score_n'] = len(scores.get(e['id'], []))
        e['ai_score'], e['ai_score_at'] = ai.get((e['id'], e.get('job_post_id')), (None, None))   # bağlı olduğu ilana göre AI puanı
        prof = e.pop('cv_profile', None)   # ham JSON listeye taşınmaz; yalnız kısa başlık
        e['has_profile'] = bool(prof)
        try:
            e['profile_headline'] = (json.loads(prof).get('headline') or '') if prof else ''
        except ValueError:
            e['profile_headline'] = ''
        e['on_report'] = e['id'] in on_report   # sağlık raporlu (bugün)
        e['on_leave'] = e['id'] in on_leave
        e['unsigned_leaves'] = unsigned.get(e['id'], 0)   # ıslak imzalı formu yüklenmemiş onaylı izin
        out.append(e)
    return out


@router.post('/applications')
def create_application(body: PersonIn, user=Depends(hr_user), conn=db.DB):
    """İş başvurusu: personel kaydı BASVURU durumunda açılır (henüz personel ve kullanıcı değildir)."""
    f = _person_fields(conn, body, tc_optional=True)   # başvuruda TC zorunlu değil
    f['applied_at'] = f['applied_at'] or date.today().isoformat()
    if not f['source']:
        raise HTTPException(400, 'Başvuru kaynağını seçin')
    cols = ', '.join(f)
    eid = conn.execute(f'INSERT INTO employees ({cols}, status, created_at, created_by) VALUES ({",".join("?" * len(f))}, ?, ?, ?)',
                       (*f.values(), 'BASVURU', db.now(), user['id'])).lastrowid
    _set_emails(conn, eid, body)
    event(conn, eid, user['id'], 'İş başvurusu açıldı', f'{f["source"]}{" · " + f["source_note"] if f["source_note"] else ""}'
          f'{" · " + f["position"] if f["position"] else ""}')
    db.audit(conn, user['id'], 'İş başvurusu açtı', 'employee', eid, f'{f["first_name"]} {f["last_name"]}')
    return {'id': eid}


@router.post('/applications/from-cv')
async def application_from_cv(file: UploadFile = File(...), source: str = Form('Doğrudan başvuru'), position: str = Form(''),
                              job_post_id: Optional[int] = Form(None),
                              user=Depends(hr_user), conn=db.DB):
    """CV Yükle: yüklenen özgeçmiş Claude ile okunur; aday kaydı, Türkçe Aday Özeti ve (varsa) fotoğrafı kendiliğinden açılır.
    Aynı e-posta ya da ad-soyadla kayıt varsa yeni kayıt açılmaz (409). Okuma bitene dek veritabanına yazılmaz."""
    import io
    from fastapi.concurrency import run_in_threadpool
    from .. import cv_reader
    if source not in SOURCES:
        raise HTTPException(400, 'Başvuru kaynağı geçersiz')
    if not cv_reader.available():
        raise HTTPException(503, 'Claude API tanımlı değil (Program Ayarları › Entegrasyonlar).')
    post = _job_post(conn, job_post_id) if job_post_id else None   # İlan Yönetimi › İçeri Al: aday ilana bağlı açılır
    if post and not position.strip():
        position = post['position'] or post['title']
    name = (file.filename or 'cv')[:200]
    path = await save_upload('hr', file)
    drop = lambda: (config.UPLOAD_DIR / path).unlink(missing_ok=True)   # noqa: E731
    try:
        r = await run_in_threadpool(cv_reader.read, config.UPLOAD_DIR / path)
    except RuntimeError as e:
        drop()
        raise HTTPException(422, f'CV okunamadı: {e}')
    except Exception as e:   # noqa: BLE001
        drop()
        raise HTTPException(422, f'CV okunamadı: {type(e).__name__}')
    p = r['person']
    dup = db.row(conn.execute('''SELECT id, first_name, last_name, status FROM employees WHERE (email IS NOT NULL AND ? != '' AND lower(email) = lower(?))
                                 OR (lower(first_name) = lower(?) AND lower(last_name) = lower(?))''',
                              (p['email'] or '', p['email'] or '', p['first_name'], p['last_name'])))
    if dup:
        drop()
        linked = ''
        if post and dup['status'] in ('BASVURU', 'REDDEDILDI') and not conn.execute('SELECT job_post_id FROM employees WHERE id = ?', (dup['id'],)).fetchone()[0]:
            conn.execute('UPDATE employees SET job_post_id = ? WHERE id = ?', (post['id'], dup['id']))   # mükerrer açılmaz; var olan kayıt ilana bağlanır
            event(conn, dup['id'], user['id'], 'İlana bağlandı', post['title'])
            conn.commit()
            linked = ' — var olan kayıt bu ilana bağlandı'
        raise HTTPException(409, f'Bu aday zaten kayıtlı: {dup["first_name"]} {dup["last_name"]} '
                                 f'({STATUSES.get(dup["status"], dup["status"])}) #{dup["id"]}{linked}')
    try:
        eid = create_application(PersonIn(first_name=p['first_name'], last_name=p['last_name'], birth_date=p['birth_date'], phone=p['phone'],
                                          email=p['email'], position=position.strip() or p['position'], source=source,
                                          source_note='CV yüklendi, otomatik okundu'), user=user, conn=conn)['id']
    except HTTPException:
        drop()
        raise
    conn.execute('UPDATE employees SET cv_file = ?, cv_name = ? WHERE id = ?', (path, name, eid))
    event(conn, eid, user['id'], 'CV yüklendi', name)
    if post:
        conn.execute('UPDATE employees SET job_post_id = ? WHERE id = ?', (post['id'], eid))
        event(conn, eid, user['id'], 'İlana bağlandı', post['title'])
        _job_imported(conn, post['id'], source)
    profile = dict(r['profile'])
    if r['warnings']:
        profile['notes'] = ' '.join(filter(None, [profile.get('notes'), 'Otomatik okuma notu: ' + ' · '.join(r['warnings'])]))
    save_profile(eid, ProfileIn(profile=profile), user=user, conn=conn)
    if r['photo']:
        await add_app_file(eid, file=UploadFile(file=io.BytesIO(r['photo']), filename='foto.jpg'), kind='photo', title='Fotoğraf', user=user, conn=conn)
    return {'id': eid, 'name': f'{p["first_name"]} {p["last_name"]}', 'photo': bool(r['photo']), 'warnings': r['warnings'], 'tokens': r['tokens']}


@router.get('/employees/{eid}')
def get_employee(eid: int, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    person_emails.attach(conn, 'employee', [e])
    files = current_files(conn, eid)
    _enrich(conn, e, files)
    e['files'] = files
    e['interviews'] = _interviews(conn, "i.employee_id = ? AND i.status = 'PLANLANDI'", (eid,)) if e['status'] in ('BASVURU', 'REDDEDILDI') else []
    e['evaluation'] = _evaluation(conn, eid) if e['interviews'] else None
    e['ai'] = _ai_score(conn, e)
    e['salary_ask'] = _salary_ask(conn, e)
    e['file_history'] = db.rows(conn.execute(
        '''SELECT f.id, f.kind, f.file_name, f.path, f.created_at, f.approved, f.note, u.full_name AS uploaded_by_name FROM employee_files f
           LEFT JOIN users u ON u.id = f.uploaded_by WHERE f.employee_id = ? ORDER BY f.id DESC''', (eid,)))
    e['required'] = required_kinds(e)
    e['events'] = db.rows(conn.execute(
        '''SELECT ev.*, u.full_name AS user_name FROM employee_events ev LEFT JOIN users u ON u.id = ev.user_id
           WHERE ev.employee_id = ? ORDER BY ev.id DESC''', (eid,)))
    e['leaves'] = _leaves(conn, 'l.employee_id = ?', (eid,))
    e['unsigned_leaves'] = sum(1 for l in e['leaves'] if l['status'] == 'ONAYLANDI' and not l['signed_file'])
    e['addresses'] = db.rows(conn.execute(
        'SELECT * FROM employee_addresses WHERE employee_id = ? ORDER BY is_primary DESC, id', (eid,)))
    e['family'] = db.rows(conn.execute(
        '''SELECT fm.*, (SELECT COUNT(*) FROM face_enroll WHERE family_id = fm.id) AS face_count
           FROM family_members fm WHERE fm.employee_id = ? ORDER BY fm.id''', (eid,)))
    e['duties'] = _duties(conn, eid)
    e['isg'] = _isg(conn, e)
    e['health_reports'] = _health(conn, eid)
    e['absence'] = auth.absence(conn, e['user_id']) if e.get('user_id') else None
    if e.get('user_id'):   # KVKK biyometrik/ses açık rıza durumu (kişi bazında işaretlenir)
        from .. import kvkk
        e['kvkk_consent'] = {'biometric': kvkk.has_consent(conn, 'biometric', 'user', e['user_id']),
                             'voice': kvkk.has_consent(conn, 'voice', 'user', e['user_id'])}
    else:
        e['kvkk_consent'] = None
    try:
        e['application_info'] = json.loads(e['application_info']) if e.get('application_info') else {}
    except (ValueError, TypeError):
        e['application_info'] = {}
    e['has_application_form'] = bool([1 for f in e['file_history'] if f['kind'] == 'BASVURU'])
    try:
        e['profile'] = json.loads(e.pop('cv_profile', None) or '{}')
    except ValueError:
        e['profile'] = {}
    e['app_files'] = _app_files(conn, eid)
    e['photo_app'] = next((f['path'] for f in reversed(e['app_files']) if f['kind'] == 'photo'), None)
    e['card_no'] = conn.execute('SELECT kart_id FROM pdks_links WHERE employee_id = ? LIMIT 1', (eid,)).fetchone()   # PDKS kart no (kart barkodu)
    e['card_no'] = e['card_no'][0] if e['card_no'] else None
    e['org_path'] = _org_path(conn, eid)
    return e


class KvkkConsentIn(BaseModel):
    kind: str          # biometric | voice
    granted: bool


@router.post('/employees/{eid}/kvkk')
def set_employee_kvkk(eid: int, body: KvkkConsentIn, user=Depends(hr_user), conn=db.DB):
    """Personel için biyometrik (yüz) / ses açık rızası — kişi bazında işaretlenir (KVKK özel nitelikli veri)."""
    e = _get(conn, eid)
    if not e.get('user_id'):
        raise HTTPException(400, 'Bu personelin kullanıcı hesabı yok; biyometrik özne tanımlı değil')
    if body.kind not in ('biometric', 'voice'):
        raise HTTPException(400, 'Geçersiz rıza türü')
    from .. import kvkk
    kvkk.set_consent(conn, body.kind, 'user', e['user_id'], body.granted, by_user=user['id'], note='İK kişi bazında açık rıza')
    db.audit(conn, user['id'], 'KVKK açık rıza (personel)', 'employee', eid, f'{body.kind}={int(body.granted)}')
    conn.commit()
    return {'ok': True}


LOGGED = {'title': 'Görev', 'department': 'Departman', 'salary': 'Maaş', 'start_date': 'İşe başlama tarihi'}


def _fmt(k, v):
    if v is None or v == '':
        return '—'
    if k == 'salary':
        return f'{v:,.2f} ₺'.replace(',', 'X').replace('.', ',').replace('X', '.')
    if k == 'start_date':
        return f'{v[8:10]}.{v[5:7]}.{v[:4]}'
    return str(v)


@router.put('/employees/{eid}')
def update_employee(eid: int, body: PersonIn, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    f = _person_fields(conn, body, eid, tc_optional=e['status'] in ('BASVURU', 'REDDEDILDI'))
    if e['status'] in ('AKTIF', 'AYRILDI'):
        f['title'] = (body.title or '').strip()[:120] or None
        f['department'] = (body.department or '').strip()[:120] or None
        f['salary'] = body.salary
        f['start_date'] = _date(body.start_date, 'İşe başlama tarihi', required=e['status'] == 'AKTIF')
        changes = [f'{LOGGED[k]}: {_fmt(k, e[k])} → {_fmt(k, f[k])}' for k in LOGGED if (e[k] or None) != (f[k] or None)]
        if changes:
            event(conn, eid, user['id'], 'Personel bilgisi değişti', ' · '.join(changes))
    if not e['tc_no'] and f['tc_no']:
        event(conn, eid, user['id'], 'TC Kimlik Numarası girildi')
    conn.execute(f'UPDATE employees SET {", ".join(f"{k} = ?" for k in f)} WHERE id = ?', (*f.values(), eid))
    _set_emails(conn, eid, body)
    db.audit(conn, user['id'], 'Personel bilgilerini düzenledi', 'employee', eid, f'{f["first_name"]} {f["last_name"]}')
    return {'ok': True}


@router.post('/employees/{eid}/reject')
def reject(eid: int, body: RejectIn, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    if e['status'] != 'BASVURU':
        raise HTTPException(400, 'Yalnızca bekleyen iş başvurusu reddedilir')
    reason = body.reason.strip()
    if not reason:
        raise HTTPException(400, 'Reddetme sebebini yazın')
    conn.execute("UPDATE employees SET status = 'REDDEDILDI', reject_reason = ?, decided_at = ?, decided_by = ? WHERE id = ?",
                 (reason[:1000], db.now(), user['id'], eid))
    conn.execute("UPDATE hr_interviews SET status = 'IPTAL' WHERE employee_id = ? AND status = 'PLANLANDI' AND start_at > ?", (eid, db.now()[:16].replace(' ', 'T')))
    event(conn, eid, user['id'], 'Başvuru reddedildi', reason[:1000])
    db.audit(conn, user['id'], 'İş başvurusunu reddetti', 'employee', eid, reason[:200])
    return {'ok': True}


# ---------- Mülakatlar (Görüşme Takvimi): aday mülakat aşamasına geçerken gün/saat ve katılımcılarla planlanır

INTERVIEW_STAGES = ('IK', 'TEKNIK', 'IDARI', 'YONETIM')   # IK: İnsan Kaynakları ön görüşmesi, Teknik'ten önce


class InterviewIn(BaseModel):
    start_at: str                      # 'YYYY-AA-GGTSS:DD' (yerel saat)
    duration_min: int = 60
    attendee_ids: List[int] = []       # katılacak personel (employees.id, AKTIF)
    location: Optional[str] = None
    note: Optional[str] = None
    stages: Optional[List[str]] = None   # mülakat tipleri: tek mülakat birden çok tipi (Teknik + İdari + Yönetim) kapsayabilir; en az 1


class StageIn(BaseModel):
    stage: str
    note: Optional[str] = None
    interview: Optional[InterviewIn] = None   # mülakat aşamasına ileri geçişte zorunlu


class FeedbackIn(BaseModel):
    score: int
    comment: str


def _iv_stages(stages, default=None):
    """Mülakat tipleri: geçerli, yinelemesiz, aşama sırasında; en az bir tip zorunlu."""
    picked = [s for s in INTERVIEW_STAGES if s in (stages or default or [])]
    if not picked or any(s not in INTERVIEW_STAGES for s in (stages or [])):
        raise HTTPException(400, 'En az bir mülakat tipi seçin (İK, Teknik, İdari, Yönetim)')
    return picked


def _iv_label(stages):
    names = [APP_STAGES[s].replace(' Mülakatı', '').replace(' Mülakat', '') for s in stages if s in APP_STAGES]
    return (' + '.join(names) + ' Mülakatı') if len(names) > 1 else APP_STAGES.get(stages[0], 'Mülakat') if stages else 'Mülakat'


def _iv_times(body):
    from datetime import datetime, timedelta
    try:
        start = datetime.strptime((body.start_at or '').strip()[:16], '%Y-%m-%dT%H:%M')
    except ValueError:
        raise HTTPException(400, 'Mülakat tarihi ve saati geçersiz')
    if not 10 <= body.duration_min <= 480:
        raise HTTPException(400, 'Mülakat süresi 10 dakika ile 8 saat arasında olmalı')
    end = start + timedelta(minutes=body.duration_min)
    if end.date() != start.date():
        raise HTTPException(400, 'Mülakat aynı gün içinde bitmeli')
    return start.strftime('%Y-%m-%dT%H:%M'), end.strftime('%Y-%m-%dT%H:%M')


def _iv_check(conn, eid, body, skip_id=None):
    """Zaman ve katılımcı doğrulaması + çakışma denetimi. (start, end, katılımcı id listesi) döner."""
    start, end = _iv_times(body)
    ids = list(dict.fromkeys(body.attendee_ids or []))
    if not ids:
        raise HTTPException(400, 'Mülakata katılacak en az bir personel seçin')
    if len(ids) > 20:
        raise HTTPException(400, 'En çok 20 katılımcı seçilebilir')
    marks = ','.join('?' * len(ids))
    found = {r['id']: r for r in db.rows(conn.execute(
        f"SELECT id, first_name, last_name FROM employees WHERE status = 'AKTIF' AND id IN ({marks})", ids))}
    if len(found) != len(ids):
        raise HTTPException(400, 'Katılımcılar aktif personel olmalı')
    # çakışma: aynı aday ya da aynı katılımcı, kesişen saat aralığı
    busy = db.rows(conn.execute(
        f'''SELECT i.id, i.start_at, i.end_at, i.employee_id, a.employee_id AS att
            FROM hr_interviews i LEFT JOIN hr_interview_attendees a ON a.interview_id = i.id
            WHERE i.status = 'PLANLANDI' AND i.id IS NOT ? AND i.start_at < ? AND i.end_at > ?
              AND (i.employee_id = ? OR a.employee_id IN ({marks}))''', (skip_id, end, start, eid, *ids)))
    if busy:
        b = busy[0]
        who = 'Adayın' if b['employee_id'] == eid else f'{found[b["att"]]["first_name"]} {found[b["att"]]["last_name"]} adlı katılımcının'
        raise HTTPException(409, f'{who} bu saatte başka mülakatı var ({b["start_at"][11:]}–{b["end_at"][11:]})')
    return start, end, ids


def _iv_now():
    from datetime import datetime
    return datetime.now().strftime('%Y-%m-%dT%H:%M')


def _iv_create(conn, eid, stages, body, user):
    start, end, ids = _iv_check(conn, eid, body)
    # adayın aynı tipi kapsayan, henüz yapılmamış (ileri tarihli) önceki planının yerini yenisi alır; yapılmış mülakatlar kalır
    for old in db.rows(conn.execute("SELECT id, stage, stages FROM hr_interviews WHERE employee_id = ? AND status = 'PLANLANDI' AND start_at > ?", (eid, _iv_now()))):
        if set((old['stages'] or old['stage']).split(',')) & set(stages):
            conn.execute("UPDATE hr_interviews SET status = 'IPTAL' WHERE id = ?", (old['id'],))
    iid = conn.execute('''INSERT INTO hr_interviews (employee_id, stage, stages, start_at, end_at, location, note, status, created_by, created_at)
                          VALUES (?,?,?,?,?,?,?,'PLANLANDI',?,?)''',
                       (eid, stages[-1], ','.join(stages), start, end, (body.location or '').strip()[:200] or None, (body.note or '').strip()[:1000] or None,
                        user['id'], db.now())).lastrowid
    conn.executemany('INSERT INTO hr_interview_attendees (interview_id, employee_id) VALUES (?,?)', [(iid, x) for x in ids])
    event(conn, eid, user['id'], f'{_iv_label(stages)} planlandı', f'{_fmt("start_date", start[:10])} {start[11:]}–{end[11:]}')
    return iid


def _iv_advance(conn, e, stages, user, note=None):
    """Planlanan mülakatın kapsadığı en ileri tip adayın aşaması olur (aday zaten daha ilerideyse aşama değişmez)."""
    cur = e.get('app_stage') if e.get('app_stage') in APP_STAGES else 'BASVURU'
    if STAGE_ORDER.index(stages[-1]) > STAGE_ORDER.index(cur):
        conn.execute('UPDATE employees SET app_stage = ? WHERE id = ?', (stages[-1], e['id']))
        event(conn, e['id'], user['id'], f'Aday aşaması: {APP_STAGES[cur]} → {APP_STAGES[stages[-1]]}', note or None)
        db.audit(conn, user['id'], 'Aday aşamasını değiştirdi', 'employee', e['id'], f'{APP_STAGES[cur]} → {APP_STAGES[stages[-1]]}')
        return stages[-1]
    return cur


def _score(values):
    """1–5 arası sistem puanı: önce her değerlendiricinin kendi puanlarının ortalaması, sonra değerlendiricilerin ortalaması
    (çok yorum yazan tek kişi sonucu tek başına belirlemesin). values: [(değerlendirici id, puan)]."""
    per = {}
    for who, s in values:
        per.setdefault(who, []).append(s)
    if not per:
        return None
    return round(sum(sum(v) / len(v) for v in per.values()) / len(per), 1)


def _feedback(conn, iids):
    """Mülakat id → o mülakata yazılmış değerlendirmeler (kim, puan, yorum)."""
    out = {}
    if iids:
        for f in db.rows(conn.execute(
                f'''SELECT f.id, f.interview_id, f.employee_id, f.score, f.comment, f.created_at, e.first_name || ' ' || e.last_name AS name
                    FROM hr_interview_feedback f JOIN employees e ON e.id = f.employee_id
                    WHERE f.interview_id IN ({",".join("?" * len(iids))}) ORDER BY f.id''', list(iids))):
            out.setdefault(f['interview_id'], []).append(f)
    return out


def _interviews(conn, where='1=1', args=()):
    rows = db.rows(conn.execute(
        f'''SELECT i.id, i.employee_id, i.stage, i.stages, i.start_at, i.end_at, i.location, i.note, i.status,
                   e.first_name || ' ' || e.last_name AS candidate, e.position, e.status AS candidate_status
            FROM hr_interviews i JOIN employees e ON e.id = i.employee_id WHERE {where} ORDER BY i.start_at, i.id''', args))
    if rows:
        marks = ','.join('?' * len(rows))
        att = {}
        for a in db.rows(conn.execute(
                f'''SELECT a.interview_id, e.id, e.first_name || ' ' || e.last_name AS name FROM hr_interview_attendees a
                    JOIN employees e ON e.id = a.employee_id WHERE a.interview_id IN ({marks}) ORDER BY e.first_name, e.last_name''',
                [r['id'] for r in rows])):
            att.setdefault(a['interview_id'], []).append({'id': a['id'], 'name': a['name']})
        fb = _feedback(conn, [r['id'] for r in rows])
        for r in rows:
            r['attendees'] = att.get(r['id'], [])
            r['stages'] = [s for s in (r['stages'] or r['stage']).split(',') if s]
            r['stage_label'] = _iv_label(r['stages'])
            mine = fb.get(r['id'], [])
            r['feedback_count'] = len(mine)
            r['score'] = _score([(f['employee_id'], f['score']) for f in mine])
            r['waiting'] = [a['name'] for a in r['attendees'] if not any(f['employee_id'] == a['id'] for f in mine)]   # henüz değerlendirme yazmayanlar
    return rows


def _evaluation(conn, eid):
    """Adayın mülakat değerlendirmesi: sistem puanı (1–5) ve kim hangi yorumda kaç puan verdi ayrıntısı."""
    ivs = _interviews(conn, "i.employee_id = ? AND i.status = 'PLANLANDI'", (eid,))
    fb = _feedback(conn, [i['id'] for i in ivs])
    allv, items = [], []
    for iv in ivs:
        people = []
        for a in iv['attendees']:
            cs = [{'id': f['id'], 'score': f['score'], 'comment': f['comment'], 'created_at': f['created_at']} for f in fb.get(iv['id'], []) if f['employee_id'] == a['id']]
            allv += [(a['id'], c['score']) for c in cs]
            people.append({'id': a['id'], 'name': a['name'], 'avg': round(sum(c['score'] for c in cs) / len(cs), 1) if cs else None, 'comments': cs})
        # katılımcı listesinden sonradan çıkarılmış kişinin yazdığı değerlendirme de görünür
        for f in fb.get(iv['id'], []):
            if not any(p['id'] == f['employee_id'] for p in people):
                people.append({'id': f['employee_id'], 'name': f['name'], 'avg': None, 'comments': []})
            p = next(p for p in people if p['id'] == f['employee_id'])
            if not any(c['id'] == f['id'] for c in p['comments']):
                p['comments'].append({'id': f['id'], 'score': f['score'], 'comment': f['comment'], 'created_at': f['created_at']})
                p['avg'] = round(sum(c['score'] for c in p['comments']) / len(p['comments']), 1)
                allv.append((f['employee_id'], f['score']))
        items.append({'id': iv['id'], 'stages': iv['stages'], 'stage': iv['stage'], 'stage_label': iv['stage_label'], 'start_at': iv['start_at'], 'end_at': iv['end_at'],
                      'score': iv['score'], 'people': people})
    return {'score': _score(allv), 'count': len(allv), 'evaluators': len({w for w, _ in allv}), 'interviews': items}


@router.get('/interviews')
def list_interviews(start: str, end: str, user=Depends(hr_user), conn=db.DB):
    """Görüşme Takvimi: [start, end) gün aralığındaki planlı mülakatlar (tarihler YYYY-AA-GG)."""
    a, b = _date(start, 'Başlangıç', required=True), _date(end, 'Bitiş', required=True)
    return _interviews(conn, "i.status = 'PLANLANDI' AND i.start_at >= ? AND i.start_at < ?", (a, b))


@router.post('/employees/{eid}/interviews')
def plan_interview(eid: int, body: InterviewIn, user=Depends(hr_user), conn=db.DB):
    """Mülakat Planla: seçilen bir ya da birden çok mülakat tipi için tek mülakat planlar. Aday, kapsanan en ileri tipin
    aşamasına geçer. Tip verilmezse adayın bulunduğu mülakat aşaması kullanılır."""
    e = _get(conn, eid)
    if e['status'] != 'BASVURU':
        raise HTTPException(400, 'Mülakat yalnızca bekleyen iş başvurusu için planlanır')
    stages = _iv_stages(body.stages, [e.get('app_stage')])
    iid = _iv_create(conn, eid, stages, body, user)
    return {'id': iid, 'stage': _iv_advance(conn, e, stages, user)}


@router.put('/interviews/{iid}')
def update_interview(iid: int, body: InterviewIn, user=Depends(hr_user), conn=db.DB):
    r = db.row(conn.execute("SELECT * FROM hr_interviews WHERE id = ? AND status = 'PLANLANDI'", (iid,)))
    if not r:
        raise HTTPException(404, 'Mülakat bulunamadı')
    start, end, ids = _iv_check(conn, r['employee_id'], body, skip_id=iid)
    stages = _iv_stages(body.stages, (r['stages'] or r['stage']).split(','))
    conn.execute('UPDATE hr_interviews SET start_at = ?, end_at = ?, location = ?, note = ?, stage = ?, stages = ? WHERE id = ?',
                 (start, end, (body.location or '').strip()[:200] or None, (body.note or '').strip()[:1000] or None, stages[-1], ','.join(stages), iid))
    conn.execute('DELETE FROM hr_interview_attendees WHERE interview_id = ?', (iid,))
    conn.executemany('INSERT INTO hr_interview_attendees (interview_id, employee_id) VALUES (?,?)', [(iid, x) for x in ids])
    event(conn, r['employee_id'], user['id'], f'{_iv_label(stages)} yeniden planlandı',
          f'{_fmt("start_date", start[:10])} {start[11:]}–{end[11:]}')
    e = _get(conn, r['employee_id'])
    if e['status'] == 'BASVURU':
        _iv_advance(conn, e, stages, user)
    return {'ok': True}


@router.delete('/interviews/{iid}')
def cancel_interview(iid: int, user=Depends(hr_user), conn=db.DB):
    r = db.row(conn.execute("SELECT * FROM hr_interviews WHERE id = ? AND status = 'PLANLANDI'", (iid,)))
    if not r:
        raise HTTPException(404, 'Mülakat bulunamadı')
    conn.execute("UPDATE hr_interviews SET status = 'IPTAL' WHERE id = ?", (iid,))
    event(conn, r['employee_id'], user['id'], f'{_iv_label((r["stages"] or r["stage"]).split(","))} iptal edildi', f'{r["start_at"][:10]} {r["start_at"][11:]}')
    # Aday bu mülakatla geldiği aşamadaysa aşama geri alınır: kalan planlı mülakatların en ileri tipine, hiç kalmadıysa Başvuru'ya
    # (yanlışlıkla açılan mülakat iptal edilince aday mülakat aşamasında asılı kalmasın).
    e = db.row(conn.execute('SELECT id, status, app_stage FROM employees WHERE id = ?', (r['employee_id'],)))
    cur = e['app_stage'] if e['app_stage'] in APP_STAGES else 'BASVURU'
    stage = cur
    if e['status'] == 'BASVURU' and cur in (r['stages'] or r['stage']).split(','):
        left = [s for x in conn.execute("SELECT COALESCE(stages, stage) FROM hr_interviews WHERE employee_id = ? AND status = 'PLANLANDI'", (e['id'],)) for s in x[0].split(',') if s in APP_STAGES]
        stage = max(left, key=STAGE_ORDER.index) if left else 'BASVURU'
        if STAGE_ORDER.index(stage) < STAGE_ORDER.index(cur):
            conn.execute('UPDATE employees SET app_stage = ? WHERE id = ?', (stage, e['id']))
            event(conn, e['id'], user['id'], f'Aday aşaması: {APP_STAGES[cur]} → {APP_STAGES[stage]}', 'Mülakat iptal edildi')
            db.audit(conn, user['id'], 'Aday aşamasını değiştirdi', 'employee', e['id'], f'{APP_STAGES[cur]} → {APP_STAGES[stage]} (mülakat iptali)')
        else:
            stage = cur
    return {'ok': True, 'app_stage': stage}


# ---------- Talep edilen maaş aralığı: herhangi bir görüşmede bir kez girilir; İK ve adayın tüm mülakatlarının katılımcıları görür
class SalaryAskIn(BaseModel):
    min: Optional[int] = None
    max: Optional[int] = None
    note: Optional[str] = None


def _salary_ask(conn, e):
    """Adayın talep ettiği maaş aralığı (girilmemişse None)."""
    if e.get('salary_ask_min') is None and e.get('salary_ask_max') is None and not e.get('salary_ask_note'):
        return None
    by = conn.execute('SELECT full_name FROM users WHERE id = ?', (e.get('salary_ask_by'),)).fetchone()
    return {'min': e.get('salary_ask_min'), 'max': e.get('salary_ask_max'), 'note': e.get('salary_ask_note'), 'at': e.get('salary_ask_at'), 'by_name': by[0] if by else None}


def _set_salary_ask(conn, eid, body, user):
    lo, hi = body.min, body.max
    for v in (lo, hi):
        if v is not None and not 0 < v <= 100_000_000:
            raise HTTPException(400, 'Maaş tutarı geçersiz')
    if lo is not None and hi is not None and lo > hi:
        raise HTTPException(400, 'Alt sınır üst sınırdan büyük olamaz')
    note = (body.note or '').strip()[:200] or None
    empty = lo is None and hi is None and not note
    conn.execute('UPDATE employees SET salary_ask_min = ?, salary_ask_max = ?, salary_ask_note = ?, salary_ask_by = ?, salary_ask_at = ? WHERE id = ?',
                 (lo, hi, note, None if empty else user['id'], None if empty else db.now(), eid))
    money = lambda v: f'₺{v:,}'.replace(',', '.')   # noqa: E731
    text = ' – '.join(money(v) for v in (lo, hi) if v is not None) + (f' ({note})' if note and (lo or hi) else note or '')
    event(conn, eid, user['id'], 'Talep edilen maaş silindi' if empty else 'Talep edilen maaş girildi', None if empty else text)
    return _salary_ask(conn, db.row(conn.execute('SELECT * FROM employees WHERE id = ?', (eid,))))


@router.put('/employees/{eid}/salary-ask')
def set_salary_ask(eid: int, body: SalaryAskIn, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    if e['status'] not in ('BASVURU', 'REDDEDILDI'):
        raise HTTPException(400, 'Talep edilen maaş yalnız iş başvurularına girilir')
    return {'salary_ask': _set_salary_ask(conn, eid, body, user)}


@router.get('/employees/{eid}/evaluation')
def get_evaluation(eid: int, user=Depends(hr_user), conn=db.DB):
    _get(conn, eid)
    return _evaluation(conn, eid)


# ---------- Mülakatlarım (Kişisel): mülakata katılımcı seçilen personel mülakatı görür, yorum ve 1–5 puan yazar

def _my_emp(conn, user):
    r = conn.execute("SELECT id FROM employees WHERE user_id = ? AND status = 'AKTIF'", (user['id'],)).fetchone()
    return r[0] if r else None


def my_interviews(conn, user):
    """Katılımcısı olduğum, adayı hâlâ değerlendirmede olan mülakatlar; her birinde yalnız kendi yorumlarım."""
    me = _my_emp(conn, user)
    if not me:
        return []
    rows = _interviews(conn, "i.status = 'PLANLANDI' AND e.status = 'BASVURU' AND i.id IN (SELECT interview_id FROM hr_interview_attendees WHERE employee_id = ?)", (me,))
    fb = _feedback(conn, [r['id'] for r in rows])
    now = _iv_now()
    heads = {}
    if rows:
        for c in db.rows(conn.execute(f'SELECT * FROM employees WHERE id IN ({",".join("?" * len(rows))})', [r['employee_id'] for r in rows])):
            try:
                p = json.loads(c['cv_profile']) if c['cv_profile'] else {}
            except ValueError:
                p = {}
            heads[c['id']] = {'headline': p.get('headline') or '', 'summary': p.get('summary') or '', 'salary_ask': _salary_ask(conn, c)}
    out = []
    for r in rows:
        mine = [{'id': f['id'], 'score': f['score'], 'comment': f['comment'], 'created_at': f['created_at']} for f in fb.get(r['id'], []) if f['employee_id'] == me]
        out.append({'id': r['id'], 'candidate': r['candidate'], 'position': r['position'], **heads.get(r['employee_id'], {}),
                    'stages': r['stages'], 'stage': r['stage'], 'stage_label': r['stage_label'], 'start_at': r['start_at'], 'end_at': r['end_at'],
                    'location': r['location'], 'note': r['note'], 'attendees': r['attendees'], 'my_feedback': mine,
                    'started': r['start_at'] <= now, 'pending': not mine})   # pending: henüz değerlendirme yazmadım
    return out


@iv_me_router.get('')
def my_interviews_list(user=Depends(auth.current_user), conn=db.DB):
    return my_interviews(conn, user)


def _my_interview(conn, user, iid):
    me = _my_emp(conn, user)
    r = me and db.row(conn.execute(
        '''SELECT i.* FROM hr_interviews i JOIN hr_interview_attendees a ON a.interview_id = i.id AND a.employee_id = ?
           WHERE i.id = ? AND i.status = 'PLANLANDI' ''', (me, iid)))
    if not r:
        raise HTTPException(404, 'Mülakat bulunamadı')
    return me, r


@iv_me_router.put('/{iid}/salary-ask')
def my_salary_ask(iid: int, body: SalaryAskIn, user=Depends(auth.current_user), conn=db.DB):
    """Mülakat katılımcısı adayın talep ettiği maaş aralığını girer / düzeltir; adayın diğer mülakatlarının katılımcıları da görür."""
    _me, r = _my_interview(conn, user, iid)
    return {'salary_ask': _set_salary_ask(conn, r['employee_id'], body, user)}


@iv_me_router.post('/{iid}/feedback')
def add_feedback(iid: int, body: FeedbackIn, user=Depends(auth.current_user), conn=db.DB):
    """Katılımcı yorumu: birkaç satır yorum + 1–5 puan. Aynı katılımcı birden çok yorum yazabilir."""
    me, r = _my_interview(conn, user, iid)
    if not 1 <= body.score <= 5:
        raise HTTPException(400, 'Puan 1 ile 5 arasında olmalı')
    comment = (body.comment or '').strip()
    if len(comment) < 3:
        raise HTTPException(400, 'Yorumunuzu yazın')
    if len(comment) > 2000:
        raise HTTPException(400, 'Yorum en çok 2000 karakter olabilir')
    if r['start_at'] > _iv_now():
        raise HTTPException(400, 'Mülakat saati gelmeden değerlendirme yazılamaz')
    fid = conn.execute('INSERT INTO hr_interview_feedback (interview_id, employee_id, user_id, score, comment, created_at) VALUES (?,?,?,?,?,?)',
                       (iid, me, user['id'], body.score, comment, db.now())).lastrowid
    event(conn, r['employee_id'], user['id'], 'Mülakat değerlendirmesi yazıldı', f'{_iv_label((r["stages"] or r["stage"]).split(","))} · {body.score}/5')
    return {'id': fid}


@iv_me_router.delete('/{iid}/feedback/{fid}')
def delete_feedback(iid: int, fid: int, user=Depends(auth.current_user), conn=db.DB):
    me, r = _my_interview(conn, user, iid)
    if not conn.execute('DELETE FROM hr_interview_feedback WHERE id = ? AND interview_id = ? AND employee_id = ?', (fid, iid, me)).rowcount:
        raise HTTPException(404, 'Değerlendirme bulunamadı')
    event(conn, r['employee_id'], user['id'], 'Mülakat değerlendirmesi silindi', _iv_label((r['stages'] or r['stage']).split(',')))
    return {'ok': True}


# ---------- İlan Yönetimi
# Kariyer.net, Eleman Online ve LinkedIn'de açılan ilanlar burada kayıt altına alınır. Bu platformların işverenlere açık bir
# API'si olmadığından ilan açma/kapama ve başvuru çekme platform üzerinden kendiliğinden yapılamaz; "İçeri Al" platformdan
# indirilen CV'leri toplu alır, CV Yükle hattıyla okuyup adayları ilana bağlı olarak Aday Havuzu'na ekler.

JOB_PLATFORMS = ['Kariyer.net', 'Eleman Online', 'LinkedIn', 'İŞKUR', 'Şirket web sitesi', 'Diğer']
JOB_STATUSES = {'TASLAK': 'Taslak', 'YAYINDA': 'Yayında', 'KAPALI': 'Kapalı'}


# ---------- Etiket bilgisi: Aday Özeti'ndeki yetkinlik / belge etiketine tıklanınca açılan panelin içeriği
class TermInfoIn(BaseModel):
    term: str
    group: Optional[str] = None
    refresh: bool = False


@router.post('/term-info')
async def term_info_get(body: TermInfoIn, user=Depends(hr_user), conn=db.DB):
    from fastapi.concurrency import run_in_threadpool
    from .. import term_info
    key, term, group = term_info.norm(body.term, body.group)
    if len(term) < 2:
        raise HTTPException(400, 'Etiket çok kısa')
    row = db.row(conn.execute('SELECT * FROM hr_term_info WHERE key = ?', (key,)))
    if row and not body.refresh:
        return {'term': row['term'], 'group': row['grp'], 'data': json.loads(row['data']), 'created_at': row['created_at'], 'cached': True}
    if not term_info.available():
        raise HTTPException(503, 'Etiket açıklaması için Claude API anahtarı tanımlı değil (Program Ayarları › Entegrasyonlar).')
    try:
        r = await run_in_threadpool(term_info.explain, term, group)
    except RuntimeError as e:
        raise HTTPException(502, str(e)) from None
    now = db.now()
    conn.execute('INSERT INTO hr_term_info (key, term, grp, data, model, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?) '
                 'ON CONFLICT(key) DO UPDATE SET term = excluded.term, grp = excluded.grp, data = excluded.data, model = excluded.model, '
                 'created_by = excluded.created_by, created_at = excluded.created_at',
                 (key, term, group or None, json.dumps(r['data'], ensure_ascii=False), r['model'], user['id'], now))
    return {'term': term, 'group': group or None, 'data': r['data'], 'created_at': now, 'cached': False}


# ---------- Aday puanı: adayın özeti, bağlı olduğu ilanın metnine göre yapay zekâ ile 0–100 puanlanır (ön eleme yardımcısı)
class AiScoreIn(BaseModel):
    refresh: bool = False


def _ai_inputs(conn, e):
    """(ilan, modele gidecek aday bilgisi, imza) — aday ilana bağlı değilse ilan None."""
    from .. import cand_score
    post = db.row(conn.execute('SELECT * FROM hr_job_posts WHERE id = ?', (e['job_post_id'],))) if e.get('job_post_id') else None
    prof = e.get('profile')
    if prof is None:
        try:
            prof = json.loads(e.get('cv_profile') or '{}')
        except ValueError:
            prof = {}
    cand = cand_score.candidate_payload(prof, e.get('position'))
    return post, cand, (cand_score.signature(post, cand) if post else None)


def _ai_score(conn, e):
    """Adayın bağlı olduğu ilana göre kayıtlı AI puanı (yoksa None). stale: ilan metni ya da özet puandan sonra değişmiş."""
    if not e.get('job_post_id'):
        return None
    r = db.row(conn.execute('SELECT s.*, u.full_name AS by_name FROM hr_ai_scores s LEFT JOIN users u ON u.id = s.created_by '
                            'WHERE s.employee_id = ? AND s.job_post_id = ?', (e['id'], e['job_post_id'])))
    if not r:
        return None
    post, _cand, sig = _ai_inputs(conn, e)
    return {'score': r['score'], 'data': json.loads(r['data']), 'created_at': r['created_at'], 'by_name': r['by_name'],
            'post_title': post['title'] if post else None, 'stale': bool(post and r['sig'] and r['sig'] != sig)}


@router.post('/employees/{eid}/ai-score')
async def ai_score(eid: int, body: AiScoreIn, user=Depends(hr_user), conn=db.DB):
    """Adayı bağlı olduğu ilana göre puanlar. Kayıtlı puan güncelse (ilan ve özet değişmemişse) yeniden üretilmez; refresh zorlar."""
    from fastapi.concurrency import run_in_threadpool
    from .. import cand_score
    e = _get(conn, eid)
    if e['status'] not in ('BASVURU', 'REDDEDILDI'):
        raise HTTPException(400, 'Yalnız iş başvuruları puanlanır')
    post, cand, sig = _ai_inputs(conn, e)
    if not post:
        raise HTTPException(400, 'Aday bir ilana bağlı değil; önce “İlana Bağla” ile ilanını seçin')
    if not (post['description'] or '').strip():
        raise HTTPException(400, 'İlanın metni boş; puanlama için ilan metnini girin')
    if not cand_score.enough(cand):
        raise HTTPException(400, 'Aday Özeti boş; puanlanacak eğitim / deneyim / yetkinlik bilgisi yok')
    old = db.row(conn.execute('SELECT * FROM hr_ai_scores WHERE employee_id = ? AND job_post_id = ?', (eid, post['id'])))
    if old and old['sig'] == sig and not body.refresh:
        return {'score': old['score'], 'data': json.loads(old['data']), 'created_at': old['created_at'], 'cached': True}
    if not cand_score.available():
        raise HTTPException(503, 'Aday puanlaması için Claude API anahtarı tanımlı değil (Program Ayarları › Entegrasyonlar).')
    try:
        r = await run_in_threadpool(cand_score.evaluate, post, cand)
    except RuntimeError as err:
        raise HTTPException(502, str(err)) from None
    now, d = db.now(), r['data']
    conn.execute('INSERT INTO hr_ai_scores (employee_id, job_post_id, score, data, sig, model, created_by, created_at) VALUES (?,?,?,?,?,?,?,?) '
                 'ON CONFLICT(employee_id, job_post_id) DO UPDATE SET score = excluded.score, data = excluded.data, sig = excluded.sig, '
                 'model = excluded.model, created_by = excluded.created_by, created_at = excluded.created_at',
                 (eid, post['id'], d['score'], json.dumps(d, ensure_ascii=False), sig, r['model'], user['id'], now))
    event(conn, eid, user['id'], 'AI puanı verildi', f'{post["title"]} · {d["score"]}/100')
    return {'score': d['score'], 'data': d, 'created_at': now, 'cached': False}


class JobChannelIn(BaseModel):
    id: Optional[int] = None
    platform: str
    url: Optional[str] = None
    ref_no: Optional[str] = None
    published_at: Optional[str] = None
    expires_at: Optional[str] = None
    applicants: Optional[int] = None


class JobPostIn(BaseModel):
    title: str
    position: Optional[str] = None
    department: Optional[str] = None
    location: Optional[str] = None
    salary: Optional[str] = None
    description: Optional[str] = None
    status: str = 'YAYINDA'
    channels: list[JobChannelIn] = []


def _job_fields(body: JobPostIn):
    c = lambda v, n=200: (v or '').strip()[:n] or None   # noqa: E731
    if not (body.title or '').strip():
        raise HTTPException(400, 'İlan başlığı zorunlu')
    if body.status not in JOB_STATUSES:
        raise HTTPException(400, 'İlan durumu geçersiz')
    if len(body.channels) > 12:
        raise HTTPException(400, 'Bir ilana en çok 12 platform eklenebilir')
    chans = []
    for ch in body.channels:
        if ch.platform not in JOB_PLATFORMS:
            raise HTTPException(400, 'Platform geçersiz')
        url = c(ch.url, 500)
        if url and not re.match(r'^https?://', url, re.I):
            raise HTTPException(400, f'{ch.platform}: ilan bağlantısı http:// ya da https:// ile başlamalı')
        if ch.applicants is not None and not 0 <= ch.applicants <= 1_000_000:
            raise HTTPException(400, 'Başvuru sayısı geçersiz')
        pub, exp = _date(ch.published_at, 'Yayın tarihi'), _date(ch.expires_at, 'Bitiş tarihi')
        if pub and exp and exp < pub:
            raise HTTPException(400, f'{ch.platform}: bitiş tarihi yayın tarihinden önce olamaz')
        chans.append({'id': ch.id, 'platform': ch.platform, 'url': url, 'ref_no': c(ch.ref_no, 80), 'published_at': pub, 'expires_at': exp,
                      'applicants': ch.applicants})
    return ({'title': body.title.strip()[:200], 'position': c(body.position), 'department': c(body.department), 'location': c(body.location), 'salary': c(body.salary, 120),
             'description': c(body.description, 8000), 'status': body.status}, chans)


def _job_post(conn, pid):
    p = db.row(conn.execute('SELECT * FROM hr_job_posts WHERE id = ?', (pid,)))
    if not p:
        raise HTTPException(404, 'İlan bulunamadı')
    return p


def _save_channels(conn, pid, chans):
    old = {r[0] for r in conn.execute('SELECT id FROM hr_job_post_channels WHERE post_id = ?', (pid,))}
    keep = set()
    for ch in chans:
        vals = (ch['platform'], ch['url'], ch['ref_no'], ch['published_at'], ch['expires_at'], ch['applicants'])
        if ch['id'] in old:
            conn.execute('UPDATE hr_job_post_channels SET platform = ?, url = ?, ref_no = ?, published_at = ?, expires_at = ?, applicants = ? WHERE id = ?',
                         (*vals, ch['id']))
            keep.add(ch['id'])
        else:
            conn.execute('INSERT INTO hr_job_post_channels (post_id, platform, url, ref_no, published_at, expires_at, applicants) VALUES (?, ?, ?, ?, ?, ?, ?)',
                         (pid, *vals))
    for cid in old - keep:
        conn.execute('DELETE FROM hr_job_post_channels WHERE id = ?', (cid,))


@router.get('/job-posts')
def list_job_posts(user=Depends(hr_user), conn=db.DB):
    posts = db.rows(conn.execute("SELECT p.*, u.full_name AS created_by_name FROM hr_job_posts p LEFT JOIN users u ON u.id = p.created_by "
                                 "ORDER BY CASE p.status WHEN 'YAYINDA' THEN 0 WHEN 'TASLAK' THEN 1 ELSE 2 END, p.id DESC"))
    chans = {}
    for ch in db.rows(conn.execute('SELECT * FROM hr_job_post_channels ORDER BY id')):
        chans.setdefault(ch['post_id'], []).append(ch)
    empty = lambda: {'total': 0, 'waiting': 0, 'rejected': 0, 'hired': 0, 'stages': {}, 'sources': {}}   # noqa: E731
    counts = {}
    for pid, status, stage, source, n in conn.execute(
            "SELECT job_post_id, status, COALESCE(app_stage, 'BASVURU'), source, COUNT(*) FROM employees WHERE job_post_id IS NOT NULL "
            "GROUP BY job_post_id, status, COALESCE(app_stage, 'BASVURU'), source"):
        c = counts.setdefault(pid, empty())
        c['total'] += n
        c['sources'][source or 'Diğer'] = c['sources'].get(source or 'Diğer', 0) + n
        if status == 'BASVURU':
            c['waiting'] += n
            c['stages'][stage] = c['stages'].get(stage, 0) + n
        elif status == 'REDDEDILDI':
            c['rejected'] += n
        else:
            c['hired'] += n
    for p in posts:
        p['channels'] = chans.get(p['id'], [])
        p['status_label'] = JOB_STATUSES.get(p['status'], p['status'])
        p['counts'] = counts.get(p['id']) or empty()
    return posts


@router.post('/job-posts')
def create_job_post(body: JobPostIn, user=Depends(hr_user), conn=db.DB):
    f, chans = _job_fields(body)
    pid = conn.execute(f'INSERT INTO hr_job_posts ({", ".join(f)}, created_by, created_at, closed_at) VALUES ({",".join("?" * len(f))}, ?, ?, ?)',
                       (*f.values(), user['id'], db.now(), db.now() if f['status'] == 'KAPALI' else None)).lastrowid
    _save_channels(conn, pid, chans)
    db.audit(conn, user['id'], 'İş ilanı kaydetti', 'job_post', pid, f['title'])
    return {'id': pid}


@router.put('/job-posts/{pid}')
def update_job_post(pid: int, body: JobPostIn, user=Depends(hr_user), conn=db.DB):
    old = _job_post(conn, pid)
    f, chans = _job_fields(body)
    closed = None if f['status'] != 'KAPALI' else old['closed_at'] if old['status'] == 'KAPALI' else db.now()
    conn.execute(f'UPDATE hr_job_posts SET {", ".join(k + " = ?" for k in f)}, closed_at = ? WHERE id = ?', (*f.values(), closed, pid))
    _save_channels(conn, pid, chans)
    db.audit(conn, user['id'], 'İş ilanını güncelledi', 'job_post', pid, f['title'] + (f' · {JOB_STATUSES[f["status"]]}' if f['status'] != old['status'] else ''))
    return {'ok': True}


@router.delete('/job-posts/{pid}')
def delete_job_post(pid: int, user=Depends(hr_user), conn=db.DB):
    p = _job_post(conn, pid)
    n = conn.execute('SELECT COUNT(*) FROM employees WHERE job_post_id = ?', (pid,)).fetchone()[0]
    if n:
        raise HTTPException(400, f'Bu ilana bağlı {n} aday var; ilan silinemez. Yayından kaldırmak için durumunu "Kapalı" yapın.')
    conn.execute('DELETE FROM hr_job_post_channels WHERE post_id = ?', (pid,))
    conn.execute('DELETE FROM hr_job_posts WHERE id = ?', (pid,))
    db.audit(conn, user['id'], 'İş ilanını sildi', 'job_post', pid, p['title'])
    return {'ok': True}


class JobLinkIn(BaseModel):
    job_post_id: Optional[int] = None


@router.post('/employees/{eid}/job-post')
def set_job_post(eid: int, body: JobLinkIn, user=Depends(hr_user), conn=db.DB):
    """Adayı bir ilana bağlar (ya da bağı kaldırır)."""
    e = _get(conn, eid)
    if e['status'] not in ('BASVURU', 'REDDEDILDI'):
        raise HTTPException(400, 'Yalnız iş başvuruları ilana bağlanır')
    p = _job_post(conn, body.job_post_id) if body.job_post_id else None
    conn.execute('UPDATE employees SET job_post_id = ? WHERE id = ?', (p['id'] if p else None, eid))
    event(conn, eid, user['id'], 'İlana bağlandı' if p else 'İlan bağı kaldırıldı', p['title'] if p else None)
    return {'ok': True}


def _job_imported(conn, pid, platform):
    """İçeri alınan her aday için ilanın o platform satırındaki sayaç ve son alım zamanı güncellenir."""
    conn.execute('UPDATE hr_job_post_channels SET imported = imported + 1, last_import_at = ? '
                 'WHERE id = (SELECT id FROM hr_job_post_channels WHERE post_id = ? AND platform = ? ORDER BY id LIMIT 1)', (db.now(), pid, platform))


@router.post('/employees/{eid}/stage')
def set_stage(eid: int, body: StageIn, user=Depends(hr_user), conn=db.DB):
    """Aday aşamasını değiştirir. Mülakat aşamasına ileri geçiş mülakat planıyla olur (tek mülakat birden çok tipi kapsayabilir);
    Onay'a her aşamadan doğrudan geçilebilir (mülakatsız işe alım); geriye istenen aşamaya dönülebilir."""
    e = _get(conn, eid)
    if e['status'] != 'BASVURU':
        raise HTTPException(400, 'Yalnızca bekleyen iş başvurusunun aşaması değişir')
    if body.stage not in APP_STAGES:
        raise HTTPException(400, 'Aşama geçersiz')
    cur = e.get('app_stage') if e.get('app_stage') in APP_STAGES else 'BASVURU'
    a, b = STAGE_ORDER.index(cur), STAGE_ORDER.index(body.stage)
    if a == b:
        return {'ok': True, 'stage': cur}
    note = (body.note or '').strip()[:1000]
    if b > a and body.stage in INTERVIEW_STAGES:   # mülakat aşamasına ileri geçiş: gün/saat ve katılımcılarla planlanır
        if not body.interview:
            raise HTTPException(400, f'{APP_STAGES[body.stage]} için tarih, saat ve katılımcıları seçin')
        stages = _iv_stages(body.interview.stages, [body.stage])
        if stages[-1] != body.stage:
            raise HTTPException(400, f'Seçilen mülakat tipleri {APP_STAGES[body.stage]} aşamasıyla bitmeli')
        _iv_create(conn, eid, stages, body.interview, user)
    if b < a:   # geri alınan aşamaların ileri tarihli planları düşer
        later = STAGE_ORDER[b + 1:]
        conn.execute(f"UPDATE hr_interviews SET status = 'IPTAL' WHERE employee_id = ? AND status = 'PLANLANDI' AND start_at > ? AND stage IN ({','.join('?' * len(later))})",
                     (eid, _iv_now(), *later))
    direct = body.stage == 'ONAY' and not conn.execute("SELECT 1 FROM hr_interviews WHERE employee_id = ? AND status = 'PLANLANDI'", (eid,)).fetchone()
    conn.execute('UPDATE employees SET app_stage = ? WHERE id = ?', (body.stage, eid))
    event(conn, eid, user['id'], f'Aday aşaması: {APP_STAGES[cur]} → {APP_STAGES[body.stage]}',
          ' · '.join(filter(None, ['Mülakatsız doğrudan onay' if direct else None, note])) or None)
    db.audit(conn, user['id'], 'Aday aşamasını değiştirdi', 'employee', eid, f'{APP_STAGES[cur]} → {APP_STAGES[body.stage]}' + (' (mülakatsız)' if direct else ''))
    return {'ok': True, 'stage': body.stage}


@router.post('/employees/{eid}/reopen')
def reopen(eid: int, user=Depends(hr_user), conn=db.DB):
    """Reddedilen başvuru yeniden değerlendirmeye alınır (ör. yeniden başvuru)."""
    e = _get(conn, eid)
    if e['status'] != 'REDDEDILDI':
        raise HTTPException(400, 'Yalnızca reddedilen başvuru yeniden açılır')
    conn.execute("UPDATE employees SET status = 'BASVURU', applied_at = ? WHERE id = ?", (date.today().isoformat(), eid))
    event(conn, eid, user['id'], 'Başvuru yeniden değerlendirmeye alındı')
    return {'ok': True}


@router.post('/employees/{eid}/accept')
def accept(eid: int, body: AcceptIn, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    if e['status'] != 'BASVURU':
        raise HTTPException(400, 'Yalnızca bekleyen iş başvurusu kabul edilir')
    if e.get('app_stage') != 'ONAY':
        raise HTTPException(400, 'Aday doğrudan kabul edilemez: önce mülakat aşamalarından geçip Onay aşamasına gelmeli')
    title = body.title.strip()
    if not title:
        raise HTTPException(400, 'Görevi yazın')
    start = _date(body.start_date, 'Resmi işe başlama tarihi', required=True)
    if body.salary is not None and not 0 <= body.salary <= 100_000_000:
        raise HTTPException(400, 'Maaş geçersiz')
    conn.execute('''UPDATE employees SET status = 'AKTIF', title = ?, department = ?, salary = ?, start_date = ?, decided_at = ?,
                    decided_by = ?, reject_reason = NULL WHERE id = ?''',
                 (title[:120], (body.department or '').strip()[:120] or None, body.salary, start, db.now(), user['id'], eid))
    event(conn, eid, user['id'], 'Başvuru kabul edildi, personel oldu',
          f'Görev: {title} · İşe başlama: {_fmt("start_date", start)}' + (f' · Maaş: {_fmt("salary", body.salary)}' if body.salary else ''))
    db.audit(conn, user['id'], 'İş başvurusunu kabul etti', 'employee', eid, title)
    _feed(conn, 'HIRE', f'{e["first_name"]} {e["last_name"]} ekibimize katıldı · {title}', 'employee', eid)
    return {'ok': True}


@router.post('/employees/{eid}/leave-job')
def leave_job(eid: int, body: LeaveJobIn, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    if e['status'] != 'AKTIF':
        raise HTTPException(400, 'Yalnızca aktif personelin işten ayrılışı girilir')
    end = _date(body.end_date, 'İşten ayrılış tarihi', required=True)
    conn.execute("UPDATE employees SET status = 'AYRILDI', end_date = ?, end_reason = ? WHERE id = ?",
                 (end, (body.reason or '').strip()[:500] or None, eid))
    event(conn, eid, user['id'], 'İşten ayrıldı', f'{_fmt("start_date", end)}' + (f' · {body.reason.strip()}' if (body.reason or '').strip() else ''))
    _feed(conn, 'TERMINATION', f'{e["first_name"]} {e["last_name"]} aramızdan ayrıldı')
    return {'ok': True}


@router.post('/employees/{eid}/rehire')
def rehire(eid: int, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    if e['status'] != 'AYRILDI':
        raise HTTPException(400, 'Yalnızca ayrılan personel yeniden aktif yapılır')
    if e.get('deceased_at'):
        raise HTTPException(400, 'Vefat işlemi uygulanmış kayıt yeniden işe alınamaz')
    conn.execute("UPDATE employees SET status = 'AKTIF', end_date = NULL, end_reason = NULL WHERE id = ?", (eid,))
    event(conn, eid, user['id'], 'Yeniden işe alındı')
    _feed(conn, 'HIRE', f'{e["first_name"]} {e["last_name"]} yeniden ekibimizde', 'employee', eid)
    return {'ok': True}


# ---------- Vefat işlemi ----------
# Sessiz süreç: personel kaydı kapanır (AYRILDI + deceased_at), bekleyen izin talepleri iptal edilir, bağlı kullanıcı
# hesabı kapatılır (oturum, güvenilir cihaz ve anlık bildirim abonelikleri silinir). HİÇBİR modülde bildirim, haber akışı
# kaydı ya da personel geçmişi olayı üretilmez; yalnız işlem kaydına (audit) yazılır. Geçmiş kayıtlar (görevler, evraklar,
# imzalar) olduğu gibi korunur.
class DeceasedIn(BaseModel):
    date: str


def _deceased_open(conn, e):
    """Kişinin üzerinde açık duran işler (işlemi yapan kişiye bilgi: devredilmesi gerekenler)."""
    uid = e.get('user_id')
    one = lambda q, *a: conn.execute(q, a).fetchone()[0]   # noqa: E731
    out = {'pending_leaves': one("SELECT COUNT(*) FROM leave_requests WHERE employee_id = ? AND status = 'BEKLIYOR'", e['id']),
           'has_user': bool(uid) and not e.get('user_deleted'), 'user_active': bool(e.get('user_active')),
           'field_tasks': 0, 'todos': 0, 'user_tasks': 0, 'org_nodes': one('SELECT COUNT(*) FROM org_nodes WHERE employee_id = ?', e['id'])}
    if uid:
        out['field_tasks'] = one("""SELECT COUNT(*) FROM field_tasks t WHERE t.status IN ('BASLANGIC', 'GOREVDE')
                                    AND (t.lead_id = ? OR t.driver_id = ? OR t.pilot_id = ?
                                         OR EXISTS (SELECT 1 FROM field_task_staff s WHERE s.task_id = t.id AND s.user_id = ?))""", uid, uid, uid, uid)
        out['todos'] = one("SELECT COUNT(*) FROM todos WHERE assignee_id = ? AND status = 'pending'", uid)
        out['user_tasks'] = one('SELECT COUNT(*) FROM user_tasks WHERE user_id = ? AND done_at IS NULL', uid)
    return out


def _deceased_guard(conn, e, user):
    if e['status'] not in ('AKTIF', 'AYRILDI'):
        raise HTTPException(400, 'Vefat işlemi yalnızca personel kaydına uygulanır')
    if e.get('deceased_at'):
        raise HTTPException(400, 'Bu kayda vefat işlemi zaten uygulanmış')
    uid = e.get('user_id')
    if uid and uid == user['id']:
        raise HTTPException(400, 'Bu işlem kendi kaydınıza uygulanamaz')
    if uid and auth.is_master(e.get('username')):
        raise HTTPException(403, 'Sistem sahibinin hesabı bu işlemle kapatılamaz; önce sistem sahipliği devredilmelidir')
    if uid and auth.ADMIN in auth.user_roles(conn, uid) and conn.execute(
            '''SELECT COUNT(*) FROM users x JOIN user_roles r ON r.user_id = x.id
               WHERE r.role = ? AND x.active = 1 AND x.deleted_at IS NULL AND x.id != ?''', (auth.ADMIN, uid)).fetchone()[0] == 0:
        raise HTTPException(400, 'Kişi son sistem yöneticisi; önce başka bir sistem yöneticisi atayın')


@router.get('/employees/{eid}/deceased')
def deceased_preview(eid: int, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    return {'name': f'{e["first_name"]} {e["last_name"]}', 'deceased_at': e.get('deceased_at'), 'open': _deceased_open(conn, e)}


@router.post('/employees/{eid}/deceased')
def deceased(eid: int, body: DeceasedIn, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    _deceased_guard(conn, e, user)
    day = _date(body.date, 'Vefat tarihi', required=True)
    if day > date.today().isoformat():
        raise HTTPException(400, 'Vefat tarihi ileri bir tarih olamaz')
    now, uid = db.now(), e.get('user_id')
    conn.execute("UPDATE employees SET status = 'AYRILDI', end_date = COALESCE(end_date, ?), end_reason = COALESCE(end_reason, 'Vefat'), deceased_at = ? WHERE id = ?",
                 (day, day, eid))
    n_leave = conn.execute("""UPDATE leave_requests SET status = 'IPTAL', decided_by = ?, decided_at = ?, decision_note = 'Kayıt kapatıldı'
                              WHERE employee_id = ? AND status = 'BEKLIYOR'""", (user['id'], now, eid)).rowcount
    if uid:
        conn.execute('UPDATE users SET active = 0 WHERE id = ?', (uid,))
        for tbl in ('sessions', 'trusted_devices', 'push_subs'):
            try:
                conn.execute(f'DELETE FROM {tbl} WHERE user_id = ?', (uid,))
            except Exception:   # noqa: BLE001 — tablo bu kurulumda yoksa
                pass
    db.audit(conn, user['id'], 'Vefat işlemi uygulandı', 'employee', eid,
             f'{e["first_name"]} {e["last_name"]} · {day}' + (' · kullanıcı hesabı kapatıldı' if uid else '') + (f' · {n_leave} bekleyen izin iptal' if n_leave else ''))
    return {'ok': True, 'open': _deceased_open(conn, _get(conn, eid))}


@router.post('/employees/{eid}/deceased/undo')
def deceased_undo(eid: int, user=Depends(hr_user), conn=db.DB):
    """Yanlış kişiye uygulanan işlemi geri alır: kayıt ve hesap yeniden aktif olur (iptal edilen izin talepleri ve silinen
    oturumlar geri gelmez). Bildirim üretmez; yalnız işlem kaydı."""
    e = _get(conn, eid)
    if not e.get('deceased_at'):
        raise HTTPException(400, 'Bu kayda vefat işlemi uygulanmamış')
    conn.execute("UPDATE employees SET status = 'AKTIF', end_date = NULL, end_reason = NULL, deceased_at = NULL WHERE id = ?", (eid,))
    if e.get('user_id') and not e.get('user_deleted'):
        conn.execute('UPDATE users SET active = 1 WHERE id = ?', (e['user_id'],))
    db.audit(conn, user['id'], 'Vefat işlemi geri alındı', 'employee', eid, f'{e["first_name"]} {e["last_name"]}')
    return {'ok': True}


def _feed(conn, kind, text, ref_type=None, ref_id=None):
    """Şirketten Haberler akışına sistem olayı ekler (akışı bozmaz)."""
    try:
        from .. import feed
        feed.add_event(conn, kind, text, ref_type, ref_id)
    except Exception:   # noqa: BLE001
        pass


@router.get('/users')
def link_options(user=Depends(hr_user), conn=db.DB):
    """Personele bağlanabilecek kullanıcılar (bilgisi girilmemiş, otomatik açılmış personel kaydı olanlar dahil)."""
    return db.rows(conn.execute(
        '''SELECT u.id, u.full_name, u.username, e.id AS employee_id, e.tc_no FROM users u
           LEFT JOIN employees e ON e.user_id = u.id WHERE u.deleted_at IS NULL ORDER BY u.full_name'''))


@router.put('/employees/{eid}/user')
def link_user(eid: int, body: LinkIn, user=Depends(hr_user), conn=db.DB):
    """Personeli sistem kullanıcısıyla eşleştirir. Kullanıcının otomatik açılmış (TC'si ve dosyası olmayan) kaydı birleştirilir."""
    e = _get(conn, eid)
    if body.user_id is None:
        conn.execute('UPDATE employees SET user_id = NULL WHERE id = ?', (eid,))
        event(conn, eid, user['id'], 'Kullanıcı bağlantısı kaldırıldı')
        return {'ok': True}
    u = db.row(conn.execute('SELECT id, full_name FROM users WHERE id = ? AND deleted_at IS NULL', (body.user_id,)))
    if not u:
        raise HTTPException(404, 'Kullanıcı bulunamadı')
    other = db.row(conn.execute('SELECT * FROM employees WHERE user_id = ? AND id != ?', (u['id'], eid)))
    if other:
        used = other['tc_no'] or conn.execute('SELECT 1 FROM employee_files WHERE employee_id = ?', (other['id'],)).fetchone() \
            or conn.execute('SELECT 1 FROM leave_requests WHERE employee_id = ?', (other['id'],)).fetchone()
        if used:
            raise HTTPException(400, f'{u["full_name"]} başka bir personel kaydına bağlı (#{other["id"]}); önce o kaydın bağlantısını kaldırın')
        conn.execute('DELETE FROM employee_events WHERE employee_id = ?', (other['id'],))
        person_emails.drop(conn, 'employee', [other['id']])
        conn.execute('DELETE FROM employees WHERE id = ?', (other['id'],))
    conn.execute('UPDATE employees SET user_id = ? WHERE id = ?', (u['id'], eid))
    event(conn, eid, user['id'], 'Kullanıcıyla eşleştirildi', u['full_name'])
    return {'ok': True, 'merged': other['id'] if other else None, 'status': e['status']}


# ---------- Adresler (birden fazla; biri birincil)

class AddressIn(BaseModel):
    label: str
    address: str
    district: Optional[str] = None
    city: Optional[str] = None
    postal_code: Optional[str] = None
    note: Optional[str] = None
    is_primary: bool = False


def _address_fields(body):
    address = body.address.strip()
    if not address:
        raise HTTPException(400, 'Adresi yazın')
    label = body.label.strip()[:40] or 'Diğer'
    clean = lambda v, n: (v or '').strip()[:n] or None   # noqa: E731
    pc = clean(body.postal_code, 10)
    if pc and not re.fullmatch(r'\d{5}', pc):
        raise HTTPException(400, 'Posta kodu 5 haneli olmalı')
    return {'label': label, 'address': address[:1000], 'district': clean(body.district, 80), 'city': clean(body.city, 80),
            'postal_code': pc, 'note': clean(body.note, 300)}


def _set_primary(conn, eid, aid, primary):
    """İstenirse bu adres birincil olur; personelin birincil adresi yoksa (ilk adres) kendiliğinden birincildir."""
    if primary or not conn.execute('SELECT 1 FROM employee_addresses WHERE employee_id = ? AND is_primary = 1 AND id != ?', (eid, aid)).fetchone():
        conn.execute('UPDATE employee_addresses SET is_primary = (id = ?) WHERE employee_id = ?', (aid, eid))


def _address(conn, eid, aid):
    a = db.row(conn.execute('SELECT * FROM employee_addresses WHERE id = ? AND employee_id = ?', (aid, eid)))
    if not a:
        raise HTTPException(404, 'Adres bulunamadı')
    return a


@router.post('/employees/{eid}/addresses')
def add_address(eid: int, body: AddressIn, user=Depends(hr_user), conn=db.DB):
    _get(conn, eid)
    f = _address_fields(body)
    aid = conn.execute(f'INSERT INTO employee_addresses ({", ".join(f)}, employee_id, created_at) VALUES ({",".join("?" * len(f))}, ?, ?)',
                       (*f.values(), eid, db.now())).lastrowid
    _set_primary(conn, eid, aid, body.is_primary)
    event(conn, eid, user['id'], 'Adres eklendi', f'{f["label"]}: {f["address"]}')
    return {'id': aid}


@router.put('/employees/{eid}/addresses/{aid}')
def update_address(eid: int, aid: int, body: AddressIn, user=Depends(hr_user), conn=db.DB):
    old = _address(conn, eid, aid)
    f = _address_fields(body)
    conn.execute(f'UPDATE employee_addresses SET {", ".join(f"{k} = ?" for k in f)}, updated_at = ? WHERE id = ?', (*f.values(), db.now(), aid))
    _set_primary(conn, eid, aid, body.is_primary)
    if (old['label'], old['address']) != (f['label'], f['address']):
        event(conn, eid, user['id'], 'Adres değişti', f'{old["label"]}: {old["address"]} → {f["label"]}: {f["address"]}')
    return {'ok': True}


class HomeLocIn(BaseModel):
    lat: float
    lng: float
    label: Optional[str] = 'Ev'


def _hr_or_admin(user=Depends(auth.current_user)):
    if 'hr' in user.get('modules', []) or user.get('master') or auth.ADMIN in user.get('roles', []):
        return user
    raise HTTPException(403, 'Bu işlem için İK ya da Sistem Yöneticisi yetkisi gerekir')


@router.post('/employees/{eid}/home-location')
def set_home_location(eid: int, body: HomeLocIn, user=Depends(_hr_or_admin), conn=db.DB):
    """Canlı Konum › kişi balonu › 'Ev olarak kaydet': enlem/boylam personelin 'Ev' adresine yazılır (yoksa adres açılır).
    İK › Adresler'de harita üzerinde ev işaretiyle gösterilir."""
    _get(conn, eid)
    if not (-90 <= body.lat <= 90 and -180 <= body.lng <= 180):
        raise HTTPException(400, 'Geçersiz koordinat')
    label = (body.label or 'Ev').strip()[:40] or 'Ev'
    lat, lng = round(body.lat, 6), round(body.lng, 6)
    a = db.row(conn.execute('SELECT * FROM employee_addresses WHERE employee_id = ? AND label = ? ORDER BY is_primary DESC, id LIMIT 1', (eid, label)))
    if a:
        conn.execute('UPDATE employee_addresses SET lat = ?, lng = ?, updated_at = ? WHERE id = ?', (lat, lng, db.now(), a['id']))
        aid = a['id']
    else:
        aid = conn.execute('''INSERT INTO employee_addresses (employee_id, label, address, note, lat, lng, is_primary, created_at)
                              VALUES (?,?,?,?,?,?,?,?)''',
                           (eid, label, f'Konumdan kaydedildi ({lat}, {lng}) — adresi düzenleyin', 'Canlı Konum › Ev olarak kaydet',
                            lat, lng, 0, db.now())).lastrowid
        _set_primary(conn, eid, aid, False)
    conn.commit()
    event(conn, eid, user['id'], 'Ev konumu kaydedildi', f'{label}: {lat}, {lng}')
    db.audit(conn, user['id'], 'Personel ev konumu kaydetti', 'employee', eid, f'{lat}, {lng}')
    return {'ok': True, 'address_id': aid, 'lat': lat, 'lng': lng, 'created': not a}


@router.delete('/employees/{eid}/addresses/{aid}')
def delete_address(eid: int, aid: int, user=Depends(hr_user), conn=db.DB):
    a = _address(conn, eid, aid)
    conn.execute('DELETE FROM employee_addresses WHERE id = ?', (aid,))
    if a['is_primary']:   # birincil silinince en eski adres birincil olur
        conn.execute('UPDATE employee_addresses SET is_primary = 1 WHERE id = '
                     '(SELECT id FROM employee_addresses WHERE employee_id = ? ORDER BY id LIMIT 1)', (eid,))
    event(conn, eid, user['id'], 'Adres silindi', f'{a["label"]}: {a["address"]}')
    return {'ok': True}


# ---------- Aile üyeleri (personel detayı › Ailesi) — yüz tanımada eğitilebilir

RELATIONS = ['Eş', 'Çocuk', 'Anne', 'Baba', 'Kardeş', 'Nişanlı', 'Diğer']


class FamilyIn(BaseModel):
    full_name: str
    relation: Optional[str] = None
    birth_date: Optional[str] = None
    phone: Optional[str] = None
    note: Optional[str] = None


def _family_fields(body):
    name = (body.full_name or '').strip()
    if not name:
        raise HTTPException(400, 'Ad soyad girilmeli')
    rel = (body.relation or '').strip()[:40] or None
    return {'full_name': name[:120], 'relation': rel, 'birth_date': _date(body.birth_date, 'Doğum tarihi'),
            'phone': (body.phone or '').strip()[:40] or None, 'note': (body.note or '').strip()[:500] or None}


@router.post('/employees/{eid}/family')
def add_family(eid: int, body: FamilyIn, user=Depends(hr_user), conn=db.DB):
    _get(conn, eid)
    f = _family_fields(body)
    fid = conn.execute(f'INSERT INTO family_members ({", ".join(f)}, employee_id, created_at) VALUES ({",".join("?" * len(f))}, ?, ?)',
                       (*f.values(), eid, db.now())).lastrowid
    event(conn, eid, user['id'], 'Aile üyesi eklendi', f'{f["full_name"]} ({f["relation"] or "yakın"})')
    return {'id': fid}


@router.put('/employees/{eid}/family/{fid}')
def update_family(eid: int, fid: int, body: FamilyIn, user=Depends(hr_user), conn=db.DB):
    if not conn.execute('SELECT 1 FROM family_members WHERE id = ? AND employee_id = ?', (fid, eid)).fetchone():
        raise HTTPException(404, 'Aile üyesi bulunamadı')
    f = _family_fields(body)
    conn.execute(f'UPDATE family_members SET {", ".join(f"{k} = ?" for k in f)} WHERE id = ?', (*f.values(), fid))
    return {'ok': True}


@router.delete('/employees/{eid}/family/{fid}')
def delete_family(eid: int, fid: int, user=Depends(hr_user), conn=db.DB):
    row = conn.execute('SELECT full_name FROM family_members WHERE id = ? AND employee_id = ?', (fid, eid)).fetchone()
    if not row:
        raise HTTPException(404, 'Aile üyesi bulunamadı')
    conn.execute('DELETE FROM family_members WHERE id = ?', (fid,))   # face_enroll CASCADE ile silinir
    event(conn, eid, user['id'], 'Aile üyesi silindi', row[0])
    try:
        from .. import facebridge
        facebridge.push(conn)   # silinen yüz izleri fabrikadan da düşsün
    except Exception:   # noqa: BLE001
        pass
    return {'ok': True}


def _family(conn, eid, fid):
    if not conn.execute('SELECT 1 FROM family_members WHERE id = ? AND employee_id = ?', (fid, eid)).fetchone():
        raise HTTPException(404, 'Aile üyesi bulunamadı')


@router.get('/employees/{eid}/family/{fid}/faces')
def family_faces(eid: int, fid: int, user=Depends(hr_user), conn=db.DB):
    """Aile üyesinin yüz tanıma eğitim fotoğrafları."""
    _family(conn, eid, fid)
    from .. import faceenroll
    return {'faces': faceenroll.list_for(conn, 'family', family_id=fid)}


@router.post('/employees/{eid}/family/{fid}/faces')
async def family_face_add(eid: int, fid: int, file: UploadFile = File(...), user=Depends(hr_user), conn=db.DB):
    """Aile üyesini yüz tanımada eğit: fotoğraf yükle."""
    _family(conn, eid, fid)
    from fastapi.concurrency import run_in_threadpool

    from .. import faceenroll
    import os
    import tempfile
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(413, 'Fotoğraf çok büyük (en çok 15 MB)')
    fd, tmp = tempfile.mkstemp(suffix='.jpg', dir=str(config.UPLOAD_DIR))
    try:
        with os.fdopen(fd, 'wb') as f:
            f.write(data)
        ok, res = await run_in_threadpool(faceenroll.enroll, conn, 'family', None, None, tmp, user['id'], fid)
    except RuntimeError as e:
        raise HTTPException(503, str(e))
    finally:
        os.unlink(tmp)
    if not ok:
        raise HTTPException(422, res)
    conn.commit()
    try:
        from .. import facebridge
        facebridge.push(conn)
    except Exception:   # noqa: BLE001
        pass
    return {'ok': True, 'face': res}


@router.get('/employees/{eid}/family-recognized')
def family_recognized(eid: int, user=Depends(hr_user), conn=db.DB):
    """Personelin aile üyelerine atanmış kamera gruplarından son görülme kırpıkları. {family_id: [shots]}."""
    fids = [r[0] for r in conn.execute('SELECT id FROM family_members WHERE employee_id = ?', (eid,)).fetchall()]
    if not fids:
        return {'shots': {}}
    from .. import facebridge, facecore
    if facebridge.remote():
        return facebridge.rpc('family_shots', family_ids=fids, per=6)
    return facecore.family_shots(conn, fids, 6)


@router.delete('/employees/{eid}/family/{fid}/faces/{enroll_id}')
def family_face_del(eid: int, fid: int, enroll_id: int, user=Depends(hr_user), conn=db.DB):
    _family(conn, eid, fid)
    from .. import faceenroll
    if faceenroll.delete(conn, enroll_id):
        conn.commit()
        try:
            from .. import facebridge
            facebridge.push(conn)
        except Exception:   # noqa: BLE001
            pass
    return {'ok': True}


# ---------- Görev tanımı (madde madde, gizlilik dereceli)

def _duties(conn, eid):
    return db.rows(conn.execute('SELECT id, text, level, section, role, phase, sort, created_at, updated_at FROM employee_duties '
                                'WHERE employee_id = ? ORDER BY sort, id', (eid,)))


def shareable_duties(conn, user_ids):
    """Kullanıcı → paylaşılabilir (Genel / Kurum İçi) görev tanımı maddeleri. Diğer modüllerin belgeleri için."""
    if not user_ids:
        return {}
    q = ','.join('?' * len(user_ids))
    out, pos = {}, {}
    for uid, text, section in conn.execute(
            f'''SELECT e.user_id, d.text, d.section FROM employee_duties d JOIN employees e ON e.id = d.employee_id
                WHERE e.user_id IN ({q}) AND d.level IN ({','.join('?' * len(SHAREABLE_LEVELS))}) ORDER BY d.sort, d.id''',
            (*user_ids, *SHAREABLE_LEVELS)):
        out.setdefault(uid, []).append(text)
        if section == 'POZISYON':
            pos.setdefault(uid, []).append(text)
    # Uçuş ekibi pozisyonu görevleri varsa saha belgelerinde onlar yazılır (uzun rol listesi yerine)
    return {uid: pos.get(uid) or items for uid, items in out.items()}


class DutyIn(BaseModel):
    text: str
    level: str = 'KURUM_ICI'
    section: str = 'DIGER'
    role: Optional[str] = None
    phase: Optional[str] = None


class DutyOrderIn(BaseModel):
    ids: list[int]


def _duty_fields(body):
    text = (body.text or '').strip()[:2000]
    if not text:
        raise HTTPException(400, 'Görev tanımı maddesini yazın')
    if body.level not in DUTY_LEVELS:
        raise HTTPException(400, 'Geçersiz gizlilik derecesi')
    if body.section not in DUTY_SECTIONS:
        raise HTTPException(400, 'Geçersiz bölüm')
    return text, body.level


@router.post('/employees/{eid}/duties')
def add_duty(eid: int, body: DutyIn, user=Depends(hr_user), conn=db.DB):
    _get(conn, eid)
    text, level = _duty_fields(body)
    top = conn.execute('SELECT COALESCE(MAX(sort), 0) + 1 FROM employee_duties WHERE employee_id = ?', (eid,)).fetchone()[0]
    conn.execute('INSERT INTO employee_duties (employee_id, text, level, sort, created_at, created_by, section, role, phase) VALUES (?,?,?,?,?,?,?,?,?)',
                 (eid, text, level, top, db.now(), user['id'], body.section,
                  (body.role or '').strip()[:80] or None, (body.phase or '').strip()[:80] or None))
    event(conn, eid, user['id'], 'Görev tanımı maddesi eklendi', f'[{DUTY_LEVELS[level]}] {text[:200]}')
    return _duties(conn, eid)


@router.put('/employees/{eid}/duties/{did}')
def update_duty(eid: int, did: int, body: DutyIn, user=Depends(hr_user), conn=db.DB):
    old = db.row(conn.execute('SELECT * FROM employee_duties WHERE id = ? AND employee_id = ?', (did, eid)))
    if not old:
        raise HTTPException(404, 'Madde bulunamadı')
    text, level = _duty_fields(body)
    conn.execute('UPDATE employee_duties SET text = ?, level = ?, section = ?, role = ?, phase = ?, updated_at = ? WHERE id = ?',
                 (text, level, body.section, (body.role or '').strip()[:80] or None, (body.phase or '').strip()[:80] or None, db.now(), did))
    if (old['text'], old['level']) != (text, level):
        event(conn, eid, user['id'], 'Görev tanımı maddesi değişti', f'[{DUTY_LEVELS[level]}] {text[:200]}')
    return _duties(conn, eid)


@router.delete('/employees/{eid}/duties/{did}')
def delete_duty(eid: int, did: int, user=Depends(hr_user), conn=db.DB):
    old = db.row(conn.execute('SELECT * FROM employee_duties WHERE id = ? AND employee_id = ?', (did, eid)))
    if not old:
        raise HTTPException(404, 'Madde bulunamadı')
    conn.execute('DELETE FROM employee_duties WHERE id = ?', (did,))
    event(conn, eid, user['id'], 'Görev tanımı maddesi silindi', old['text'][:200])
    return _duties(conn, eid)


@router.put('/employees/{eid}/duties-order')
def order_duties(eid: int, body: DutyOrderIn, user=Depends(hr_user), conn=db.DB):
    _get(conn, eid)
    for i, did in enumerate(body.ids):
        conn.execute('UPDATE employee_duties SET sort = ? WHERE id = ? AND employee_id = ?', (i, did, eid))
    return _duties(conn, eid)


# ---------- İSG: görev tanımı üst bilgileri, KKD, eğitimler, tehlikeler, tebliğ-tebellüğ, görev matrisi, genel hükümler
ISG_LISTS = {   # tür → (tablo, alanlar)
    'ppe': ('employee_ppe', ('name', 'usage', 'issued_at', 'note')),
    'trainings': ('employee_trainings', ('name', 'done_at', 'valid_until', 'note')),
    'hazards': ('employee_hazards', ('hazard', 'control')),
}
ISG_KEY = 'isg.general'


def _isg(conn, e):
    out = {k: e.get(k) for k in ('flight_position', 'supervisor', 'deputy_id', 'deputy_note', 'emergency_duty',
                                 'duty_doc_no', 'duty_rev', 'duty_signed_at', 'duty_signed_file')}
    out['deputy_name'] = (conn.execute("SELECT first_name || ' ' || last_name FROM employees WHERE id = ?", (e['deputy_id'],)).fetchone() or [None])[0] if e.get('deputy_id') else None
    for kind, (table, cols) in ISG_LISTS.items():
        out[kind] = db.rows(conn.execute(f'SELECT id, {", ".join(cols)} FROM {table} WHERE employee_id = ? ORDER BY sort, id', (e['id'],)))
    try:
        out['ppe_required'] = json.loads(e.get('ppe_required') or '[]')   # kamerayla denetlenecek zorunlu KKD
    except (ValueError, TypeError):
        out['ppe_required'] = []
    return out


# Kamerayla (Görüntü İşleme/İSG) denetlenebilen zorunlu KKD kalemleri. Anahtarlar sabit; etiketler arayüzde.
PPE_ITEMS = ('kask', 'eldiven', 'gozluk', 'yelek', 'maske', 'kulaklik', 'ayakkabi', 'tulum')


class PpeRequiredIn(BaseModel):
    items: Optional[list] = None


@router.put('/employees/{eid}/ppe-required')
def update_ppe_required(eid: int, body: PpeRequiredIn, user=Depends(hr_user), conn=db.DB):
    """Bu personel için kamerayla denetlenecek zorunlu KKD listesi (kask/eldiven…). Görüntü İşleme/İSG kullanır."""
    _get(conn, eid)
    items = [x for x in dict.fromkeys(body.items or []) if x in PPE_ITEMS]
    conn.execute('UPDATE employees SET ppe_required = ? WHERE id = ?', (json.dumps(items), eid))
    event(conn, eid, user['id'], 'Zorunlu KKD (kamera denetimi) güncellendi', ', '.join(items) or '—')
    return {'ppe_required': items}


class IsgIn(BaseModel):
    flight_position: Optional[str] = None
    supervisor: Optional[str] = None
    deputy_id: Optional[int] = None
    deputy_note: Optional[str] = None
    emergency_duty: Optional[str] = None
    duty_doc_no: Optional[str] = None
    duty_rev: Optional[str] = None


@router.put('/employees/{eid}/isg')
def update_isg(eid: int, body: IsgIn, user=Depends(hr_user), conn=db.DB):
    _get(conn, eid)
    if body.deputy_id and (body.deputy_id == eid or not conn.execute('SELECT 1 FROM employees WHERE id = ?', (body.deputy_id,)).fetchone()):
        raise HTTPException(400, 'Geçersiz vekil')
    f = {k: (v.strip()[:2000] or None) if isinstance(v, str) else v for k, v in body.model_dump().items()}
    conn.execute(f'UPDATE employees SET {", ".join(f"{k} = ?" for k in f)} WHERE id = ?', (*f.values(), eid))
    event(conn, eid, user['id'], 'Görev tanımı bilgileri güncellendi', f.get('flight_position'))
    return _isg(conn, _get(conn, eid))


class IsgItemIn(BaseModel):
    name: Optional[str] = None
    usage: Optional[str] = None
    issued_at: Optional[str] = None
    note: Optional[str] = None
    done_at: Optional[str] = None
    valid_until: Optional[str] = None
    hazard: Optional[str] = None
    control: Optional[str] = None


def _isg_values(kind, body):
    table, cols = ISG_LISTS[kind]
    v = {c: ((getattr(body, c) or '').strip()[:1000] or None) for c in cols}
    first = cols[0]
    if not v[first]:
        raise HTTPException(400, 'Ad / tehlike alanı boş olamaz')
    for c in ('issued_at', 'done_at', 'valid_until'):
        if c in v and v[c]:
            v[c] = _date(v[c], 'Tarih')
    return table, v


@router.post('/employees/{eid}/isg/{kind}')
def add_isg_item(eid: int, kind: str, body: IsgItemIn, user=Depends(hr_user), conn=db.DB):
    if kind not in ISG_LISTS:
        raise HTTPException(404, 'Bilinmeyen liste')
    _get(conn, eid)
    table, v = _isg_values(kind, body)
    top = conn.execute(f'SELECT COALESCE(MAX(sort), 0) + 1 FROM {table} WHERE employee_id = ?', (eid,)).fetchone()[0]
    conn.execute(f'INSERT INTO {table} ({", ".join(v)}, employee_id, sort, created_at) VALUES ({",".join("?" * len(v))}, ?, ?, ?)',
                 (*v.values(), eid, top, db.now()))
    return _isg(conn, _get(conn, eid))


@router.put('/employees/{eid}/isg/{kind}/{iid}')
def update_isg_item(eid: int, kind: str, iid: int, body: IsgItemIn, user=Depends(hr_user), conn=db.DB):
    if kind not in ISG_LISTS:
        raise HTTPException(404, 'Bilinmeyen liste')
    table, v = _isg_values(kind, body)
    if not conn.execute(f'UPDATE {table} SET {", ".join(f"{k} = ?" for k in v)} WHERE id = ? AND employee_id = ?', (*v.values(), iid, eid)).rowcount:
        raise HTTPException(404, 'Kayıt bulunamadı')
    return _isg(conn, _get(conn, eid))


@router.delete('/employees/{eid}/isg/{kind}/{iid}')
def delete_isg_item(eid: int, kind: str, iid: int, user=Depends(hr_user), conn=db.DB):
    if kind not in ISG_LISTS:
        raise HTTPException(404, 'Bilinmeyen liste')
    conn.execute(f'DELETE FROM {ISG_LISTS[kind][0]} WHERE id = ? AND employee_id = ?', (iid, eid))
    return _isg(conn, _get(conn, eid))


# ---------- Sağlık raporları: rapor süresince personel raporlu görünür ve sisteme giremez
def _health(conn, eid):
    return db.rows(conn.execute(
        '''SELECT r.*, u.full_name AS created_by_name FROM employee_health_reports r LEFT JOIN users u ON u.id = r.created_by
           WHERE r.employee_id = ? ORDER BY r.start_date DESC, r.id DESC''', (eid,)))


@router.post('/employees/{eid}/health-reports')
async def add_health_report(eid: int, start_date: str = Form(...), end_date: str = Form(...), note: str = Form(''),
                            file: Optional[UploadFile] = File(None), user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    s, t = _date(start_date, 'Başlama tarihi', required=True), _date(end_date, 'Bitiş tarihi', required=True)
    if t < s:
        raise HTTPException(400, 'Bitiş tarihi başlama tarihinden önce olamaz')
    path = await save_upload('hr', file) if file is not None and file.filename else None
    conn.execute('''INSERT INTO employee_health_reports (employee_id, start_date, end_date, file, file_name, note, created_by, created_at)
                    VALUES (?,?,?,?,?,?,?,?)''', (eid, s, t, path, (file.filename or '')[:200] if path else None, (note or '').strip()[:500] or None, user['id'], db.now()))
    event(conn, eid, user['id'], 'Sağlık raporu eklendi', f'{s[8:10]}.{s[5:7]}.{s[:4]} – {t[8:10]}.{t[5:7]}.{t[:4]}')
    auth._absence_cache.pop(e.get('user_id'), None)   # rapor bugün başlıyorsa oturum hemen kapansın
    return _health(conn, eid)


@router.delete('/employees/{eid}/health-reports/{rid}')
def delete_health_report(eid: int, rid: int, user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    r = db.row(conn.execute('SELECT * FROM employee_health_reports WHERE id = ? AND employee_id = ?', (rid, eid)))
    if not r:
        raise HTTPException(404, 'Rapor bulunamadı')
    conn.execute('DELETE FROM employee_health_reports WHERE id = ?', (rid,))
    event(conn, eid, user['id'], 'Sağlık raporu silindi', f'{r["start_date"]} – {r["end_date"]}')
    auth._absence_cache.pop(e.get('user_id'), None)
    return _health(conn, eid)


@router.post('/employees/{eid}/duty-signed')
async def upload_duty_signed(eid: int, file: UploadFile = File(...), user=Depends(hr_user), conn=db.DB):
    """Islak imzalı görev tanımı (tebliğ-tebellüğ) taraması."""
    _get(conn, eid)
    path = await save_upload('hr', file)
    conn.execute('UPDATE employees SET duty_signed_file = ?, duty_signed_at = ? WHERE id = ?', (path, db.now(), eid))
    event(conn, eid, user['id'], 'İmzalı görev tanımı yüklendi', file.filename)
    return _isg(conn, _get(conn, eid))


@router.delete('/employees/{eid}/duty-signed')
def delete_duty_signed(eid: int, user=Depends(hr_user), conn=db.DB):
    _get(conn, eid)
    conn.execute('UPDATE employees SET duty_signed_file = NULL, duty_signed_at = NULL WHERE id = ?', (eid,))
    event(conn, eid, user['id'], 'İmzalı görev tanımı kaldırıldı')
    return _isg(conn, _get(conn, eid))


@router.get('/matrix')
def duty_matrix(user=Depends(hr_user), conn=db.DB):
    """Personel – rol – uçuş ekibi görev matrisi ve acil durum görev dağılımı (aktif personel)."""
    rows = db.rows(conn.execute(
        '''SELECT e.id, e.first_name || ' ' || e.last_name AS name, e.title, e.flight_position, e.emergency_duty, e.supervisor,
                  e.deputy_note, e.duty_signed_at, d.first_name || ' ' || d.last_name AS deputy_name, e.user_id,
                  (SELECT COUNT(*) FROM employee_duties x WHERE x.employee_id = e.id) AS duty_count
           FROM employees e LEFT JOIN employees d ON d.id = e.deputy_id
           WHERE e.status = 'AKTIF' ORDER BY e.first_name, e.last_name'''))
    for r in rows:
        r['roles'] = [x[0] for x in conn.execute('SELECT role FROM user_roles WHERE user_id = ? ORDER BY role', (r['user_id'],))] if r['user_id'] else []
    return rows


ISG_DEFAULT = {'doc_no': '', 'rev': '', 'place': '', 'purpose': '', 'scope': '', 'legal': [], 'phases': [], 'zones': [], 'common': [], 'emergency_note': ''}


def isg_general(conn):
    import json
    r = conn.execute('SELECT v FROM app_kv WHERE k = ?', (ISG_KEY,)).fetchone()
    try:
        return {**ISG_DEFAULT, **(json.loads(r[0]) if r else {})}
    except ValueError:
        return dict(ISG_DEFAULT)


@router.get('/isg-general')
def get_isg_general(user=Depends(auth.require_sysconfig('modules', module='hr')), conn=db.DB):
    return isg_general(conn)


@router.put('/isg-general')
def put_isg_general(body: dict, user=Depends(auth.require_sysconfig('modules', module='hr')), conn=db.DB):
    import json
    data = {k: body.get(k, v) for k, v in ISG_DEFAULT.items()}
    conn.execute('INSERT OR REPLACE INTO app_kv (k, v) VALUES (?, ?)', (ISG_KEY, json.dumps(data, ensure_ascii=False)))
    db.audit(conn, user['id'], 'İSG genel hükümlerini güncelledi', 'settings', None)
    return data


# ---------- Aday Özeti (tek biçimli başvuru ekranı) ve başvuru ekleri
def _app_files(conn, eid):
    return db.rows(conn.execute('SELECT id, kind, title, path, file_name, created_at FROM employee_app_files WHERE employee_id = ? ORDER BY id', (eid,)))


class ProfileIn(BaseModel):
    profile: dict = {}


@router.get('/profile-schema')
def profile_schema(user=Depends(hr_user)):
    from .. import hr_profile
    return hr_profile.schema()


@router.put('/employees/{eid}/profile')
def save_profile(eid: int, body: ProfileIn, user=Depends(hr_user), conn=db.DB):
    from .. import hr_profile
    _get(conn, eid)
    clean = hr_profile.clean(body.profile)
    conn.execute('UPDATE employees SET cv_profile = ? WHERE id = ?', (json.dumps(clean, ensure_ascii=False), eid))
    event(conn, eid, user['id'], 'Aday özeti güncellendi')
    return {'ok': True, 'profile': clean}


@router.post('/employees/{eid}/app-files')
async def add_app_file(eid: int, file: UploadFile = File(...), kind: str = Form('other'), title: str = Form(''),
                       user=Depends(hr_user), conn=db.DB):
    from .. import hr_profile
    _get(conn, eid)
    if kind not in hr_profile.FILE_KINDS:
        raise HTTPException(400, 'Dosya türü geçersiz')
    if kind == 'photo':   # tek fotoğraf: yenisi eskisinin yerini alır
        if Path(file.filename or '').suffix.lower() not in ('.jpg', '.jpeg', '.png', '.webp'):
            raise HTTPException(400, 'Fotoğraf JPG, PNG ya da WEBP olmalı')
        conn.execute("DELETE FROM employee_app_files WHERE employee_id = ? AND kind = 'photo'", (eid,))
    path = await save_upload('hr', file)
    fid = conn.execute('INSERT INTO employee_app_files (employee_id, kind, title, path, file_name, created_by, created_at) VALUES (?,?,?,?,?,?,?)',
                       (eid, kind, title.strip()[:200] or None, path, (file.filename or 'dosya')[:200], user['id'], db.now())).lastrowid
    event(conn, eid, user['id'], 'Başvuru eki yüklendi', file.filename)
    return {'id': fid, 'path': path, 'files': _app_files(conn, eid)}


@router.delete('/employees/{eid}/app-files/{fid}')
def delete_app_file(eid: int, fid: int, user=Depends(hr_user), conn=db.DB):
    r = db.row(conn.execute('SELECT * FROM employee_app_files WHERE id = ? AND employee_id = ?', (fid, eid)))
    if not r:
        raise HTTPException(404, 'Dosya bulunamadı')
    conn.execute('DELETE FROM employee_app_files WHERE id = ?', (fid,))
    event(conn, eid, user['id'], 'Başvuru eki silindi', r['file_name'])
    return {'ok': True, 'files': _app_files(conn, eid)}


@router.get('/employees/{eid}/preview')
def preview_file(eid: int, path: str, user=Depends(hr_user), conn=db.DB):
    """CV ya da başvuru ekinin tarayıcıda gösterilebilir (PDF) hali. Yalnız bu kayda ait dosyalar."""
    from fastapi.responses import FileResponse
    from .. import hr_profile
    e = _get(conn, eid)
    mine = {e.get('cv_file')} | {f['path'] for f in _app_files(conn, eid)}
    if not path or path not in mine:
        raise HTTPException(404, 'Dosya bu kayda ait değil')
    pdf = hr_profile.preview_pdf(path)
    if not pdf:
        raise HTTPException(415, 'Bu dosya türü önizlenemiyor; indirip açabilirsiniz')
    return FileResponse(pdf, media_type='application/pdf', headers={'Content-Disposition': 'inline', 'Cache-Control': 'private, max-age=3600'})


# ---------- Dosyalar: CV, özlük dosyaları, sözleşmeler

@router.post('/employees/{eid}/cv')
async def upload_cv(eid: int, file: UploadFile = File(...), user=Depends(hr_user), conn=db.DB):
    _get(conn, eid)
    path = await save_upload('hr', file)
    conn.execute('UPDATE employees SET cv_file = ?, cv_name = ? WHERE id = ?', (path, (file.filename or 'cv')[:200], eid))
    event(conn, eid, user['id'], 'CV yüklendi', file.filename)
    return {'path': path}


@router.post('/employees/{eid}/files/{kind}')
async def upload_file(eid: int, kind: str, file: UploadFile = File(...), user=Depends(hr_user), conn=db.DB):
    e = _get(conn, eid)
    if kind not in FILE_KINDS:
        raise HTTPException(400, 'Geçersiz dosya türü')
    if e['status'] not in ('AKTIF', 'AYRILDI'):
        raise HTTPException(400, 'Özlük dosyaları ve sözleşmeler kabul edilen personele girilir')
    path = await save_upload('hr', file)
    conn.execute('INSERT INTO employee_files (employee_id, kind, path, file_name, size, uploaded_by, created_at) VALUES (?,?,?,?,?,?,?)',
                 (eid, kind, path, (file.filename or kind)[:200], None, user['id'], db.now()))
    event(conn, eid, user['id'], f'{FILE_KINDS[kind]} yüklendi', file.filename)
    return {'path': path}


@router.delete('/employees/{eid}/files/{fid}')
def delete_file(eid: int, fid: int, user=Depends(hr_user), conn=db.DB):
    f = db.row(conn.execute('SELECT * FROM employee_files WHERE id = ? AND employee_id = ?', (fid, eid)))
    if not f:
        raise HTTPException(404, 'Dosya bulunamadı')
    conn.execute('DELETE FROM employee_files WHERE id = ?', (fid,))
    event(conn, eid, user['id'], f'{FILE_KINDS.get(f["kind"], f["kind"])} {"reddedildi" if not f["approved"] else "kaldırıldı"}', f['file_name'])
    return {'ok': True}


@router.post('/employees/{eid}/files/{fid}/approve')
def approve_file(eid: int, fid: int, user=Depends(hr_user), conn=db.DB):
    """Personelin kendi yüklediği (onayda bekleyen) özlük evrakını İK onaylar."""
    f = db.row(conn.execute('SELECT * FROM employee_files WHERE id = ? AND employee_id = ?', (fid, eid)))
    if not f:
        raise HTTPException(404, 'Dosya bulunamadı')
    if f['approved']:
        return {'ok': True}
    conn.execute('UPDATE employee_files SET approved = 1 WHERE id = ?', (fid,))
    event(conn, eid, user['id'], f'{FILE_KINDS.get(f["kind"], f["kind"])} onaylandı', f['file_name'])
    return {'ok': True}


@router.get('/pending-files')
def pending_files(user=Depends(hr_user), conn=db.DB):
    """Onay bekleyen (personelin kendi yüklediği) özlük evrakları."""
    return db.rows(conn.execute(
        '''SELECT f.id, f.employee_id, f.kind, f.file_name, f.path, f.created_at,
                  e.first_name || ' ' || e.last_name AS employee_name, u.full_name AS uploaded_by_name
           FROM employee_files f JOIN employees e ON e.id = f.employee_id
           LEFT JOIN users u ON u.id = f.uploaded_by
           WHERE f.approved = 0 ORDER BY f.id DESC'''))


# ---------- İzinler

class LeaveIn(BaseModel):
    kind: str
    start: str
    end: str
    reason: Optional[str] = None
    location: Optional[str] = None


class DecideIn(BaseModel):
    start: Optional[str] = None
    end: Optional[str] = None
    note: Optional[str] = None


def _leaves(conn, where, args=()):
    rows = db.rows(conn.execute(
        f'''SELECT l.*, e.first_name || ' ' || e.last_name AS employee_name, e.title AS employee_title, e.tc_no AS employee_tc, e.department AS employee_department, e.user_id,
                   r.full_name AS requested_by_name, d.full_name AS decided_by_name, s.full_name AS signed_by_name, en.full_name AS ended_by_name
            FROM leave_requests l JOIN employees e ON e.id = l.employee_id
            LEFT JOIN users r ON r.id = l.requested_by LEFT JOIN users d ON d.id = l.decided_by LEFT JOIN users s ON s.id = l.signed_by
            LEFT JOIN users en ON en.id = l.ended_by
            WHERE {where} ORDER BY l.req_start DESC, l.id DESC''', args))
    for r in rows:
        r['req_days'] = leave_days(r['req_start'], r['req_end'])
        r['days'] = leave_days(r['start_date'], r['end_date']) if r['start_date'] else None
        r['unsigned'] = r['status'] == 'ONAYLANDI' and not r['signed_file']
        r['changed'] = r['status'] == 'ONAYLANDI' and (r['start_date'], r['end_date']) != (r['req_start'], r['req_end']) and not r.get('ended_at')
        r['ended'] = bool(r.get('ended_at'))
        r['active'] = r['status'] == 'ONAYLANDI' and not r['ended'] and bool(r['start_date']) and r['start_date'] <= db.now()[:10] <= (r['end_date'] or '')
        r['pass_token'] = exitpass.make_token(conn, 'leave', r['id'], r['end_date'] or r['req_end']) if r['status'] == 'ONAYLANDI' else None
    return rows


def _leave_fields(body):
    if body.kind not in LEAVE_KINDS:
        raise HTTPException(400, 'İzin türünü seçin (ücretli / ücretsiz)')
    start, end = _date(body.start, 'İzin başlangıcı', True), _date(body.end, 'İzin bitişi', True)
    if end < start:
        raise HTTPException(400, 'İzin bitişi başlangıçtan önce olamaz')
    if leave_days(start, end) > 366:
        raise HTTPException(400, 'İzin en fazla bir yıl olabilir')
    reason = (body.reason or '').strip()
    if not reason:
        raise HTTPException(400, 'İzin sebebini yazın')
    location = (body.location or '').strip()
    if not location:
        raise HTTPException(400, 'İzinde nerede olacağınızı yazın')
    return start, end, reason[:1000], location[:300]


@router.get('/leaves')
def list_leaves(status: Optional[str] = None, date_from: str = '', date_to: str = '', user=Depends(hr_user), conn=db.DB):
    if status:
        return _leaves(conn, 'l.status = ?', (status,))
    if date_from or date_to:
        # İşlem bekleyenler (onay / imzalı form) ve yaklaşan / süren izinler her zaman; geçmiş izinler tarihi dönemle çakışıyorsa
        db.date_cond('x', date_from, date_to)   # biçim denetimi
        args, conds = [], []
        if date_to:
            conds.append('substr(COALESCE(l.start_date, l.req_start), 1, 10) <= ?'); args.append(date_to)
        if date_from:
            conds.append('substr(COALESCE(l.end_date, l.req_end), 1, 10) >= ?'); args.append(date_from)
        return _leaves(conn, f"""(l.status = 'BEKLIYOR' OR (l.status = 'ONAYLANDI' AND (l.signed_file IS NULL OR l.end_date >= date('now', 'localtime')))
                                 OR ({' AND '.join(conds)}))""", tuple(args))
    return _leaves(conn, '1 = 1')


@router.post('/employees/{eid}/leaves')
def hr_add_leave(eid: int, body: LeaveIn, user=Depends(hr_user), conn=db.DB):
    """İK personel adına izin girer (onaylı olarak kaydedilir)."""
    e = _get(conn, eid)
    if e['status'] != 'AKTIF':
        raise HTTPException(400, 'İzin yalnızca aktif personele girilir')
    start, end, reason, location = _leave_fields(body)
    lid = conn.execute(
        '''INSERT INTO leave_requests (employee_id, requested_by, kind, req_start, req_end, reason, location, status, start_date,
                                       end_date, decided_by, decided_at, created_at) VALUES (?,?,?,?,?,?,?,'ONAYLANDI',?,?,?,?,?)''',
        (eid, user['id'], body.kind, start, end, reason, location, start, end, user['id'], db.now(), db.now())).lastrowid
    db.audit(conn, user['id'], 'Personel adına izin girdi', 'leave', lid, f'{e["first_name"]} {e["last_name"]} {start}–{end}')
    return {'id': lid}


def _pending(conn, lid):
    r = db.row(conn.execute('SELECT * FROM leave_requests WHERE id = ?', (lid,)))
    if not r:
        raise HTTPException(404, 'İzin talebi bulunamadı')
    if r['status'] != 'BEKLIYOR':
        raise HTTPException(400, 'Bu talep zaten sonuçlandı')
    return r


@router.post('/leaves/{lid}/approve')
def approve_leave(lid: int, body: DecideIn, user=Depends(hr_user), conn=db.DB):
    auth._absence_cache.clear()   # izin bugünü kapsıyorsa kişi hemen izinli sayılsın
    r = _pending(conn, lid)
    start = _date(body.start, 'İzin başlangıcı') or r['req_start']
    end = _date(body.end, 'İzin bitişi') or r['req_end']
    if end < start:
        raise HTTPException(400, 'İzin bitişi başlangıçtan önce olamaz')
    conn.execute('''UPDATE leave_requests SET status = 'ONAYLANDI', start_date = ?, end_date = ?, decided_by = ?, decided_at = ?,
                    decision_note = ?, seen_at = NULL WHERE id = ?''',
                 (start, end, user['id'], db.now(), (body.note or '').strip()[:1000] or None, lid))
    db.audit(conn, user['id'], 'İzin talebini onayladı', 'leave', lid, f'{start}–{end}')
    return {'ok': True}


class EndIn(BaseModel):
    note: Optional[str] = None


@router.post('/leaves/{lid}/end')
def end_leave(lid: int, body: EndIn, user=Depends(hr_user), conn=db.DB):
    """İzin tamamlandı: personel planlanan tarihten önce işe döndü → izin bugün kapanır (end_date = bugün), planlanan bitiş
    planned_end'de saklanır, kim/ne zaman/neden kaydedilir; kişi hemen izinli sayılmaz (pano, oturum, rehber)."""
    auth._absence_cache.clear()
    r = db.row(conn.execute('SELECT * FROM leave_requests WHERE id = ?', (lid,)))
    if not r:
        raise HTTPException(404, 'İzin bulunamadı')
    if r['status'] != 'ONAYLANDI':
        raise HTTPException(400, 'Yalnız onaylanmış izin tamamlanabilir')
    if r['ended_at']:
        raise HTTPException(400, 'Bu izin zaten tamamlandı')
    today = db.now()[:10]
    if r['end_date'] and r['end_date'] < today:
        raise HTTPException(400, 'İzin süresi zaten dolmuş')
    if r['start_date'] and r['start_date'] > today:
        raise HTTPException(400, 'İzin henüz başlamadı')
    note = (body.note or '').strip()[:1000] or None
    conn.execute('''UPDATE leave_requests SET planned_end = COALESCE(planned_end, end_date), end_date = ?, ended_at = ?, ended_by = ?, end_note = ?
                    WHERE id = ?''', (today, db.now(), user['id'], note, lid))
    db.audit(conn, user['id'], 'İzni erken tamamladı', 'leave', lid, f"planlanan {r['end_date']} → {today}" + (f' · {note}' if note else ''))
    return {'ok': True, 'end_date': today, 'planned_end': r['end_date']}


@router.post('/leaves/{lid}/reject')
def reject_leave(lid: int, body: DecideIn, user=Depends(hr_user), conn=db.DB):
    _pending(conn, lid)
    note = (body.note or '').strip()
    if not note:
        raise HTTPException(400, 'Reddetme sebebini yazın')
    conn.execute('''UPDATE leave_requests SET status = 'REDDEDILDI', decided_by = ?, decided_at = ?, decision_note = ?, seen_at = NULL
                    WHERE id = ?''', (user['id'], db.now(), note[:1000], lid))
    db.audit(conn, user['id'], 'İzin talebini reddetti', 'leave', lid, note[:200])
    return {'ok': True}


@router.post('/leaves/{lid}/signed')
async def upload_signed(lid: int, file: UploadFile = File(...), user=Depends(hr_user), conn=db.DB):
    """Onaylanan iznin ıslak imzalı formu (taranmış PDF / fotoğraf). Yüklenene kadar izin kırmızı görünür."""
    r = db.row(conn.execute('SELECT * FROM leave_requests WHERE id = ?', (lid,)))
    if not r:
        raise HTTPException(404, 'İzin kaydı bulunamadı')
    if r['status'] != 'ONAYLANDI':
        raise HTTPException(400, 'Islak imzalı form yalnızca onaylanan izne eklenir')
    path = await save_upload('hr', file)
    conn.execute('UPDATE leave_requests SET signed_file = ?, signed_name = ?, signed_at = ?, signed_by = ? WHERE id = ?',
                 (path, (file.filename or 'izin-formu')[:200], db.now(), user['id'], lid))
    event(conn, r['employee_id'], user['id'], 'Islak imzalı izin formu yüklendi', f'{r["start_date"]} – {r["end_date"]} · {file.filename}')
    return {'path': path}


@router.delete('/leaves/{lid}/signed')
def delete_signed(lid: int, user=Depends(hr_user), conn=db.DB):
    r = db.row(conn.execute('SELECT * FROM leave_requests WHERE id = ?', (lid,)))
    if not r or not r['signed_file']:
        raise HTTPException(404, 'Islak imzalı form bulunamadı')
    conn.execute('UPDATE leave_requests SET signed_file = NULL, signed_name = NULL, signed_at = NULL, signed_by = NULL WHERE id = ?', (lid,))
    event(conn, r['employee_id'], user['id'], 'Islak imzalı izin formu kaldırıldı', r['signed_name'])
    return {'ok': True}


# ---------- Kişisel › İzinlerim (her kullanıcı)

def my_employee(conn, user):
    sync_users(conn)
    e = db.row(conn.execute('SELECT id, status FROM employees WHERE user_id = ?', (user['id'],)))
    if not e:
        raise HTTPException(400, 'Personel kaydınız bulunamadı; İnsan Kaynakları ile görüşün')
    return e


@me_router.get('')
def my_leaves(user=Depends(auth.current_user), conn=db.DB):
    e = my_employee(conn, user)
    rows = _leaves(conn, 'l.employee_id = ?', (e['id'],))
    conn.execute("UPDATE leave_requests SET seen_at = ? WHERE employee_id = ? AND status != 'BEKLIYOR' AND seen_at IS NULL",
                 (db.now(), e['id']))
    year = str(date.today().year)
    used = sum(r['days'] or 0 for r in rows if r['status'] == 'ONAYLANDI' and r['kind'] == 'UCRETLI' and (r['start_date'] or '')[:4] == year)
    return {'items': rows, 'kinds': LEAVE_KINDS, 'used_paid_this_year': used}


@me_router.post('')
def request_leave(body: LeaveIn, user=Depends(auth.current_user), conn=db.DB):
    e = my_employee(conn, user)
    start, end, reason, location = _leave_fields(body)
    if start < date.today().isoformat():
        raise HTTPException(400, 'Geçmiş tarih için izin istenemez; İnsan Kaynakları ile görüşün')
    lid = conn.execute(
        '''INSERT INTO leave_requests (employee_id, requested_by, kind, req_start, req_end, reason, location, created_at)
           VALUES (?,?,?,?,?,?,?,?)''', (e['id'], user['id'], body.kind, start, end, reason, location, db.now())).lastrowid
    db.audit(conn, user['id'], 'İzin talebinde bulundu', 'leave', lid, f'{LEAVE_KINDS[body.kind]} {start}–{end}')
    return {'id': lid}


@me_router.delete('/{lid}')
def cancel_leave(lid: int, user=Depends(auth.current_user), conn=db.DB):
    e = my_employee(conn, user)
    r = db.row(conn.execute('SELECT * FROM leave_requests WHERE id = ? AND employee_id = ?', (lid, e['id'])))
    if not r:
        raise HTTPException(404, 'İzin talebi bulunamadı')
    if r['status'] != 'BEKLIYOR':
        raise HTTPException(400, 'Sonuçlanmış talep geri çekilemez; İnsan Kaynakları ile görüşün')
    conn.execute("UPDATE leave_requests SET status = 'IPTAL', decided_at = ?, seen_at = ? WHERE id = ?", (db.now(), db.now(), lid))
    return {'ok': True}


# ---------- Bildirimler (app/notifications.py)

def pending_leaves(conn):
    return _leaves(conn, "l.status = 'BEKLIYOR'")


def decided_unseen(conn, user_id):
    return _leaves(conn, "e.user_id = ? AND l.status IN ('ONAYLANDI', 'REDDEDILDI') AND l.seen_at IS NULL", (user_id,))


# ---------- Görev Formu: personel iş için fabrika dışına çıkar; yönetici onaylar, güvenlik QR kodunu okutur

class DutyReqIn(BaseModel):
    employee_ids: list[int] = []     # göreve gidecek personel (birden fazla; görev araca/göreve özel)
    destination: str
    purpose: str
    depart_at: str
    return_at: Optional[str] = None
    vehicle_plate: Optional[str] = None
    approver_id: Optional[int] = None


class DutyDecideIn(BaseModel):
    note: Optional[str] = None


def _duty_reqs(conn, where, args=()):
    rows = db.rows(conn.execute(
        f'''SELECT d.*, e.first_name || ' ' || e.last_name AS employee_name, e.title AS employee_title,
                   e.department AS employee_department, e.user_id AS employee_user_id,
                   rq.full_name AS requested_by_name, ap.full_name AS approver_name, dc.full_name AS decided_by_name
            FROM duty_requests d LEFT JOIN employees e ON e.id = d.employee_id
            LEFT JOIN users rq ON rq.id = d.requested_by
            LEFT JOIN users ap ON ap.id = d.approver_id
            LEFT JOIN users dc ON dc.id = d.decided_by
            WHERE {where} ORDER BY d.depart_at DESC, d.id DESC''', args))
    # Göreve gidecek personel (çoklu). Eski kayıtlarda duty_people boşsa employee_id'ye düşülür.
    people = {}
    if rows:
        ph = ','.join('?' * len(rows))
        for p in conn.execute(
                f'''SELECT dp.duty_id, dp.employee_id, e.first_name || ' ' || e.last_name AS name, e.title
                    FROM duty_people dp JOIN employees e ON e.id = dp.employee_id
                    WHERE dp.duty_id IN ({ph}) ORDER BY name''', [r['id'] for r in rows]):
            people.setdefault(p[0], []).append({'id': p[1], 'name': p[2], 'title': p[3]})
    for r in rows:
        r['people'] = people.get(r['id']) or ([{'id': r['employee_id'], 'name': r['employee_name'], 'title': r['employee_title']}] if r['employee_id'] else [])
        r['people_names'] = ', '.join(p['name'] for p in r['people'])
        r['pass_token'] = exitpass.make_token(conn, 'duty', r['id'], r['return_at'] or r['depart_at']) if r['status'] == 'ONAYLANDI' else None
        r['durum'] = _duty_durum(r)   # yaşam döngüsü rozeti (frontend doğrudan kullanır)
    return rows


def _duty_durum(r):
    """Görev formunun yaşam döngüsü durumu (tek anahtar): BEKLIYOR → ONAYLANDI → GOREVDE → BITTI, ayrıca REDDEDILDI / IPTAL."""
    st = r['status']
    if st == 'IPTAL':
        return 'IPTAL'
    if st == 'REDDEDILDI':
        return 'REDDEDILDI'
    if st == 'BEKLIYOR':
        return 'BEKLIYOR'
    # ONAYLANDI
    if r['returned_at']:
        return 'BITTI'
    if r['exited_at']:
        return 'GOREVDE'
    return 'ONAYLANDI'


def _can_approve_duty_reqs(user):
    """Her görev formunu onaylayabilenler: Patron / Üst Yönetim rolü ya da İK modülü yetkisi."""
    return auth.BOSS in user['roles'] or 'hr' in user['modules']


@duties_me_router.get('/staff')
def duty_staff(user=Depends(auth.current_user), conn=db.DB):
    """Görev formunda 'göreve gidecek personel' seçimi için aktif personel listesi (herkese açık; İK yetkisi gerekmez)."""
    rows = db.rows(conn.execute(
        "SELECT id, first_name || ' ' || last_name AS name, title, department FROM employees "
        "WHERE status = 'AKTIF' ORDER BY first_name, last_name"))
    return {'items': rows}


@duties_me_router.get('/vehicles')
def duty_vehicles(user=Depends(auth.current_user), conn=db.DB):
    """Görev formunda / saha araç çıkışında araç plakası seçimi için ŞU AN ŞİRKETTE BULUNAN araçlar
    (güvenlikte girişi yapılmış = vehicle_visits'te çıkışı yapılmamış plakalar). Plaka serbest metin değil,
    bu listeden seçilir. Model adı varsa Fleet/Saha araç tablosundan eklenir. Herkese açık (yetki gerekmez)."""
    rows = db.rows(conn.execute(
        """SELECT v.plate AS id, v.plate,
                  COALESCE((SELECT description FROM field_vehicles f WHERE f.plate = v.plate AND f.active = 1),
                           MAX(v.note), '') AS description
             FROM vehicle_visits v
            WHERE v.exited_at IS NULL
            GROUP BY v.plate
            ORDER BY v.plate"""))
    return {'items': rows}


@duties_me_router.get('')
def my_duty_reqs(user=Depends(auth.current_user), conn=db.DB):
    """Kişisel › Görevlerim: oluşturduğum, göreve gittiğim (ana ya da ek personel), onayıma gelen ya da KARAR VERDİĞİM formlar.
    Onaylananlar pass_token taşır."""
    uid = user['id']
    rows = _duty_reqs(conn, '''(d.requested_by = ? OR e.user_id = ? OR d.approver_id = ? OR d.decided_by = ?
                                OR EXISTS (SELECT 1 FROM duty_people dp2 JOIN employees e2 ON e2.id = dp2.employee_id
                                           WHERE dp2.duty_id = d.id AND e2.user_id = ?))''', (uid, uid, uid, uid, uid))
    conn.execute("UPDATE duty_requests SET seen_at = ? WHERE requested_by = ? AND status != 'BEKLIYOR' AND seen_at IS NULL",
                 (db.now(), user['id']))
    return {'items': rows}


@duties_me_router.post('')
def create_duty(body: DutyReqIn, user=Depends(auth.current_user), conn=db.DB):
    ids = list(dict.fromkeys(e for e in (body.employee_ids or []) if e))   # tekrarları at
    emps = db.rows(conn.execute(
        f"SELECT * FROM employees WHERE id IN ({','.join('?' * len(ids))})", ids)) if ids else []
    if not emps:
        raise HTTPException(400, 'En az bir görevli personel seçin')
    destination = (body.destination or '').strip()
    purpose = (body.purpose or '').strip()
    depart_at = (body.depart_at or '').strip()
    if not destination:
        raise HTTPException(400, 'Gidilecek yeri yazın')
    if not purpose:
        raise HTTPException(400, 'Görevin amacını yazın')
    if not depart_at:
        raise HTTPException(400, 'Çıkış zamanını girin')
    return_at = (body.return_at or '').strip() or None
    vehicle_plate = (body.vehicle_plate or '').strip() or None
    # Onaylayan = formu dolduranın yöneticisi (yoksa seçilen ilk personelin yöneticisi; o da yoksa boş → Patron/İK)
    approver_id = body.approver_id
    if not approver_id:
        me = db.row(conn.execute('SELECT manager_id FROM employees WHERE user_id = ?', (user['id'],)))
        approver_id = (me['manager_id'] if me else None) or emps[0]['manager_id']
    did = conn.execute(
        '''INSERT INTO duty_requests (employee_id, requested_by, approver_id, destination, purpose, depart_at, return_at,
                                      vehicle_plate, created_at) VALUES (?,?,?,?,?,?,?,?,?)''',
        (emps[0]['id'], user['id'], approver_id, destination[:300], purpose[:1000], depart_at, return_at,
         vehicle_plate, db.now())).lastrowid
    for e in emps:
        conn.execute('INSERT OR IGNORE INTO duty_people (duty_id, employee_id) VALUES (?,?)', (did, e['id']))
    names = ', '.join(f'{e["first_name"]} {e["last_name"]}' for e in emps)
    db.audit(conn, user['id'], 'Görev formu oluşturdu', 'duty', did, f'{names} → {destination}')
    return {'id': did}


@duties_me_router.delete('/{did}')
def cancel_duty(did: int, user=Depends(auth.current_user), conn=db.DB):
    r = db.row(conn.execute('SELECT * FROM duty_requests WHERE id = ? AND requested_by = ?', (did, user['id'])))
    if not r:
        raise HTTPException(404, 'Görev formu bulunamadı')
    if r['status'] != 'BEKLIYOR':
        raise HTTPException(400, 'Sonuçlanmış görev formu geri çekilemez')
    conn.execute("UPDATE duty_requests SET status = 'IPTAL', decided_at = ?, seen_at = ? WHERE id = ?", (db.now(), db.now(), did))
    return {'ok': True}


@duties_me_router.post('/{did}/cancel')
def cancel_duty_any(did: int, user=Depends(auth.current_user), conn=db.DB):
    """Görev iptali (onaylanmış / görevdeki formlar dahil): talebi açan, onaylayan, Patron ya da İK iptal edebilir.
    Görev bitmişse (geri dönüş kaydı var) iptal edilemez; aksi halde status='IPTAL' işaretlenir."""
    r = db.row(conn.execute('SELECT * FROM duty_requests WHERE id = ?', (did,)))
    if not r:
        raise HTTPException(404, 'Görev formu bulunamadı')
    if not (r['requested_by'] == user['id'] or r['approver_id'] == user['id'] or _can_approve_duty_reqs(user)):
        raise HTTPException(403, 'Bu görev formunu iptal etme yetkiniz yok')
    if r['returned_at']:
        raise HTTPException(400, 'Bitmiş görev formu iptal edilemez')
    conn.execute("UPDATE duty_requests SET status = 'IPTAL', decided_at = ?, seen_at = ? WHERE id = ?",
                 (db.now(), db.now(), did))
    db.audit(conn, user['id'], 'Görev formunu iptal etti', 'duty', did)
    return {'ok': True}


@duties_router.get('/pending')
def pending_duty_reqs(user=Depends(auth.current_user), conn=db.DB):
    """Onaylayacağım bekleyen görev formları (benim onayımda olanlar; Patron / İK hepsini görür)."""
    if _can_approve_duty_reqs(user):
        return {'items': _duty_reqs(conn, "d.status = 'BEKLIYOR'")}
    return {'items': _duty_reqs(conn, "d.status = 'BEKLIYOR' AND d.approver_id = ?", (user['id'],))}


def _duty_pending(conn, did, user):
    r = db.row(conn.execute('SELECT * FROM duty_requests WHERE id = ?', (did,)))
    if not r:
        raise HTTPException(404, 'Görev formu bulunamadı')
    if r['status'] != 'BEKLIYOR':
        raise HTTPException(400, 'Bu görev formu zaten sonuçlandı')
    if not (_can_approve_duty_reqs(user) or r['approver_id'] == user['id']):
        raise HTTPException(403, 'Bu görev formunu onaylama yetkiniz yok')
    return r


@duties_router.post('/{did}/approve')
def approve_duty(did: int, body: DutyDecideIn, user=Depends(auth.current_user), conn=db.DB):
    _duty_pending(conn, did, user)
    conn.execute('''UPDATE duty_requests SET status = 'ONAYLANDI', decided_by = ?, decided_at = ?, decision_note = ?,
                    seen_at = NULL WHERE id = ?''',
                 (user['id'], db.now(), (body.note or '').strip()[:1000] or None, did))
    db.audit(conn, user['id'], 'Görev formunu onayladı', 'duty', did)
    return {'ok': True}


@duties_router.post('/{did}/reject')
def reject_duty(did: int, body: DutyDecideIn, user=Depends(auth.current_user), conn=db.DB):
    _duty_pending(conn, did, user)
    note = (body.note or '').strip()
    if not note:
        raise HTTPException(400, 'Reddetme sebebini yazın')
    conn.execute('''UPDATE duty_requests SET status = 'REDDEDILDI', decided_by = ?, decided_at = ?, decision_note = ?,
                    seen_at = NULL WHERE id = ?''', (user['id'], db.now(), note[:1000], did))
    db.audit(conn, user['id'], 'Görev formunu reddetti', 'duty', did, note[:200])
    return {'ok': True}


# ---------- Görev Formu bildirimleri (app/notifications.py)

def on_leave_today(conn):
    """Bugün izinde/raporlu olan aktif personel (onaylı izinler)."""
    today = db.now()[:10]
    return db.rows(conn.execute(
        """SELECT l.id, e.first_name || ' ' || e.last_name AS name, e.title, l.kind,
                  COALESCE(l.start_date, l.req_start) AS start_date, COALESCE(l.end_date, l.req_end) AS end_date
             FROM leave_requests l JOIN employees e ON e.id = l.employee_id
            WHERE l.status = 'ONAYLANDI' AND substr(COALESCE(l.start_date, l.req_start), 1, 10) <= ?
              AND substr(COALESCE(l.end_date, l.req_end), 1, 10) >= ?
              AND (l.ended_at IS NULL OR substr(l.ended_at, 1, 10) > ?)
            ORDER BY name""", (today, today, today)))


def _time_passed(iso):
    """ISO zaman şu andan önce mi? Saat dilimli ('+03:00') değerler doğru karşılaştırılır; dilimsiz eski kayıtlar Türkiye saati sayılır."""
    from datetime import datetime, timedelta, timezone
    try:
        d = datetime.fromisoformat(iso)
    except (TypeError, ValueError):
        return True
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone(timedelta(hours=3)))
    return d <= datetime.now(timezone.utc)


def on_duty_now(conn):
    """Şu an görevde olan personel: onaylı görev formları, dönüş geçmemiş, henüz geri girmemiş. QR ile çıkış okutmuş olanlar
    (ya da saha görevi araç çıkışı) kesin; çıkış okutmadan planlı çıkış saati geçmiş olanlar da listelenir ve pending_exit=True
    ile işaretlenir ('çıkış okutmadı'). Görev araca/göreve özel olduğundan her görevdeki HER personel ayrı satır döner."""
    today = db.now()[:10]
    rows = db.rows(conn.execute(
        """SELECT d.id, e.first_name || ' ' || e.last_name AS name, e.title, u.photo,
                  d.destination, d.vehicle_plate, d.depart_at, d.return_at, d.source, d.exited_at
             FROM duty_requests d
             JOIN duty_people dp ON dp.duty_id = d.id
             JOIN employees e ON e.id = dp.employee_id
             LEFT JOIN users u ON u.id = e.user_id
            WHERE d.status = 'ONAYLANDI' AND d.returned_at IS NULL
              AND substr(d.depart_at, 1, 10) <= ?
              AND (d.return_at IS NULL OR substr(d.return_at, 1, 10) >= ?)
            ORDER BY d.depart_at DESC, name""", (today, today)))
    out = []
    for r in rows:
        exited = bool(r['exited_at']) or r['source'] == 'field'
        if not exited and not _time_passed(r['depart_at']):
            continue   # planlı çıkış saati henüz gelmedi
        r['pending_exit'] = not exited
        out.append(r)
    return out


def on_duty_groups(conn):
    """Şu an görevde olan araç/görev GRUPLARI (güvenlik kartları için): plaka + personel listesi + çıkış zamanı.
    Onaylı, geri dönmemiş gruplar (manuel görev formu + saha görevi araç çıkışı)."""
    today = db.now()[:10]
    rows = db.rows(conn.execute(
        """SELECT d.id, d.destination, d.vehicle_plate, d.depart_at, d.return_at, d.source
             FROM duty_requests d
            WHERE d.status = 'ONAYLANDI' AND d.returned_at IS NULL
              AND (d.exited_at IS NOT NULL OR d.source = 'field')
              AND substr(d.depart_at, 1, 10) <= ?
              AND (d.return_at IS NULL OR substr(d.return_at, 1, 10) >= ?)
            ORDER BY d.depart_at DESC, d.id DESC""", (today, today)))
    if not rows:
        return []
    ph = ','.join('?' * len(rows))
    people = {}
    for p in conn.execute(
            f"""SELECT dp.duty_id, e.first_name || ' ' || e.last_name AS name, e.title, u.photo
                FROM duty_people dp JOIN employees e ON e.id = dp.employee_id
                LEFT JOIN users u ON u.id = e.user_id
                WHERE dp.duty_id IN ({ph}) ORDER BY name""", [r['id'] for r in rows]):
        people.setdefault(p[0], []).append({'name': p[1], 'title': p[2], 'photo': p[3]})
    for r in rows:
        r['people'] = people.get(r['id'], [])
        r['people_names'] = ', '.join(x['name'] for x in r['people'])
    return rows


def pending_duties_for(conn, user):
    """Bu kullanıcının onayını bekleyen görev formları (approver ya da Patron / İK)."""
    if _can_approve_duty_reqs(user):
        return _duty_reqs(conn, "d.status = 'BEKLIYOR'")
    return _duty_reqs(conn, "d.status = 'BEKLIYOR' AND d.approver_id = ?", (user['id'],))


def duties_decided_unseen(conn, user_id):
    """Oluşturanın henüz görmediği sonuçlanmış görev formları."""
    return _duty_reqs(conn, "d.requested_by = ? AND d.status IN ('ONAYLANDI', 'REDDEDILDI') AND d.seen_at IS NULL", (user_id,))


# ---------- Evraklarım: personel kendi eksik özlük evrakını yükler; tamamlanana kadar kırmızı uyarı ve geri sayım
docs_router = APIRouter(prefix='/api/me/documents')
DOCS_DAYS = 5
DOCS_START_KEY = 'hr.docs_deadline_start'


def _docs_start(conn):
    """Geri sayımın başladığı an (özellik açıldığında bir kez yazılır)."""
    r = conn.execute('SELECT v FROM app_kv WHERE k = ?', (DOCS_START_KEY,)).fetchone()
    if r:
        return r[0]
    now = db.now()
    conn.execute('INSERT OR IGNORE INTO app_kv (k, v) VALUES (?, ?)', (DOCS_START_KEY, now))
    return now


def my_docs(conn, user_id):
    """Kullanıcının bağlı olduğu aktif personelin eksik zorunlu evrakı: {employee_id, missing: [(tür, ad)], deadline} | None"""
    from datetime import datetime, timedelta
    e = db.row(conn.execute("SELECT * FROM employees WHERE user_id = ? AND status = 'AKTIF'", (user_id,)))
    if not e:
        return None
    e['is_intern'] = _is_intern(conn, user_id)   # stajer/şirket dışı → zorunlu evrak muaf
    files = current_files(conn, e['id'])
    missing = [(k, FILE_KINDS[k]) for k in required_kinds(e) if k not in files]
    start = max(_docs_start(conn), e['created_at'] or '')
    deadline = (datetime.fromisoformat(start[:19]) + timedelta(days=DOCS_DAYS)).isoformat(timespec='seconds')
    return {'employee_id': e['id'], 'missing': missing, 'deadline': deadline, 'files': files, 'employee': e}


@docs_router.get('')
def my_documents(user=Depends(auth.current_user), conn=db.DB):
    d = my_docs(conn, user['id'])
    if not d:
        return {'employee': None}
    need = set(required_kinds(d['employee']))
    kinds = [{'kind': k, 'label': FILE_KINDS[k], 'required': k in need, 'contract': k in CONTRACTS,
              'file': ({'name': d['files'][k]['file_name'], 'path': d['files'][k]['path'], 'at': d['files'][k]['created_at'],
                        'approved': d['files'][k]['approved']} if k in d['files'] else None)}
             for k in FILE_KINDS if k in need or k in d['files']]
    kinds.sort(key=lambda x: (x['file'] is not None, not x['required']))
    return {'employee': {'id': d['employee_id'], 'name': f"{d['employee']['first_name']} {d['employee']['last_name']}"},
            'kinds': kinds, 'missing': len(d['missing']), 'deadline': d['deadline'] if d['missing'] else None,
            'optional': {k: v for k, v in FILE_KINDS.items() if k not in need}}


@docs_router.post('/{kind}')
async def upload_my_document(kind: str, file: UploadFile = File(...), user=Depends(auth.current_user)):
    if kind not in FILE_KINDS:
        raise HTTPException(400, 'Geçersiz evrak türü')
    path = await save_upload('hr', file)
    with db.connect() as conn:
        e = db.row(conn.execute("SELECT id FROM employees WHERE user_id = ? AND status = 'AKTIF'", (user['id'],)))
        if not e:
            raise HTTPException(400, 'Hesabınız bir personel kaydına bağlı değil')
        conn.execute('INSERT INTO employee_files (employee_id, kind, path, file_name, size, note, uploaded_by, approved, created_at) VALUES (?,?,?,?,?,?,?,0,?)',
                     (e['id'], kind, path, (file.filename or kind)[:200], None, 'Personel tarafından yüklendi (Evraklarım)', user['id'], db.now()))
        event(conn, e['id'], user['id'], f'{FILE_KINDS[kind]} yüklendi (personel · onay bekliyor)', file.filename)
    return {'ok': True, 'pending': True}


# ---------- PDKS (giriş-çıkış) entegrasyonu: Firebird'den okunur, personelle eşlenir
_PDKS_TR = str.maketrans('İIıŞşĞğÜüÖöÇç', 'iiissgguuoocc')


def _pdks_key(s):
    return ' '.join((s or '').translate(_PDKS_TR).lower().split())


def pdks_links(conn, people):
    """PDKS kart_id → employee_id. Kayıtlı eşleşmeyi döndürür; eksikleri aktif personelle ad eşleştirip kaydeder."""
    links = {r[0]: r[1] for r in conn.execute('SELECT kart_id, employee_id FROM pdks_links WHERE employee_id IS NOT NULL')}
    by_name = {}
    for e in db.rows(conn.execute("SELECT id, first_name, last_name FROM employees WHERE status = 'AKTIF'")):
        by_name.setdefault(_pdks_key(f'{e["first_name"]} {e["last_name"]}'), e['id'])
    now = db.now()
    for p in people:
        card = p['kart_id']
        if not card or card in links:
            continue
        eid = by_name.get(_pdks_key(f'{p["ad"]} {p["soyad"]}'))
        conn.execute('INSERT OR REPLACE INTO pdks_links (kart_id, employee_id, pdks_name, matched_by, updated_at) VALUES (?,?,?,?,?)',
                     (card, eid, f'{p["ad"]} {p["soyad"]}'.strip(), 'ad' if eid else None, now))
        if eid:
            links[card] = eid
    return links


@router.get('/pdks/attendance')
async def pdks_attendance(date_from: str = '', date_to: str = '', user=Depends(hr_user)):
    """Seçili dönemde personel giriş-çıkış tablosu (PDKS Firebird, salt okuma). Yön tutulmadığından ilk okuma=giriş, son=çıkış."""
    from datetime import date as _d, timedelta
    from fastapi.concurrency import run_in_threadpool
    from .. import pdks
    if not pdks.configured():
        return {'enabled': False, 'message': 'PDKS bağlantısı Program Ayarları › Entegrasyonlar’dan tanımlanmalı.'}
    today = _d.today()
    df = date_from or (today - timedelta(days=6)).isoformat()
    dt = date_to or today.isoformat()
    try:
        people = await run_in_threadpool(pdks.fetch_personnel)
        att = await run_in_threadpool(pdks.daily_attendance, df, dt)
    except Exception as e:   # noqa: BLE001
        return {'enabled': True, 'from': df, 'to': dt, 'error': pdks._friendly(e)}

    def build():
        with db.connect() as conn:
            links = pdks_links(conn, people)
            emps = {e['id']: e for e in db.rows(conn.execute(
                "SELECT id, first_name, last_name, title, department FROM employees WHERE status = 'AKTIF'"))}
        days = [(_d.fromisoformat(df) + timedelta(days=i)).isoformat() for i in range((_d.fromisoformat(dt) - _d.fromisoformat(df)).days + 1)]
        pby = {p['kart_id']: p for p in people}
        rows, seen = [], set()
        for card, byday in att.items():
            eid = links.get(card)
            seen.add(card)
            name = (f"{emps[eid]['first_name']} {emps[eid]['last_name']}" if eid in emps
                    else (f"{pby[card]['ad']} {pby[card]['soyad']}".strip() if card in pby else f'Kart {card}'))
            rows.append({'kart_id': card, 'employee_id': eid, 'name': name, 'matched': eid in emps,
                         'title': emps[eid]['title'] if eid in emps else (pby.get(card, {}).get('unvan')),
                         'days': byday})
        rows.sort(key=lambda r: (not r['matched'], _pdks_key(r['name'])))
        # Hareketi olmayan eşli personel de görünsün (devamsızlık)
        linked_eids = {r['employee_id'] for r in rows if r['employee_id']}
        for eid, e in emps.items():
            if eid not in linked_eids:
                rows.append({'kart_id': None, 'employee_id': eid, 'name': f"{e['first_name']} {e['last_name']}",
                             'matched': True, 'title': e['title'], 'days': {}})
        unmatched = [pby[c]['ad'] + ' ' + pby[c]['soyad'] for c in seen if not links.get(c)]
        return {'enabled': True, 'from': df, 'to': dt, 'days': days, 'rows': rows, 'unmatched': unmatched}
    return await run_in_threadpool(build)


@router.get('/pdks/today')
async def pdks_today(user=Depends(hr_user)):
    """Bugün içeride görünen (en az bir okuma yapmış) personel: ana sayfa kutucuğu / hızlı bakış."""
    from datetime import date as _d
    from fastapi.concurrency import run_in_threadpool
    from .. import pdks
    if not pdks.configured():
        return {'enabled': False, 'count': 0, 'people': []}
    today = _d.today().isoformat()
    try:
        people = await run_in_threadpool(pdks.fetch_personnel)
        att = await run_in_threadpool(pdks.daily_attendance, today, today)
    except Exception:   # noqa: BLE001
        return {'enabled': True, 'count': 0, 'people': [], 'error': True}

    def build():
        with db.connect() as conn:
            links = pdks_links(conn, people)
            names = {e['id']: f"{e['first_name']} {e['last_name']}" for e in db.rows(conn.execute("SELECT id, first_name, last_name FROM employees"))}
        pby = {p['kart_id']: p for p in people}
        out = []
        for card, byday in att.items():
            v = byday.get(today)
            if not v:
                continue
            eid = links.get(card)
            out.append({'name': names.get(eid) or (f"{pby[card]['ad']} {pby[card]['soyad']}".strip() if card in pby else f'Kart {card}'),
                        'giris': v['giris'], 'cikis': v['cikis']})
        out.sort(key=lambda x: x['giris'])
        return {'enabled': True, 'count': len(out), 'people': out}
    return await run_in_threadpool(build)


class PdksLinkIn(BaseModel):
    kart_id: str
    employee_id: Optional[int] = None   # None = eşleşmeyi kaldır


@router.put('/pdks/link')
def pdks_link(body: PdksLinkIn, user=Depends(hr_user), conn=db.DB):
    """PDKS kart numarasını bir personele elle bağla / bağı kaldır (otomatik ad eşleştirmesini geçersiz kılar)."""
    if not body.kart_id:
        raise HTTPException(400, 'Kart numarası gerekli')
    if body.employee_id and not conn.execute('SELECT 1 FROM employees WHERE id = ?', (body.employee_id,)).fetchone():
        raise HTTPException(404, 'Personel bulunamadı')
    conn.execute('INSERT OR REPLACE INTO pdks_links (kart_id, employee_id, pdks_name, matched_by, updated_at) VALUES (?,?,?,?,?)',
                 (body.kart_id.strip(), body.employee_id, None, 'elle' if body.employee_id else 'yok', db.now()))
    db.audit(conn, user['id'], 'PDKS kart eşleştirmesi güncellendi', 'employee', body.employee_id, f'kart {body.kart_id}')
    return {'ok': True}


# ---------- İş Başvuru Formu okuma (Claude görüntü modeli): el yazısı formdan yapılandırılmış bilgi → İK onayı
@router.post('/employees/{eid}/application/parse')
async def parse_application(eid: int, user=Depends(hr_user)):
    """Personelin yüklü İş Başvuru Formu’nu okuyup taslak bilgi döndürür (KAYDETMEZ). Claude API gerektirir."""
    from fastapi.concurrency import run_in_threadpool
    from .. import application_form, config
    with db.connect() as conn:
        f = db.row(conn.execute("SELECT path, file_name FROM employee_files WHERE employee_id = ? AND kind = 'BASVURU' ORDER BY id DESC LIMIT 1", (eid,)))
    if not f:
        raise HTTPException(400, 'Bu personelde yüklü İş Başvuru Formu yok.')
    if not application_form.available():
        raise HTTPException(503, 'Claude API tanımlı değil (Program Ayarları › Entegrasyonlar).')
    try:
        r = await run_in_threadpool(application_form.extract, config.UPLOAD_DIR / f['path'])
    except Exception as e:   # noqa: BLE001
        raise HTTPException(422, f'Form okunamadı: {type(e).__name__} · {str(e)[:150]}')
    return {'fields': r['fields'], 'labels': application_form.FIELDS, 'file_name': f['file_name'], 'tokens': r['tokens']}


class ApplicationIn(BaseModel):
    info: dict = {}


@router.put('/employees/{eid}/application')
def save_application(eid: int, body: ApplicationIn, user=Depends(hr_user), conn=db.DB):
    """İK’nın gözden geçirdiği başvuru bilgilerini kaydeder."""
    import json
    from .. import application_form
    _get(conn, eid)
    clean = {k: (str(v).strip()[:500] or None) for k, v in (body.info or {}).items() if k in application_form.FIELDS}
    conn.execute('UPDATE employees SET application_info = ? WHERE id = ?', (json.dumps(clean, ensure_ascii=False), eid))
    event(conn, eid, user['id'], 'Başvuru bilgileri güncellendi')
    return {'ok': True, 'info': clean}


# ---------- Organizasyon şeması (üstten alta bağlı kartlar)
def _org_path(conn, eid):
    """Personelin organizasyon şemasındaki en üstten kendisine kadar zinciri: [{name, title, self}] (yoksa []).."""
    node = conn.execute('SELECT id, parent_id FROM org_nodes WHERE employee_id = ? LIMIT 1', (eid,)).fetchone()
    if not node:
        return []
    chain, cid, seen = [], node[0], set()
    sql = 'SELECT o.id, o.parent_id, o.title, e.first_name, e.last_name FROM org_nodes o LEFT JOIN employees e ON e.id = o.employee_id WHERE o.id = ?'
    while cid and cid not in seen:
        seen.add(cid)
        r = db.row(conn.execute(sql, (cid,)))
        if not r:
            break
        nm = ((r['first_name'] or '') + ' ' + (r['last_name'] or '')).strip() or '—'
        chain.append({'name': nm, 'title': r['title'], 'self': r['id'] == node[0]})
        cid = r['parent_id']
    return list(reversed(chain))


def _org_tree(conn):
    rows = db.rows(conn.execute('''SELECT o.id, o.parent_id, o.employee_id, o.title, o.sort,
        e.first_name, e.last_name, e.title AS emp_title, e.status, u.photo
        FROM org_nodes o LEFT JOIN employees e ON e.id = o.employee_id LEFT JOIN users u ON u.id = e.user_id
        ORDER BY o.sort, o.id'''))
    by_parent = {}
    for r in rows:
        r['name'] = f"{r['first_name'] or ''} {r['last_name'] or ''}".strip() or '(personel seçilmedi)'
        r['children'] = []
        by_parent.setdefault(r['parent_id'], []).append(r)
    def build(pid):
        out = []
        for r in by_parent.get(pid, []):
            r['children'] = build(r['id'])
            out.append(r)
        return out
    return build(None)


class OrgNodeIn(BaseModel):
    parent_id: Optional[int] = None
    employee_id: Optional[int] = None
    title: Optional[str] = None


@router.get('/org')
def org_chart(user=Depends(hr_user), conn=db.DB):
    return {'tree': _org_tree(conn)}


@router.post('/org')
def org_add(body: OrgNodeIn, user=Depends(hr_user), conn=db.DB):
    if body.parent_id is not None and not conn.execute('SELECT 1 FROM org_nodes WHERE id = ?', (body.parent_id,)).fetchone():
        raise HTTPException(404, 'Üst kart bulunamadı')
    if body.parent_id is None and conn.execute('SELECT 1 FROM org_nodes WHERE parent_id IS NULL').fetchone():
        raise HTTPException(400, 'Şemada zaten bir en üst kart var')
    top = conn.execute('SELECT COALESCE(MAX(sort), 0) + 1 FROM org_nodes WHERE parent_id IS ?', (body.parent_id,)).fetchone()[0]
    cur = conn.execute('INSERT INTO org_nodes (parent_id, employee_id, title, sort, created_at) VALUES (?,?,?,?,?)',
                       (body.parent_id, body.employee_id, (body.title or '').strip()[:120] or None, top, db.now()))
    db.audit(conn, user['id'], 'Organizasyon şemasına kart ekledi', 'employee', body.employee_id, None)
    return {'id': cur.lastrowid, 'tree': _org_tree(conn)}


@router.put('/org/{nid}')
def org_edit(nid: int, body: OrgNodeIn, user=Depends(hr_user), conn=db.DB):
    if not conn.execute('SELECT 1 FROM org_nodes WHERE id = ?', (nid,)).fetchone():
        raise HTTPException(404, 'Kart bulunamadı')
    conn.execute('UPDATE org_nodes SET employee_id = ?, title = ? WHERE id = ?',
                 (body.employee_id, (body.title or '').strip()[:120] or None, nid))
    return {'tree': _org_tree(conn)}


@router.delete('/org/{nid}')
def org_delete(nid: int, user=Depends(hr_user), conn=db.DB):
    if not conn.execute('SELECT 1 FROM org_nodes WHERE id = ?', (nid,)).fetchone():
        raise HTTPException(404, 'Kart bulunamadı')
    conn.execute('DELETE FROM org_nodes WHERE id = ?', (nid,))   # alt kartlar CASCADE ile silinir
    db.audit(conn, user['id'], 'Organizasyon şemasından kart sildi', 'employee', None, None)
    return {'tree': _org_tree(conn)}
