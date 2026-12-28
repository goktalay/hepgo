"""Mastertool hesap veritabanı (data/sshm.db, stdlib sqlite3): tek kullanıcı hesabı, uygulama bazında lisans / kütüphane / sürüm.
Uygulama kodları: sm = SSH Master, fm = FTP Masters; oyunlar vf = VOLFAI, sv = SIMUMAV; web uygulamaları mw = MASTERWORLD, mm = Mail Masters (<kod>_profiles;
mw ayrıca canlı veri kaynak kaydı mw_sources + mw_points — docs/masterworld.md §3). Kütüphane blob'u uçtan uca şifrelidir: sunucu okuyamaz.
Eski SSH Master şeması (uygulama sütunsuz) init() içinde yerinde taşınır; mevcut veriler sm'e bağlanır."""
import os
import sqlite3
import time

from . import settings

DB_PATH = settings.DATA_DIR / 'sshm.db'


def now():
    return time.strftime('%Y-%m-%dT%H:%M:%S')


_DUZ = str.maketrans('çğıöşüâîû', 'cgiosuaiu')


def duz(s):
    """Arama için yalın biçim: Türkçe büyük/küçük harf ve aksan farkı gözetilmez (Şimşek = şimşek = simsek). SQL'de duz(sütun) olarak da çağrılır."""
    return str(s or '').replace('İ', 'i').replace('I', 'ı').lower().translate(_DUZ)


