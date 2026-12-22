"""Skyrex hesabıyla giriş (tek oturum açma) ve Skyrex hesap merkezi için firma kullanım özeti — docs/skyrex-uyelik.md › HEPGO.

Giriş akışı: kullanıcı hepgo.com'da (Veilox) Skyrex hesabıyla doğrulanır; Veilox bu firma için 60 sn geçerli, tek kullanımlık bir
bilet üretip tarayıcıyı GET /api/auth/skyrex?bilet=… adresine yollar. Firma bileti YEREL soketten Veilox'a sorar (config.VEILOX_SOCKET):
Veilox bileti yakar, firmayı (slug / adres) eşler ve kimliği (e-posta, Skyrex kimliği) döner. Firmaya gizli anahtar yazılmaz —
otomatik açılan firmaların .env'inde federasyon anahtarı olmadığından imzalı bilet yerine bu yol seçildi.

Kurallar: hesap OTOMATİK AÇILMAZ (firma yöneticisi kullanıcıyı aynı e-postayla ekler); pasif, silinmiş, merkez-destek temsil kaydı ve
başka bir Skyrex hesabına bağlı kullanıcı reddedilir; izin/rapor, askı, şifre süresi ve ilk girişte şifre değiştirme kapıları şifreli
girişle AYNIDIR. Merkez kipinde (CAYMAZ_FEDERATION_CENTRAL=1) düğme de uçlar da kapalıdır.

Özet (GET /api/skyrex/firma-ozet): yalnız Veilox'un yerel soketten yaptığı, tek kullanımlık iç jetonla doğrulanan istek. Kullanıcı
sayısı, günlük giriş sayıları, giriş kayıtları, modül kayıt sayıları ve veri klasörü boyutu döner; iş verisi içeriği DÖNMEZ.
"""
import hashlib
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta
from urllib.parse import urlencode, urlsplit

import httpx
from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from .. import auth, config, db, policy

router = APIRouter(prefix='/api')

GUN = 90
_GIZLI = {'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer'}
# Tünelden (Cloudflare) gelen her istekte bu başlıklardan en az biri vardır ve istemci bunları silemez; yerel soket çağrısında hiçbiri olmaz.
_TUNEL_BASLIK = ('cf-connecting-ip', 'cf-ray', 'cf-visitor', 'cdn-loop', 'x-forwarded-for', 'x-forwarded-proto', 'x-real-ip')
_deneme = {}            # ip → [zamanlar] (bilet denemesi)
_kilit = threading.Lock()
_boyut = {'at': 0.0, 'v': None}


# ---------------- firma kimliği ----------------
def kimlik():
    """(slug, adres): Veilox'un bileti / iç jetonu bu firmayla eşlemesi için. İkisi de boşsa Skyrex girişi kapalıdır."""
    host = (urlsplit(config.PUBLIC_URL).hostname or '').lower() if config.PUBLIC_URL else ''
    return config.TENANT_SLUG, host


def etkin():
    return bool(config.SKYREX_LOGIN and not config.FEDERATION_CENTRAL and any(kimlik()))


def giris_adresi(request):
    """Giriş ekranındaki düğmenin adresi; kapalıysa None. Beyaz etikette (HEPGO görünmez) ve firmanın kendi adresi dışında
    (ör. app.hepgo.com geçidi: dönüş firmanın kendi adresine olur, geçidin çerezine değil) düğme gösterilmez."""
    if not etkin() or config.WHITE_LABEL or not config.SKYREX_GIRIS_URL.startswith(('https://', 'http://')):
        return None
    slug, host = kimlik()
    if host:
        istek = (request.headers.get('x-forwarded-host') or request.headers.get('host') or '').split(',')[0].split(':')[0].strip().lower()
        if istek != host:
            return None
    return f'{config.SKYREX_GIRIS_URL}?{urlencode({"firma": slug or host})}'


def _tunelden(request):
    return any(h in request.headers for h in _TUNEL_BASLIK)


