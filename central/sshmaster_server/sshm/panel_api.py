"""Skyrex Hesabım + Yönetim paneli — uçlar ve sayfa rotaları (yalnız hesap.skyrex.com.tr; site kodu hs).

Kullanıcı (çerezli oturum; her uç YALNIZ oturum sahibinin verisini döner, istekten kullanıcı kimliği alınmaz):
  GET /api/panel/ozet · /api/panel/urun/{k}[?yenile=1] · /api/panel/kullanim?gun=30|90|365 · /api/panel/kayitlar · /api/panel/indirmeler
  PUT /api/panel/profil {name}
Yönetim (yalnız users.role = 'yonetici'; değilse 404 not_found; her yazma işlemi events'e kind='yonetim' kaydı bırakır):
  GET /api/yonetim/ozet · hesaplar · hesaplar/{id} · firmalar · onaylar · kayitlar · paketler · abonelikler · odemeler
  PUT /api/yonetim/hesaplar/{id} · paketler/{key}      POST …/hesaplar/{id}/oturum-kapat | sifirlama-postasi | dogrulama-postasi | hediye
  DELETE …/hesaplar/{id}/hediye/{gid} · …/hesaplar/{id} {email}      POST /api/yonetim/onaylar {urun, id, karar}
Sayfalar: /hesabim ve altı → static/panel/panel.html · /yonetim ve altı → static/panel/yonetim.html · /panel/{ad} statik · /sso/git/{k}
GET dışı isteklerde X-SSHM: 1 zorunludur (main.current; çerezli oturumda CSRF). HEPGO'nun X-Central-Secret uçları (/api/sm/admin/*) AYNEN durur.
Zamanlar epoch saniyedir (veritabanındaki yerel ISO metinleri çevrilir)."""
import re
import time
import urllib.parse
from html import escape as h

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from . import db, iyzico, mailer, merkez, olay, settings, urunler, uyelik, uyelik_api
from . import main as m

app = m.app
PANEL_DIR = settings.STATIC_DIR / 'panel'          # ön yüz dosyaları (testler değiştirir)
PANEL_FILE_RE = re.compile(r'^[a-z0-9][a-z0-9_-]*(\.[a-z0-9_-]+)*\.(css|js|svg|png|webp|woff2|json)$')
PANEL_MIME = {'css': 'text/css; charset=utf-8', 'js': 'text/javascript; charset=utf-8', 'svg': 'image/svg+xml', 'png': 'image/png', 'webp': 'image/webp',
              'woff2': 'font/woff2', 'json': 'application/json'}
ALT_RE = re.compile(r'^[a-z0-9-]{1,40}(/[a-z0-9-]{1,40}){0,2}$')   # /hesabim/<bölüm>[/<alt>…], /yonetim/<bölüm>[/<id>]
ADET_MAX = 200
NO_STORE = {'Cache-Control': 'private, no-store'}
ep = urunler.iso_epoch
PAID_SQL = "(s.status IN ('ACTIVE', 'UNPAID') OR (s.status = 'CANCELED' AND s.period_end > ?))"   # aboneliğin paketi açık tuttuğu durumlar
_yenile = {}      # kullanıcı → son ?yenile=1 anı (30 sn'de bir)
_destek = {}      # kullanıcı → (an, açık talep sayısı)


def _json(d):
    return JSONResponse(d, headers=NO_STORE)


def _nf(request):
    return HTMLResponse(m._page_msg(request, 'Sayfa bulunamadı', '<a href="/">Ana sayfaya dönün</a>.'), status_code=404)


def _int(v, default, lo, hi):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def _sayfa(request):
    q = request.query_params
    return _int(q.get('sayfa'), 1, 1, 100000), _int(q.get('adet'), 50, 1, ADET_MAX)


# ---------------- kimlik ----------------
def uye(request, conn):
    """Hesabım uçları: hs sitesi + çerezli web oturumu. Dönüş (kullanıcı, oturum)."""
    if m.site_of(request) != 'hs':
        raise m.Err(404, 'not_found', 'Bulunamadı')
    return m.current(request, conn, web_only=True)


def yonetici(request, conn):
    """Yönetim uçları: hs sitesi + çerezli oturum + role = 'yonetici'. Yetkisiz herkese (oturumsuz dahil) 404 not_found döner — uçların varlığı
    belli olmaz. X-SSHM eksikse yönetici 403 csrf alır, başkası yine 404."""
    yok = m.Err(404, 'not_found', 'Bulunamadı')
    if m.site_of(request) != 'hs':
        raise yok
    try:
        u, s = m.current(request, conn, require=False, web_only=True)
    except m.Err as e:
        if e.code != 'csrf':
            raise yok
        srow = conn.execute('SELECT user_id FROM sessions WHERE token_hash = ?', (m.sha(request.cookies.get(m.COOKIE) or ''),)).fetchone()
        r = conn.execute('SELECT role, status FROM users WHERE id = ?', (srow['user_id'],)).fetchone() if srow else None
        if r and r['role'] == 'yonetici' and r['status'] == 'AKTIF':
            raise
        raise yok
    if not u or u['role'] != 'yonetici' or s['kind'] != 'web':   # yalnız web oturumu (uygulama / ortak oturum belirteci çerezde taşınsa da geçmez)
        raise yok
    return u, s


async def y_govde(request):
    """Yönetim yazma uçlarının gövdesi: ÖNCE yetki (yetkisize gövde hatası değil 404), sonra JSON sözlük."""
    with db.connect() as conn:
        yonetici(request, conn)
    return await m.body(request)


def _iz(conn, request, me, islem, hedef=None, **ek):
    """Yönetici işleminin izi (events kind='yonetim'): actor_id = işlemi yapan, user_id / email = etkilenen hesap (varsa)."""
    olay.yaz(conn, 'yonetim', user_id=hedef['id'] if hedef else None, email=hedef['email'] if hedef else None, request=request, actor_id=me['id'],
             detail={'islem': islem} | ({'hedef': hedef['id']} if hedef else {}) | ek)


# ---------------- ortak parçalar ----------------
def _user(u):
    return {'id': u['id'], 'email': u['email'], 'name': u['name'], 'kind': u['kind'], 'role': u['role'], 'created_at': ep(u['created_at']),
            'last_login': ep(u['last_login']), 'verified': bool(u['verified_at']) or u['status'] == 'AKTIF'}


def _paket(conn, uid):
    e = uyelik.effective(conn, uid)
    s = conn.execute('SELECT period, status FROM subscriptions WHERE user_id = ?', (uid,)).fetchone()
    return {'key': e['plan']['key'], 'name': e['plan']['name'], 'kaynak': e['kaynak'], 'bitis': e['bitis'],
            'period': s['period'] if s and e['kaynak'] == 'abonelik' else None, 'status': s['status'] if s else None}, e['plan']['rights']


def _urun_tanim(k, haklar):
    p = settings.PRODUCTS[k]
    hak = haklar.get(k) if isinstance(haklar.get(k), dict) else {}
    return {'k': k, 'ad': p['ad'], 'site': p['site'], 'giris': f'/sso/git/{k}', 'hak': hak, 'hak_metin': uyelik_api.right_text(k, hak)}


def _urun_kart(k, haklar, o):
    b = o['ozet']
    return _urun_tanim(k, haklar) | {'bagli': bool(b.get('bagli')), 'bayat': bool(o['bayat']), 'neden': o['neden'] or b.get('neden'),
                                     'kota': b.get('kota'), 'sayaclar': (b.get('sayaclar') or [])[:3],
                                     'son_gorulme': (b.get('hesap') or {}).get('son_gorulme'), 'guncelleme': o['guncelleme']}


