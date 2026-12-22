"""Skyrex hesabı ↔ HEPGO: tek oturum açma (hepgo.com) ve Skyrex hesap merkezinin çağırdığı özet uçları — docs/skyrex-uyelik.md › HEPGO.

Giriş:  GET /api/skyrex/giris[?firma=] → state çerezi + hesap.skyrex.com.tr/sso/yetki → GET /api/skyrex/donus?kod=&durum= → kod takası →
        hedef firma (firma parametresi · e-postanın yöneticisi olduğu firma · seçim · "firma adresinizi yazın") → 60 sn geçerli, tek
        kullanımlık BİLET → https://<firma>/api/auth/skyrex?bilet=… Firma bileti yerel soketten POST /api/skyrex/ic/bilet ile sorar.
        Bilet imzalı değil, burada bellekte tutulan rastgele bir değerdir: firmalara anahtar dağıtmak gerekmez (otomatik açılan firmaların
        .env'inde federasyon anahtarı yoktur), bilet tek yerde yakılır ve içinde kimlik taşımaz.
Özet:   /api/skyrex/ozet · yonetim/ozet|bekleyen|onay|firmalar|kayitlar — başlıklar X-Uyelik-Urun: hp + X-Uyelik-Secret (HEPGO_UYELIK_SECRET).
        Firma sayıları her firmanın yerel soketindeki GET /api/skyrex/firma-ozet ucundan toplanır (tek kullanımlık iç jeton; firma onu
        POST /api/skyrex/ic/jeton ile bize doğrulatır). Firma veritabanına buradan ERİŞİLMEZ; iş verisi içeriği hiçbir uçta dönmez.
İç uçlar (/api/skyrex/ic/*) yalnız yerel soketten yanıt verir: tünelden (Cloudflare) gelen istek 404 alır.
HEPGO_UYELIK_SECRET tanımsızsa giriş de özet uçları da kapalıdır (404 / düğme görünmez).
"""
import hashlib
import hmac
import http.client
import json
import os
import re
import secrets
import socket
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, wait

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

from . import db, provision, settings
settings.load()

router = APIRouter()
URUN = 'hp'
SECRET = os.environ.get('HEPGO_UYELIK_SECRET', '')
SKYREX_URL = os.environ.get('VEILOX_SKYREX_URL', 'https://hesap.skyrex.com.tr').rstrip('/')
# Merkezde KAYITLI dönüş adresi (settings.PRODUCTS['hp']['donus'] ile birebir aynı olmalı). State çerezi bu adresin host'unda yazılır.
DONUS = os.environ.get('VEILOX_SKYREX_DONUS', 'https://www.hepgo.com/api/skyrex/donus').strip()
FIRM_BASE = os.environ.get('VEILOX_CF_BASE', 'hepgo.com').strip().lower() or 'hepgo.com'
# Soketi kayıtta olmayan (elle kurulmuş) firmalar: "slug=/yol.sock,slug2=/yol2.sock"
SOKETLER = dict(x.strip().split('=', 1) for x in os.environ.get('VEILOX_SKYREX_SOCKETS', '').split(',') if '=' in x)

STATE_S, SECIM_S, BILET_S, IC_S = 600, 300, 60, 20
ONBELLEK_S = 60           # firma özetleri (bellek içi)
FIRMA_TIMEOUT = 2.5       # firma başına
TOPLAM_TIMEOUT = 4.5      # bir isteğin tüm firmaları beklediği en uzun süre (merkez bağlayıcısı 6 sn bekler)
GUN = 90
YANLIS = (20, 900)        # IP başına yanlış gizli denemesi / pencere (sn); aşılınca doğru gizli de 429 alır
_TUNEL_BASLIK = ('cf-connecting-ip', 'cf-ray', 'cf-visitor', 'cdn-loop', 'x-forwarded-for', 'x-forwarded-proto', 'x-real-ip')
_FIRMA_RE = re.compile(r'^[a-z0-9]([a-z0-9.-]{0,118}[a-z0-9])?$')

_kilit = threading.Lock()
_biletler = {}     # sha256(bilet) → {slug, host, kimlik, exp}
_secimler = {}     # jeton → {kimlik, adim, firmalar, exp}
_ic = {}           # iç jeton → {slug, host, exp}
_onbellek = {}     # (slug, email, sonra, limit) → (an, veri|None)
_yanlis = {}       # ip → [zamanlar]
_hiz = {}          # (ad, ip) → [zamanlar]
_havuz = ThreadPoolExecutor(max_workers=8, thread_name_prefix='skyrex-ozet')


