"""Mastertool hesap servisi ayarları (SSH Master + FTP Masters; tarihî adı sshm). .env dosyaları içe aktarımda yüklenir; ortamdaki değer ezilmez.
Sırayla: SSHM_ENV_FILE (vars. <kök>/.env), ardından VEILOX_ENV_FILE (vars. /opt/hepgo/veilox/.env — register@hepgo.com SMTP
ayarları ve Merkez iç anahtarı VEILOX_CENTRAL_API_SECRET oradan okunur; dosya yoksa atlanır)."""
import os
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
_loaded = set()


def _load(path):
    path = Path(path)
    if path in _loaded or not path.exists():
        return
    _loaded.add(path)
    try:
        text = path.read_text(encoding='utf-8')
    except OSError:
        return
    for line in text.splitlines():
        line = line.strip()
        if line and not line.startswith('#') and '=' in line:
            k, v = line.split('=', 1)
            os.environ.setdefault(k.strip(), v.strip())


def load():
    _load(os.environ.get('SSHM_ENV_FILE', BASE / '.env'))
    _load(os.environ.get('VEILOX_ENV_FILE', '/opt/hepgo/veilox/.env'))


load()
DATA_DIR = Path(os.environ.get('SSHM_DATA_DIR', BASE / 'data'))
RELEASE_DIR = DATA_DIR / 'releases'
STATIC_DIR = BASE / 'static'
PUBLIC_URL = os.environ.get('SSHM_PUBLIC_URL', 'https://sshmasters.com').rstrip('/')
PORTAL_URL = os.environ.get('MT_PUBLIC_URL', 'https://mastertool.download').rstrip('/')
# Hesap portalı (mastertool.download) yayında mı: 1 iken ürün sitelerindeki Hesabım / doğrulama / sıfırlama / indirme portala yönlenir
# (giriş, kayıt, şifremi unuttum ürün sitesinde yerinde kalır) ve e-posta
# bağlantıları portala gider. 0 iken (DNS / tünel hazır olana dek) hesap sayfaları sshmasters.com'da çalışmaya devam eder.
PORTAL_LIVE = os.environ.get('MT_PORTAL_LIVE', '0') == '1'
SITE_URLS = {'sm': PUBLIC_URL, 'fm': os.environ.get('FTPM_PUBLIC_URL', 'https://ftpmasters.com').rstrip('/'),
             'sq': os.environ.get('SQLM_PUBLIC_URL', 'https://sqlmaster.app').rstrip('/'),
             'np': os.environ.get('NOTEPADM_PUBLIC_URL', 'https://notepadmaster.com').rstrip('/'),
             'cv': os.environ.get('CONVERTM_PUBLIC_URL', 'https://convertmaster.app').rstrip('/'), 'mt': PORTAL_URL}
# Master UI'nin kendi tanıtım sitesi (masterui.app): içerik portalın /master-ui sayfasıyla aynı kaynaktan üretilir (seo.render_masterui);
# hesap sayfaları yoktur (giriş / kayıt / Hesabım portala gider). Site kodu 'mu' = uygulama kodu.
SITE_URLS['mu'] = os.environ.get('MASTERUI_PUBLIC_URL', 'https://masterui.app').rstrip('/')
ACCOUNT_URL = PORTAL_URL if PORTAL_LIVE else PUBLIC_URL      # e-postalardaki doğrulama / sıfırlama / hesap bağlantıları
DEFAULT_SITE = os.environ.get('MT_DEFAULT_SITE', 'sm')         # tanınmayan Host (yerel erişim, testler) hangi site gibi davranır
# Google Analytics ölçüm kimlikleri (gizli değildir; yalnız tanıtım sayfalarına, ziyaretçi izin verince yüklenir — kit.js)
GA_IDS = {} if os.environ.get('MT_GA_OFF') == '1' else {
    'sm': 'G-BYC3QW5M7K', 'fm': 'G-0SW2PWQ7L6', 'sq': 'G-B86095ZLQB', 'np': 'G-3YL6GD9GWP', 'cv': 'G-TERFDLKWWQ', 'mt': 'G-7SLLGSBLGD'}