def _urun_kartlari(u, haklar):
    """Ürün kartları (hz, hp, gt, mt). Ağ çağrısı yapabilir: çağıranın bağlantısında bekleyen yazma OLMAMALI."""
    oz = urunler.ozetler(u, urunler.BAGLI) | {'mt': urunler.ozet(u, 'mt')}
    return [_urun_kart(k, haklar, oz[k]) for k in urunler.SIRA]


def _kullanim(conn, uid, n):
    """Kullanıcının n günlük serileri: girişler, indirmeler, ürün girişleri + ürünlerden gelen ölçüler (usage_daily)."""
    gun = olay.gunler(n)
    ix = {g: i for i, g in enumerate(gun)}
    s = olay.seri(conn, ('giris', 'urun_giris'), n, uid)
    diziler = [{'k': 'giris', 'urun': 'skyrex', 'ad': 'Girişler', 'birim': '', 'veri': s['giris']},
               {'k': 'indirme', 'urun': 'mt', 'ad': 'İndirmeler', 'birim': '', 'veri': urunler.indirme_seri(conn, n, uid)[1]},
               {'k': 'urun_giris', 'urun': 'skyrex', 'ad': 'Ürün girişleri', 'birim': '', 'veri': s['urun_giris']}]
    adlar = {}
    for k in urunler.BAGLI:   # dizi adı / birimi ürünün son özetinden
        b, _ = urunler._onbellek(conn, uid, k)
        for d in ((b or {}).get('seri') or {}).get('diziler') or []:
            adlar[(k, d.get('k'))] = (d.get('ad') or d.get('k'), d.get('birim') or '')
    olcu = {}
    for r in conn.execute('SELECT product, metric, day, value FROM usage_daily WHERE user_id = ? AND day >= ? ORDER BY product, metric', (uid, gun[0])):
        if r['day'] in ix and r['product'] in settings.PRODUCTS:
            olcu.setdefault((r['product'], r['metric']), [0] * n)[ix[r['day']]] = r['value']
    for (k, mt), veri in sorted(olcu.items(), key=lambda x: (urunler.SIRA.index(x[0][0]) if x[0][0] in urunler.SIRA else 9, x[0][1])):
        ad, birim = adlar.get((k, mt), (mt, ''))
        diziler.append({'k': f'{k}.{mt}', 'urun': k, 'ad': f"{settings.PRODUCTS[k]['ad']} · {ad}", 'birim': birim, 'veri': veri})
    return gun, diziler


def _destek_acik(u):
    """Açık destek talebi sayısı (destek sistemi yanıt vermezse 0; kullanıcı başına 2 dk önbellek)."""
    c = _destek.get(u['id'])
    if c and time.time() - c[0] < 120:
        return c[1]
    try:
        ts = merkez.call('GET', '/api/federation/mastertool/tickets', params={'email': u['email']})
        n = sum(1 for t in ts if isinstance(t, dict) and str(t.get('status') or '').lower() not in ('kapali', 'kapalı', 'cozuldu', 'çözüldü', 'closed'))
    except Exception:
        n = 0
    if len(_destek) > 5000:
        _destek.clear()
    _destek[u['id']] = (time.time(), n)
    return n


def _indirmeler(conn, uid, limit):
    return [{'at': ep(r['at']), 'app': r['app'], 'ad': urunler._uygulama_adi(r['app']), 'version': r['version'], 'kind': r['kind'], 'ip': r['ip']}
            for r in conn.execute('SELECT d.at, d.app, d.kind, d.ip, r.version FROM downloads d LEFT JOIN releases r ON r.id = d.release_id '
                                  'WHERE d.user_id = ? ORDER BY d.id DESC LIMIT ?', (uid, limit))]


# ---------------- kullanıcı API'si ----------------
@app.get('/api/panel/ozet')
def panel_ozet(request: Request):
    with db.connect() as conn:
        u, _ = uye(request, conn)
        paket, haklar = _paket(conn, u['id'])
    kartlar = _urun_kartlari(u, haklar)
    destek = _destek_acik(u)
    with db.connect() as conn:
        uid, t30 = u['id'], time.time() - 30 * 86400
        say = lambda q, *a: conn.execute(q, a).fetchone()[0]   # noqa: E731
        gun, diziler = _kullanim(conn, uid, 30)
        son, _ = olay.listele(conn, uid, adet=8)
        return _json({'user': _user(u), 'paket': paket, 'urunler': kartlar,
                      'sayilar': {'oturum': say('SELECT COUNT(*) FROM sessions WHERE user_id = ?', uid),
                                  'indirme': say('SELECT COUNT(*) FROM downloads WHERE user_id = ?', uid),
                                  'giris_30g': say("SELECT COUNT(*) FROM events WHERE user_id = ? AND kind = 'giris' AND at >= ?", uid, t30),
                                  'urun_giris_30g': say("SELECT COUNT(*) FROM events WHERE user_id = ? AND kind = 'urun_giris' AND at >= ?", uid, t30),
                                  'destek_acik': destek},
                      'seri': {'gun': gun, 'diziler': [{'k': d['k'], 'ad': d['ad'], 'veri': d['veri']} for d in diziler if d['k'] != 'urun_giris']},
                      'son_olaylar': son})


@app.get('/api/panel/urun/{k}')
def panel_urun(k: str, request: Request, yenile: int = 0):
    if k not in urunler.SIRA:
        raise m.Err(404, 'not_found', 'Ürün bulunamadı')
    with db.connect() as conn:
        u, _ = uye(request, conn)
        _, haklar = _paket(conn, u['id'])
    taze = False
    if yenile == 1 and time.time() - _yenile.get(u['id'], 0) >= 30:   # önbelleği atlama: kullanıcı başına 30 sn'de bir
        if len(_yenile) > 5000:
            _yenile.clear()
        _yenile[u['id']] = time.time()
        taze = True
    o = urunler.ozet(u, k, yenile=taze)
    return _json({'urun': _urun_tanim(k, haklar), 'ozet': o['ozet'], 'bayat': bool(o['bayat']), 'guncelleme': o['guncelleme']})


@app.get('/api/panel/kullanim')
def panel_kullanim(request: Request, gun: int = 30):
    n = gun if gun in (30, 90, 365) else 30
    with db.connect() as conn:
        u, _ = uye(request, conn)
        g, diziler = _kullanim(conn, u['id'], n)
    return _json({'gun': g, 'diziler': diziler,
                  'toplamlar': [{'k': d['k'], 'ad': d['ad'], 'deger': round(sum(d['veri']), 2), 'birim': d['birim']} for d in diziler]})


@app.get('/api/panel/kayitlar')
def panel_kayitlar(request: Request, tur: str = '', urun: str = ''):
    sayfa, adet = _sayfa(request)
    with db.connect() as conn:
        u, _ = uye(request, conn)
        rows, toplam = olay.listele(conn, u['id'], tur[:30], urun[:20], sayfa, adet)
    return _json({'kayitlar': rows, 'toplam': toplam, 'sayfa': sayfa, 'adet': adet})


@app.get('/api/panel/indirmeler')
def panel_indirmeler(request: Request):
    with db.connect() as conn:
        u, _ = uye(request, conn)
        gun, veri = urunler.indirme_seri(conn, 90, u['id'])
        apps = [{'app': r['app'], 'ad': urunler._uygulama_adi(r['app']), 'adet': r['c']}
                for r in conn.execute('SELECT app, COUNT(*) c FROM downloads WHERE user_id = ? GROUP BY app ORDER BY c DESC', (u['id'],))]
        return _json({'indirmeler': _indirmeler(conn, u['id'], 500), 'seri': {'gun': gun, 'diziler': [{'k': 'indirme', 'ad': 'İndirmeler', 'veri': veri}]},
                      'uygulamalar': apps})