def etkin():
    return bool(SECRET and SKYREX_URL.startswith(('https://', 'http://')) and DONUS.startswith(('https://', 'http://')))


SCHEMA = """
CREATE TABLE IF NOT EXISTS skyrex_links (      -- Skyrex hesabıyla giriş yapmış üyeler (özetteki paket sınırı için son bilinen hak)
    skyrex_id INTEGER PRIMARY KEY,
    email     TEXT NOT NULL,
    name      TEXT DEFAULT '',
    paket     TEXT DEFAULT '',
    hak       TEXT DEFAULT '{}',
    first_at  REAL NOT NULL,
    last_at   REAL NOT NULL
);
"""


def init():
    with db.connect() as conn:
        conn.executescript(SCHEMA)
        conn.commit()


# ---------------- yardımcılar ----------------
def _ip(request):
    return request.headers.get('cf-connecting-ip') or (request.client.host if request.client else '?')


def _https(request):
    return request.headers.get('x-forwarded-proto', '').split(',')[0].strip().lower() == 'https' or request.url.scheme == 'https'


def _host(request):
    return (request.headers.get('host') or '').strip().lower()


def _sinirla(ad, ip, limit, pencere):
    now = time.time()
    with _kilit:
        if len(_hiz) > 20000:
            _hiz.clear()
        z = _hiz[(ad, ip)] = [t for t in _hiz.get((ad, ip), []) if now - t < pencere]
        if len(z) >= limit:
            return False
        z.append(now)
    return True


def _epoch(s):
    if not s:
        return None
    try:
        return time.mktime(time.strptime(str(s)[:19], '%Y-%m-%dT%H:%M:%S'))
    except ValueError:
        return None


def _firm_url(c):
    return (c.get('url') or '').strip().rstrip('/') or f"https://{c['slug']}.{FIRM_BASE}"


def _firm_host(c):
    return (urllib.parse.urlsplit(_firm_url(c)).hostname or '').lower()


def _firma_bul(conn, raw):
    """Firma adresi (slug · slug.hepgo.com · kendi alan adı) → firma satırı. /api/public/firm-lookup ile aynı kural."""
    raw = (raw or '').strip().lower().split('://', 1)[-1].split('/', 1)[0].split('?', 1)[0]
    if not raw or not _FIRMA_RE.match(raw):
        return None
    slug = raw[:-len(FIRM_BASE) - 1] if raw.endswith('.' + FIRM_BASE) else (raw if '.' not in raw else None)
    c = db.row(conn, 'SELECT * FROM companies WHERE slug=?', (provision.slugify(slug),)) if slug else None
    if not c:
        for r in db.rows(conn, "SELECT * FROM companies WHERE url != ''"):
            host = (r['url'] or '').split('://', 1)[-1].split('/', 1)[0].lower()
            if host and host in (raw, 'www.' + raw):
                return r
    return c


_BEKLEYEN = ('pending', 'approved', 'provisioning')


def _durum_kodu(c):
    st = c.get('status')
    return None if st == 'active' else 'bekliyor' if st in _BEKLEYEN else 'kullanilamiyor'


def _durum(c):
    st = c.get('status')
    return {'active': 'aktif', 'suspended': 'askida', 'offline': 'cevrimdisi', 'error': 'hata'}.get(st, 'bekliyor' if st in _BEKLEYEN else str(st or ''))


def _temizle(d, now):
    for k in [k for k, v in d.items() if v['exp'] < now]:
        d.pop(k, None)
    if len(d) > 5000:
        d.clear()


# ---------------- tek oturum açma ----------------
def _cerez_adi(request, ad):
    """HTTPS'te __Host- öneki: çerez yalnız bu host'a aittir, alt alan adları (firma siteleri) aynı adla çerez yazıp üzerine çıkamaz."""
    return f'__Host-{ad}' if _https(request) else ad


def _cerez_yaz(resp, request, ad, deger, sure):
    resp.set_cookie(_cerez_adi(request, ad), deger, max_age=sure, httponly=True, samesite='lax', secure=_https(request), path='/')


def _cerez_sil(resp, request, ad):
    resp.delete_cookie(_cerez_adi(request, ad), path='/', secure=_https(request), httponly=True, samesite='lax')


def _git(url):
    return RedirectResponse(url, status_code=302, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})


def _sayfa(request, kod):
    r = _git(f'/giris?skyrex={kod}')
    _cerez_sil(r, request, 'hp_sso')
    return r


def _yanit_oku(r, sinir=64 * 1024):
    raw = r.read(sinir + 1)
    if len(raw) > sinir:
        raise ValueError('yanıt çok büyük')
    return json.loads(raw)


