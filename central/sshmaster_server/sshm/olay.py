"""Hesap olay günlüğü (events tablosu): giriş, başarısız giriş, çıkış, indirme, tek giriş, paket / ödeme, yönetici işlemleri.
Skyrex Hesabım (kullanıcının kendi kayıtları) ve Yönetim paneli (tüm kayıtlar) buradan okur.

Kurallar:
  - yaz() isteği ASLA bozmaz: her hata yutulur ve loglanır.
  - Parola, auth_hash, belirteç, anahtar gibi gizli veri kaydedilmez; detail içinde bu adlı alanlar atılır.
  - conn verilirse kayıt çağıranın işlemine eklenir (commit'i çağıran yapar; commit=True ile hemen yazılır — hata fırlatılacak yollarda gerekir).
    conn verilmezse kısa ömürlü kendi bağlantısıyla yazar. Çağıranın açık bir yazma işlemi varken conn VERMEDEN çağırmayın (kilit beklenir)."""
import json
import logging
import re
import time

from . import db, settings

log = logging.getLogger('sshm.olay')
KINDS = ('kayit', 'dogrulama', 'giris', 'giris_hatali', 'cikis', 'sifre', 'sifre_sifirlama', 'oturum_kapat', 'urun_giris', 'indirme', 'paket', 'odeme',
         'yonetim', 'hesap')
SECRET_KEY_RE = re.compile(r'pass|parola|sifre|şifre|hash|token|belirte|secret|gizli|anahtar|kod|cookie|cerez|çerez|authorization|identity|tckn|kart|card', re.I)
DETAIL_MAX = 2000
_son_temizlik = 0.0


def istemci_ip(request):
    from . import main   # döngüsel içe aktarma olmasın: main bu modülü en sonda değil, kanca noktalarında kullanır
    return main.client_ip(request)


def cihaz(ua):
    """User-Agent → okunur kısa ad ('Chrome · Windows'). Tanınmazsa ''."""
    ua = ua or ''
    b = next((n for k, n in (('Edg/', 'Edge'), ('OPR/', 'Opera'), ('Firefox/', 'Firefox'), ('Chrome/', 'Chrome'), ('Safari/', 'Safari'),
                             ('Electron/', 'Masaüstü uygulama'), ('okhttp', 'Android uygulama'), ('CFNetwork', 'iOS uygulama'),
                             ('python', 'Betik'), ('curl', 'curl')) if k.lower() in ua.lower()), '')
    o = next((n for k, n in (('Android', 'Android'), ('iPhone', 'iPhone'), ('iPad', 'iPad'), ('Windows', 'Windows'), ('Mac OS X', 'macOS'),
                             ('Macintosh', 'macOS'), ('CrOS', 'ChromeOS'), ('Linux', 'Linux')) if k in ua), '')
    return ' · '.join(x for x in (b, o) if x)


def _temiz(d, depth=0):
    """detail sözlüğü: gizli olabilecek alan adları atılır, değerler kısaltılır (iç içe en çok 2 düzey)."""
    if isinstance(d, dict):
        if depth > 2:
            return None
        return {str(k)[:40]: _temiz(v, depth + 1) for k, v in list(d.items())[:30] if not SECRET_KEY_RE.search(str(k))}
    if isinstance(d, (list, tuple)):
        return [_temiz(v, depth + 1) for v in list(d)[:30]] if depth <= 2 else None
    if isinstance(d, str):
        return d[:300]
    if isinstance(d, (int, float, bool)) or d is None:
        return d
    return str(d)[:300]


def _insert(conn, row):
    conn.execute('INSERT INTO events (user_id, email, at, kind, product, ip, ua, device, detail, actor_id) VALUES (?,?,?,?,?,?,?,?,?,?)', row)


def yaz(conn, kind, user=None, user_id=None, email=None, request=None, product=None, device=None, detail=None, actor_id=None, commit=False):
    """Bir olay yazar. user: users satırı (id ve email oradan alınır). Dönüş: yazıldı mı. Hata fırlatmaz."""
    try:
        if kind not in KINDS:
            raise ValueError(f'bilinmeyen olay türü: {kind}')
        if user is not None:
            user_id, email = user['id'], user['email']
        ua = ((request.headers.get('user-agent') or '')[:300] if request is not None else '') or None
        ip = (istemci_ip(request) or None) if request is not None else None
        dev = (str(device)[:120] if device else '') or cihaz(ua) or None
        det = _temiz(detail) if detail else None
        det = json.dumps(det, ensure_ascii=False)[:DETAIL_MAX] if det else None
        row = (user_id, (str(email)[:254].lower() if email else None), time.time(), kind, (str(product)[:20] if product else None), ip, ua, dev, det, actor_id)
        if conn is None:
            with db.connect() as c:
                _insert(c, row)
                c.commit()
        else:
            _insert(conn, row)
            if commit:
                conn.commit()
        temizle(conn)
        return True
    except Exception:
        log.exception('olay yazılamadı (%s)', kind)
        return False