@app.put('/api/panel/profil')
async def panel_profil(request: Request):
    """Üyenin kendi adı (Hesabım › Ayarlar). E-posta, tür ve rol buradan DEĞİŞMEZ (gövdedeki başka alanlar yok sayılır)."""
    b = await m.body(request)
    with db.connect() as conn:
        u, _ = uye(request, conn)
        m.rate(request, 'panel-profil', 20, 600)
        name = re.sub(r'\s+', ' ', str(b.get('name') or '')).strip()[:80]
        if len(name) < 2:
            raise m.Err(422, 'invalid_name', 'Adınızı girin')
        if name != u['name']:
            conn.execute('UPDATE users SET name = ? WHERE id = ?', (name, u['id']))
            olay.yaz(conn, 'hesap', user=u, request=request, detail={'islem': 'ad'})
            conn.commit()
        return _json({'ok': True, 'user': _user(conn.execute('SELECT * FROM users WHERE id = ?', (u['id'],)).fetchone())})


# ---------------- yönetim: özet ----------------
def _mt_yonetim(conn):
    gun, veri = urunler.indirme_seri(conn, 90)
    say = lambda q, *a: conn.execute(q, a).fetchone()[0]   # noqa: E731
    return {'uye': say('SELECT COUNT(DISTINCT user_id) FROM (SELECT user_id FROM downloads UNION SELECT user_id FROM libraries '
                       "UNION SELECT user_id FROM sessions WHERE kind IN ('app', 'sso'))"),
            'aktif_24s': say("SELECT COUNT(DISTINCT user_id) FROM sessions WHERE kind IN ('app', 'sso') AND last_seen >= ?", time.time() - 86400),
            'bekleyen': 0,
            'sayaclar': [{'k': 'indirme', 'ad': 'Toplam indirme', 'deger': say('SELECT COUNT(*) FROM downloads'), 'birim': ''},
                         {'k': 'kutuphane', 'ad': 'Eşitlenen kütüphane', 'deger': say('SELECT COUNT(*) FROM libraries'), 'birim': ''},
                         {'k': 'surum', 'ad': 'Yayımlanan sürüm', 'deger': say('SELECT COUNT(*) FROM releases'), 'birim': ''}],
            'seri': {'gun': gun, 'diziler': [{'k': 'indirme', 'ad': 'İndirmeler', 'birim': '', 'veri': veri}]}}


def _yerel_seri(conn, k):
    """Ürün yönetim özeti vermiyorsa: merkezin bildiği üyelerin toplam kullanımı (usage_daily)."""
    gun = olay.gunler(90)
    ix = {g: i for i, g in enumerate(gun)}
    d = {}
    for r in conn.execute('SELECT metric, day, SUM(value) v FROM usage_daily WHERE product = ? AND day >= ? GROUP BY metric, day', (k, gun[0])):
        if r['day'] in ix:
            d.setdefault(r['metric'], [0] * 90)[ix[r['day']]] = r['v']
    return {'gun': gun, 'diziler': [{'k': mt, 'ad': mt, 'birim': '', 'veri': v} for mt, v in sorted(d.items())]}


# ---------------- herkese açık sayaç (skyrex.com.tr ana sayfası) ----------------
# Yalnız iki toplam: etkin hesap sayısı ve Hürzeka'da bugüne dek işlenen token. Kişisel veri, ülke ya da ürün kırılımı YOKTUR.
SAYAC_KOKEN = ('https://skyrex.com.tr', 'https://www.skyrex.com.tr')
_sayac = {'at': 0.0, 'v': None, 'token': None}


@app.get('/api/genel/sayac')
def genel_sayac(request: Request):
    if m.site_of(request) != 'hs':
        raise m.Err(404, 'not_found', 'Bulunamadı')
    now = time.time()
    if not _sayac['v'] or now - _sayac['at'] > 600:
        with db.connect() as conn:
            hesap = conn.execute("SELECT COUNT(*) FROM users WHERE status = 'AKTIF'").fetchone()[0]
        try:   # Hürzeka'ya ulaşılamazsa son bilinen değer korunur
            o = urunler.yonetim('hz', '/yonetim/ozet')
            for x in urunler.yonetim_ozet_temiz(o.get('veri'))['sayaclar'] if o.get('veri') else ():
                if x.get('k') == 'token_toplam' and x.get('deger'):
                    _sayac['token'] = int(x['deger'])
        except Exception:
            pass
        _sayac.update(at=now, v={'hesap': int(hesap), 'token': _sayac['token'], 'guncelleme': int(now)})
    bas = {'Cache-Control': 'public, max-age=300', 'Vary': 'Origin'}
    koken = request.headers.get('origin') or ''
    if koken in SAYAC_KOKEN:
        bas['Access-Control-Allow-Origin'] = koken
    return JSONResponse(_sayac['v'], headers=bas)


@app.get('/api/yonetim/ozet')
def y_ozet(request: Request):
    with db.connect() as conn:
        yonetici(request, conn)
    uo = urunler.yonetim_hepsi('/yonetim/ozet')
    with db.connect() as conn:
        now = time.time()
        say = lambda q, *a: conn.execute(q, a).fetchone()[0]   # noqa: E731
        durum = {r['status']: r['n'] for r in conn.execute('SELECT status, COUNT(*) n FROM users GROUP BY status')}
        planlar = {p['key']: p for p in uyelik.plans(conn, all_=True)}
        gelir, dagilim = 0.0, {}
        for r in conn.execute("SELECT plan, period, COUNT(*) n FROM subscriptions WHERE status IN ('ACTIVE', 'UNPAID') GROUP BY plan, period"):
            p = planlar.get(r['plan'])
            if p:
                gelir += r['n'] * (p['monthly'] if r['period'] == 'aylik' else p['yearly'] / 12)
        for r in conn.execute(f'SELECT s.plan, COUNT(*) n FROM subscriptions s WHERE {PAID_SQL} GROUP BY s.plan', (now,)):
            dagilim[r['plan']] = dagilim.get(r['plan'], 0) + r['n']
        for r in conn.execute(f'SELECT g.plan, COUNT(DISTINCT g.user_id) n FROM grants g WHERE g.until > ? AND NOT EXISTS '
                              f'(SELECT 1 FROM subscriptions s WHERE s.user_id = g.user_id AND {PAID_SQL}) GROUP BY g.plan', (now, now)):
            dagilim[r['plan']] = dagilim.get(r['plan'], 0) + r['n']
        ucretli = sum(v for k, v in dagilim.items() if k != uyelik.FREE)
        dagilim[uyelik.FREE] = max(0, sum(durum.values()) - ucretli)
        urun_ozet = []
        for k in urunler.SIRA:
            if k == 'mt':
                urun_ozet.append({'k': 'mt', 'ad': settings.PRODUCTS['mt']['ad'], 'bagli': True, 'bayat': False, 'neden': None} | _mt_yonetim(conn))
                continue
            o = uo[k]
            t = urunler.yonetim_ozet_temiz(o['veri'])
            if o['veri'] is None:
                t['seri'] = _yerel_seri(conn, k)
            urun_ozet.append({'k': k, 'ad': settings.PRODUCTS[k]['ad'], 'bagli': o['bagli'], 'bayat': o['bayat'], 'neden': o['neden']} | t)
        gun = olay.gunler(90)
        s = olay.seri(conn, ('kayit', 'giris', 'giris_hatali', 'urun_giris'), 90)
        adlar = (('kayit', 'Kayıtlar'), ('giris', 'Girişler'), ('giris_hatali', 'Hatalı girişler'), ('indirme', 'İndirmeler'), ('urun_giris', 'Ürün girişleri'))
        s['indirme'] = urunler.indirme_seri(conn, 90)[1]
        son = [_y_olay(r) for r in conn.execute(_Y_OLAY_SQL + ' ORDER BY e.at DESC, e.id DESC LIMIT 20')]
        return _json({'sayilar': {'hesap': sum(durum.values()), 'aktif': durum.get('AKTIF', 0), 'bekleyen': durum.get('BEKLIYOR', 0),
                                  'askida': durum.get('ASKIDA', 0), 'kurumsal': say("SELECT COUNT(*) FROM users WHERE kind = 'kurumsal'"),
                                  'abone': say("SELECT COUNT(*) FROM subscriptions WHERE status IN ('ACTIVE', 'UNPAID')"), 'aylik_gelir': round(gelir, 2),
                                  'oturum': say('SELECT COUNT(*) FROM sessions'),
                                  'giris_24s': say("SELECT COUNT(*) FROM events WHERE kind = 'giris' AND at >= ?", now - 86400),
                                  'hatali_giris_24s': say("SELECT COUNT(*) FROM events WHERE kind = 'giris_hatali' AND at >= ?", now - 86400),
                                  'indirme_30g': say('SELECT COUNT(*) FROM downloads WHERE at >= ?', time.strftime('%Y-%m-%dT%H:%M:%S', time.localtime(now - 30 * 86400))),
                                  'onay_bekleyen': durum.get('BEKLIYOR', 0) + int(sum(x['bekleyen'] for x in urun_ozet))},
                      'seri': {'gun': gun, 'diziler': [{'k': k, 'ad': ad, 'veri': s[k]} for k, ad in adlar]},
                      'paket_dagilim': [{'key': p['key'], 'name': p['name'], 'adet': dagilim.get(p['key'], 0)} for p in planlar.values()],
                      'urunler': urun_ozet, 'son_olaylar': son})