def _veilox(path, body, timeout=5):
    """Veilox'un iç ucu (yerel soket). Yanıt sözlüğü; ulaşılamazsa ya da hata dönerse None. Testler bu işlevi değiştirir."""
    try:
        with httpx.Client(transport=httpx.HTTPTransport(uds=config.VEILOX_SOCKET), base_url='http://veilox', timeout=timeout) as c:
            r = c.post(path, json=body)
        d = r.json() if r.status_code == 200 else None
    except (httpx.HTTPError, ValueError):
        return None
    return d if isinstance(d, dict) else None


# ---------------- giriş ----------------
_MESAJ = {
    'gecersiz': 'Giriş bağlantısı geçersiz ya da süresi dolmuş. Lütfen giriş ekranından yeniden deneyin.',
    'ulasilamadi': 'Giriş şu an doğrulanamadı. Lütfen biraz sonra yeniden deneyin.',
    'cok': 'Çok fazla deneme yapıldı. Lütfen biraz sonra yeniden deneyin.',
    'kullanici_yok': 'Skyrex hesabınızın e-posta adresi bu firmada kayıtlı bir kullanıcıyla eşleşmiyor. Hesap otomatik açılmaz: '
                     'firma yöneticinizden sizi aynı e-posta adresiyle kullanıcı olarak eklemesini isteyin.',
    'belirsiz': 'Bu e-posta adresi firmada birden çok kullanıcıda kayıtlı olduğu için giriş yapılamadı. Firma yöneticinizle görüşün.',
    'pasif': 'Bu firmadaki kullanıcı hesabınız pasif durumda. Firma yöneticinizle görüşün.',
    'baska_hesap': 'Bu kullanıcı başka bir Skyrex hesabına bağlı. Firma yöneticinizle görüşün.',
    'izinli': 'İzinli ya da raporlu olduğunuz sürede sisteme giriş yapılamaz.',
    'askida': 'Firma hesabı askıya alınmış. Lütfen firma yöneticinizle iletişime geçin.',
}


def _sonuc(kod):
    return RedirectResponse(f'/api/auth/skyrex/sonuc?d={kod}', status_code=303, headers=_GIZLI)


def _kullanici(conn, email, sid):
    """Bilet kimliği → (kullanıcı, None) ya da (None, neden). Sıra: Skyrex bağı → kullanıcı adı → e-posta alanı (tek eşleşme)."""
    u = db.row(conn.execute('SELECT * FROM users WHERE skyrex_id = ? AND deleted_at IS NULL', (sid,)))
    if not u:
        adaylar = db.rows(conn.execute('SELECT * FROM users WHERE deleted_at IS NULL AND lower(username) = ?', (email,)))
        if not adaylar:
            adaylar = db.rows(conn.execute('SELECT * FROM users WHERE deleted_at IS NULL AND lower(email) = ?', (email,)))
        if len(adaylar) > 1:
            return None, 'belirsiz'
        u = adaylar[0] if adaylar else None
    from . import federation
    if not u or federation.is_support_account(u):   # merkez destek temsil kaydı yalnız master onayıyla girer
        return None, 'kullanici_yok'
    if not u['active']:
        return None, 'pasif'
    if u.get('skyrex_id') and u['skyrex_id'] != sid:
        return None, 'baska_hesap'
    return u, None


def _kayit(conn, request, user, ad, basarili):
    from .auth_routes import _client_ip
    conn.execute('INSERT INTO login_logs (user_id, username, success, ip, user_agent, at, via) VALUES (?,?,?,?,?,?,?)',
                 (user['id'] if user else None, ad, int(basarili), _client_ip(request), (request.headers.get('user-agent') or '')[:300],
                  db.now(), 'skyrex'))


