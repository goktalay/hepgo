"""Ürün bağlayıcıları — Skyrex Hesabım + Yönetim paneli için ürünlerin (Hürzeka, GÖKTUNGU, HEPGO) kullanım özetleri.

Her ürün kendi sunucusunda şu uçları sunar (kök = settings.PRODUCTS[k]['ozet_url'], başlıklar X-Uyelik-Urun + X-Uyelik-Secret):
  GET  /ozet?skyrex_id=&email=      üyenin özeti (hesap, kota, sayaclar, seri, olaylar, ogeler, baglantilar) ya da {"bagli": false}
  GET  /yonetim/ozet | /yonetim/bekleyen | /yonetim/firmalar | /yonetim/kayitlar?sonra=&limit=
  POST /yonetim/onay {id, karar}
Adres YALNIZ ayardan gelir (istek parametresinden asla), yönlendirme izlenmez (gizli başlık başka sunucuya gitmesin), yanıt boyutu sınırlıdır.
Üye özeti product_cache'te 5 dk tutulur; ürün yanıt vermezse son başarılı gövde bayat:true ile döner. Ürün özetindeki günlük seri usage_daily'ye
işlenir. Mastertool (mt) aynı veritabanında olduğundan bağlayıcısı yoktur: yerel_ozet() aynı biçimi kendi verisinden üretir."""
import json
import logging
import re
import threading
import time
import urllib.parse
import urllib.request

from . import db, olay, settings

log = logging.getLogger('sshm.urunler')
BAGLI = ('hz', 'hp', 'gt')          # bağlayıcısı olabilen ürünler (panel sırası)
SIRA = ('hz', 'hp', 'gt', 'mt')     # Hesabım'daki ürün sırası
CACHE_S = 300                       # üye özeti önbelleği
YONETIM_CACHE_S = 60                # yönetim uçları (bellek içi)
TIMEOUT = 6
BODY_MAX = 512 * 1024
HATA_BEKLE = 45                     # ürün yanıt vermediyse bu kadar saniye yeniden denenmez (her istekte 6 sn beklenmesin)
DAY_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')
KEY_RE = re.compile(r'^[a-z0-9_.-]{1,40}$')


class _Yonlenme(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):   # 3xx izlenmez: gizli başlık yalnız ayardaki adrese gider
        return None


URUN_OPEN = urllib.request.build_opener(_Yonlenme).open   # testler değiştirir
_hata = {}            # ürün → son hata anı
_yonetim = {}         # (ürün, yol) → (an, gövde)
_kilit = threading.Lock()


class UrunHata(Exception):
    def __init__(self, neden):
        self.neden = neden   # hazir_degil | hata


def ayar(k):
    """(kök adres, gizli) ya da None (ürün yok, adres ya da gizli tanımsız → bağlayıcı hazır değil)."""
    p = settings.PRODUCTS.get(k) or {}
    url, sec = p.get('ozet_url') or '', p.get('secret') or ''
    return (url, sec) if k in BAGLI and url.startswith(('https://', 'http://')) and sec else None


def cagir(k, yol, params=None, govde=None):
    """Ürünün ucunu çağırır; JSON sözlük döner. Her hata UrunHata'ya çevrilir (adres / ayrıntı çağırana ve kullanıcıya sızmaz)."""
    a = ayar(k)
    if not a:
        raise UrunHata('hazir_degil')
    if time.time() - _hata.get(k, 0) < HATA_BEKLE:
        raise UrunHata('hata')
    url = a[0] + yol + ('?' + urllib.parse.urlencode(params) if params else '')
    data = json.dumps(govde).encode() if govde is not None else None
    req = urllib.request.Request(url, data=data, method='POST' if data is not None else 'GET',
                                 headers={'X-Uyelik-Urun': k, 'X-Uyelik-Secret': a[1], 'Accept': 'application/json', 'User-Agent': 'skyrex-hesap'})
    if data is not None:
        req.add_header('Content-Type', 'application/json')
    try:
        with URUN_OPEN(req, timeout=TIMEOUT) as r:
            if not 200 <= r.status < 300:
                raise ValueError(f'durum {r.status}')
            raw = r.read(BODY_MAX + 1)
        if len(raw) > BODY_MAX:
            raise ValueError('yanıt çok büyük')
        out = json.loads(raw)
        if not isinstance(out, dict):
            raise ValueError('yanıt sözlük değil')
    except Exception as e:
        _hata[k] = time.time()
        log.warning('ürün bağlayıcı hatası (%s %s): %s', k, yol, type(e).__name__)
        raise UrunHata('hata')
    _hata.pop(k, None)
    return out