def connect():
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA journal_mode=WAL')
    conn.execute('PRAGMA foreign_keys=ON')
    conn.create_function('duz', 1, duz, deterministic=True)
    try:
        os.chmod(DB_PATH, 0o600)
    except OSError:
        pass
    return conn


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    pw_hash TEXT NOT NULL,                         -- auth_hash'in sunucu özeti (düz şifre sunucuya HİÇ gelmez)
    status TEXT NOT NULL DEFAULT 'BEKLIYOR',      -- BEKLIYOR (e-posta doğrulanmadı) | AKTIF | ASKIDA
    verified_at TEXT,
    kdf_salt TEXT NOT NULL,                        -- kütüphane şifreleme anahtarı için PBKDF2 tuzu (base64); şifre değişince yenilenir
    sync_enabled INTEGER NOT NULL DEFAULT 1,
    dl_token TEXT NOT NULL UNIQUE,                 -- kişiye özel indirme bağlantısı (/indir/<token>); yalnız aynı kullanıcı oturumuyla çalışır
    note TEXT,
    created_at TEXT NOT NULL,
    last_login TEXT,
    role TEXT NOT NULL DEFAULT 'uye',              -- uye | yonetici (Skyrex Yönetim paneli; SSHM_ADMIN_EMAILS ya da tools/yonetici.py)
    kind TEXT NOT NULL DEFAULT 'bireysel'          -- bireysel | kurumsal
);
CREATE TABLE IF NOT EXISTS sessions (
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL,                            -- web | app | sso (Master Tool ortak oturumu: cihazdaki tüm uygulamalar)
    app TEXT,                                      -- uygulama oturumunda sm | fm (web oturumunda NULL)
    parent_id INTEGER,                             -- sso'dan türetilen uygulama oturumu: ana sso oturumu (o kapanınca bu da düşer)
    device TEXT,
    app_version TEXT,
    ip TEXT,
    created_at TEXT NOT NULL,
    last_seen REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_sessions_user ON sessions(user_id);
CREATE TABLE IF NOT EXISTS tokens (                -- e-posta doğrulama / şifre sıfırlama (tek kullanımlık, özet saklanır)
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,                            -- verify | reset | newsalt (şifre değiştirme için sunucunun verdiği yeni tuz)
    token_hash TEXT NOT NULL UNIQUE,
    salt TEXT,                                     -- reset / newsalt: istemcinin yeni auth_hash'i türeteceği tuz
    expires REAL NOT NULL,
    used_at TEXT
);
CREATE TABLE IF NOT EXISTS libraries (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    app TEXT NOT NULL DEFAULT 'sm',
    version INTEGER NOT NULL,
    blob TEXT NOT NULL,
    size INTEGER NOT NULL,
    device TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY (user_id, app)
);
CREATE TABLE IF NOT EXISTS mu_devices (            -- Master UI: hesaptaki bilgisayarlar (info uçtan uca şifreli; sshm/cihaz.py)
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    did TEXT NOT NULL,
    info TEXT NOT NULL,
    seen REAL NOT NULL,
    PRIMARY KEY (user_id, did)
);
CREATE TABLE IF NOT EXISTS releases (
    id INTEGER PRIMARY KEY,
    app TEXT NOT NULL DEFAULT 'sm',
    version TEXT NOT NULL,
    setup_file TEXT NOT NULL,
    setup_size INTEGER NOT NULL,
    setup_sha256 TEXT NOT NULL,
    portable_file TEXT,
    portable_size INTEGER,
    notes TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (app, version)
);
CREATE TABLE IF NOT EXISTS release_files (        -- sürümün Windows dışı paketleri (Mac, Ubuntu, Android); main.EXTRA_FILES
    release_id INTEGER NOT NULL REFERENCES releases(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    file TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (release_id, kind)
);
CREATE TABLE IF NOT EXISTS downloads (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    release_id INTEGER REFERENCES releases(id) ON DELETE SET NULL,
    app TEXT NOT NULL DEFAULT 'sm',
    kind TEXT NOT NULL,                            -- setup | portable
    ip TEXT,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_downloads_user ON downloads(user_id);
CREATE TABLE IF NOT EXISTS user_apps (             -- uygulama bazında lisans / yetki ve senkron tercihi
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    app TEXT NOT NULL,                             -- sm | fm
    license TEXT NOT NULL DEFAULT 'AKTIF',         -- AKTIF | KAPALI (yönetici kapatır; uygulamaya giriş ve indirme kapanır)
    sync_enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, app)
);
CREATE TABLE IF NOT EXISTS vf_profiles (            -- VOLFAI (web oyunu, uygulama kodu vf): kullanıcı başına tek profil JSON'u (≤ 64 KB)
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    profile TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sv_profiles (            -- SIMUMAV (simumav.com, uygulama kodu sv): hesap servisinde görünen özet (pilot adı, uçuş, saat)
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    profile TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mw_profiles (            -- MASTERWORLD (masterworld.app, uygulama kodu mw): üyenin küre ayarları (katmanlar, görünüm …)
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    profile TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mm_profiles (            -- Mail Masters (mailmasters.app, uygulama kodu mm): üyenin ayar kaydı (posta verisi burada DEĞİL, Mail Masters sunucusunda)
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    profile TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mw_sources (             -- MASTERWORLD canlı veri kaynakları (docs/masterworld.md §3; Merkez › Mastertool › MASTERWORLD)
    id INTEGER PRIMARY KEY,
    slug TEXT NOT NULL UNIQUE,                     -- [a-z0-9-]{2,40}; Excel içe aktarma anahtarı
    category TEXT NOT NULL,                        -- air | sea | space | natural | weather | environment | camera | radio | ground | basemap | ham | infra | news
    kind TEXT NOT NULL,                            -- katman türü (aircraft, vessel, quake, camera, radio …)
    name TEXT NOT NULL,
    data_desc TEXT, endpoint TEXT, protocol TEXT, auth TEXT, push_pull TEXT, scale TEXT, license TEXT, note TEXT,
    adapter TEXT,                                  -- masterworld sunucusundaki adaptör; NULL = yalnız katalog
    params TEXT NOT NULL DEFAULT '{}',             -- adaptör parametreleri JSON (≤ 4 KB)
    api_key TEXT,                                  -- YALNIZ YAZILIR: yönetici yanıtlarında has_key; değer yalnız iç uçta (§3.3)
    key_required INTEGER NOT NULL DEFAULT 0,
    noncommercial INTEGER NOT NULL DEFAULT 0,
    attribution_required INTEGER NOT NULL DEFAULT 0,
    attribution TEXT,
    attribution_url TEXT,
    rate_per_min REAL,
    ttl_s INTEGER,
    enabled INTEGER NOT NULL DEFAULT 0,
    default_on INTEGER NOT NULL DEFAULT 0,
    sort INTEGER NOT NULL DEFAULT 100,
    origin TEXT NOT NULL DEFAULT 'manual',         -- excel | builtin | manual
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mw_points (              -- elle eklenen tekil noktalar (kamera / radyo …): adapter='points' kaynağa bağlı
    id INTEGER PRIMARY KEY,
    source_id INTEGER NOT NULL REFERENCES mw_sources(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    lat REAL NOT NULL,
    lon REAL NOT NULL,
    media_type TEXT,                               -- image | mjpeg | audio | link | NULL
    media_url TEXT,
    props TEXT NOT NULL DEFAULT '{}',              -- serbest JSON (≤ 2 KB)
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_mw_points_source ON mw_points(source_id);
CREATE TABLE IF NOT EXISTS web_releases (           -- web uygulaması paketleri (SIMUMAV / MASTERWORLD tar.gz; GitHub Actions → /api/<sv|mw>/web-releases)
    id INTEGER PRIMARY KEY,
    app TEXT NOT NULL,
    version TEXT NOT NULL,
    file TEXT NOT NULL,
    size INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    notes TEXT,
    created_at TEXT NOT NULL,
    created_by TEXT,                               -- 'release-key' | 'central'
    UNIQUE (app, version)
);
"""


# ---------------- Skyrex üyelik merkezi (docs/skyrex-uyelik.md) ----------------
UYELIK_SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (                 -- paketler: fiyat ve haklar buradan okunur (yönetici değiştirebilir); iyzico plan referansları
    key TEXT PRIMARY KEY,                          -- ucretsiz | silver | gold
    name TEXT NOT NULL,
    sort INTEGER NOT NULL DEFAULT 0,               -- büyük olan üst pakettir (yükseltme / düşürme yönü)
    monthly REAL NOT NULL DEFAULT 0,               -- KDV dahil TL / ay
    yearly REAL NOT NULL DEFAULT 0,                -- KDV dahil TL / yıl
    rights TEXT NOT NULL DEFAULT '{}',             -- ürün bazında haklar JSON (uyelik.DEFAULT_PLANS biçimi)
    active INTEGER NOT NULL DEFAULT 1,
    iyz_product TEXT,                              -- iyzico ürün referansı (tüm paketlerde aynı ürün: yükseltme aynı ürün içinde olur)
    iyz_monthly TEXT, iyz_yearly TEXT,             -- iyzico ödeme planı referansları (fiyat değişirse YENİ plan açılır)
    iyz_monthly_price REAL, iyz_yearly_price REAL, -- o referansların açıldığı fiyat (fiyat değişimini yakalamak için)
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS subscriptions (         -- kullanıcı başına tek abonelik (iyzico)
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    plan TEXT NOT NULL,
    period TEXT NOT NULL,                          -- aylik | yillik
    status TEXT NOT NULL,                          -- ACTIVE | PENDING | UNPAID | CANCELED | EXPIRED | UPGRADED
    iyz_ref TEXT UNIQUE,                           -- iyzico abonelik referansı
    iyz_next_ref TEXT,                             -- dönem sonunda devreye girecek abonelik referansı (düşürmede iyzico yenisini açarsa)
    iyz_customer TEXT,
    started_at TEXT NOT NULL,
    period_end REAL,                               -- ödenmiş dönemin bitişi (epoch); iptalde paket bu ana dek açık kalır
    unpaid_since REAL,                             -- ödeme alınamadı: bu andan UNPAID_GRACE_DAYS sonra paket kapanır
    canceled_at TEXT,
    next_plan TEXT,                                -- dönem sonunda geçilecek paket (düşürme)
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS grants (                -- ödemesiz verilen paket (geçiş dönemi, hediye, kurumsal anlaşma); bitiş anına dek geçerli
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    plan TEXT NOT NULL,
    until REAL NOT NULL,
    reason TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_grants_user ON grants(user_id);
CREATE TABLE IF NOT EXISTS billing (               -- fatura / iyzico alıcı bilgileri (yalnız ödeme yapan üyeler)
    user_id INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL, surname TEXT NOT NULL, gsm TEXT NOT NULL,
    identity TEXT NOT NULL,                        -- TCKN (gerçek kişi) ya da VKN (tüzel kişi)
    address TEXT NOT NULL, city TEXT NOT NULL, country TEXT NOT NULL DEFAULT 'Turkey',
    company TEXT, tax_office TEXT,                 -- kurumsal fatura (isteğe bağlı)
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pay_sessions (          -- ödeme formu oturumları (iyzico checkout belirteci)
    id INTEGER PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL DEFAULT 'abonelik',         -- abonelik | kart (kart güncelleme)
    plan TEXT NOT NULL, period TEXT NOT NULL, amount REAL NOT NULL,
    token TEXT NOT NULL UNIQUE,
    form TEXT,                                     -- iyzico'nun verdiği form içeriği (yalnız /odeme/form sayfasında gösterilir)
    status TEXT NOT NULL DEFAULT 'baslatildi',
    iyz_ref TEXT,
    consent_at TEXT NOT NULL, consent_ip TEXT,     -- ön bilgilendirme + mesafeli satış sözleşmesi + hemen ifa onayı (ispat kaydı)
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pay_sessions_user ON pay_sessions(user_id);
CREATE TABLE IF NOT EXISTS pay_events (            -- ödeme olay günlüğü (bildirimler, durum değişimleri); kart verisi HİÇ tutulmaz
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    kind TEXT NOT NULL,
    ref TEXT,
    body TEXT,
    at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_pay_events_ref ON pay_events(ref);
"""


# ---------------- Skyrex Hesabım + Yönetim paneli (README › Hesabım ve Yönetim paneli) ----------------
PANEL_SCHEMA = """
CREATE TABLE IF NOT EXISTS events (                -- hesap olay günlüğü (giriş, çıkış, indirme, yönetici işlemi …); 400 gün saklanır (olay.temizle)
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,   -- hesap silinince kayıt e-postayla kalır
    email TEXT,
    at REAL NOT NULL,                              -- epoch saniye
    kind TEXT NOT NULL,                            -- kayit | dogrulama | giris | giris_hatali | cikis | sifre | sifre_sifirlama | oturum_kapat |
                                                   -- urun_giris | indirme | paket | odeme | yonetim | hesap
    product TEXT,                                  -- ürün / uygulama kodu (hz, gt, hp, mt, sm …)
    ip TEXT, ua TEXT, device TEXT,
    detail TEXT,                                   -- JSON (gizli veri, parola ya da özet ASLA yazılmaz)
    actor_id INTEGER                               -- yönetici işleminde işlemi yapan yönetici
);
CREATE INDEX IF NOT EXISTS ix_events_user ON events(user_id, at);
CREATE INDEX IF NOT EXISTS ix_events_at ON events(at);
CREATE INDEX IF NOT EXISTS ix_events_kind ON events(kind, at);
CREATE TABLE IF NOT EXISTS product_cache (         -- ürün bağlayıcı yanıtı (urunler.py): son başarılı gövde; hata olursa bayat olarak sunulur
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    product TEXT NOT NULL,
    fetched_at REAL NOT NULL,
    body TEXT NOT NULL,
    PRIMARY KEY (user_id, product)
);
CREATE TABLE IF NOT EXISTS usage_daily (           -- ürün özetlerindeki günlük seri (kullanım grafikleri ve yönetim toplamları)
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    product TEXT NOT NULL,
    day TEXT NOT NULL,                             -- YYYY-MM-DD
    metric TEXT NOT NULL,
    value REAL NOT NULL,
    PRIMARY KEY (user_id, product, day, metric)
);
"""


def _cols(conn, table):
    return {r[1] for r in conn.execute(f'PRAGMA table_info({table})')}


def _migrate(conn):
    """SSH Master (v1) şemasından Mastertool şemasına: mevcut kütüphane / sürüm / indirme / oturum kayıtları sm'e bağlanır,
    kullanıcıların senkron tercihi user_apps(sm)'e taşınır. Tekrar çalıştırmak güvenlidir."""
    tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    conn.execute('PRAGMA legacy_alter_table=ON')   # RENAME diğer tablolardaki FK başvurularını eski ada çevirmesin
    if 'libraries' in tables and 'app' not in _cols(conn, 'libraries'):
        conn.executescript("""ALTER TABLE libraries RENAME TO libraries_v1;
            CREATE TABLE libraries (user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE, app TEXT NOT NULL DEFAULT 'sm',
                version INTEGER NOT NULL, blob TEXT NOT NULL, size INTEGER NOT NULL, device TEXT, updated_at TEXT NOT NULL, PRIMARY KEY (user_id, app));
            INSERT INTO libraries (user_id, app, version, blob, size, device, updated_at)
                SELECT user_id, 'sm', version, blob, size, device, updated_at FROM libraries_v1;
            DROP TABLE libraries_v1;""")
    if 'releases' in tables and 'app' not in _cols(conn, 'releases'):
        conn.execute('PRAGMA foreign_keys=OFF')   # downloads.release_id kimlikleri korunur (id aynen kopyalanır)
        conn.executescript("""ALTER TABLE releases RENAME TO releases_v1;
            CREATE TABLE releases (id INTEGER PRIMARY KEY, app TEXT NOT NULL DEFAULT 'sm', version TEXT NOT NULL, setup_file TEXT NOT NULL,
                setup_size INTEGER NOT NULL, setup_sha256 TEXT NOT NULL, portable_file TEXT, portable_size INTEGER, notes TEXT,
                created_at TEXT NOT NULL, UNIQUE (app, version));
            INSERT INTO releases (id, app, version, setup_file, setup_size, setup_sha256, portable_file, portable_size, notes, created_at)
                SELECT id, 'sm', version, setup_file, setup_size, setup_sha256, portable_file, portable_size, notes, created_at FROM releases_v1;
            DROP TABLE releases_v1;""")
        conn.execute('PRAGMA foreign_keys=ON')
    if 'sessions' in tables and 'app' not in _cols(conn, 'sessions'):
        conn.execute('ALTER TABLE sessions ADD COLUMN app TEXT')
        conn.execute("UPDATE sessions SET app = 'sm' WHERE kind = 'app'")
    if 'sessions' in tables and 'parent_id' not in _cols(conn, 'sessions'):
        conn.execute('ALTER TABLE sessions ADD COLUMN parent_id INTEGER')
    if 'downloads' in tables and 'app' not in _cols(conn, 'downloads'):
        conn.execute("ALTER TABLE downloads ADD COLUMN app TEXT NOT NULL DEFAULT 'sm'")
    conn.execute('PRAGMA legacy_alter_table=OFF')
    if 'users' in tables:   # Skyrex paneli: rol ve hesap türü (var olan hesaplar üye / bireysel olur)
        cols = _cols(conn, 'users')
        if 'role' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN role TEXT NOT NULL DEFAULT 'uye'")
        if 'kind' not in cols:
            conn.execute("ALTER TABLE users ADD COLUMN kind TEXT NOT NULL DEFAULT 'bireysel'")


def init():
    with connect() as conn:
        _migrate(conn)
        conn.executescript(SCHEMA)
        conn.executescript(UYELIK_SCHEMA)
        conn.executescript(PANEL_SCHEMA)
        # v1 kullanıcıları: SSH Master lisansı ve mevcut senkron tercihi (yalnız eksik satırlar)
        conn.execute("""INSERT OR IGNORE INTO user_apps (user_id, app, license, sync_enabled, created_at)
                        SELECT id, 'sm', 'AKTIF', sync_enabled, created_at FROM users""")
        conn.commit()


def yonetici_ata(conn, emails):
    """SSHM_ADMIN_EMAILS: listedeki e-postalara sahip AKTIF hesaplar yönetici yapılır (doğrulanmamış / askıdaki hesaba rol verilmez).
    Listeden çıkarılan hesabın rolü kendiliğinden DÜŞMEZ (tools/yonetici.py --kaldir ya da Yönetim paneli). Dönüş: yeni atanan sayısı."""
    n = 0
    for e in emails:
        n += conn.execute("UPDATE users SET role = 'yonetici' WHERE email = ? AND status = 'AKTIF' AND role != 'yonetici'", (e.strip().lower(),)).rowcount
    conn.commit()
    return n