@router.get('/auth/skyrex')
def skyrex_giris(request: Request, bilet: str = '', conn=db.DB):
    if not etkin():
        raise HTTPException(404, 'Bulunamadı')
    from .auth_routes import _client_ip, _expire_check
    ip = _client_ip(request) or '?'
    now = time.time()
    with _kilit:
        _deneme[ip] = [t for t in _deneme.get(ip, []) if now - t < 600]
        if len(_deneme) > 5000:
            _deneme.clear()
        cok = len(_deneme.get(ip, [])) >= 30
        if not cok:
            _deneme.setdefault(ip, []).append(now)
    if cok:
        return _sonuc('cok')
    if not 20 <= len(bilet) <= 200:
        return _sonuc('gecersiz')
    # Tek kullanım: bilet özeti firma veritabanına ÖNCE yazılır (Veilox da bileti ilk soruşta yakar); ikinci kullanım burada durur.
    try:
        conn.execute('INSERT INTO skyrex_bilet (ozet, at) VALUES (?, ?)', (hashlib.sha256(bilet.encode()).hexdigest(), db.now()))
    except sqlite3.IntegrityError:
        return _sonuc('gecersiz')
    conn.execute('DELETE FROM skyrex_bilet WHERE at < ?', ((datetime.now() - timedelta(days=1)).isoformat(timespec='seconds'),))
    conn.commit()
    slug, host = kimlik()
    v = _veilox('/api/skyrex/ic/bilet', {'bilet': bilet, 'firma': slug, 'adres': host})
    if v is None:
        return _sonuc('ulasilamadi')
    email = str(v.get('email') or '').strip().lower()
    sid = v.get('skyrex_id')
    if v.get('ok') is not True or '@' not in email or not isinstance(sid, int) or isinstance(sid, bool) or sid <= 0:
        return _sonuc('gecersiz')
    user, neden = _kullanici(conn, email, sid)
    if not user:
        _kayit(conn, request, None, email, False)
        db.audit(conn, None, 'Skyrex girişi reddedildi', 'session', None, f'{email} · {neden} · {ip}')
        conn.commit()
        return _sonuc(neden)
    if not auth.is_master(user['username']):   # şifreli girişle aynı kapılar: izin / rapor, merkezin yumuşak askısı
        engel = 'izinli' if auth.absence(conn, user['id']) else None
        if not engel:
            from .. import central_client
            engel = 'askida' if central_client.suspension().get('suspended') else None
        if engel:   # giriş kaydına hatalı deneme YAZILMAZ (kullanıcının şifreli girişini kilitlemesin); iz kaydı yeter
            db.audit(conn, user['id'], 'Skyrex girişi engellendi', 'session', None, f'{engel} · {ip}')
            conn.commit()
            return _sonuc(engel)
    pol = policy.get(conn)
    _expire_check(conn, user['id'], pol)   # şifre süresi dolduysa must_change_password; kapı current_user'da (428) aynen işler
    token = auth.create_session(conn, user['id'], pol['session_hours'], *auth.request_device(request))
    if not user.get('skyrex_id'):   # ilk girişte bağla (silinmiş kayıtta kalmış eski bağ tekil dizini tıkamasın)
        conn.execute('UPDATE users SET skyrex_id = NULL WHERE skyrex_id = ? AND deleted_at IS NOT NULL', (sid,))
        conn.execute('UPDATE users SET skyrex_id = ? WHERE id = ?', (sid, user['id']))
    conn.execute('UPDATE users SET last_seen = ? WHERE id = ?', (db.now(), user['id']))
    _kayit(conn, request, user, user['username'], True)
    db.audit(conn, user['id'], 'Sisteme Skyrex hesabıyla giriş yaptı', 'session', None, f'{ip} · skyrex:{sid}')
    conn.commit()
    resp = RedirectResponse('/app', status_code=303, headers=_GIZLI)
    auth.set_session_cookie(resp, request, token, pol['session_hours'])
    return resp