# ---------------- yönetim: hesaplar ----------------
SIRALA = {'yeni': 'u.id DESC', 'eski': 'u.id ASC', 'email': 'u.email COLLATE NOCASE ASC', '-email': 'u.email COLLATE NOCASE DESC',
          'ad': 'u.name COLLATE NOCASE ASC', '-ad': 'u.name COLLATE NOCASE DESC', 'son_giris': 'u.last_login IS NULL, u.last_login DESC',
          '-son_giris': 'u.last_login IS NOT NULL, u.last_login ASC'}
SIRALA |= {'-created_at': SIRALA['yeni'], 'created_at': SIRALA['eski'], 'name': SIRALA['ad'], '-name': SIRALA['-ad'],
           '-last_login': SIRALA['son_giris'], 'last_login': SIRALA['-son_giris'], 'id': 'u.id ASC', '-id': 'u.id DESC'}


@app.get('/api/yonetim/hesaplar')
def y_hesaplar(request: Request, ara: str = '', tur: str = '', durum: str = '', paket: str = '', rol: str = '', sirala: str = ''):
    sayfa, adet = _sayfa(request)
    now = time.time()
    w, a = [], []
    ara = ara.strip()[:100]
    if ara:
        w.append("(u.email LIKE ? ESCAPE '\\' OR duz(u.name) LIKE ? ESCAPE '\\' OR duz(IFNULL(b.company, '')) LIKE ? ESCAPE '\\'" + (' OR u.id = ?)' if ara.isdigit() else ')'))
        a += [olay.like(ara)] + [olay.like(db.duz(ara))] * 2 + ([int(ara)] if ara.isdigit() else [])
    if tur in ('bireysel', 'kurumsal'):
        w.append('u.kind = ?'); a.append(tur)
    if durum.upper() in ('AKTIF', 'BEKLIYOR', 'ASKIDA'):
        w.append('u.status = ?'); a.append(durum.upper())
    if rol in ('uye', 'yonetici'):
        w.append('u.role = ?'); a.append(rol)
    if paket:
        ucretli = (f'(EXISTS (SELECT 1 FROM subscriptions s WHERE s.user_id = u.id AND {PAID_SQL} {{p}}) '
                   'OR EXISTS (SELECT 1 FROM grants g WHERE g.user_id = u.id AND g.until > ? {g}))')
        if paket == uyelik.FREE:
            w.append('NOT ' + ucretli.format(p='', g='')); a += [now, now]
        else:
            w.append(ucretli.format(p='AND s.plan = ?', g='AND g.plan = ?')); a += [now, paket[:40], now, paket[:40]]
    where = (' WHERE ' + ' AND '.join(w)) if w else ''
    with db.connect() as conn:
        yonetici(request, conn)
        toplam = conn.execute(f'SELECT COUNT(*) FROM users u LEFT JOIN billing b ON b.user_id = u.id{where}', a).fetchone()[0]
        rows = conn.execute(
            'SELECT u.id, u.email, u.name, u.kind, u.role, u.status, u.created_at, u.last_login, b.company, '
            '(SELECT COUNT(*) FROM sessions x WHERE x.user_id = u.id) oturum, (SELECT COUNT(*) FROM downloads d WHERE d.user_id = u.id) indirme '
            f'FROM users u LEFT JOIN billing b ON b.user_id = u.id{where} ORDER BY {SIRALA.get(sirala, SIRALA["yeni"])} LIMIT ? OFFSET ?',
            (*a, adet, (sayfa - 1) * adet)).fetchall()
        out = []
        for r in rows:
            e = uyelik.effective(conn, r['id'], now)
            out.append({'id': r['id'], 'email': r['email'], 'name': r['name'], 'kind': r['kind'], 'role': r['role'], 'status': r['status'],
                        'created_at': ep(r['created_at']), 'last_login': ep(r['last_login']),
                        'paket': {'key': e['plan']['key'], 'name': e['plan']['name'], 'kaynak': e['kaynak']},
                        'oturum': r['oturum'], 'indirme': r['indirme'], 'company': r['company'] or ''})
        return _json({'hesaplar': out, 'toplam': toplam, 'sayfa': sayfa, 'adet': adet})


def _hedef(conn, uid):
    u = conn.execute('SELECT * FROM users WHERE id = ?', (uid,)).fetchone()
    if not u:
        raise m.Err(404, 'not_found', 'Hesap bulunamadı')
    return u


def _baska_yonetici(conn, uid):
    """uid dışında etkin (AKTIF) yönetici var mı?"""
    return bool(conn.execute("SELECT 1 FROM users WHERE role = 'yonetici' AND status = 'AKTIF' AND id != ?", (uid,)).fetchone())


