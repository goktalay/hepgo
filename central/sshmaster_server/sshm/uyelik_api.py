"""Skyrex üyelik merkezi — uç noktalar ve hesap.skyrex.com.tr sayfaları (site kodu hs). İş kuralları: uyelik.py; sözleşme: docs/skyrex-uyelik.md.

Üye uçları (çerez ya da Bearer; çerezli değişiklikte X-SSHM: 1):
  GET  /api/uyelik/paketler            paketler + ödeme altyapısı durumu (herkese açık)
  GET  /api/uyelik/durum               geçerli paket, abonelik, fatura bilgisi
  POST /api/uyelik/odeme/baslat        {plan, period, billing{…}, onay:true} → {url}
  POST /api/uyelik/degistir            {plan}  ·  POST /api/uyelik/iptal  ·  POST /api/uyelik/kart
iyzico:
  POST /odeme/sonuc                    tarayıcı dönüşü (form alanı token) → sonuç doğrulanır → /uyelik
  POST /api/uyelik/bildirim            abonelik bildirimleri (subscription.order.success / failure)
Ürünler (X-Uyelik-Urun + X-Uyelik-Secret):
  GET  /sso/yetki?urun=&donus=&durum=  tek giriş: oturum varsa tek kullanımlık kodla ürüne döner
  POST /api/uyelik/ic/kod              {kod} → üye + yetki        GET /api/uyelik/ic/uye?id=|email= → yetki
Yönetim (X-Central-Secret): /api/sm/admin/uyelik…"""
import hmac
import json
import time
import urllib.parse
import urllib.request
from html import escape as h

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse

from . import db, iyzico, mailer, olay, settings, uyelik
from . import main as m

app = m.app
PRODUCT_ORDER = ('mt', 'hz', 'gt', 'hp')
RELAY_OPEN = urllib.request.urlopen   # testler değiştirir
# Ödeme formu sayfası: iyzico betiği ve çerçevesi (yalnız bu sayfada)
PAY_CSP = ("default-src 'self'; script-src 'self' 'unsafe-inline' https://*.iyzipay.com https://*.iyzico.com; style-src 'self' 'unsafe-inline' "
           "https://*.iyzipay.com; img-src 'self' data: https://*.iyzipay.com https://*.iyzico.com; font-src 'self' data: https://*.iyzipay.com; "
           "connect-src 'self' https://*.iyzipay.com https://*.iyzico.com; frame-src https://*.iyzipay.com https://*.iyzico.com; "
           "frame-ancestors 'none'; base-uri 'none'")


def _wrap(fn):
    """uyelik.Hata / iyzico hatası → hizmetin ortak hata biçimi."""
    try:
        return fn()
    except uyelik.Hata as e:
        raise m.Err(e.status, e.code, e.message)
    except iyzico.IyzicoError as e:
        if e.code == 'not_configured':
            raise m.Err(503, 'payment_disabled', 'Ödeme altyapısı henüz açılmadı; lütfen daha sonra deneyin')
        raise m.Err(502, 'payment_error', f'Ödeme sağlayıcı hatası: {e.message}')


def _date(ts):
    return time.strftime('%d.%m.%Y', time.localtime(ts)) if ts else ''


# ---------------- üye uçları ----------------
@app.get('/api/uyelik/paketler')
def u_plans():
    with db.connect() as conn:
        return {'plans': uyelik.plans(conn), 'payment': iyzico.status(), 'products': {k: settings.PRODUCTS[k]['ad'] for k in PRODUCT_ORDER},
                'grace_days': settings.UNPAID_GRACE_DAYS}


@app.get('/api/uyelik/durum')
def u_state(request: Request):
    with db.connect() as conn:
        u, _ = m.current(request, conn)
        uyelik.sync(conn, u['id'])
        e = uyelik.effective(conn, u['id'])
        return JSONResponse({'user': m.user_public(u), 'plan': e['plan'], 'kaynak': e['kaynak'], 'bitis': e['bitis'],
                             'subscription': uyelik.sub_public(conn, u['id']), 'billing': uyelik.billing_get(conn, u['id']),
                             'payment': iyzico.status(), 'products': {k: {'ad': settings.PRODUCTS[k]['ad'], 'site': settings.PRODUCTS[k]['site']}
                                                                      for k in PRODUCT_ORDER}},
                            headers={'Cache-Control': 'no-store'})