class _Yonlenme(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):   # gizli başlık yalnız ayardaki adrese gider
        return None


KOD_OPEN = urllib.request.build_opener(_Yonlenme).open   # testler değiştirir


def _kod_tak(kod):
    """Tek kullanımlık kodu merkezde kimliğe çevirir: {id, email, name, paket, hak} ya da None."""
    req = urllib.request.Request(SKYREX_URL + '/api/uyelik/ic/kod', data=json.dumps({'kod': kod}).encode(), method='POST',
                                 headers={'Content-Type': 'application/json', 'Accept': 'application/json', 'User-Agent': 'hepgo-skyrex',
                                          'X-Uyelik-Urun': URUN, 'X-Uyelik-Secret': SECRET})
    try:
        with KOD_OPEN(req, timeout=8) as r:
            if not 200 <= r.status < 300:
                return None
            b = _yanit_oku(r)
        u = b['user']
        sid, email = u['id'], str(u['email']).strip().lower()
        if not isinstance(sid, int) or isinstance(sid, bool) or sid <= 0 or '@' not in email or len(email) > 254:
            return None
        paket = b.get('paket') if isinstance(b.get('paket'), dict) else {}
        hak = b.get('hak') if isinstance(b.get('hak'), dict) else {}
        return {'id': sid, 'email': email, 'name': str(u.get('name') or '')[:120], 'paket': str(paket.get('name') or '')[:60],
                'hak': {'sirket': bool(hak.get('sirket')), 'kullanici': int(hak.get('kullanici') or 0)}}
    except Exception:   # noqa: BLE001 — ağ / biçim hatası: giriş yapılmaz, ayrıntı sızmaz
        return None


def _bag_yaz(k):
    try:
        with db.connect() as conn:
            now = time.time()
            conn.execute('INSERT INTO skyrex_links (skyrex_id, email, name, paket, hak, first_at, last_at) VALUES (?,?,?,?,?,?,?) '
                         'ON CONFLICT(skyrex_id) DO UPDATE SET email=excluded.email, name=excluded.name, paket=excluded.paket, '
                         'hak=excluded.hak, last_at=excluded.last_at',
                         (k['id'], k['email'], k['name'], k['paket'], json.dumps(k['hak']), now, now))
            conn.commit()
    except Exception:   # noqa: BLE001 — bağ kaydı yazılamasa da giriş sürer
        pass


def _bilet_adresi(c, k):
    """Firma için tek kullanımlık bilet üretir; tarayıcının gideceği adresi döner."""
    bilet = secrets.token_urlsafe(32)
    now = time.time()
    with _kilit:
        _temizle(_biletler, now)
        _biletler[hashlib.sha256(bilet.encode()).hexdigest()] = {'slug': c['slug'], 'host': _firm_host(c), 'kimlik': k, 'exp': now + BILET_S}
    return f'{_firm_url(c)}/api/auth/skyrex?' + urllib.parse.urlencode({'bilet': bilet})


@router.get('/api/skyrex/giris')
def giris(request: Request, firma: str = '', y: str = ''):
    if not etkin():
        return _git('/giris?skyrex=kapali')
    firma = firma.strip().lower()[:120]
    if not _FIRMA_RE.match(firma):
        firma = ''
    d = urllib.parse.urlsplit(DONUS)
    if _host(request) != d.netloc.lower() and not y:   # çerez dönüş adresinin host'unda yazılmalı (hepgo.com ↔ www.hepgo.com)
        return _git(f'{d.scheme}://{d.netloc}/api/skyrex/giris?' + urllib.parse.urlencode({'firma': firma, 'y': '1'}))
    if not _sinirla('giris', _ip(request), 30, 600):
        return _sayfa(request, 'cok')
    state = secrets.token_urlsafe(24)
    r = _git(f'{SKYREX_URL}/sso/yetki?' + urllib.parse.urlencode({'urun': URUN, 'donus': DONUS, 'durum': state}))
    _cerez_yaz(r, request, 'hp_sso', f'{state}|{firma}', STATE_S)
    return r