@app.get('/api/yonetim/hesaplar/{uid}')
def y_hesap(uid: int, request: Request):
    with db.connect() as conn:
        yonetici(request, conn)
        t = _hedef(conn, uid)
        paket, haklar = _paket(conn, uid)
    kartlar = _urun_kartlari(t, haklar)
    with db.connect() as conn:
        sub = uyelik.sub_public(conn, uid)
        if sub:
            sub |= {'started_at': ep(sub['started_at']), 'canceled_at': ep(sub['canceled_at'])}
        gun, diziler = _kullanim(conn, uid, 30)
        return _json({
            'user': _user(t) | {'status': t['status'], 'verified_at': ep(t['verified_at']), 'note': t['note'] or ''},
            'paket': paket, 'subscription': sub,
            'grants': [{'id': g['id'], 'plan': g['plan'], 'until': g['until'], 'reason': g['reason'] or '', 'created_at': ep(g['created_at']),
                        'aktif': g['until'] > time.time()}
                       for g in conn.execute('SELECT * FROM grants WHERE user_id = ? ORDER BY until DESC LIMIT 50', (uid,))],
            'billing': uyelik.billing_get(conn, uid),   # kimlik numarası maskeli (identity_mask)
            'sessions': [{'id': x['id'], 'kind': x['kind'], 'app': x['app'], 'app_ad': urunler._uygulama_adi(x['app']) if x['app'] else '', 'device': x['device'], 'app_version': x['app_version'], 'ip': x['ip'],
                          'created_at': ep(x['created_at']), 'last_seen': x['last_seen']}
                         for x in conn.execute('SELECT * FROM sessions WHERE user_id = ? ORDER BY last_seen DESC LIMIT 200', (uid,))],
            'indirmeler': _indirmeler(conn, uid, 50),
            'kayitlar': [_y_olay(r) for r in conn.execute(_Y_OLAY_SQL + ' WHERE e.user_id = ? ORDER BY e.at DESC, e.id DESC LIMIT 100', (uid,))],
            'urunler': kartlar, 'seri': {'gun': gun, 'diziler': diziler}})


@app.put('/api/yonetim/hesaplar/{uid}')
async def y_hesap_guncelle(uid: int, request: Request):
    b = await y_govde(request)
    with db.connect() as conn:
        me, _ = yonetici(request, conn)
        t = _hedef(conn, uid)
        degisen = {}
        st = b.get('status', t['status'])
        role = b.get('role', t['role'])
        if 'status' in b and st not in ('AKTIF', 'ASKIDA'):
            raise m.Err(422, 'invalid', 'Durum AKTIF ya da ASKIDA olmalı')
        if 'role' in b and role not in ('uye', 'yonetici'):
            raise m.Err(422, 'invalid', 'Rol uye ya da yonetici olmalı')
        if 'kind' in b and b['kind'] not in ('bireysel', 'kurumsal'):
            raise m.Err(422, 'invalid', 'Tür bireysel ya da kurumsal olmalı')
        # koruyucular: yönetici kendi rolünü düşüremez / kendini askıya alamaz; son etkin yönetici düşürülemez / askıya alınamaz
        if t['role'] == 'yonetici' and (role != 'yonetici' or st == 'ASKIDA'):
            if t['id'] == me['id']:
                raise m.Err(409, 'self_change', 'Kendi yönetici rolünüzü düşüremez, kendi hesabınızı askıya alamazsınız')
            if not _baska_yonetici(conn, t['id']):
                raise m.Err(409, 'last_admin', 'Son yönetici düşürülemez ya da askıya alınamaz')
        if role == 'yonetici' and t['role'] != 'yonetici' and st != 'AKTIF':
            raise m.Err(409, 'not_active', 'Yönetici rolü yalnız etkin (doğrulanmış) hesaba verilebilir')
        if 'status' in b and st != t['status']:
            conn.execute('UPDATE users SET status = ?, verified_at = COALESCE(verified_at, ?) WHERE id = ?', (st, db.now() if st == 'AKTIF' else None, uid))
            if st == 'ASKIDA':
                conn.execute('DELETE FROM sessions WHERE user_id = ?', (uid,))   # askıya alınan hemen düşer
            degisen['status'] = st
            olay.yaz(conn, 'hesap', user=t, detail={'islem': 'aski' if st == 'ASKIDA' else 'aktif', 'kaynak': 'yonetim'})
        if 'role' in b and role != t['role']:
            conn.execute('UPDATE users SET role = ? WHERE id = ?', (role, uid))
            degisen['role'] = role
        if 'kind' in b and b['kind'] != t['kind']:
            conn.execute('UPDATE users SET kind = ? WHERE id = ?', (b['kind'], uid))
            degisen['kind'] = b['kind']
        if 'name' in b:
            name = re.sub(r'\s+', ' ', str(b['name'] or '')).strip()[:80]
            if len(name) < 2:
                raise m.Err(422, 'invalid_name', 'Ad en az 2 karakter olmalı')
            if name != t['name']:
                conn.execute('UPDATE users SET name = ? WHERE id = ?', (name, uid))
                degisen['name'] = name
        if 'note' in b:
            note = str(b['note'] or '').strip()[:1000] or None
            if note != t['note']:
                conn.execute('UPDATE users SET note = ? WHERE id = ?', (note, uid))
                degisen['note'] = True   # not metni olay günlüğüne yazılmaz
        if degisen:
            _iz(conn, request, me, 'hesap_guncelle', t, degisen=degisen)
        conn.commit()
        t = _hedef(conn, uid)
        return _json({'ok': True, 'degisen': sorted(degisen), 'user': _user(t) | {'status': t['status'], 'note': t['note'] or ''}})


@app.post('/api/yonetim/hesaplar/{uid}/oturum-kapat')
def y_oturum_kapat(uid: int, request: Request):
    with db.connect() as conn:
        me, s = yonetici(request, conn)
        t = _hedef(conn, uid)
        n = conn.execute('DELETE FROM sessions WHERE user_id = ? AND id != ?', (uid, s['id'] if uid == me['id'] else 0)).rowcount   # kendi oturumu kalır
        olay.yaz(conn, 'oturum_kapat', user=t, detail={'tur': 'hepsi', 'adet': n, 'kaynak': 'yonetim'})
        _iz(conn, request, me, 'oturum_kapat', t, adet=n)
        conn.commit()
    return _json({'ok': True, 'kapatilan': n})


def _posta(request, uid, tur):
    with db.connect() as conn:
        me, _ = yonetici(request, conn)
        m.rate(request, 'yonetim-posta', 30, 600)
        t = _hedef(conn, uid)
        if not mailer.enabled():
            raise m.Err(503, 'mail_disabled', 'E-posta gönderimi yapılandırılmamış')
        if tur == 'verify':
            if t['status'] != 'BEKLIYOR':
                raise m.Err(409, 'already_verified', 'Bu hesabın e-postası zaten doğrulanmış')
            conn.execute("UPDATE tokens SET used_at = ? WHERE user_id = ? AND kind = 'verify' AND used_at IS NULL", (db.now(), uid))
            tok = m.new_token(conn, uid, 'verify', settings.VERIFY_HOURS * 3600)
        else:
            if t['status'] == 'ASKIDA':
                raise m.Err(409, 'suspended', 'Askıdaki hesaba sıfırlama postası gönderilmez')
            conn.execute("UPDATE tokens SET used_at = ? WHERE user_id = ? AND kind = 'reset' AND used_at IS NULL", (db.now(), uid))
            tok = m.new_token(conn, uid, 'reset', settings.RESET_MINUTES * 60, salt=m.b64salt())
        _iz(conn, request, me, 'dogrulama_postasi' if tur == 'verify' else 'sifirlama_postasi', t)
        conn.commit()
    if tur == 'verify':
        mailer.send_verify(t['email'], t['name'], m.acct(f'/dogrula/{tok}', 'hs'), 'hs')
    else:
        mailer.send_reset(t['email'], t['name'], m.acct(f'/sifre-sifirla/{tok}', 'hs'), 'hs')
    return _json({'ok': True})


@app.post('/api/yonetim/hesaplar/{uid}/sifirlama-postasi')
def y_sifirlama_postasi(uid: int, request: Request):
    return _posta(request, uid, 'reset')