@app.post('/api/uyelik/odeme/baslat')
async def u_pay_start(request: Request):
    m.rate(request, 'uyelik-odeme', 10, 600)
    b = await m.body(request)
    with db.connect() as conn:
        u, _ = m.current(request, conn, web_only=True)
        if b.get('onay') is not True:   # ön bilgilendirme + mesafeli satış sözleşmesi + hizmetin hemen başlamasına onay
            raise m.Err(422, 'consent_required', 'Devam etmek için ön bilgilendirme formunu ve mesafeli satış sözleşmesini onaylayın')
        f = _wrap(lambda: uyelik.start(conn, u, str(b.get('plan') or ''), str(b.get('period') or ''), b.get('billing') or {},
                                       m.client_ip(request), f'{settings.HESAP_URL}/odeme/sonuc'))
    return {'url': f['url'] or f'/odeme/form/{urllib.parse.quote(f["token"], safe="")}'}


@app.post('/api/uyelik/degistir')
async def u_change(request: Request):
    m.rate(request, 'uyelik-degistir', 10, 600)
    b = await m.body(request)
    with db.connect() as conn:
        u, _ = m.current(request, conn, web_only=True)
        if b.get('onay') is not True:
            raise m.Err(422, 'consent_required', 'Devam etmek için ön bilgilendirme formunu ve mesafeli satış sözleşmesini onaylayın')
        return {'when': _wrap(lambda: uyelik.change(conn, u['id'], str(b.get('plan') or '')))}


@app.post('/api/uyelik/iptal')
def u_cancel(request: Request):
    m.rate(request, 'uyelik-iptal', 10, 600)
    with db.connect() as conn:
        u, _ = m.current(request, conn, web_only=True)
        _wrap(lambda: uyelik.cancel(conn, u['id']))
        return {'ok': True, 'subscription': uyelik.sub_public(conn, u['id'])}


@app.post('/api/uyelik/kart')
def u_card(request: Request):
    m.rate(request, 'uyelik-kart', 10, 600)
    with db.connect() as conn:
        u, _ = m.current(request, conn, web_only=True)
        f = _wrap(lambda: uyelik.card_update(conn, u, f'{settings.HESAP_URL}/odeme/sonuc'))
    return {'url': f['url'] or f'/odeme/form/{urllib.parse.quote(f["token"], safe="")}'}


# ---------------- iyzico dönüşü ve bildirimi ----------------
@app.api_route('/odeme/sonuc', methods=['GET', 'POST'])
async def pay_return(request: Request):
    """iyzico, ödeme formundan sonra tarayıcıyı buraya gönderir (POST, form alanı token). Siteler arası POST'ta oturum çerezi gelmez:
    kimlik belirteçten bulunur, sonuç iyzico'dan doğrulanır, ardından /uyelik sayfasına GET ile dönülür (çerez yeniden geçerlidir)."""
    m.rate(request, 'odeme-sonuc', 30, 600)
    tok = request.query_params.get('token') or ''
    if request.method == 'POST':
        try:
            tok = str((await request.form()).get('token') or tok)
        except Exception:
            pass
    ok = False
    kind = None
    if tok and len(tok) <= 200:
        with db.connect() as conn:
            first = bool(conn.execute("SELECT 1 FROM pay_sessions WHERE token = ? AND status = 'baslatildi' AND kind = 'abonelik'", (tok,)).fetchone())
            try:
                uid, ok, kind = uyelik.finish(conn, tok)
            except iyzico.IyzicoError:
                uid, ok = None, False
            if ok and first:   # paket bu istekte açıldı: bilgilendirme e-postası (gönderilemezse ödeme akışı bozulmaz)
                try:
                    r = conn.execute('SELECT u.email, u.name, s.plan, s.period, s.amount FROM pay_sessions s JOIN users u ON u.id = s.user_id '
                                     'WHERE s.token = ?', (tok,)).fetchone()
                    mailer.send_plan(r['email'], r['name'], (uyelik.plan(conn, r['plan']) or {}).get('name', r['plan']), r['period'], r['amount'],
                                     f'{settings.HESAP_URL}/uyelik')
                except Exception:
                    pass
    return RedirectResponse('/uyelik?odeme=' + ('kart' if ok and kind == 'kart' else 'ok' if ok else 'hata'), status_code=303)