@router.get('/api/skyrex/donus')
def donus(request: Request, kod: str = '', durum: str = ''):
    cerez = request.cookies.get(_cerez_adi(request, 'hp_sso')) or ''
    state, _, firma = cerez.partition('|')
    if not etkin():
        return _sayfa(request, 'kapali')
    if not _sinirla('donus', _ip(request), 30, 600):
        return _sayfa(request, 'cok')
    if not state or not durum or not hmac.compare_digest(state.encode(), durum.encode()) or not 10 <= len(kod) <= 200:
        return _sayfa(request, 'hata')
    k = _kod_tak(kod)
    if not k:
        return _sayfa(request, 'hata')
    _bag_yaz(k)
    with db.connect() as conn:
        if firma:   # 1) firma giriş ekranından gelindi
            c = _firma_bul(conn, firma)
            if not c:
                return _sayfa(request, 'firma_yok')
            if _durum_kodu(c):
                return _sayfa(request, _durum_kodu(c))
            r = _git(_bilet_adresi(c, k))
            _cerez_sil(r, request, 'hp_sso')
            return r
        benim = db.rows(conn, 'SELECT * FROM companies WHERE lower(master_username)=? ORDER BY id', (k['email'],))
    aktif = [c for c in benim if c['status'] == 'active']
    if len(aktif) == 1:   # 2) yöneticisi olduğu tek firma
        r = _git(_bilet_adresi(aktif[0], k))
        _cerez_sil(r, request, 'hp_sso')
        return r
    if not aktif and any(c['status'] in _BEKLEYEN for c in benim):
        return _sayfa(request, 'bekliyor')
    # birden çok firma → seçim; hiç yok → "firma adresinizi yazın" (çalışanlar) — kimlik kısa süreli, bellekte, çerez jetonuyla
    jeton = secrets.token_urlsafe(24)
    adim = 'sec' if aktif else 'adres'
    with _kilit:
        _temizle(_secimler, time.time())
        _secimler[jeton] = {'kimlik': k, 'adim': adim, 'firmalar': [c['slug'] for c in aktif], 'exp': time.time() + SECIM_S}
    r = _git(f'/giris?skyrex={adim}')
    _cerez_sil(r, request, 'hp_sso')
    _cerez_yaz(r, request, 'hp_sso_k', jeton, SECIM_S)
    return r


def _secim(request):
    s = _secimler.get(request.cookies.get(_cerez_adi(request, 'hp_sso_k')) or '')
    return s if s and s['exp'] >= time.time() else None


@router.get('/api/skyrex/durum')
def durum(request: Request):
    """Seçim / adres adımı için sayfanın okuduğu durum (kimlik sunucuda; sayfaya yalnız kendi e-postası ve kendi firmaları gider)."""
    s = _secim(request)
    if not s:
        raise HTTPException(404, 'Giriş oturumunun süresi doldu. Lütfen yeniden deneyin.')
    firmalar = []
    if s['firmalar']:
        with db.connect() as conn:
            for slug in s['firmalar']:
                c = db.row(conn, "SELECT slug, name, url FROM companies WHERE slug=? AND status='active'", (slug,))
                if c:
                    firmalar.append({'slug': c['slug'], 'ad': c['name'], 'adres': _firm_host(c)})
    return {'adim': s['adim'], 'email': s['kimlik']['email'], 'firmalar': firmalar}


@router.post('/api/skyrex/sec')
async def sec(request: Request):
    """Seçilen / adresi yazılan firma için bilet. Çerez SameSite=Lax: başka siteden gönderilen POST'ta çerez gelmez."""
    s = _secim(request)
    if not s:
        raise HTTPException(404, 'Giriş oturumunun süresi doldu. Lütfen yeniden deneyin.')
    try:
        b = await request.json()
        firma = str(b.get('firma') or '') if isinstance(b, dict) else ''
    except ValueError:
        firma = ''
    if not _sinirla('sec', _ip(request), 30, 600):
        raise HTTPException(429, 'Çok fazla deneme. Biraz sonra tekrar deneyin.')
    with db.connect() as conn:
        c = _firma_bul(conn, firma)
    if s['adim'] == 'sec' and (not c or c['slug'] not in s['firmalar']):
        raise HTTPException(400, 'Listeden bir firma seçin.')
    if not c:
        raise HTTPException(404, 'Bu adreste kayıtlı bir firma bulunamadı. Adresi kontrol edin.')
    kod = _durum_kodu(c)
    if kod:
        raise HTTPException(409, 'Bu firmanın kurulumu henüz tamamlanmadı.' if kod == 'bekliyor' else 'Bu firma hesabı şu an kullanılamıyor.')
    with _kilit:
        _secimler.pop(request.cookies.get(_cerez_adi(request, 'hp_sso_k')) or '', None)
    r = JSONResponse({'url': _bilet_adresi(c, s['kimlik'])}, headers={'Cache-Control': 'no-store'})
    _cerez_sil(r, request, 'hp_sso_k')
    return r