@app.post('/api/yonetim/hesaplar/{uid}/dogrulama-postasi')
def y_dogrulama_postasi(uid: int, request: Request):
    return _posta(request, uid, 'verify')


@app.post('/api/yonetim/hesaplar/{uid}/hediye')
async def y_hediye(uid: int, request: Request):
    b = await y_govde(request)
    with db.connect() as conn:
        me, _ = yonetici(request, conn)
        t = _hedef(conn, uid)
        plan, neden = str(b.get('plan') or '')[:40], re.sub(r'\s+', ' ', str(b.get('neden') or '')).strip()[:200]
        gun = _int(b.get('gun'), 0, 0, 100000)
        uyelik_api._wrap(lambda: uyelik.grant(conn, uid, plan, gun, neden))   # paket / süre denetimi + 'paket' olayı
        gid = conn.execute('SELECT MAX(id) FROM grants WHERE user_id = ?', (uid,)).fetchone()[0]
        _iz(conn, request, me, 'hediye_ver', t, plan=plan, gun=gun, hediye=gid)
        conn.commit()
    return _json({'ok': True, 'id': gid})


@app.delete('/api/yonetim/hesaplar/{uid}/hediye/{gid}')
def y_hediye_sil(uid: int, gid: int, request: Request):
    with db.connect() as conn:
        me, _ = yonetici(request, conn)
        t = _hedef(conn, uid)
        g = conn.execute('SELECT * FROM grants WHERE id = ? AND user_id = ?', (gid, uid)).fetchone()   # yalnız bu hesabın hediyesi
        if not g:
            raise m.Err(404, 'not_found', 'Hediye paket bulunamadı')
        conn.execute('DELETE FROM grants WHERE id = ?', (gid,))
        olay.yaz(conn, 'paket', user=t, detail={'islem': 'paket_geri_alindi', 'plan': g['plan']})
        _iz(conn, request, me, 'hediye_sil', t, plan=g['plan'], hediye=gid)
        conn.commit()
    return _json({'ok': True})


def _hesap_sil(conn, request, me, t, islem):
    """Hesabı siler (bağlı kayıtlar ON DELETE CASCADE ile gider; olay günlüğü e-postayla kalır). Etkin abonelik önce iyzico'da iptal edilir —
    edilemezse hesap SİLİNMEZ (kart çekilmeye devam etmesin)."""
    if t['role'] == 'yonetici':
        raise m.Err(409, 'admin_account', 'Yönetici hesabı silinemez; önce rolünü düşürün')
    sub = conn.execute('SELECT status FROM subscriptions WHERE user_id = ?', (t['id'],)).fetchone()
    if sub and sub['status'] in (iyzico.ACTIVE, iyzico.UNPAID):
        uyelik_api._wrap(lambda: uyelik.cancel(conn, t['id']))
    conn.execute('DELETE FROM users WHERE id = ?', (t['id'],))
    olay.yaz(conn, 'hesap', email=t['email'], detail={'islem': 'silme', 'kaynak': 'yonetim'})
    olay.yaz(conn, 'yonetim', email=t['email'], request=request, actor_id=me['id'], detail={'islem': islem, 'hedef': t['id']})
    conn.commit()


@app.delete('/api/yonetim/hesaplar/{uid}')
async def y_hesap_sil(uid: int, request: Request):
    try:
        b = await request.json()
    except Exception:
        b = {}
    email = str(b.get('email') or '').strip().lower() if isinstance(b, dict) else ''
    await run_in_threadpool(_hesap_sil_is, request, uid, email)   # iyzico iptali ağ çağrısıdır: bağlantı da iş parçacığında açılır
    return _json({'ok': True})


def _hesap_sil_is(request, uid, email):
    with db.connect() as conn:
        me, _ = yonetici(request, conn)
        t = _hedef(conn, uid)
        if email != t['email'].lower():   # yazarak onay
            raise m.Err(422, 'confirm_email', 'Silmek için hesabın e-posta adresini aynen yazın')
        _hesap_sil(conn, request, me, t, 'hesap_sil')


# ---------------- yönetim: firmalar, onaylar, kayıtlar ----------------
def _kaynaklar(sonuc):
    return [{'urun': k, 'bagli': sonuc[k]['bagli'], 'bayat': sonuc[k]['bayat'], 'neden': sonuc[k]['neden']} for k in urunler.BAGLI]


def _epostalar(conn, emails):
    """e-posta → merkezdeki hesap kimliği."""
    emails = sorted({e.lower() for e in emails if e})[:900]
    if not emails:
        return {}
    return {r['email'].lower(): r['id'] for r in conn.execute(f"SELECT id, email FROM users WHERE email IN ({','.join('?' * len(emails))})", emails)}


@app.get('/api/yonetim/firmalar')
def y_firmalar(request: Request, ara: str = '', urun: str = ''):
    with db.connect() as conn:
        yonetici(request, conn)
    sonuc = urunler.yonetim_hepsi('/yonetim/firmalar')
    out = []
    with db.connect() as conn:
        now = time.time()
        for r in conn.execute("SELECT u.*, b.company FROM users u LEFT JOIN billing b ON b.user_id = u.id WHERE u.kind = 'kurumsal' ORDER BY u.id DESC LIMIT 2000"):
            out.append({'urun': 'skyrex', 'id': str(r['id']), 'ad': r['company'] or r['name'], 'tur': 'kurumsal', 'durum': r['status'], 'kullanici': 1,
                        'paket': uyelik.effective(conn, r['id'], now)['plan']['name'], 'olusturma': ep(r['created_at']), 'son_gorulme': ep(r['last_login']),
                        'yonetici_email': r['email'], 'hesap_id': r['id']})
        dis = []
        for k in urunler.BAGLI:
            for f in urunler._liste((sonuc[k]['veri'] or {}).get('firmalar'), 2000):
                dis.append({'urun': k, 'id': urunler._s(f.get('id'), 100), 'ad': urunler._s(f.get('ad'), 200), 'tur': urunler._s(f.get('tur'), 20),
                            'durum': urunler._s(f.get('durum'), 30), 'kullanici': urunler._n(f.get('kullanici')), 'paket': urunler._s(f.get('paket'), 60),
                            'olusturma': urunler._t(f.get('olusturma')), 'son_gorulme': urunler._t(f.get('son_gorulme')),
                            'yonetici_email': urunler._s(f.get('yonetici_email'), 254).lower()})
        ids = _epostalar(conn, [f['yonetici_email'] for f in dis])
        out += [f | {'hesap_id': ids.get(f['yonetici_email'])} for f in dis]
    ara = db.duz(ara.strip())[:100]
    if urun:
        out = [f for f in out if f['urun'] == urun]
    if ara:
        out = [f for f in out if ara in db.duz(f['ad']) or ara in f['yonetici_email'].lower()]
    return _json({'firmalar': out, 'kaynaklar': _kaynaklar(sonuc)})


@app.get('/api/yonetim/onaylar')
def y_onaylar(request: Request):
    with db.connect() as conn:
        yonetici(request, conn)
        out = [{'urun': 'skyrex', 'id': str(r['id']), 'email': r['email'], 'ad': r['name'], 'at': ep(r['created_at']), 'ayrinti': 'E-posta doğrulanmadı'}
               for r in conn.execute("SELECT id, email, name, created_at FROM users WHERE status = 'BEKLIYOR' ORDER BY id DESC LIMIT 1000")]
    sonuc = urunler.yonetim_hepsi('/yonetim/bekleyen')
    for k in urunler.BAGLI:
        for x in urunler._liste((sonuc[k]['veri'] or {}).get('bekleyen'), 1000):
            out.append({'urun': k, 'id': urunler._s(x.get('id'), 100), 'email': urunler._s(x.get('email'), 254), 'ad': urunler._s(x.get('ad'), 200),
                        'at': urunler._t(x.get('at')), 'ayrinti': urunler._s(x.get('ayrinti'), 300)})
    return _json({'onaylar': out, 'kaynaklar': _kaynaklar(sonuc)})


