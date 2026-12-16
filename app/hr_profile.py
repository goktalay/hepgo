"""Aday Özeti: iş başvurularında CV'den çıkarılan bilgilerin TEK BİÇİMLİ yapısı ve dosya önizlemesi.

Her başvuruda aynı ekran gösterilir (static/js/modules/hr_profile.js). Veri employees.cv_profile içinde JSON olarak durur;
ekler (örnek çalışma, ön yazı, sertifika…) employee_app_files tablosundadır. Word / ODT gibi tarayıcının gösteremediği
dosyalar önizleme için LibreOffice ile bir kez PDF'e çevrilir (data/cache/hrprev)."""
import hashlib
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import config

# Tek satırlık alanlar (anahtar → başlık)
SCALARS = {
    'headline': 'Meslek / ünvan', 'kind': 'Başvuru türü', 'position': 'Başvurduğu pozisyon', 'summary': 'Özet',
    'birth_date': 'Doğum tarihi', 'birth_place': 'Doğum yeri', 'city': 'Yaşadığı şehir', 'phone': 'Telefon', 'email': 'E-posta',
    'linkedin': 'LinkedIn', 'website': 'Web / GitHub', 'military': 'Askerlik', 'driving': 'Ehliyet', 'marital': 'Medeni durum',
    'availability': 'Başlayabileceği tarih / dönem', 'salary_expectation': 'Ücret beklentisi', 'cover_letter': 'Ön yazı (e-posta metni)',
    'notes': 'Notlar',
}
LONG = {'summary': 2000, 'cover_letter': 8000, 'notes': 2000}
# Satır satır bölümler (anahtar → (başlık, [(alan, başlık)]))
LISTS = {
    'education': ('Eğitim', [('school', 'Okul'), ('department', 'Bölüm'), ('degree', 'Derece'), ('start', 'Başlangıç'), ('end', 'Bitiş'), ('gpa', 'Ortalama'), ('note', 'Not')]),
    'experience': ('Deneyim', [('company', 'Kurum'), ('title', 'Görev'), ('start', 'Başlangıç'), ('end', 'Bitiş'), ('location', 'Yer'), ('description', 'Açıklama')]),
    'projects': ('Projeler', [('name', 'Proje'), ('role', 'Rol'), ('year', 'Yıl'), ('description', 'Açıklama')]),
    'skills': ('Yetkinlikler', [('group', 'Alan'), ('items', 'Beceriler')]),
    'languages': ('Yabancı diller', [('name', 'Dil'), ('level', 'Düzey')]),
    'certificates': ('Sertifika ve eğitimler', [('name', 'Belge'), ('issuer', 'Veren'), ('year', 'Yıl')]),
    'references': ('Referanslar', [('name', 'Ad soyad'), ('title', 'Görev'), ('company', 'Kurum'), ('phone', 'Telefon'), ('email', 'E-posta')]),
    'works': ('Örnek çalışmalar', [('title', 'Başlık'), ('description', 'Açıklama'), ('file', 'Dosya'), ('url', 'Bağlantı')]),
}
MAIL = ('from', 'date', 'subject', 'mailbox')
FILE_KINDS = {'work': 'Örnek çalışma / portfolyo', 'cover_letter': 'Ön yazı', 'certificate': 'Sertifika', 'transcript': 'Transkript',
              'form': 'Başvuru formu', 'photo': 'Fotoğraf', 'other': 'Diğer'}
MAX_ROWS = 40


def _s(v, n=400):
    return (str(v).strip()[:n] or None) if v not in (None, '') else None


def clean(data):
    """Dışarıdan gelen özeti şemaya indirger (bilinmeyen anahtarlar atılır, uzunluklar sınırlanır)."""
    data = data if isinstance(data, dict) else {}
    out = {}
    for k in SCALARS:
        v = _s(data.get(k), LONG.get(k, 300))
        if v:
            out[k] = v
    for k, (_t, fields) in LISTS.items():
        rows = []
        for r in (data.get(k) or [])[:MAX_ROWS]:
            if not isinstance(r, dict):
                continue
            row = {f: _s(r.get(f), 1500 if f in ('description', 'items', 'note') else 300) for f, _ in fields}
            row = {f: v for f, v in row.items() if v}
            if row:
                rows.append(row)
        if rows:
            out[k] = rows
    mail = data.get('mail') if isinstance(data.get('mail'), dict) else {}
    mail = {f: _s(mail.get(f), 300) for f in MAIL}
    mail = {f: v for f, v in mail.items() if v}
    if mail:
        out['mail'] = mail
    return out


def schema():
    return {'scalars': SCALARS, 'lists': {k: {'title': t, 'fields': f} for k, (t, f) in LISTS.items()}, 'file_kinds': FILE_KINDS}


INLINE = {'.pdf', '.jpg', '.jpeg', '.png', '.webp'}
CONVERT = {'.doc', '.docx', '.odt', '.rtf', '.txt'}


def preview_pdf(rel):
    """'hr/<ad>' dosyasının önizleme PDF'i (yol). PDF ise kendisi; Word/ODT/RTF/TXT ise LibreOffice ile çevrilmiş kopya.
    Çevrilemiyorsa None."""
    src = (config.UPLOAD_DIR / rel).resolve()
    if not src.is_file() or config.UPLOAD_DIR.resolve() not in src.parents:
        return None
    ext = src.suffix.lower()
    if ext == '.pdf':
        return src
    if ext not in CONVERT:
        return None
    cache = config.DATA_DIR / 'cache' / 'hrprev'
    cache.mkdir(parents=True, exist_ok=True)
    out = cache / (hashlib.sha256(f'{rel}:{src.stat().st_size}'.encode()).hexdigest()[:24] + '.pdf')
    if out.is_file():
        return out
    exe = shutil.which('soffice') or shutil.which('libreoffice')
    if not exe:
        return None
    with tempfile.TemporaryDirectory() as t:
        try:   # ayrı profil dizini: eşzamanlı çevirmeler ve servis kullanıcısının ev dizini sorun olmasın
            subprocess.run([exe, f'-env:UserInstallation=file://{t}/prof', '--headless', '--convert-to', 'pdf', '--outdir', t, str(src)],
                           capture_output=True, timeout=90, check=True)
        except Exception:   # noqa: BLE001
            return None
        made = Path(t) / (src.stem + '.pdf')
        if not made.is_file():
            return None
        shutil.move(str(made), out)
    return out