# ---------------- gövde temizliği (ürün yanıtına körü körüne güvenilmez; arayüze giden biçim sabitlenir) ----------------
def _s(v, n=200):
    return str(v)[:n] if isinstance(v, (str, int, float)) and not isinstance(v, bool) else ''


def _n(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) < 1e15 else 0


def _t(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 1e11 else None


def _url(v):
    """Bağlantı: yalnız http(s) ya da site içi yol (javascript: vb. şemalar atılır)."""
    v = _s(v, 500)
    return v if v.startswith(('https://', 'http://')) or (v.startswith('/') and not v.startswith('//')) else ''


def _liste(v, n):
    return [x for x in v[:n] if isinstance(x, dict)] if isinstance(v, list) else []


def _sayaclar(v):
    return [{'k': _s(x.get('k'), 40), 'ad': _s(x.get('ad'), 80), 'deger': _n(x.get('deger')), 'birim': _s(x.get('birim'), 20)} for x in _liste(v, 24)]


def _seri(v):
    v = v if isinstance(v, dict) else {}
    gun = [g for g in (v.get('gun') if isinstance(v.get('gun'), list) else [])[:400] if isinstance(g, str) and DAY_RE.match(g)]
    diziler = []
    for d in _liste(v.get('diziler'), 12):
        k = _s(d.get('k'), 40)
        veri = d.get('veri') if isinstance(d.get('veri'), list) else []
        if KEY_RE.match(k) and len(veri) >= len(gun):
            diziler.append({'k': k, 'ad': _s(d.get('ad'), 80) or k, 'birim': _s(d.get('birim'), 20), 'veri': [_n(x) for x in veri[:len(gun)]]})
    return {'gun': gun, 'diziler': diziler}


def temizle(b):
    """Üye özeti gövdesi → sözleşme biçimi (bilinmeyen alanlar atılır)."""
    if not isinstance(b, dict) or b.get('bagli') is not True:
        return {'bagli': False}
    hs = b.get('hesap') if isinstance(b.get('hesap'), dict) else {}
    kt = b.get('kota') if isinstance(b.get('kota'), dict) else None
    return {'bagli': True,
            'hesap': {'olusturma': _t(hs.get('olusturma')), 'son_gorulme': _t(hs.get('son_gorulme')), 'durum': _s(hs.get('durum'), 20), 'rol': _s(hs.get('rol'), 20)},
            'kota': {'ad': _s(kt.get('ad'), 80), 'kullanilan': _n(kt.get('kullanilan')), 'sinir': _n(kt.get('sinir')), 'yenilenme': _t(kt.get('yenilenme'))} if kt else None,
            'sayaclar': _sayaclar(b.get('sayaclar')), 'seri': _seri(b.get('seri')),
            'olaylar': [{'at': _t(x.get('at')), 'tur': olay_turu(_s(x.get('tur'), 40)), 'ip': _s(x.get('ip'), 64), 'cihaz': _s(x.get('cihaz'), 120), 'ayrinti': _s(x.get('ayrinti'), 300)}
                        for x in _liste(b.get('olaylar'), 200)],
            'ogeler': [{'grup': _s(x.get('grup'), 60), 'baslik': _s(x.get('baslik'), 120), 'alt': _s(x.get('alt'), 200), 'at': _t(x.get('at'))}
                       for x in _liste(b.get('ogeler'), 200)],
            'baglantilar': [y for y in ({'ad': _s(x.get('ad'), 60), 'url': _url(x.get('url'))} for x in _liste(b.get('baglantilar'), 12)) if y['ad'] and y['url']]}


# ---------------- üye özeti (önbellekli) ----------------
def _onbellek(conn, uid, k):
    r = conn.execute('SELECT fetched_at, body FROM product_cache WHERE user_id = ? AND product = ?', (uid, k)).fetchone()
    if not r:
        return None, 0
    try:
        b = json.loads(r['body'])
    except ValueError:
        return None, 0
    return (b if isinstance(b, dict) else None), r['fetched_at']


def seri_isle(conn, uid, k, seri):
    """Özetteki günlük seri → usage_daily (aynı gün yeniden gelirse değer güncellenir)."""
    rows = [(uid, k, g, d['k'], d['veri'][i]) for d in seri.get('diziler', []) for i, g in enumerate(seri.get('gun', []))]
    conn.executemany('INSERT INTO usage_daily (user_id, product, day, metric, value) VALUES (?,?,?,?,?) '
                     'ON CONFLICT(user_id, product, day, metric) DO UPDATE SET value = excluded.value', rows)


def ozet(u, k, yenile=False, yalniz_onbellek=False):
    """Üyenin ürün özeti: {'ozet': gövde, 'bayat': bool, 'guncelleme': epoch|None, 'neden': None|hazir_degil|hata}.
    Ağ çağrısı sırasında veritabanı bağlantısı / kilidi TUTULMAZ. mt için yerel özet döner."""
    uid = u['id']
    if k == 'mt':
        with db.connect() as conn:
            return {'ozet': yerel_ozet(conn, u), 'bayat': False, 'guncelleme': time.time(), 'neden': None}
    if not ayar(k):
        return {'ozet': {'bagli': False, 'neden': 'hazir_degil'}, 'bayat': False, 'guncelleme': None, 'neden': 'hazir_degil'}
    with db.connect() as conn:
        eski, at = _onbellek(conn, uid, k)
    if eski is not None and (yalniz_onbellek or (not yenile and time.time() - at < CACHE_S)):
        return {'ozet': eski, 'bayat': time.time() - at >= CACHE_S, 'guncelleme': at, 'neden': None}
    if yalniz_onbellek:
        return {'ozet': {'bagli': False, 'neden': 'bekliyor'}, 'bayat': True, 'guncelleme': None, 'neden': 'bekliyor'}
    try:
        b = temizle(cagir(k, '/ozet', {'skyrex_id': uid, 'email': u['email']}))
    except UrunHata as e:
        if eski is not None:
            return {'ozet': eski, 'bayat': True, 'guncelleme': at, 'neden': e.neden}
        return {'ozet': {'bagli': False, 'neden': e.neden}, 'bayat': True, 'guncelleme': None, 'neden': e.neden}
    now = time.time()
    try:
        with db.connect() as conn:
            conn.execute('INSERT INTO product_cache (user_id, product, fetched_at, body) VALUES (?,?,?,?) '
                         'ON CONFLICT(user_id, product) DO UPDATE SET fetched_at = excluded.fetched_at, body = excluded.body',
                         (uid, k, now, json.dumps(b, ensure_ascii=False)))
            if b.get('bagli'):
                seri_isle(conn, uid, k, b['seri'])
            conn.commit()
    except Exception:   # hesap bu arada silindiyse vb.: yanıt yine döner, önbellek yazılamaz
        log.exception('ürün önbelleği yazılamadı (%s)', k)
    return {'ozet': b, 'bayat': False, 'guncelleme': now, 'neden': None}


def ozetler(u, ks=BAGLI, yenile=False, yalniz_onbellek=False):
    """Birden çok ürünün özeti; ağ çağrıları koşut yapılır (yavaş ürün diğerlerini bekletmez). Dönüş {k: ozet() çıktısı}."""
    out = {}

    def al(k):
        try:
            out[k] = ozet(u, k, yenile, yalniz_onbellek)
        except Exception:
            log.exception('ürün özeti alınamadı (%s)', k)
            out[k] = {'ozet': {'bagli': False, 'neden': 'hata'}, 'bayat': True, 'guncelleme': None, 'neden': 'hata'}
    ts = [threading.Thread(target=al, args=(k,), daemon=True) for k in ks]
    for t in ts:
        t.start()
    for t in ts:
        t.join(TIMEOUT * 2 + 2)
    for k in ks:
        out.setdefault(k, {'ozet': {'bagli': False, 'neden': 'hata'}, 'bayat': True, 'guncelleme': None, 'neden': 'hata'})
    return out


# ---------------- yönetim uçları (bellek içi kısa önbellek; hata olursa son yanıt bayat döner) ----------------
def yonetim(k, yol, params=None, yenile=False):
    """Ürünün yönetim ucu: {'veri': gövde|None, 'bagli': bool, 'bayat': bool, 'neden': None|hazir_degil|hata}."""
    if not ayar(k):
        return {'veri': None, 'bagli': False, 'bayat': False, 'neden': 'hazir_degil'}
    key = (k, yol, json.dumps(params or {}, sort_keys=True))
    with _kilit:
        eski = _yonetim.get(key)
    if eski and not yenile and time.time() - eski[0] < YONETIM_CACHE_S:
        return {'veri': eski[1], 'bagli': True, 'bayat': False, 'neden': None}
    try:
        b = cagir(k, yol, params)
    except UrunHata as e:
        return {'veri': eski[1] if eski else None, 'bagli': bool(eski), 'bayat': True, 'neden': e.neden}
    with _kilit:
        if len(_yonetim) > 200:
            _yonetim.clear()
        _yonetim[key] = (time.time(), b)
    return {'veri': b, 'bagli': True, 'bayat': False, 'neden': None}


def yonetim_hepsi(yol, ks=BAGLI, params=None):
    """Tüm bağlı ürünlerde aynı yönetim ucu, koşut. Dönüş {k: yonetim() çıktısı}."""
    out = {}

    def al(k):
        try:
            out[k] = yonetim(k, yol, params)
        except Exception:
            log.exception('ürün yönetim ucu alınamadı (%s)', k)
    ts = [threading.Thread(target=al, args=(k,), daemon=True) for k in ks]
    for t in ts:
        t.start()
    for t in ts:
        t.join(TIMEOUT + 2)
    for k in ks:
        out.setdefault(k, {'veri': None, 'bagli': False, 'bayat': True, 'neden': 'hata'})
    return out


def yonetim_onay(k, kimlik, karar):
    """Ürüne onay / ret kararı iletir; başarıysa o ürünün yönetim önbelleği atılır. Başarısızsa UrunHata."""
    b = cagir(k, '/yonetim/onay', govde={'id': str(kimlik)[:100], 'karar': karar})
    if b.get('ok') is not True:
        raise UrunHata('hata')
    with _kilit:
        for key in [x for x in _yonetim if x[0] == k]:
            _yonetim.pop(key, None)
    return True


def yonetim_ozet_temiz(b):
    b = b if isinstance(b, dict) else {}
    return {'uye': _n(b.get('uye')), 'aktif_24s': _n(b.get('aktif_24s')), 'bekleyen': _n(b.get('bekleyen')), 'sayaclar': _sayaclar(b.get('sayaclar')),
            'seri': _seri(b.get('seri'))}


# ---------------- Mastertool: yerel özet (bağlayıcı gövdesiyle aynı biçim) ----------------
def iso_epoch(s):
    """Veritabanındaki yerel 'YYYY-AA-GGTSS:DD:SS' → epoch saniye (boş / bozuk → None)."""
    if not s:
        return None
    try:
        return time.mktime(time.strptime(str(s)[:19], '%Y-%m-%dT%H:%M:%S'))
    except ValueError:
        return None


def _uygulama_adi(a):
    from . import main
    if a == 'hs':            # hesap sitesinin kodu uygulama adı değildir
        return ''
    return (main.RELEASE_APPS.get(a) or main.GAMES.get(a) or {}).get('name') or a


# Ürünlerin kendi olay adları → hesap sisteminin olay türleri (etiket ve yönetimdeki "olay türü" süzgeci ortak çalışsın).
# Karşılığı olmayan türler olduğu gibi geçer; arayüz onları ayrıca etiketler.
OLAY_ES = {'login': 'giris', 'login_failed': 'giris_hatali', 'logout': 'cikis', 'register': 'kayit', 'verified': 'dogrulama',
           'password': 'sifre', 'reset_request': 'sifre_sifirlama', 'reset': 'sifre_sifirlama', 'sessions_closed': 'oturum_kapat'}


def olay_turu(t):
    return OLAY_ES.get(t, t)


def indirme_seri(conn, n, user_id=None):
    gun = olay.gunler(n)
    ix = {g: i for i, g in enumerate(gun)}
    veri = [0] * n
    q = 'SELECT substr(at, 1, 10) d, COUNT(*) c FROM downloads WHERE at >= ?' + (' AND user_id = ?' if user_id is not None else '') + ' GROUP BY d'
    for r in conn.execute(q, [gun[0]] + ([user_id] if user_id is not None else [])):
        if r['d'] in ix:
            veri[ix[r['d']]] = r['c']
    return gun, veri


def yerel_ozet(conn, u):
    uid = u['id']
    ses = conn.execute('SELECT * FROM sessions WHERE user_id = ? ORDER BY last_seen DESC', (uid,)).fetchall()
    libs = conn.execute('SELECT app, version, size, updated_at FROM libraries WHERE user_id = ?', (uid,)).fetchall()
    dl = conn.execute('SELECT app, COUNT(*) c, MAX(at) son FROM downloads WHERE user_id = ? GROUP BY app', (uid,)).fetchall()
    kullanilan = {r['app'] for r in dl} | {r['app'] for r in libs} | {s['app'] for s in ses if s['kind'] == 'app' and s['app']}
    gun, ind = indirme_seri(conn, 90, uid)
    gir = olay.seri(conn, ('giris',), 90, uid)['giris']
    olaylar = [{'at': r['at'], 'tur': r['kind'], 'ip': r['ip'] or '', 'cihaz': r['device'] or '',
                'ayrinti': _uygulama_adi(r['product']) if r['product'] else ''}
               for r in conn.execute("SELECT * FROM events WHERE user_id = ? AND kind IN ('giris','cikis','indirme','oturum_kapat') "
                                     "AND (product IS NULL OR product NOT IN ('hz','gt','hp')) ORDER BY at DESC LIMIT 50", (uid,))]
    ogeler = [{'grup': 'Cihazlar', 'baslik': s['device'] or ('Web tarayıcı' if s['kind'] == 'web' else 'Uygulama'),
               'alt': ' · '.join(x for x in ({'web': 'Web oturumu', 'sso': 'Master Tool ortak oturumu', 'app': _uygulama_adi(s['app'] or 'sm')}.get(s['kind'], ''),
                                             s['app_version'] or '') if x), 'at': s['last_seen']} for s in ses[:50]]
    ogeler += [{'grup': 'Eşitlenen kütüphaneler', 'baslik': _uygulama_adi(r['app']), 'alt': f"sürüm {r['version']} · {max(1, r['size'] // 1024)} KB",
                'at': iso_epoch(r['updated_at'])} for r in libs]
    ogeler += [{'grup': 'İndirilen uygulamalar', 'baslik': _uygulama_adi(r['app']), 'alt': f"{r['c']} indirme", 'at': iso_epoch(r['son'])} for r in dl]
    return {'bagli': True,
            'hesap': {'olusturma': iso_epoch(u['created_at']), 'son_gorulme': ses[0]['last_seen'] if ses else iso_epoch(u['last_login']),
                      'durum': {'AKTIF': 'aktif', 'BEKLIYOR': 'bekliyor', 'ASKIDA': 'askida'}.get(u['status'], 'aktif'), 'rol': u['role']},
            'kota': None,
            'sayaclar': [{'k': 'uygulama', 'ad': 'Kullanılan uygulama', 'deger': len(kullanilan), 'birim': ''},
                         {'k': 'indirme', 'ad': 'Toplam indirme', 'deger': sum(r['c'] for r in dl), 'birim': ''},
                         {'k': 'esitleme', 'ad': 'Eşitlenen kütüphane', 'deger': len(libs), 'birim': ''},
                         {'k': 'oturum', 'ad': 'Açık oturum', 'deger': len(ses), 'birim': ''}],
            'seri': {'gun': gun, 'diziler': [{'k': 'indirme', 'ad': 'İndirmeler', 'birim': '', 'veri': ind},
                                             {'k': 'giris', 'ad': 'Girişler', 'birim': '', 'veri': gir}]},
            'olaylar': olaylar, 'ogeler': ogeler,
            'baglantilar': [{'ad': 'Uygulamaları aç', 'url': f'{settings.PORTAL_URL}/uygulamalar'},
                            {'ad': 'İndirmelerim', 'url': '/hesabim/indirmeler'}]}