@router.get('/auth/skyrex/sonuc')
def skyrex_sonuc(d: str = ''):
    """Giriş yapılamadığında gösterilen açıklama sayfası (metin sabit listeden; istekten hiçbir şey yansıtılmaz, betik yok)."""
    if not etkin():
        raise HTTPException(404, 'Bulunamadı')
    mesaj = _MESAJ.get(d, _MESAJ['gecersiz'])
    html = ('<!DOCTYPE html><html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<meta name="robots" content="noindex"><title>Skyrex hesabıyla giriş</title>'
            '<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;font-family:system-ui,-apple-system,'
            '"Segoe UI",sans-serif;background:#0f1d3d;color:#e8eefc;padding:24px}main{max-width:440px;background:#16264d;border-radius:16px;'
            'padding:28px}h1{font-size:20px;margin:0 0 12px}p{line-height:1.55;color:#cdd9f5;margin:0 0 20px}a{display:inline-block;'
            'background:#2563eb;color:#fff;text-decoration:none;font-weight:600;padding:11px 18px;border-radius:10px}</style></head>'
            f'<body><main><h1>Skyrex hesabıyla giriş yapılamadı</h1><p>{mesaj}</p><a href="/app">Giriş ekranına dön</a></main></body></html>')
    return HTMLResponse(html, headers={**_GIZLI, 'Content-Security-Policy': "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})


# ---------------- özet (yalnız Veilox, yerel soket) ----------------
def _epoch(s):
    if not s:
        return None
    try:
        return time.mktime(time.strptime(str(s)[:19], '%Y-%m-%dT%H:%M:%S'))
    except ValueError:
        return None


def _giris_satiri(r):
    return {'id': r['id'], 'at': _epoch(r['at']), 'kullanici': r['username'] or '', 'basarili': bool(r['success']), 'ip': r['ip'] or '',
            'cihaz': auth.DEVICE_LABEL.get(auth.device_of(r['user_agent']), '') if r['user_agent'] else '', 'yol': r['via'] or ''}


def _girisler(conn, sonra, limit, user_id=None):
    """Giriş kayıtları, yeniden eskiye. sonra > 0 ise o andan sonraki EN ESKİ `limit` kayıt (ileri sayfalama), değilse EN YENİ `limit`."""
    kosul, args = [], []
    if user_id is not None:
        kosul.append('user_id = ?'); args.append(user_id)
    if sonra > 0:
        kosul.append('at > ?'); args.append(datetime.fromtimestamp(sonra).isoformat(timespec='seconds'))
    q = ('SELECT id, username, success, ip, user_agent, at, via FROM login_logs' + (' WHERE ' + ' AND '.join(kosul) if kosul else '')
         + f" ORDER BY at {'ASC' if sonra > 0 else 'DESC'}, id {'ASC' if sonra > 0 else 'DESC'} LIMIT ?")
    rows = [_giris_satiri(r) for r in db.rows(conn.execute(q, (*args, limit)))]
    return rows[::-1] if sonra > 0 else rows


# Modül kayıt sayıları: yalnız tek tablo COUNT (dizinden sayılır); içerik okunmaz. Tablo yoksa o satır atlanır.
_MODUL = (('cari', 'Firma / cari kaydı', 'companies'), ('fatura', 'Fatura', 'invoices'), ('finans', 'Finans hareketi', 'fin_txns'),
          ('urun', 'Ürün', 'products'), ('personel', 'Personel', 'employees'), ('is_emri', 'İş emri', 'orders'), ('evrak', 'Evrak', 'documents'))


def _veri_boyutu():
    """Veri klasörünün boyutu (bayt); 10 dk önbellek, en çok ~1,5 sn tarama (kesilirse eldeki toplam döner)."""
    if _boyut['v'] is not None and time.monotonic() - _boyut['at'] < 600:
        return _boyut['v']
    toplam, bitis, yigin = 0, time.monotonic() + 1.5, [str(config.DATA_DIR)]
    while yigin and time.monotonic() < bitis:
        try:
            with os.scandir(yigin.pop()) as it:
                for e in it:
                    try:
                        if e.is_dir(follow_symlinks=False):
                            yigin.append(e.path)
                        elif e.is_file(follow_symlinks=False):
                            toplam += e.stat(follow_symlinks=False).st_size
                    except OSError:
                        pass
        except OSError:
            pass
    _boyut.update(at=time.monotonic(), v=toplam)
    return toplam


@router.get('/skyrex/firma-ozet')
def firma_ozet(request: Request, email: str = '', sonra: float = 0, limit: int = 50, conn=db.DB):
    if not etkin() or _tunelden(request):
        raise HTTPException(404, 'Bulunamadı')
    jeton = request.headers.get('x-hepgo-ic') or ''
    slug, host = kimlik()
    v = _veilox('/api/skyrex/ic/jeton', {'jeton': jeton, 'firma': slug, 'adres': host}, timeout=3) if 20 <= len(jeton) <= 200 else None
    if not v or v.get('ok') is not True:
        raise HTTPException(404, 'Bulunamadı')
    limit = max(1, min(int(limit), 500))
    sonra = sonra if 0 < sonra < 1e11 else 0
    from .federation import FED_SENTINEL
    aktif, toplam = conn.execute('SELECT COALESCE(SUM(active), 0), COUNT(*) FROM users WHERE deleted_at IS NULL AND password_hash != ?',
                                 (FED_SENTINEL,)).fetchone()
    bugun = datetime.now().date()
    gun = [(bugun - timedelta(days=i)).isoformat() for i in range(GUN - 1, -1, -1)]
    ix = {g: i for i, g in enumerate(gun)}
    giris, hatali = [0] * GUN, [0] * GUN
    for d, ok, yok in conn.execute('SELECT substr(at, 1, 10), SUM(success), SUM(1 - success) FROM login_logs WHERE at >= ? GROUP BY 1', (gun[0],)):
        if d in ix:
            giris[ix[d]], hatali[ix[d]] = int(ok or 0), int(yok or 0)
    moduller = []
    for k, ad, tablo in _MODUL:
        try:
            moduller.append({'k': k, 'ad': ad, 'deger': conn.execute(f'SELECT COUNT(*) FROM {tablo}').fetchone()[0]})
        except sqlite3.Error:
            pass
    out = {'firma': slug or host, 'ad': config.COMPANY_NAME, 'kullanici': {'aktif': int(aktif or 0), 'toplam': int(toplam or 0)},
           'son_giris': _epoch(conn.execute('SELECT MAX(at) FROM login_logs WHERE success = 1').fetchone()[0]),
           'seri': {'gun': gun, 'giris': giris, 'giris_hatali': hatali},
           'girisler': _girisler(conn, sonra, limit), 'moduller': moduller, 'veri_boyut': _veri_boyutu()}
    e = email.strip().lower()
    if e:
        adaylar = db.rows(conn.execute('SELECT id, username, active, skyrex_id, created_at FROM users WHERE deleted_at IS NULL AND password_hash != ? '
                                       'AND (lower(username) = ? OR lower(email) = ?)', (FED_SENTINEL, e, e)))
        u = next((x for x in adaylar if (x['username'] or '').lower() == e), adaylar[0] if len(adaylar) == 1 else None)
        if u:
            roller = auth.user_roles(conn, u['id'])
            master = auth.is_master(u['username'])
            out['uye'] = {'var': True, 'aktif': bool(u['active']), 'rol': 'yonetici' if master or auth.ADMIN in roller else 'uye',
                          'roller': (['MASTER'] if master else []) + roller[:20], 'skyrex_bagli': bool(u['skyrex_id']), 'olusturma': _epoch(u['created_at']),
                          'son_giris': _epoch(conn.execute('SELECT MAX(at) FROM login_logs WHERE success = 1 AND user_id = ?', (u['id'],)).fetchone()[0]),
                          'girisler': _girisler(conn, 0, 50, u['id'])}
        else:
            out['uye'] = {'var': False}
    return out