def _onay_skyrex(request, kimlik, karar):
    with db.connect() as conn:
        me, _ = yonetici(request, conn)
        t = _hedef(conn, _int(kimlik, 0, 0, 2 ** 62))
        if t['status'] != 'BEKLIYOR':
            raise m.Err(409, 'not_pending', 'Bu hesap onay beklemiyor')
        if karar == 'onay':
            conn.execute("UPDATE users SET status = 'AKTIF', verified_at = COALESCE(verified_at, ?) WHERE id = ?", (db.now(), t['id']))
            conn.execute("UPDATE tokens SET used_at = ? WHERE user_id = ? AND kind = 'verify' AND used_at IS NULL", (db.now(), t['id']))
            olay.yaz(conn, 'hesap', user=t, detail={'islem': 'aktif', 'kaynak': 'yonetim'})
            _iz(conn, request, me, 'onay', t, urun='skyrex')
            conn.commit()
        else:
            _hesap_sil(conn, request, me, t, 'onay_ret')


def _onay_urun(request, k, kimlik, karar):
    with db.connect() as conn:
        yonetici(request, conn)
    try:
        urunler.yonetim_onay(k, kimlik, karar)
    except urunler.UrunHata as e:
        if e.neden == 'hazir_degil':
            raise m.Err(409, 'product_not_ready', 'Bu ürünün bağlantısı henüz kurulmadı')
        raise m.Err(502, 'product_error', 'Ürün şu an yanıt vermiyor; biraz sonra yeniden deneyin')
    with db.connect() as conn:
        me, _ = yonetici(request, conn)
        olay.yaz(conn, 'yonetim', request=request, actor_id=me['id'], product=k, detail={'islem': 'onay' if karar == 'onay' else 'onay_ret', 'urun': k,
                                                                                         'hedef': str(kimlik)[:100]})
        conn.commit()


@app.post('/api/yonetim/onaylar')
async def y_onay(request: Request):
    b = await y_govde(request)
    k, kimlik, karar = str(b.get('urun') or ''), b.get('id'), b.get('karar')
    if karar not in ('onay', 'ret') or kimlik in (None, '') or not isinstance(kimlik, (str, int)) or k not in ('skyrex',) + urunler.BAGLI:
        raise m.Err(422, 'invalid', 'İstek geçersiz')
    await run_in_threadpool(_onay_skyrex if k == 'skyrex' else lambda r, i, c: _onay_urun(r, k, i, c), request, kimlik, karar)
    return _json({'ok': True})


_Y_OLAY_SQL = 'SELECT e.*, a.email AS actor_email FROM events e LEFT JOIN users a ON a.id = e.actor_id'


def _y_olay(r):
    return {'kaynak': 'skyrex'} | olay.satir(r) | {'email': r['email'], 'user_id': r['user_id'], 'actor_email': r['actor_email']}


@app.get('/api/yonetim/kayitlar')
def y_kayitlar(request: Request, ara: str = '', tur: str = '', urun: str = '', kaynak: str = 'skyrex', hesap: int = 0):
    sayfa, adet = _sayfa(request)
    ara = ara.strip()[:100]
    with db.connect() as conn:
        yonetici(request, conn)
        if kaynak in ('', 'skyrex'):
            w, a = [], []
            if ara:
                w.append("(e.email LIKE ? ESCAPE '\\' OR e.ip LIKE ? ESCAPE '\\' OR e.device LIKE ? ESCAPE '\\' OR e.detail LIKE ? ESCAPE '\\')")
                a += [olay.like(ara)] * 4
            if tur:
                w.append('e.kind = ?'); a.append(tur[:30])
            if urun:
                w.append('e.product = ?'); a.append(urun[:20])
            if hesap:
                w.append('e.user_id = ?'); a.append(hesap)
            where = (' WHERE ' + ' AND '.join(w)) if w else ''
            toplam = conn.execute(f'SELECT COUNT(*) FROM events e{where}', a).fetchone()[0]
            rows = [_y_olay(r) for r in conn.execute(f'{_Y_OLAY_SQL}{where} ORDER BY e.at DESC, e.id DESC LIMIT ? OFFSET ?', (*a, adet, (sayfa - 1) * adet))]
            return _json({'kayitlar': rows, 'toplam': toplam, 'sayfa': sayfa, 'adet': adet, 'kaynaklar': []})
    if kaynak not in urunler.BAGLI:
        raise m.Err(422, 'invalid', 'Kaynak geçersiz')
    o = urunler.yonetim(kaynak, '/yonetim/kayitlar', {'sonra': 0, 'limit': 200})
    rows = [{'kaynak': kaynak, 'id': None, 'at': urunler._t(x.get('at')), 'email': urunler._s(x.get('email'), 254).lower(), 'user_id': None,
             'kind': urunler.olay_turu(urunler._s(x.get('tur'), 40)), 'product': kaynak, 'ip': urunler._s(x.get('ip'), 64), 'ua': '', 'device': urunler._s(x.get('cihaz'), 120),
             'detail': {'ayrinti': urunler._s(x.get('ayrinti'), 300)}, 'actor_email': None}
            for x in urunler._liste((o['veri'] or {}).get('kayitlar'), 2000)]
    if tur:
        rows = [r for r in rows if r['kind'] == tur]
    if ara:
        q = ara.lower()
        rows = [r for r in rows if q in r['email'] or q in r['ip'] or q in r['device'].lower() or q in r['detail']['ayrinti'].lower()]
    rows.sort(key=lambda r: r['at'] or 0, reverse=True)
    with db.connect() as conn:
        ids = _epostalar(conn, [r['email'] for r in rows])
    parca = [r | {'user_id': ids.get(r['email'])} for r in rows[(sayfa - 1) * adet:sayfa * adet]]
    return _json({'kayitlar': parca, 'toplam': len(rows), 'sayfa': sayfa, 'adet': adet,
                  'kaynaklar': [{'urun': kaynak, 'bagli': o['bagli'], 'bayat': o['bayat'], 'neden': o['neden']}]})


# ---------------- yönetim: paketler, abonelikler, ödemeler ----------------
@app.get('/api/yonetim/paketler')
def y_paketler(request: Request):
    with db.connect() as conn:
        yonetici(request, conn)
        return _json({'plans': uyelik.plans(conn, all_=True), 'payment': iyzico.status(),
                      'products': {k: settings.PRODUCTS[k]['ad'] for k in uyelik_api.PRODUCT_ORDER},
                      'aboneler': {r['plan']: r['n'] for r in conn.execute(
                          "SELECT plan, COUNT(*) n FROM subscriptions WHERE status IN ('ACTIVE', 'UNPAID') GROUP BY plan")}})


@app.put('/api/yonetim/paketler/{key}')
async def y_paket_guncelle(key: str, request: Request):
    b = await y_govde(request)
    with db.connect() as conn:
        me, _ = yonetici(request, conn)
        p = uyelik_api.plan_update(conn, key, b)   # /api/sm/admin/uyelik/paket ile aynı kurallar
        _iz(conn, request, me, 'paket_guncelle', None, paket=key, alanlar=sorted(k for k in ('monthly', 'yearly', 'name', 'active', 'rights') if k in b))
        conn.commit()
        return _json(p)