def temizle(conn=None, force=False):
    """Saklama süresi (settings.EVENT_DAYS = 400 gün) dolan olayları siler; en çok günde bir çalışır (açılışta force=True). Hata fırlatmaz."""
    global _son_temizlik
    now = time.time()
    if not force and now - _son_temizlik < 86400:
        return
    _son_temizlik = now
    try:
        own = conn is None
        c = db.connect() if own else conn
        c.execute('DELETE FROM events WHERE at < ?', (now - settings.EVENT_DAYS * 86400,))
        c.execute('DELETE FROM product_cache WHERE fetched_at < ?', (now - 30 * 86400,))
        c.execute("DELETE FROM usage_daily WHERE day < date('now', 'localtime', ?)", (f'-{settings.EVENT_DAYS} days',))
        if own:
            c.commit()
            c.close()
    except Exception:
        log.exception('olay temizliği yapılamadı')


def _json(s):
    try:
        v = json.loads(s) if s else {}
    except ValueError:
        v = {}
    return v if isinstance(v, dict) else {}


def satir(r):
    """events satırı → API biçimi (kullanıcıya dönen alanlar)."""
    return {'id': r['id'], 'at': r['at'], 'kind': r['kind'], 'product': r['product'], 'ip': r['ip'], 'ua': r['ua'], 'device': r['device'],
            'detail': _json(r['detail'])}


def like(s):
    """LIKE deseni için kaçış (ESCAPE '\\' ile kullanılır): kullanıcı metnindeki % ve _ düz karakter sayılır."""
    return '%' + str(s).replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'


def listele(conn, user_id, tur='', urun='', sayfa=1, adet=50):
    """Bir kullanıcının KENDİ olayları (yalnız user_id eşleşen satırlar). Yönetici işlem kayıtları (kind='yonetim': yöneticinin IP / tarayıcı
    bilgisini taşır) kullanıcıya DÖNMEZ; kullanıcı aynı işlemin 'hesap' / 'paket' / 'oturum_kapat' kaydını görür. Dönüş (kayıtlar, toplam)."""
    w, a = ['user_id = ?', "kind != 'yonetim'"], [user_id]
    if tur:
        w.append('kind = ?'); a.append(tur)
    if urun:
        w.append('product = ?'); a.append(urun)
    where = ' AND '.join(w)
    toplam = conn.execute(f'SELECT COUNT(*) FROM events WHERE {where}', a).fetchone()[0]
    rows = conn.execute(f'SELECT * FROM events WHERE {where} ORDER BY at DESC, id DESC LIMIT ? OFFSET ?', (*a, adet, (sayfa - 1) * adet)).fetchall()
    return [satir(r) for r in rows], toplam


def gunler(n, now=None):
    """Bugün dahil son n günün 'YYYY-AA-GG' listesi (yerel saat, eskiden yeniye)."""
    now = now or time.time()
    t = time.localtime(now)
    noon = time.mktime((t.tm_year, t.tm_mon, t.tm_mday, 12, 0, 0, 0, 0, -1))   # öğlen: yaz saati geçişinde gün kaymaz
    return [time.strftime('%Y-%m-%d', time.localtime(noon - i * 86400)) for i in range(n - 1, -1, -1)]


def seri(conn, kinds, n, user_id=None):
    """Olay türlerinin günlük sayıları: {kind: [n gün]} (gunler(n) ile aynı sırada). user_id verilirse yalnız o kullanıcı."""
    gun = gunler(n)
    ix = {g: i for i, g in enumerate(gun)}
    out = {k: [0] * n for k in kinds}
    q = (f"SELECT kind, date(at, 'unixepoch', 'localtime') d, COUNT(*) c FROM events WHERE at >= ? AND kind IN ({','.join('?' * len(kinds))})"
         + (' AND user_id = ?' if user_id is not None else '') + ' GROUP BY kind, d')
    args = [time.time() - (n + 1) * 86400, *kinds] + ([user_id] if user_id is not None else [])
    for r in conn.execute(q, args):
        if r['d'] in ix:
            out[r['kind']][ix[r['d']]] = r['c']
    return out