@app.post('/api/uyelik/bildirim')
async def pay_webhook(request: Request):
    m.rate(request, 'uyelik-bildirim', 300, 60)
    raw = await request.body()
    try:
        ev = json.loads(raw[:20000] or b'{}')
    except ValueError:
        ev = None
    if not isinstance(ev, dict):
        return JSONResponse({'ok': False}, status_code=400)
    if not iyzico.webhook_ok(ev, request.headers.get('x-iyz-signature-v3')):
        return JSONResponse({'ok': False}, status_code=403)
    ref = str(ev.get('subscriptionReferenceCode') or '')
    with db.connect() as conn:
        ours = uyelik.owns(conn, ref)
        done = uyelik.event(conn, ev)
    if not ours and settings.IYZICO_RELAY_URLS:
        # Aynı iyzico hesabını kullanan diğer sistemler (GÖKTUNGU'nun kendi aboneliği): iyzico tek bildirim adresi tanır, bizim olmayan olay aktarılır.
        done = await run_in_threadpool(_relay, raw, request.headers.get('x-iyz-signature-v3') or '')
    return JSONResponse({'ok': done}, status_code=200 if done else 503)


def _relay(raw, sig):
    ok = True
    for url in settings.IYZICO_RELAY_URLS:
        req = urllib.request.Request(url, data=raw, method='POST', headers={'Content-Type': 'application/json', 'User-Agent': 'skyrex-uyelik'})
        if sig:
            req.add_header('X-IYZ-SIGNATURE-V3', sig)
        try:
            with RELAY_OPEN(req, timeout=10) as r:
                ok = ok and 200 <= r.status < 300
        except Exception:
            ok = False
    return ok


# ---------------- ürünler: tek giriş ve yetki ----------------
def _product(request):
    k = request.headers.get('x-uyelik-urun') or ''
    p = settings.PRODUCTS.get(k)
    sec = request.headers.get('x-uyelik-secret') or ''
    if not p or not p['secret'] or not hmac.compare_digest(sec.encode(), p['secret'].encode()):
        raise m.Err(403, 'forbidden', 'Yetkisiz')
    return k