LEGAL_PROVIDER = os.environ.get('MT_LEGAL_PROVIDER', 'Skyrex Havacılık Teknoloji A.Ş.')   # gizlilik sayfasında veri sorumlusu
LEGAL_DATE = '16 Ekim 2026'
RELEASE_KEYS = {'sm': os.environ.get('SSHM_RELEASE_KEY', ''), 'fm': os.environ.get('FTPM_RELEASE_KEY', ''), 'sq': os.environ.get('SQLM_RELEASE_KEY', ''),
                'np': os.environ.get('NOTEPADM_RELEASE_KEY', ''), 'cv': os.environ.get('CONVERTM_RELEASE_KEY', ''),
                'mt': os.environ.get('MASTERTOOL_RELEASE_KEY', ''),
                # Araçlar (main.TOOLS): anahtar adı = slug'ın tiresiz büyük harfi + _RELEASE_KEY
                'ip': os.environ.get('IPTOOLS_RELEASE_KEY', ''), 'fs': os.environ.get('FILESEARCH_RELEASE_KEY', ''),
                'qp': os.environ.get('QUICKPREVIEW_RELEASE_KEY', ''), 'm3': os.environ.get('MASTER3D_RELEASE_KEY', ''),
                'sd': os.environ.get('SOCIALDOWNLOAD_RELEASE_KEY', ''),
                'mp': os.environ.get('MASTERPROCESS_RELEASE_KEY', '') or os.environ.get('MP_RELEASE_KEY', ''),
                'md': os.environ.get('MASTERDOWNLOAD_RELEASE_KEY', '') or os.environ.get('MD_RELEASE_KEY', ''),
                'vm': os.environ.get('VIDEOMASTER_RELEASE_KEY', '') or os.environ.get('VIDEOM_RELEASE_KEY', ''),
                'mu': os.environ.get('MASTERUI_RELEASE_KEY', ''),
                'mpl': os.environ.get('MASTERPLANNER_RELEASE_KEY', ''),
                'sv': os.environ.get('SIMUMAV_RELEASE_KEY', ''),   # mt = Master Tool masaüstü (başlatıcı); sv = SIMUMAV web paketi (/api/sv/web-releases)
                'mw': os.environ.get('MASTERWORLD_RELEASE_KEY', ''),
                'mm': os.environ.get('MAILMASTERS_RELEASE_KEY', '')}   # mw = MASTERWORLD web paketi (/api/mw/web-releases)
# Destek talepleri Merkez'in talep ekranına düşer: Merkez aynı sunucuda UNIX soketinde (ya da MT_MERKEZ_URL) iç anahtarla çağrılır
MERKEZ_UDS = os.environ.get('MT_MERKEZ_UDS', '/run/hepgo/merkez.sock')
MERKEZ_URL = os.environ.get('MT_MERKEZ_URL', 'http://merkez').rstrip('/')
CENTRAL_SECRET = os.environ.get('SSHM_CENTRAL_SECRET', '') or os.environ.get('VEILOX_CENTRAL_API_SECRET', '')
SALT_KEY = os.environ.get('SSHM_SALT_KEY', '') or 'sshm-dev-salt-key'   # bilinmeyen e-postaya deterministik tuz (varlık sızmasın)
SECURE_COOKIE = os.environ.get('SSHM_SECURE_COOKIE', '1') != '0'
# SIMUMAV sunucusunun sv_profiles yazımı için paylaşılan gizli (X-Simumav-Secret; simumav .env'deki SIMUMAV_MT_SHARED_SECRET ile aynı)
SIMUMAV_SHARED_SECRET = os.environ.get('SIMUMAV_MT_SHARED_SECRET', '')
SIMUMAV_SITE = os.environ.get('SIMUMAV_PUBLIC_URL', 'https://simumav.com').rstrip('/')
# MASTERWORLD (masterworld.app, docs/masterworld.md): sunucunun kaynak kaydını çektiği iç uç (/api/mw/internal/sources) için paylaşılan gizli
# (X-Masterworld-Secret; masterworld .env'deki MASTERWORLD_MT_SHARED_SECRET ile aynı) ve CORS'a izinli site kökeni
MASTERWORLD_SHARED_SECRET = os.environ.get('MASTERWORLD_MT_SHARED_SECRET', '')
MASTERWORLD_SITE = os.environ.get('MASTERWORLD_PUBLIC_URL', 'https://masterworld.app').rstrip('/')
# Mail Masters (mailmasters.app): kendi sitesinde çalışan web uygulaması; CORS'a izinli site kökeni
MAILMASTERS_SITE = os.environ.get('MAILMASTERS_PUBLIC_URL', 'https://mailmasters.app').rstrip('/')
WEB_RELEASE_MAX = 95 * 1024 * 1024   # Cloudflare tek istek sınırı altında
TOKEN_DAYS = 30            # uygulama/web oturumu: bu kadar gün kullanılmazsa düşer (her istekte uzar)
VERIFY_HOURS = 24          # e-posta doğrulama bağlantısı
RESET_MINUTES = 60         # şifre sıfırlama bağlantısı
LIBRARY_MAX = 5 * 1024 * 1024
KDF_ITER = 310_000