# ---------------- iç uçlar (yalnız yerel soket; firma uygulaması çağırır) ----------------
def _yerel(request):
    return not any(h in request.headers for h in _TUNEL_BASLIK)


async def _ic_govde(request):
    if not _yerel(request):
        raise HTTPException(404, 'Bulunamadı')
    try:
        b = await request.json()
    except ValueError:
        b = None
    return b if isinstance(b, dict) else {}


def _eslesir(kayit, b):
    firma, adres = str(b.get('firma') or '').strip().lower(), str(b.get('adres') or '').strip().lower()
    return bool((firma and firma == kayit['slug']) or (adres and adres == kayit['host']))


@router.post('/api/skyrex/ic/bilet')
async def ic_bilet(request: Request):
    """Firma, tarayıcının getirdiği bileti sorar. Bilet İLK soruşta yakılır (yanlış firma sorsa bile); firma eşleşmezse kimlik dönmez."""
    b = await _ic_govde(request)
    with _kilit:
        kayit = _biletler.pop(hashlib.sha256(str(b.get('bilet') or '').encode()).hexdigest(), None)
    if not kayit or kayit['exp'] < time.time() or not _eslesir(kayit, b):
        return {'ok': False}
    k = kayit['kimlik']
    return {'ok': True, 'email': k['email'], 'skyrex_id': k['id'], 'name': k['name'], 'paket': k['paket'], 'hak': k['hak']}


@router.post('/api/skyrex/ic/jeton')
async def ic_jeton(request: Request):
    """Firma, özet isteğindeki iç jetonu sorar (bizim az önce ve bu firma için ürettiğimiz tek kullanımlık değer mi?)."""
    b = await _ic_govde(request)
    with _kilit:
        kayit = _ic.pop(str(b.get('jeton') or ''), None)
    return {'ok': bool(kayit and kayit['exp'] >= time.time() and _eslesir(kayit, b))}


# ---------------- firma özetleri (yerel soket) ----------------
class _UDS(http.client.HTTPConnection):
    def __init__(self, yol, timeout):
        super().__init__('firma', timeout=timeout)
        self._yol = yol

    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        s.connect(self._yol)
        self.sock = s


def _soket(c):
    return SOKETLER.get(c['slug']) or c.get('socket') or str(provision.SOCK_DIR / f"{c['slug']}.sock")


def _firma_cagir(c, params):
    """Firmanın özet ucu → sözlük; soketi yoksa / yanıt vermezse None."""
    yol = _soket(c)
    if not os.path.exists(yol):
        return None
    jeton = secrets.token_urlsafe(24)
    now = time.time()
    with _kilit:
        _temizle(_ic, now)
        _ic[jeton] = {'slug': c['slug'], 'host': _firm_host(c), 'exp': now + IC_S}
    conn = _UDS(yol, FIRMA_TIMEOUT)
    try:
        conn.request('GET', '/api/skyrex/firma-ozet?' + urllib.parse.urlencode(params), headers={'X-Hepgo-Ic': jeton, 'Accept': 'application/json'})
        r = conn.getresponse()
        if r.status != 200:
            return None
        d = _yanit_oku(r, 512 * 1024)
        return d if isinstance(d, dict) else None
    except Exception:   # noqa: BLE001 — erişilemeyen firma atlanır
        return None
    finally:
        conn.close()
        with _kilit:
            _ic.pop(jeton, None)


def _firma_ozet(c, email='', sonra=0, limit=50):
    key = (c['slug'], email, sonra, limit)
    hit = _onbellek.get(key)
    if hit and time.time() - hit[0] < ONBELLEK_S:
        return hit[1]
    d = _firma_cagir(c, {k: v for k, v in (('email', email), ('sonra', sonra), ('limit', limit)) if v})
    with _kilit:
        if len(_onbellek) > 4000:
            _onbellek.clear()
        _onbellek[key] = (time.time(), d)
    return d


def _topla(firmalar, email='', sonra=0, limit=50):
    """Firma özetleri koşut toplanır. Dönüş: ({slug: özet}, [yanıt vermeyen slug'lar]). Süre dolunca bekleyenler eksik sayılır."""
    isler = {_havuz.submit(_firma_ozet, c, email, sonra, limit): c['slug'] for c in firmalar}
    wait(isler, timeout=TOPLAM_TIMEOUT)
    out, eksik = {}, []
    for f, slug in isler.items():
        d = f.result() if f.done() and not f.exception() else None
        if d is None:
            eksik.append(slug)
        else:
            out[slug] = d
    return out, sorted(eksik)