@app.get('/api/yonetim/abonelikler')
def y_abonelikler(request: Request):
    with db.connect() as conn:
        yonetici(request, conn)
        subs = [dict(r) | {'started_at': ep(r['started_at']), 'canceled_at': ep(r['canceled_at'])} for r in conn.execute(
            'SELECT s.user_id, u.email, u.name, s.plan, s.period, s.status, s.started_at, s.period_end, s.canceled_at, s.next_plan, s.unpaid_since '
            'FROM subscriptions s JOIN users u ON u.id = s.user_id ORDER BY s.updated_at DESC LIMIT 2000')]
        grants = [dict(r) | {'created_at': ep(r['created_at'])} for r in conn.execute(
            'SELECT g.id, g.user_id, u.email, u.name, g.plan, g.until, g.reason, g.created_at FROM grants g JOIN users u ON u.id = g.user_id '
            'WHERE g.until > ? ORDER BY g.until LIMIT 2000', (time.time(),))]
        return _json({'abonelikler': subs, 'hediyeler': grants})


ODEME_DETAY = ('plan', 'period', 'status', 'days', 'iyziEventType')   # pay_events gövdesinden arayüze dönen alanlar (ham bildirim dönmez)


@app.get('/api/yonetim/odemeler')
def y_odemeler(request: Request):
    sayfa, adet = _sayfa(request)
    with db.connect() as conn:
        yonetici(request, conn)
        toplam = conn.execute('SELECT COUNT(*) FROM pay_sessions').fetchone()[0]
        rows = [dict(r) | {'created_at': ep(r['created_at']), 'updated_at': ep(r['updated_at'])} for r in conn.execute(
            'SELECT s.id, s.user_id, u.email, u.name, s.kind, s.plan, s.period, s.amount, s.status, s.created_at, s.updated_at '   # belirteç / form DÖNMEZ
            'FROM pay_sessions s JOIN users u ON u.id = s.user_id ORDER BY s.id DESC LIMIT ? OFFSET ?', (adet, (sayfa - 1) * adet))]
        olaylar = []
        for r in conn.execute('SELECT e.id, e.user_id, u.email, e.kind, e.body, e.at FROM pay_events e LEFT JOIN users u ON u.id = e.user_id '
                              'ORDER BY e.id DESC LIMIT 100'):
            b = olay._json(r['body'])
            olaylar.append({'id': r['id'], 'user_id': r['user_id'], 'email': r['email'], 'kind': r['kind'], 'at': ep(r['at']),
                            'detail': {k: b[k] for k in ODEME_DETAY if isinstance(b.get(k), (str, int, float))}})
        return _json({'odemeler': rows, 'toplam': toplam, 'sayfa': sayfa, 'adet': adet, 'olaylar': olaylar})


# ---------------- sayfalar ----------------
def _kabuk(path, u):
    html = path.read_text(encoding='utf-8')
    for k, v in {'NAME': u['name'], 'ROLE': u['role'], 'EMAIL': u['email'], 'KIND': u['kind']}.items():
        html = html.replace('{{' + k + '}}', h(v))
    return HTMLResponse(html, headers={'Cache-Control': 'private, no-cache', 'Content-Security-Policy': m.ACCOUNT_CSP, 'Vary': 'Host, Cookie',
                                       'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'same-origin'})


def _girise(request, varsayilan):
    """Oturum yok → /giris?next=<istenen yol> (yalnız site içi yol; main.safe_next denetimi)."""
    q = request.url.query
    nxt = m.safe_next(request.url.path + (f'?{q}' if q else '')) or varsayilan
    return RedirectResponse('/giris?' + urllib.parse.urlencode({'next': nxt}), status_code=303)


def page_panel(request: Request):
    """/hesabim ve altı (hs): panel kabuğu. Kabuk dosyası yoksa (ön yüz kurulmadıysa) eski sayfalara düşer: /hesabim → hesap.html,
    /hesabim/uyelik → eski Üyeliğim, diğer bölümler → /hesabim."""
    if m.site_of(request) != 'hs':
        return _nf(request)
    alt = request.url.path[len('/hesabim'):].strip('/')
    if alt and not ALT_RE.match(alt):
        return _nf(request)
    with db.connect() as conn:
        u, _ = m.current(request, conn, require=False, web_only=True)
    if not u:
        return _girise(request, '/hesabim')
    kabuk = PANEL_DIR / 'panel.html'
    if not kabuk.is_file():
        if not alt:
            return m._account_page(request)
        if alt == 'uyelik':
            return uyelik_api.page_membership_old(request)
        return RedirectResponse('/hesabim', status_code=303)
    return _kabuk(kabuk, u)


@app.get('/hesabim/{yol:path}')
def page_panel_alt(yol: str, request: Request):
    if m.site_of(request) != 'hs':   # diğer sitelerde Hesabım tek sayfadır (eski davranış: /hesabim/ → /hesabim, alt yol yok)
        if not yol:
            q = request.url.query
            return RedirectResponse('/hesabim' + (f'?{q}' if q else ''), status_code=307)
        return _nf(request)
    return page_panel(request)


@app.get('/yonetim')
@app.get('/yonetim/{yol:path}')
def page_yonetim(request: Request, yol: str = ''):
    """Yönetim paneli kabuğu: yalnız hs ve yalnız yönetici; başka herkese (oturumsuz dahil) sitenin 404 sayfası."""
    alt = yol.strip('/')
    if m.site_of(request) != 'hs' or (alt and not ALT_RE.match(alt)):
        return _nf(request)
    with db.connect() as conn:
        u, _ = m.current(request, conn, require=False, web_only=True)
    if not u or u['role'] != 'yonetici':
        return _nf(request)
    kabuk = PANEL_DIR / 'yonetim.html'
    if not kabuk.is_file():
        return HTMLResponse(m._page_msg(request, 'Yönetim paneli hazırlanıyor', 'Panel arayüzü henüz kurulmadı. <a href="/hesabim">Hesabım</a>'), status_code=503)
    return _kabuk(kabuk, u)


@app.get('/panel/{ad}')
def page_panel_dosya(ad: str, request: Request):
    """static/panel/ altındaki ön yüz dosyaları: yalnız düz ad + izinli uzantı (alt dizin, gizli dosya, .html ve .. yok); yoksa 404."""
    p = PANEL_DIR / ad
    if m.site_of(request) != 'hs' or not PANEL_FILE_RE.match(ad) or p.is_symlink() or not p.is_file():
        return _nf(request)
    return FileResponse(p, media_type=PANEL_MIME[ad.rsplit('.', 1)[1]], headers={'Cache-Control': 'no-cache', 'X-Content-Type-Options': 'nosniff'})


@app.get('/sso/git/{k}')
def sso_git(k: str, request: Request):
    """Hesabım'daki "ürüne git": oturum varsa ürünün AYARDAKİ tek giriş başlangıcına (yoksa site adresine) gider — hedef istekten alınmaz."""
    p = settings.PRODUCTS.get(k)
    if m.site_of(request) != 'hs' or not p:
        return _nf(request)
    with db.connect() as conn:
        u, _ = m.current(request, conn, require=False, web_only=True)
    if not u:
        return RedirectResponse('/giris?' + urllib.parse.urlencode({'next': f'/sso/git/{k}'}), status_code=303)
    return RedirectResponse(p.get('giris_url') or p['site'], status_code=303, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})