# ---------------- Skyrex üyelik merkezi (hesap.skyrex.com.tr; site kodu hs) ----------------
# Dört ürün (Mastertool, Hürzeka, GÖKTUNGU, HEPGO) için tek hesap + iyzico abonelik. Ayrıntı: docs/skyrex-uyelik.md
HESAP_URL = os.environ.get('HESAP_PUBLIC_URL', 'https://hesap.skyrex.com.tr').rstrip('/')
SITE_URLS['hs'] = HESAP_URL
# Satıcı (yasal sayfalar, mesafeli satış sözleşmesi, e-postalar). Telefon boşsa sayfalarda gösterilmez.
SELLER = {'unvan': os.environ.get('HESAP_SELLER_NAME', 'Skyrex Havacılık Teknoloji Anonim Şirketi'),
          'adres': os.environ.get('HESAP_SELLER_ADDRESS', 'Mustafa Kemal Mah. Dumlupınar Blv. No: 266 A İç Kapı No: 18 Çankaya / Ankara'),
          'vergi_dairesi': os.environ.get('HESAP_SELLER_TAX_OFFICE', 'Maltepe'),
          'vkn': os.environ.get('HESAP_SELLER_VKN', '7721766628'),
          'mersis': os.environ.get('HESAP_SELLER_MERSIS', '0772176662800001'),
          'sicil': os.environ.get('HESAP_SELLER_SICIL', 'Ankara Ticaret Sicili Müdürlüğü — 551220'),
          'eposta': os.environ.get('HESAP_SELLER_EMAIL', 'info@skyrex.com.tr'),
          'telefon': os.environ.get('HESAP_SELLER_PHONE', ''),
          'web': os.environ.get('HESAP_SELLER_WEB', 'https://skyrex.com.tr')}
HESAP_LEGAL_DATE = '20 Aralık 2026'
# iyzico (abonelik v2). Anahtarlar YALNIZ sunucudaki .env'de; kip: sinav (sandbox) | canli
IYZICO_API_KEY = os.environ.get('IYZICO_API_KEY', '')
IYZICO_SECRET_KEY = os.environ.get('IYZICO_SECRET_KEY', '')
IYZICO_MODE = (os.environ.get('IYZICO_MODE', 'sinav') or 'sinav').lower()
IYZICO_MERCHANT_ID = os.environ.get('IYZICO_MERCHANT_ID', '')     # bildirim imzası (X-IYZ-SIGNATURE-V3) doğrulaması için; boşsa imza denetlenmez
IYZICO_BASE = os.environ.get('IYZICO_BASE_URL', '').rstrip('/') or (
    'https://api.iyzipay.com' if IYZICO_MODE == 'canli' else 'https://sandbox-api.iyzipay.com')