def _calisan(conn):
    return db.rows(conn, "SELECT * FROM companies WHERE status='active' AND mode != 'offline' ORDER BY id")


def _n(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else 0


def _gunler():
    t = time.time()
    return [time.strftime('%Y-%m-%d', time.localtime(t - i * 86400)) for i in range(GUN - 1, -1, -1)]


def _seri_topla(ozetler, ekler=()):
    """Firmaların günlük giriş dizilerini güne göre toplar (firma saatleri aynı sunucuda aynıdır; gün uyuşmazsa o gün atlanır)."""
    gun = _gunler()
    ix = {g: i for i, g in enumerate(gun)}
    giris, hatali = [0] * GUN, [0] * GUN
    for o in ozetler:
        s = o.get('seri') if isinstance(o.get('seri'), dict) else {}
        g = s.get('gun') if isinstance(s.get('gun'), list) else []
        for hedef, ad in ((giris, 'giris'), (hatali, 'giris_hatali')):
            veri = s.get(ad) if isinstance(s.get(ad), list) else []
            for i, d in enumerate(g[:len(veri)]):
                if d in ix:
                    hedef[ix[d]] += int(_n(veri[i]))
    diziler = [{'k': 'giris', 'ad': 'Girişler', 'birim': 'adet', 'veri': giris},
               {'k': 'giris_hatali', 'ad': 'Başarısız girişler', 'birim': 'adet', 'veri': hatali}]
    for k, ad, sayim in ekler:
        diziler.append({'k': k, 'ad': ad, 'birim': 'adet', 'veri': [sayim.get(g, 0) for g in gun]})
    return {'gun': gun, 'diziler': diziler}


def _olay(g, firma_adi, slug=None):
    o = {'at': g.get('at') if isinstance(g.get('at'), (int, float)) else None, 'tur': 'giris' if g.get('basarili') else 'giris_hatali',
         'ip': str(g.get('ip') or '')[:64], 'cihaz': str(g.get('cihaz') or '')[:120],
         'ayrinti': firma_adi + (' · Skyrex ile' if g.get('yol') == 'skyrex' else '')}
    if slug is not None:
        o = {'id': f"{slug}:{g.get('id')}", 'email': str(g.get('kullanici') or '')[:200], **o}
    return o


def _sayac(k, ad, deger, birim='adet'):
    return {'k': k, 'ad': ad, 'deger': deger, 'birim': birim}


# ---------------- Skyrex hesap merkezinin çağırdığı uçlar ----------------
def _yetki(request):
    """X-Uyelik-Urun: hp + X-Uyelik-Secret. Gizli tanımsız / yanlış → 404; aynı IP'den çok yanlış deneme → 429 (doğru gizliyle de)."""
    ip = _ip(request)
    now = time.time()
    with _kilit:
        if len(_yanlis) > 20000:
            _yanlis.clear()
        z = _yanlis[ip] = [t for t in _yanlis.get(ip, []) if now - t < YANLIS[1]]
        if len(z) >= YANLIS[0]:
            raise HTTPException(429, 'rate_limited')
        sec = request.headers.get('x-uyelik-secret') or ''
        if not SECRET or request.headers.get('x-uyelik-urun') != URUN or not hmac.compare_digest(sec.encode(), SECRET.encode()):
            if SECRET:
                z.append(now)
            raise HTTPException(404, 'not_found')
        if not z:
            _yanlis.pop(ip, None)


@router.get('/api/skyrex/ozet')
def ozet(request: Request, skyrex_id: int = 0, email: str = ''):
    _yetki(request)
    email = email.strip().lower()
    with db.connect() as conn:
        bag = db.row(conn, 'SELECT * FROM skyrex_links WHERE skyrex_id=?', (skyrex_id,)) if skyrex_id else None
        if bag:   # Skyrex hesabıyla giriş yapmış üye: bağdaki e-posta esastır
            email = bag['email']
        benim = db.rows(conn, 'SELECT * FROM companies WHERE lower(master_username)=? ORDER BY id', (email,)) if email else []
    if not benim:
        return {'bagli': False}
    aktif = [c for c in benim if c['status'] == 'active' and c.get('mode') != 'offline']
    ozetler, eksik = _topla(aktif, email=email)
    kullanici = sum(int(_n((o.get('kullanici') or {}).get('aktif'))) for o in ozetler.values())
    seri = _seri_topla(ozetler.values())
    olaylar, ogeler, son = [], [], None
    for c in benim:
        o = ozetler.get(c['slug']) or {}
        uye = o.get('uye') if isinstance(o.get('uye'), dict) else {}
        ku = o.get('kullanici') if isinstance(o.get('kullanici'), dict) else {}
        alt = [_firm_host(c), {'aktif': 'Aktif', 'bekliyor': 'Kurulum bekliyor', 'askida': 'Askıda', 'cevrimdisi': 'Kendi sunucusunda'}.get(_durum(c), _durum(c))]
        if o:
            alt.append(f"{int(_n(ku.get('aktif')))} aktif kullanıcı")
        ogeler.append({'grup': 'Şirketler', 'baslik': c['name'], 'alt': ' · '.join(x for x in alt if x), 'at': _epoch(c.get('created_at'))})
        for m in (o.get('moduller') if isinstance(o.get('moduller'), list) else [])[:12]:
            if isinstance(m, dict) and _n(m.get('deger')):
                ogeler.append({'grup': 'Kayıt sayıları', 'baslik': str(m.get('ad') or '')[:80], 'alt': f"{int(_n(m.get('deger')))} kayıt · {c['name']}", 'at': None})
        for g in (uye.get('girisler') if isinstance(uye.get('girisler'), list) else [])[:50]:
            if isinstance(g, dict):
                olaylar.append(_olay(g, c['name']))
        if isinstance(uye.get('son_giris'), (int, float)):
            son = max(son or 0, uye['son_giris'])
    olaylar.sort(key=lambda x: x['at'] or 0, reverse=True)
    hak = {}
    if bag:
        try:
            hak = json.loads(bag['hak'] or '{}')
        except ValueError:
            hak = {}
    sinir = int(_n(hak.get('kullanici'))) if isinstance(hak, dict) else 0
    g30 = lambda k: sum(next(d['veri'] for d in seri['diziler'] if d['k'] == k)[-30:])   # noqa: E731
    return {'bagli': True,
            'hesap': {'olusturma': min((t for t in (_epoch(c.get('created_at')) for c in benim) if t), default=None), 'son_gorulme': son,
                      'durum': 'aktif' if aktif else 'bekliyor' if any(c['status'] in _BEKLEYEN for c in benim) else 'askida', 'rol': 'yonetici'},
            # Paket sınırı bu aşamada yalnız GÖSTERİLİR (HEPGO'da hiçbir şeyi kısıtlamaz); sınır üyenin son Skyrex girişindeki hakkıdır.
            'kota': {'ad': 'Kullanıcı', 'kullanilan': kullanici, 'sinir': sinir, 'yenilenme': None} if sinir > 0 else None,
            'sayaclar': [_sayac('sirket', 'Şirket', len(benim)), _sayac('kullanici', 'Aktif kullanıcı', kullanici),
                         _sayac('giris_30g', 'Son 30 gün giriş', g30('giris')), _sayac('giris_hatali_30g', 'Son 30 gün başarısız giriş', g30('giris_hatali')),
                         _sayac('kayit', 'Toplam kayıt', sum(int(_n(m.get('deger'))) for o in ozetler.values()
                                                             for m in (o.get('moduller') if isinstance(o.get('moduller'), list) else []) if isinstance(m, dict))),
                         _sayac('veri_boyut', 'Veri boyutu', sum(int(_n(o.get('veri_boyut'))) for o in ozetler.values()), 'bayt')],
            'seri': seri, 'olaylar': olaylar[:100], 'ogeler': ogeler[:200],
            'baglantilar': [{'ad': c['name'][:60], 'url': _firm_url(c) + '/app'} for c in aktif[:12]],
            'eksik': eksik}


@router.get('/api/skyrex/yonetim/ozet')
def yonetim_ozet(request: Request):
    _yetki(request)
    with db.connect() as conn:
        firmalar = _calisan(conn)
        bekleyen = conn.execute("SELECT COUNT(*) FROM companies WHERE status='pending'").fetchone()[0]
        yeni = {r['d']: r['n'] for r in db.rows(conn, 'SELECT substr(created_at, 1, 10) d, COUNT(*) n FROM companies GROUP BY 1')}
    ozetler, eksik = _topla(firmalar)
    dun = time.time() - 86400
    seri = _seri_topla(ozetler.values(), (('yeni_firma', 'Yeni firma', yeni),))
    son = lambda k: next(d['veri'] for d in seri['diziler'] if d['k'] == k)[-1]   # noqa: E731
    return {'uye': len(firmalar), 'aktif_24s': sum(1 for o in ozetler.values() if _n(o.get('son_giris')) >= dun), 'bekleyen': bekleyen,
            'sayaclar': [_sayac('firma', 'Aktif firma', len(firmalar)),
                         _sayac('kullanici', 'Aktif kullanıcı', sum(int(_n((o.get('kullanici') or {}).get('aktif'))) for o in ozetler.values())),
                         _sayac('giris_bugun', 'Bugünkü giriş', son('giris')), _sayac('giris_hatali_bugun', 'Bugünkü başarısız giriş', son('giris_hatali')),
                         _sayac('veri_boyut', 'Veri boyutu', sum(int(_n(o.get('veri_boyut'))) for o in ozetler.values()), 'bayt')],
            'seri': seri, 'eksik': eksik}


@router.get('/api/skyrex/yonetim/bekleyen')
def yonetim_bekleyen(request: Request):
    _yetki(request)
    with db.connect() as conn:
        rows = db.rows(conn, "SELECT slug, name, master_username, firm_type, created_at FROM companies WHERE status='pending' ORDER BY id LIMIT 500")
    return {'bekleyen': [{'id': r['slug'], 'email': r['master_username'], 'ad': r['name'], 'at': _epoch(r['created_at']),
                          'ayrinti': f"{r['slug']}.{FIRM_BASE} · {r['firm_type'] or 'kobi'}"} for r in rows]}


@router.post('/api/skyrex/yonetim/onay')
async def yonetim_onay(request: Request):
    """onay: bekleyen başvuru 'approved' olur (Merkez'deki "Onayla" ile aynı; KURULUM ayrıca Merkez panelinden başlatılır — kurulum
    sudo + Cloudflare çağrıları içerdiğinden bu uçtan tetiklenmez). ret: güvenli bir ret yolu olmadığından desteklenmez (501)."""
    _yetki(request)
    try:
        b = await request.json()
    except ValueError:
        b = None
    kimlik, karar = (str(b.get('id') or '').strip().lower(), b.get('karar')) if isinstance(b, dict) else ('', None)
    if karar not in ('onay', 'ret') or not kimlik:
        raise HTTPException(422, 'invalid')
    if karar == 'ret':
        raise HTTPException(501, 'desteklenmiyor')
    with db.connect() as conn:
        n = conn.execute("UPDATE companies SET status='approved' WHERE slug=? AND status='pending'", (kimlik,)).rowcount
        conn.commit()
    if not n:
        raise HTTPException(404, 'not_found')
    return {'ok': True}


@router.get('/api/skyrex/yonetim/firmalar')
def yonetim_firmalar(request: Request):
    _yetki(request)
    with db.connect() as conn:
        hepsi = db.rows(conn, 'SELECT c.*, p.name AS paket_adi FROM companies c LEFT JOIN packages p ON p.id = c.package_id ORDER BY c.id DESC LIMIT 1000')
    ozetler, eksik = _topla([c for c in hepsi if c['status'] == 'active' and c.get('mode') != 'offline'])
    out = []
    for c in hepsi:
        o = ozetler.get(c['slug']) or {}
        out.append({'id': c['slug'], 'ad': c['name'], 'tur': 'kurumsal', 'durum': _durum(c),
                    'kullanici': int(_n((o.get('kullanici') or {}).get('aktif'))) if o else 0,
                    'paket': c.get('paket_adi') or {'esnaf': 'Esnaf', 'dron': 'Dron'}.get(c.get('firm_type'), ''),
                    'olusturma': _epoch(c.get('created_at')), 'son_gorulme': o.get('son_giris') if isinstance(o.get('son_giris'), (int, float)) else None,
                    'yonetici_email': c['master_username'], 'adres': _firm_host(c)})
    return {'firmalar': out, 'eksik': eksik}


@router.get('/api/skyrex/yonetim/kayitlar')
def yonetim_kayitlar(request: Request, sonra: float = 0, limit: int = 200):
    """Firmalardan toplanan giriş kayıtları, yeniden eskiye. sonra yoksa EN YENİ `limit`; verilirse o andan sonraki EN ESKİ `limit`."""
    _yetki(request)
    limit = max(1, min(int(limit), 500))
    sonra = int(sonra) if 0 < sonra < 1e11 else 0
    with db.connect() as conn:
        firmalar = _calisan(conn)
    ozetler, eksik = _topla(firmalar, sonra=sonra, limit=limit)
    ad = {c['slug']: c['name'] for c in firmalar}
    rows = [_olay(g, ad[slug], slug) for slug, o in ozetler.items() for g in (o.get('girisler') if isinstance(o.get('girisler'), list) else [])
            if isinstance(g, dict)]
    rows.sort(key=lambda x: x['at'] or 0, reverse=True)
    return {'kayitlar': rows[-limit:] if sonra else rows[:limit], 'eksik': eksik}