@app.get('/sso/yetki')
def sso_authorize(request: Request, urun: str = '', donus: str = '', durum: str = ''):
    """Ürün, kullanıcıyı buraya yollar. donus ürünün KAYITLI adreslerinden biri olmalıdır (açık yönlendirme yok). Oturum yoksa önce giriş."""
    p = settings.PRODUCTS.get(urun)
    if m.site_of(request) != 'hs' or not p or donus not in p['donus'] or len(durum) > 200:
        return HTMLResponse(m._page_msg(request, 'Geçersiz istek', 'Bu bağlantı geçersiz. <a href="/">Ana sayfaya dönün</a>.'), status_code=400)
    with db.connect() as conn:
        u, _ = m.current(request, conn, require=False, web_only=True)
        if not u:
            nxt = '/sso/yetki?' + urllib.parse.urlencode({'urun': urun, 'donus': donus, 'durum': durum})
            return RedirectResponse('/giris?' + urllib.parse.urlencode({'next': nxt}), status_code=302)
        code = m.new_token(conn, u['id'], f'sso:{urun}', settings.SSO_CODE_SECONDS)
        olay.yaz(conn, 'urun_giris', user=u, request=request, product=urun)   # kodun kendisi kaydedilmez
        conn.commit()
    sep = '&' if '?' in donus else '?'
    return RedirectResponse(f'{donus}{sep}' + urllib.parse.urlencode({'kod': code, 'durum': durum}), status_code=302,
                            headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'})


@app.post('/api/uyelik/ic/kod')
async def sso_exchange(request: Request):
    urun = _product(request)
    b = await m.body(request)
    with db.connect() as conn:
        t = m.take_token(conn, str(b.get('kod') or ''), f'sso:{urun}')
        if not t:
            raise m.Err(400, 'invalid_code', 'Kod geçersiz ya da süresi doldu')
        conn.execute('UPDATE tokens SET used_at = ? WHERE id = ?', (db.now(), t['id']))
        u = conn.execute("SELECT * FROM users WHERE id = ? AND status = 'AKTIF'", (t['user_id'],)).fetchone()
        conn.commit()
        if not u:
            raise m.Err(403, 'suspended', 'Hesap kullanılamıyor')
        return JSONResponse(uyelik.entitlement(conn, u, urun), headers={'Cache-Control': 'no-store'})


@app.get('/api/uyelik/ic/uye')
def product_member(request: Request, id: int = 0, email: str = ''):
    urun = _product(request)
    with db.connect() as conn:
        u = (conn.execute('SELECT * FROM users WHERE id = ?', (id,)).fetchone() if id
             else conn.execute('SELECT * FROM users WHERE email = ?', (email.strip().lower(),)).fetchone() if email else None)
        if not u:
            raise m.Err(404, 'not_found', 'Üye bulunamadı')
        if u['status'] != 'AKTIF':
            return JSONResponse({'user': {'id': u['id'], 'email': u['email'], 'name': u['name']}, 'askida': True, 'paket': None, 'hak': {}},
                                headers={'Cache-Control': 'no-store'})
        uyelik.sync(conn, u['id'])
        return JSONResponse(uyelik.entitlement(conn, u, urun), headers={'Cache-Control': 'no-store'})


# ---------------- yönetim (HEPGO Merkez) ----------------
@app.get('/api/sm/admin/uyelik')
def admin_list(request: Request):
    m.central(request)
    with db.connect() as conn:
        subs = [dict(r) for r in conn.execute(
            'SELECT s.user_id, u.email, u.name, s.plan, s.period, s.status, s.started_at, s.period_end, s.canceled_at, s.next_plan, s.unpaid_since '
            'FROM subscriptions s JOIN users u ON u.id = s.user_id ORDER BY s.updated_at DESC LIMIT 2000')]
        grants = [dict(r) for r in conn.execute(
            'SELECT g.id, g.user_id, u.email, g.plan, g.until, g.reason, g.created_at FROM grants g JOIN users u ON u.id = g.user_id '
            'WHERE g.until > ? ORDER BY g.until', (time.time(),))]
        return {'plans': uyelik.plans(conn, all_=True), 'subscriptions': subs, 'grants': grants, 'payment': iyzico.status(),
                'counts': {r['plan']: r['n'] for r in conn.execute(
                    "SELECT plan, COUNT(*) n FROM subscriptions WHERE status IN ('ACTIVE','UNPAID') GROUP BY plan")}}


@app.post('/api/sm/admin/uyelik/hediye')
async def admin_grant(request: Request):
    m.central(request)
    b = await m.body(request)
    with db.connect() as conn:
        u = (conn.execute('SELECT id FROM users WHERE id = ?', (b.get('user_id'),)).fetchone() if b.get('user_id')
             else conn.execute('SELECT id FROM users WHERE email = ?', (str(b.get('email') or '').strip().lower(),)).fetchone())
        if not u:
            raise m.Err(404, 'not_found', 'Üye bulunamadı')
        try:
            days = int(b.get('days') or 0)
        except (TypeError, ValueError):
            days = 0
        _wrap(lambda: uyelik.grant(conn, u['id'], str(b.get('plan') or ''), days, str(b.get('reason') or '')))
    return {'ok': True}


@app.delete('/api/sm/admin/uyelik/hediye/{gid}')
def admin_grant_delete(gid: int, request: Request):
    m.central(request)
    with db.connect() as conn:
        conn.execute('DELETE FROM grants WHERE id = ?', (gid,))
        conn.commit()
    return {'ok': True}


@app.put('/api/sm/admin/uyelik/paket/{key}')
async def admin_plan_update(key: str, request: Request):
    """Fiyat / hak / ad / etkinlik. Fiyat değişirse yeni iyzico planı İLK SATIŞTA açılır; mevcut aboneler eski fiyatla sürer."""
    m.central(request)
    b = await m.body(request)
    with db.connect() as conn:
        return plan_update(conn, key, b)


def plan_update(conn, key, b):
    """Paket güncelleme kuralları (HEPGO yönetim ucu ve Skyrex Yönetim paneli aynı işlevi kullanır). Dönüş: güncel paket."""
    if not uyelik.plan(conn, key):
        raise m.Err(404, 'not_found', 'Paket bulunamadı')
    sets, vals = [], []
    for col in ('monthly', 'yearly'):
        if col in b:
            try:
                v = round(float(b[col]), 2)
            except (TypeError, ValueError):
                raise m.Err(422, 'invalid', 'Fiyat geçersiz')
            if not 0 <= v <= 1_000_000 or (key == uyelik.FREE and v):
                raise m.Err(422, 'invalid', 'Fiyat geçersiz')
            sets.append(f'{col} = ?'); vals.append(v)
    if 'name' in b and 1 <= len(str(b['name']).strip()) <= 40:
        sets.append('name = ?'); vals.append(str(b['name']).strip())
    if 'active' in b and key != uyelik.FREE:
        sets.append('active = ?'); vals.append(1 if b['active'] else 0)
    if 'rights' in b:
        if not isinstance(b['rights'], dict) or len(json.dumps(b['rights'])) > 4000:
            raise m.Err(422, 'invalid', 'Haklar geçersiz')
        sets.append('rights = ?'); vals.append(json.dumps(b['rights'], ensure_ascii=False))
    if sets:
        conn.execute(f'UPDATE plans SET {", ".join(sets)}, updated_at = ? WHERE key = ?', (*vals, db.now(), key))
        conn.commit()
    return uyelik.plan(conn, key)


@app.post('/api/sm/admin/uyelik/iyzico-kur')
def admin_iyzico_setup(request: Request):
    """Ücretli paketlerin iyzico ürün ve planlarını şimdi açar (yoksa ilk satışta açılır). Anahtarların doğru olduğunu da sınar."""
    m.central(request)
    out = {}
    with db.connect() as conn:
        for p in uyelik.plans(conn):
            for period, (col, _, _) in uyelik.PERIODS.items():
                if p[col] > 0:
                    out[f"{p['key']}/{period}"] = _wrap(lambda: uyelik.ensure_refs(conn, p['key'], period))
    return {'ok': True, 'refs': out}


# ---------------- sayfalar (yalnız hesap.skyrex.com.tr) ----------------
LEGAL_PAGES = {'hakkimizda': 'Hakkımızda', 'teslimat-iade': 'Teslimat ve İade Şartları', 'mesafeli-satis': 'Mesafeli Satış Sözleşmesi',
               'on-bilgilendirme': 'Ön Bilgilendirme Formu', 'gizlilik': 'Gizlilik ve Kişisel Verilerin Korunması', 'iletisim': 'İletişim'}
PAY_LOGOS = (('iyzico-ile-ode', 'iyzico ile Öde'), ('visa', 'Visa'), ('mastercard', 'Mastercard'))
RIGHT_ROWS = (('mt', 'Mastertool'), ('hz', 'Hürzeka'), ('gt', 'Göktungu'), ('hp', 'Hepgo'))


def _money(v):
    return f'{v:,.0f}'.replace(',', '.') if float(v).is_integer() else f'{v:,.2f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


def right_text(k, r):
    """Paket hakkının okunur karşılığı (sayfalar ve sözleşme aynı metni kullanır)."""
    if k == 'mt':
        return 'Tüm uygulamalar, tam erişim'
    if k == 'hz':
        n = r.get('token_gun')
        extra = {'search': 'web araması', 'office': 'Office belgeleri', 'voice': 'sesli kullanım', 'code': 'Hürzeka Code', 'media': 'ses / video üretimi',
                 'model': 'model seçimi', 'archive': 'arşiv'}
        got = [v for f, v in extra.items() if f in (r.get('ozellikler') or [])]
        return (f'Günde {_money(n)} token' if n else 'Sınırsız') + (' · ' + ', '.join(got) if got else ' · sohbet, belge, görsel')
    if k == 'gt':
        return f"Başlangıç: {r.get('pilot') or 1} pilot, sınırsız araç · ek pilot koltuğu ve kurumsal lisans goktungu.com üzerinden"
    if k == 'hp':
        n = r.get('kullanici') or 0
        return 'Erişim yok' if not r.get('sirket') else 'Tek kullanıcılı şirket' if n <= 1 else f'{n} kullanıcıya kadar şirket'
    return ''


def _logos():
    if (settings.STATIC_DIR / 'hs' / 'img' / 'odeme-bant.png').is_file():   # iyzico'nun resmî alt bilgi bandı (iyzico ile Öde, Mastercard, Visa, Amex, Troy)
        return '<img class="band" src="/hs/img/odeme-bant.png" alt="iyzico ile Öde, Mastercard, Visa, American Express, Troy" width="429" height="32">'
    out = ''
    for slug, alt in PAY_LOGOS:
        f = next((x for x in (f'{slug}.svg', f'{slug}.png') if (settings.STATIC_DIR / 'hs' / 'img' / x).is_file()), None)
        out += f'<img src="/hs/img/{f}" alt="{h(alt)}" height="26">' if f else f'<span class="paylogo">{h(alt)}</span>'
    return out


def _layout(title, body, wide=True, script=''):
    s = settings.SELLER
    tel = f' · Tel: {h(s["telefon"])}' if s['telefon'] else ''
    legal = ''.join(f'<a href="/{k}">{h(v)}</a>' for k, v in LEGAL_PAGES.items())
    return (f'<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{h(title)} — Skyrex Hesap</title><link rel="icon" href="/favicon.svg" type="image/svg+xml">'
            f'<link rel="stylesheet" href="/site.css"><link rel="stylesheet" href="/uyelik.css"></head>'
            f'<body class="hs"><header class="hs-top"><a class="brand" href="/"><img src="/favicon.svg" alt="" width="30" height="30">Skyrex Hesap</a>'
            f'<nav><a href="/paketler">Paketler</a><a href="/uyelik">Üyeliğim</a><a href="/hesabim">Hesabım</a>'
            f'<a class="btn sm primary" href="/giris?next=/uyelik" id="hs-login">Giriş</a></nav></header>'
            f'<main class="hs-main{" wide" if wide else ""}">{body}</main>'
            f'<footer class="hs-foot"><div class="hs-pay">{_logos()}</div><nav>{legal}</nav>'
            f'<p>{h(s["unvan"])} · {h(s["adres"])}<br>{h(s["vergi_dairesi"])} V.D. {h(s["vkn"])} · MERSİS {h(s["mersis"])} · '
            f'<a href="mailto:{h(s["eposta"])}">{h(s["eposta"])}</a>{tel}</p>'
            f'<p class="small muted">Ödemeler iyzico altyapısıyla, 256 bit SSL ile alınır. Kart bilgileriniz Skyrex sunucularına iletilmez ve saklanmaz.</p>'
            f'</footer>{script}</body></html>')


def _page(html, csp=None):
    return HTMLResponse(html, headers={'Cache-Control': 'no-cache', 'Content-Security-Policy': csp or m.ACCOUNT_CSP, 'Vary': 'Host'})


def _nf(request):
    return HTMLResponse(m._page_msg(request, 'Sayfa bulunamadı', '<a href="/">Ana sayfaya dönün</a>.'), status_code=404)


def plans_html(conn):
    ps = uyelik.plans(conn)
    cards = ''
    for p in ps:
        rows = ''.join(f'<li><b>{h(n)}</b><span>{h(right_text(k, p["rights"].get(k, {})))}</span></li>' for k, n in RIGHT_ROWS)
        if p['monthly'] > 0:
            price = (f'<div class="price"><b>{_money(p["monthly"])} ₺</b><span>/ ay</span></div>'
                     f'<div class="small muted">ya da yıllık {_money(p["yearly"])} ₺ · KDV dahil</div>')
            act = (f'<a class="btn primary block" href="/uyelik?paket={h(p["key"])}&amp;donem=aylik">Aylık abone ol</a>'
                   f'<a class="btn block alt" href="/uyelik?paket={h(p["key"])}&amp;donem=yillik">Yıllık abone ol</a>')
        else:
            price = '<div class="price"><b>0 ₺</b></div><div class="small muted">Kart gerekmez</div>'
            act = '<a class="btn block" href="/kayit?next=/uyelik">Ücretsiz üye ol</a>'
        cards += f'<section class="plan{" hot" if p["key"] == "gold" else ""}"><h2>{h(p["name"])}</h2>{price}<ul>{rows}</ul>{act}</section>'
    return (f'<div class="plans">{cards}</div>'
            '<p class="small muted center">Kurumsal kullanım (çok kullanıcılı Hepgo, çok pilotlu Göktungu, çevrimdışı kurulum) ayrı fiyatlanır: '
            f'<a href="mailto:{h(settings.SELLER["eposta"])}">{h(settings.SELLER["eposta"])}</a>. '
            'Abonelik seçtiğiniz dönemde kendiliğinden yenilenir; dilediğiniz an Üyeliğim sayfasından iptal edebilirsiniz.</p>')


def page_home(request):
    with db.connect() as conn:
        ph = plans_html(conn)
    body = ('<section class="hero"><h1>Tek hesap, dört ürün</h1>'
            '<p>Mastertool, Hürzeka, Göktungu ve Hepgo için tek üyelik. Bir kez giriş yapın, paketiniz tüm ürünlerde geçerli olsun.</p></section>'
            + ph)
    return _page(_layout('Üyelik', body))


@app.get('/paketler')
def page_plans(request: Request):
    if m.site_of(request) != 'hs':
        return _nf(request)
    with db.connect() as conn:
        return _page(_layout('Paketler', '<section class="hero"><h1>Paketler</h1></section>' + plans_html(conn)))


@app.get('/uyelik')
def page_membership(request: Request):
    """Eski adres: Üyeliğim artık Hesabım panelinin bir bölümü (/hesabim/uyelik); sorgu (paket, donem, odeme) korunur."""
    if m.site_of(request) != 'hs':
        return _nf(request)
    q = request.url.query
    return RedirectResponse('/hesabim/uyelik' + (f'?{q}' if q else ''), status_code=303)


def page_membership_old(request: Request):
    """Panel kabuğu (static/panel/panel.html) henüz yokken /hesabim/uyelik bu sayfayı gösterir (panel_api.page_panel)."""
    if m.site_of(request) != 'hs':
        return _nf(request)
    with db.connect() as conn:
        u, _ = m.current(request, conn, require=False, web_only=True)
    if not u:
        q = request.url.query
        return RedirectResponse('/giris?' + urllib.parse.urlencode({'next': '/uyelik' + (f'?{q}' if q else '')}), status_code=302)
    body = '<h1>Üyeliğim</h1><div id="uy" class="muted">Yükleniyor…</div>'
    return _page(_layout('Üyeliğim', body, script='<script src="/uyelik.js"></script>'))


@app.get('/odeme/form/{token}')
def page_pay_form(token: str, request: Request):
    """iyzico ödeme formu (kart bilgisi iyzico'nun formuna girilir; bu servise gelmez). Yalnız oturumun sahibi açabilir."""
    if m.site_of(request) != 'hs':
        return _nf(request)
    with db.connect() as conn:
        u, _ = m.current(request, conn, require=False, web_only=True)
        s = conn.execute("SELECT * FROM pay_sessions WHERE token = ? AND status = 'baslatildi'", (token,)).fetchone() if u else None
        p = uyelik.plan(conn, s['plan']) if s else None
    if not s or s['user_id'] != u['id'] or not s['form']:
        return RedirectResponse('/uyelik', status_code=302)
    what = ('Kart güncelleme' if s['kind'] == 'kart' else
            f"{h(p['name'] if p else s['plan'])} · {'Aylık' if s['period'] == 'aylik' else 'Yıllık'} · {_money(s['amount'])} ₺ (KDV dahil)")
    body = (f'<h1>Güvenli ödeme</h1><p class="muted">{what}</p><div id="iyzipay-checkout-form" class="responsive"></div>{s["form"]}'
            '<p class="small muted">Kart bilgileriniz doğrudan iyzico\'ya iletilir. <a href="/uyelik">Vazgeç</a></p>')
    return _page(_layout('Ödeme', body), csp=PAY_CSP)


def legal_page(request, slug):
    path = settings.STATIC_DIR / 'hs' / f'{slug}.html'
    if m.site_of(request) != 'hs' or slug not in LEGAL_PAGES or not path.is_file():
        return _nf(request)
    s = settings.SELLER
    with db.connect() as conn:
        ps = uyelik.plans(conn)
    rows = ''.join(
        f'<tr><td>{h(p["name"])}</td><td>{_money(p["monthly"])} ₺ / ay' + (f' · {_money(p["yearly"])} ₺ / yıl' if p['yearly'] else '') + '</td><td>'
        + '<br>'.join(f'{h(n)}: {h(right_text(k, p["rights"].get(k, {})))}' for k, n in RIGHT_ROWS) + '</td></tr>' for p in ps)
    table = f'<table class="legal-t"><tr><th>Paket</th><th>Bedel (KDV dahil)</th><th>Kapsam</th></tr>{rows}</table>'
    html = path.read_text(encoding='utf-8')
    rep = {'UNVAN': h(s['unvan']), 'ADRES': h(s['adres']), 'VD': h(s['vergi_dairesi']), 'VKN': h(s['vkn']), 'MERSIS': h(s['mersis']),
           'SICIL': h(s['sicil']), 'EPOSTA': h(s['eposta']), 'WEB': h(s['web']), 'HESAP': h(settings.HESAP_URL), 'TARIH': h(settings.HESAP_LEGAL_DATE),
           'TELEFON_SATIR': f'<br>Telefon: {h(s["telefon"])}' if s['telefon'] else '', 'PAKET_TABLO': table,
           'GECIKME': str(settings.UNPAID_GRACE_DAYS)}
    for k, v in rep.items():
        html = html.replace('{{' + k + '}}', v)
    return _page(_layout(LEGAL_PAGES[slug], f'<article class="legal"><h1>{h(LEGAL_PAGES[slug])}</h1>{html}</article>'))


def _legal_route(slug):
    def page(request: Request):
        return legal_page(request, slug)
    return page


for _slug in LEGAL_PAGES:
    if _slug != 'gizlilik':   # /gizlilik ana modülde tanımlı; hs için oradan buraya yönlenir
        app.add_api_route(f'/{_slug}', _legal_route(_slug), methods=['GET'])


@app.get('/hs/img/{name}')
def page_hs_img(name: str, request: Request):
    p = settings.STATIC_DIR / 'hs' / 'img' / name
    media = {'.svg': 'image/svg+xml', '.png': 'image/png'}.get(p.suffix.lower())
    if not m.GAME_FILE_RE.match(name) or not media or not p.is_file():
        return _nf(request)
    return FileResponse(p, media_type=media, headers={'Cache-Control': 'public, max-age=86400', 'X-Content-Type-Options': 'nosniff'})