# Ürünler: kod → ad, site, tek giriş dönüş adresleri (tam eşleşme) ve iç uç gizlisi (X-Uyelik-Secret; ürünün sunucusunda aynı değer)
def _csv(name, default):
    return tuple(x.strip() for x in os.environ.get(name, default).split(',') if x.strip())


def _url(name, default=''):
    """Ürün bağlayıcı / giriş adresi: yalnız http(s) (başka şema ya da bozuk değer → boş = bağlayıcı kapalı)."""
    v = os.environ.get(name, default).strip().rstrip('/')
    return v if v.startswith(('https://', 'http://')) else ''


PRODUCTS = {
    'mt': {'ad': 'Mastertool', 'site': PORTAL_URL, 'donus': (), 'secret': ''},   # aynı veritabanı: tek giriş ve iç uç gerekmez
    'hz': {'ad': 'Hürzeka', 'site': os.environ.get('HURZEKA_PUBLIC_URL', 'https://hurzeka.com').rstrip('/'),
           'donus': _csv('HURZEKA_SSO_RETURN', 'https://hurzeka.com/api/skyrex/donus'), 'secret': os.environ.get('HURZEKA_UYELIK_SECRET', '')},
    'gt': {'ad': 'Göktungu', 'site': os.environ.get('GOKTUNGU_PUBLIC_URL', 'https://goktungu.com').rstrip('/'),
           'donus': _csv('GOKTUNGU_SSO_RETURN', 'https://goktungu.com/api/genel/skyrex_donus'), 'secret': os.environ.get('GOKTUNGU_UYELIK_SECRET', '')},
    'hp': {'ad': 'Hepgo', 'site': os.environ.get('HEPGO_PUBLIC_URL', 'https://hepgo.com').rstrip('/'),
           'donus': _csv('HEPGO_SSO_RETURN', 'https://hepgo.com/api/skyrex/donus'), 'secret': os.environ.get('HEPGO_UYELIK_SECRET', '')},
}
# Bizim olmayan abonelik bildirimlerinin aktarılacağı adresler (aynı iyzico hesabıyla kendi aboneliğini yürüten sistemler)
IYZICO_RELAY_URLS = _csv('IYZICO_RELAY_URLS', '')
# Hesabım + Yönetim paneli (panel_api.py, urunler.py): ürünün kullanım özeti uçlarının kökü (ozet_url; boşsa bağlayıcı "hazır değil")
# ve Hesabım'daki "ürüne git" düğmesinin gittiği tek giriş başlangıcı (giris_url; boşsa ürünün site adresi). Adresler YALNIZ buradan okunur.
PRODUCTS['mt'] |= {'ozet_url': '', 'giris_url': ''}
PRODUCTS['hz'] |= {'ozet_url': _url('HURZEKA_OZET_URL', 'https://hurzeka.com/api/skyrex'), 'giris_url': _url('HURZEKA_GIRIS_URL', 'https://hurzeka.com/api/skyrex/giris')}
PRODUCTS['gt'] |= {'ozet_url': _url('GOKTUNGU_OZET_URL'), 'giris_url': _url('GOKTUNGU_GIRIS_URL')}
PRODUCTS['hp'] |= {'ozet_url': _url('HEPGO_OZET_URL'), 'giris_url': _url('HEPGO_GIRIS_URL')}
ADMIN_EMAILS = tuple(x.lower() for x in _csv('SSHM_ADMIN_EMAILS', ''))   # açılışta bu e-postalı AKTIF hesaplar yönetici yapılır
EVENT_DAYS = 400               # olay günlüğü (events) saklama süresi
SSO_CODE_SECONDS = 60          # tek giriş kodu: tek kullanımlık, bu kadar saniye geçerli
UNPAID_GRACE_DAYS = 7          # ödeme alınamayınca paket bu kadar gün daha açık kalır (iyzico yeniden dener), sonra Ücretsiz
