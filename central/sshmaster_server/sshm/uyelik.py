"""Skyrex üyelik merkezi — iş kuralları (docs/skyrex-uyelik.md).

Tek hesap (bu servisin users tablosu) + tek abonelik → dört üründe haklar:
  mt Mastertool · hz Hürzeka · gt GÖKTUNGU · hp HEPGO
Paketler ve haklar `plans` tablosundadır (ilk açılışta DEFAULT_PLANS ile doldurulur; fiyat / hak sonradan yönetimden değişir).
Geçerli paket = ödenen abonelik ile ödemesiz verilen paketlerden (grants) üstte olan.
Yetki YALNIZ iyzico'nun doğruladığı duruma göre açılır: tarayıcıdan ya da bildirimden gelen "ödendi" bilgisine güvenilmez."""
import json
import re
import time

from . import db, iyzico, olay, settings

PERIODS = {'aylik': ('monthly', 'MONTHLY', 31), 'yillik': ('yearly', 'YEARLY', 366)}   # dönem → (fiyat sütunu, iyzico aralığı, gün)
HZ_ALL = ['think', 'search', 'documents', 'images', 'office', 'voice', 'media', 'faces', 'archive', 'model', 'code']
DEFAULT_PLANS = [
    {'key': 'ucretsiz', 'name': 'Ücretsiz', 'sort': 0, 'monthly': 0, 'yearly': 0, 'rights': {
        'mt': {'erisim': 'tam'},
        'hz': {'token_gun': 30000, 'ozellikler': ['think', 'documents', 'images']},
        'gt': {'paket': 'baslangic', 'pilot': 1},
        'hp': {'sirket': False, 'kullanici': 0}}},
    {'key': 'silver', 'name': 'Silver', 'sort': 10, 'monthly': 249, 'yearly': 2490, 'rights': {
        'mt': {'erisim': 'tam'},
        'hz': {'token_gun': 300000, 'ozellikler': ['think', 'documents', 'images', 'search', 'office', 'voice', 'archive', 'code']},
        'gt': {'paket': 'baslangic', 'pilot': 1},
        'hp': {'sirket': True, 'kullanici': 1}}},
    {'key': 'gold', 'name': 'Gold', 'sort': 20, 'monthly': 990, 'yearly': 9900, 'rights': {
        'mt': {'erisim': 'tam'},
        'hz': {'token_gun': 1500000, 'ozellikler': HZ_ALL},
        'gt': {'paket': 'baslangic', 'pilot': 1},   # GÖKTUNGU koltuk başına satılır: ek pilot ve kurumsal lisans goktungu.com'daki kendi aboneliğiyle (aynı iyzico hesabı)
        'hp': {'sirket': True, 'kullanici': 5}}},
]
FREE = 'ucretsiz'
OLAY_TURU = {'abonelik_etkin': 'paket', 'abonelik_iptal': 'paket', 'paket_yukseltildi': 'paket', 'paket_dusurme_planlandi': 'paket',
             'paket_verildi': 'paket', 'odeme_basarisiz': 'odeme'}   # pay_events türü → events türü (olay.py)
IYZ_PRODUCT_NAME = 'Skyrex Üyelik'
_checked = {}   # user_id → son iyzico eşitleme anı (gereksiz sorgu olmasın)


class Hata(Exception):
    def __init__(self, status, code, message):
        self.status, self.code, self.message = status, code, message


def seed(conn):
    """Eksik paketleri ekler; var olan satıra DOKUNMAZ (yönetimden yapılan fiyat / hak değişikliği korunur)."""
    for p in DEFAULT_PLANS:
        conn.execute('INSERT OR IGNORE INTO plans (key, name, sort, monthly, yearly, rights, updated_at) VALUES (?,?,?,?,?,?,?)',
                     (p['key'], p['name'], p['sort'], p['monthly'], p['yearly'], json.dumps(p['rights'], ensure_ascii=False), db.now()))
    conn.commit()


def _plan(r):
    return {'key': r['key'], 'name': r['name'], 'sort': r['sort'], 'monthly': r['monthly'], 'yearly': r['yearly'],
            'rights': json.loads(r['rights'] or '{}'), 'active': bool(r['active'])}


def plans(conn, all_=False):
    rows = conn.execute('SELECT * FROM plans' + ('' if all_ else ' WHERE active = 1') + ' ORDER BY sort').fetchall()
    return [_plan(r) for r in rows]


def plan(conn, key):
    r = conn.execute('SELECT * FROM plans WHERE key = ?', (key,)).fetchone()
    return _plan(r) if r else None


def _log(conn, uid, kind, ref=None, body=None):
    conn.execute('INSERT INTO pay_events (user_id, kind, ref, body, at) VALUES (?,?,?,?,?)',
                 (uid, kind, ref, json.dumps(body, ensure_ascii=False)[:8000] if body is not None else None, db.now()))
    # hesap olay günlüğü (Hesabım / Yönetim paneli): paket ve ödeme olayları; yalnız paket / dönem / durum yazılır (ödeme verisi yok)
    tur = OLAY_TURU.get(kind) or ('odeme' if kind.startswith('subscription.') else None)
    if tur and uid:
        b = body if isinstance(body, dict) else {}
        olay.yaz(conn, tur, user_id=uid, email=(conn.execute('SELECT email FROM users WHERE id = ?', (uid,)).fetchone() or [None])[0],
                 detail={'islem': kind} | {k: b[k] for k in ('plan', 'period', 'status', 'days') if isinstance(b.get(k), (str, int, float))})


# ---------------- geçerli paket ----------------
def _paid(sub, now):
    """Aboneliğin şu an açık tuttuğu paket anahtarı ve bitiş anı (yoksa (None, None))."""
    if not sub:
        return None, None
    st = sub['status']
    if st == iyzico.ACTIVE:
        return sub['plan'], sub['period_end']
    if st == iyzico.UNPAID and sub['unpaid_since'] and now < sub['unpaid_since'] + settings.UNPAID_GRACE_DAYS * 86400:
        return sub['plan'], sub['unpaid_since'] + settings.UNPAID_GRACE_DAYS * 86400
    if st == iyzico.CANCELED and sub['period_end'] and now < sub['period_end']:
        return sub['plan'], sub['period_end']
    return None, None


def effective(conn, uid, now=None):
    """Kullanıcının geçerli paketi: {'plan': {...}, 'kaynak': abonelik|hediye|ucretsiz, 'bitis': epoch|None}."""
    now = now or time.time()
    sub = conn.execute('SELECT * FROM subscriptions WHERE user_id = ?', (uid,)).fetchone()
    key, until = _paid(sub, now)
    best = (plan(conn, key), 'abonelik', until) if key and plan(conn, key) else None
    for g in conn.execute('SELECT plan, until FROM grants WHERE user_id = ? AND until > ?', (uid, now)):
        p = plan(conn, g['plan'])
        if p and (not best or p['sort'] > best[0]['sort']):
            best = (p, 'hediye', g['until'])
    if not best:
        best = (plan(conn, FREE), 'ucretsiz', None)
    return {'plan': best[0], 'kaynak': best[1], 'bitis': best[2]}


def entitlement(conn, u, urun=None):
    """Ürünlere dönen yetki kaydı. urun verilirse 'hak' o ürünün haklarıdır."""
    e = effective(conn, u['id'])
    p = e['plan']
    out = {'user': {'id': u['id'], 'email': u['email'], 'name': u['name']},
           'paket': {'key': p['key'], 'name': p['name'], 'sort': p['sort']}, 'kaynak': e['kaynak'], 'bitis': e['bitis'],
           'haklar': p['rights']}
    if urun:
        out['hak'] = p['rights'].get(urun, {})
    return out


def sub_public(conn, uid):
    s = conn.execute('SELECT * FROM subscriptions WHERE user_id = ?', (uid,)).fetchone()
    if not s:
        return None
    return {'plan': s['plan'], 'period': s['period'], 'status': s['status'], 'started_at': s['started_at'], 'period_end': s['period_end'],
            'canceled_at': s['canceled_at'], 'next_plan': s['next_plan'],
            'unpaid_until': s['unpaid_since'] + settings.UNPAID_GRACE_DAYS * 86400 if s['status'] == iyzico.UNPAID and s['unpaid_since'] else None}


# ---------------- fatura bilgileri ----------------
def tckn_ok(v):
    if not re.fullmatch(r'[1-9]\d{10}', v):
        return False
    d = [int(c) for c in v]
    return (sum(d[0:9:2]) * 7 - sum(d[1:8:2])) % 10 == d[9] and sum(d[:10]) % 10 == d[10]


def vkn_ok(v):
    if not re.fullmatch(r'\d{10}', v):
        return False
    t = 0
    for i in range(9):
        x = (int(v[i]) + 9 - i) % 10
        y = (x * 2 ** (9 - i)) % 9
        t += 9 if x != 0 and y == 0 else y
    return (10 - t % 10) % 10 == int(v[9])


def clean_billing(b):
    def s(k, lo, hi, label):
        v = re.sub(r'\s+', ' ', str(b.get(k) or '')).strip()
        if not lo <= len(v) <= hi:
            raise Hata(422, 'invalid_billing', f'{label} geçersiz')
        return v
    gsm = re.sub(r'[^\d+]', '', str(b.get('gsm') or ''))
    gsm = '+9' + gsm if re.fullmatch(r'05\d{9}', gsm) else '+90' + gsm if re.fullmatch(r'5\d{9}', gsm) else gsm
    if not re.fullmatch(r'\+\d{10,14}', gsm):
        raise Hata(422, 'invalid_billing', 'Cep telefonu geçersiz (örnek: 05xx xxx xx xx)')
    ident = re.sub(r'\D', '', str(b.get('identity') or ''))
    if not (tckn_ok(ident) or vkn_ok(ident)):
        raise Hata(422, 'invalid_billing', 'T.C. kimlik numarası ya da vergi numarası geçersiz')
    company = re.sub(r'\s+', ' ', str(b.get('company') or '')).strip()[:150] or None
    return {'name': s('name', 2, 50, 'Ad'), 'surname': s('surname', 2, 50, 'Soyad'), 'gsm': gsm, 'identity': ident,
            'address': s('address', 10, 300, 'Adres'), 'city': s('city', 2, 50, 'İl'), 'country': 'Turkey', 'company': company,
            'tax_office': re.sub(r'\s+', ' ', str(b.get('tax_office') or '')).strip()[:80] or None}


def billing_get(conn, uid):
    r = conn.execute('SELECT * FROM billing WHERE user_id = ?', (uid,)).fetchone()
    if not r:
        return None
    d = {k: r[k] for k in ('name', 'surname', 'gsm', 'address', 'city', 'company', 'tax_office')}
    d['identity_mask'] = '*' * (len(r['identity']) - 3) + r['identity'][-3:]   # kimlik numarası arayüze tam dönmez
    return d


def billing_save(conn, uid, b):
    conn.execute('INSERT INTO billing (user_id, name, surname, gsm, identity, address, city, country, company, tax_office, updated_at) '
                 'VALUES (?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET name=excluded.name, surname=excluded.surname, gsm=excluded.gsm, '
                 'identity=excluded.identity, address=excluded.address, city=excluded.city, country=excluded.country, company=excluded.company, '
                 'tax_office=excluded.tax_office, updated_at=excluded.updated_at',
                 (uid, b['name'], b['surname'], b['gsm'], b['identity'], b['address'], b['city'], b['country'], b['company'], b['tax_office'], db.now()))


def _customer(u, b):
    contact = b['company'] or f"{b['name']} {b['surname']}"
    addr = {'contactName': contact, 'city': b['city'], 'country': b['country'], 'address': b['address']}
    return {'name': b['name'], 'surname': b['surname'], 'email': u['email'], 'gsmNumber': b['gsm'], 'identityNumber': b['identity'],
            'billingAddress': addr, 'shippingAddress': addr}


# ---------------- iyzico plan referansları ----------------
def ensure_refs(conn, key, period):
    """Paketin o dönem için iyzico plan referansı; yoksa ya da fiyat değiştiyse açılır. Tüm paketler TEK iyzico ürününde durur
    (yükseltme aynı ürün içinde yapılabilsin)."""
    col = PERIODS[period][0]
    r = conn.execute('SELECT * FROM plans WHERE key = ?', (key,)).fetchone()
    price = float(r[col])
    if r[f'iyz_{col}'] and r[f'iyz_{col}_price'] is not None and abs(r[f'iyz_{col}_price'] - price) < 0.005:
        return r[f'iyz_{col}']
    prod = conn.execute('SELECT iyz_product FROM plans WHERE iyz_product IS NOT NULL LIMIT 1').fetchone()
    prod = prod[0] if prod else iyzico.product_create(IYZ_PRODUCT_NAME, 'Mastertool, Hürzeka, Göktungu ve Hepgo için tek üyelik')
    conn.execute('UPDATE plans SET iyz_product = ?', (prod,))
    conn.commit()   # ürün referansı plan açılamasa da kalsın (ikinci ürün açılmasın)
    ref = iyzico.plan_create(prod, f"{r['name']} {'Aylık' if period == 'aylik' else 'Yıllık'} {price:.0f} TL", price, PERIODS[period][1])
    conn.execute(f'UPDATE plans SET iyz_{col} = ?, iyz_{col}_price = ?, updated_at = ? WHERE key = ?', (ref, price, db.now(), key))
    conn.commit()
    return ref


def _need_paid_plan(conn, key, period):
    p = plan(conn, key)
    if period not in PERIODS or not p or not p['active'] or p[PERIODS[period][0]] <= 0:
        raise Hata(422, 'invalid_plan', 'Paket ya da dönem geçersiz')
    return p


# ---------------- ödeme akışı ----------------
def start(conn, u, key, period, billing, ip, callback_url):
    """Yeni abonelik için ödeme formu. Onay (ön bilgilendirme + sözleşme + hemen ifa) çağıran uçta denetlenir ve burada kayda geçer."""
    p = _need_paid_plan(conn, key, period)
    sub = conn.execute('SELECT * FROM subscriptions WHERE user_id = ?', (u['id'],)).fetchone()
    if sub and sub['status'] in (iyzico.ACTIVE, iyzico.UNPAID):
        raise Hata(409, 'has_subscription', 'Etkin bir aboneliğiniz var; paket değiştirmek için "Paketi değiştir"i kullanın')
    b = clean_billing(billing)
    billing_save(conn, u['id'], b)
    conn.commit()
    ref = ensure_refs(conn, key, period)
    f = iyzico.checkout_start(ref, callback_url, _customer(u, b), f"sk-{u['id']}-{key}-{period}")
    conn.execute('INSERT INTO pay_sessions (user_id, plan, period, amount, token, form, consent_at, consent_ip, created_at, updated_at) '
                 'VALUES (?,?,?,?,?,?,?,?,?,?)', (u['id'], key, period, p[PERIODS[period][0]], f['token'], f['form'], db.now(), ip, db.now(), db.now()))
    _log(conn, u['id'], 'odeme_baslatildi', f['token'][:12], {'plan': key, 'period': period})
    conn.commit()
    return f


def _activate(conn, uid, key, period, ref, customer, pend):
    pend = pend or time.time() + PERIODS[period][2] * 86400
    conn.execute('INSERT INTO subscriptions (user_id, plan, period, status, iyz_ref, iyz_customer, started_at, period_end, updated_at) '
                 'VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(user_id) DO UPDATE SET plan=excluded.plan, period=excluded.period, status=excluded.status, '
                 'iyz_ref=excluded.iyz_ref, iyz_customer=excluded.iyz_customer, started_at=excluded.started_at, period_end=excluded.period_end, '
                 'unpaid_since=NULL, canceled_at=NULL, next_plan=NULL, iyz_next_ref=NULL, updated_at=excluded.updated_at',
                 (uid, key, period, iyzico.ACTIVE, ref, customer or None, db.now(), pend, db.now()))
    _log(conn, uid, 'abonelik_etkin', ref, {'plan': key, 'period': period})


def finish(conn, token):
    """iyzico'nun tarayıcıyı geri gönderdiği belirteçle sonucu DOĞRULAR. Dönüş: (kullanıcı kimliği | None, tamam mı, oturum türü)."""
    s = conn.execute('SELECT * FROM pay_sessions WHERE token = ?', (token or '',)).fetchone()
    if not s:
        return None, False, None
    if s['status'] == 'tamam':   # sayfa yenilendi / bildirim önce geldi
        return s['user_id'], True, s['kind']
    if s['kind'] == 'kart':     # kart güncelleme: abonelik durumu iyzico'dan yeniden okunur
        conn.execute("UPDATE pay_sessions SET status = 'tamam', updated_at = ? WHERE id = ?", (db.now(), s['id']))
        sync(conn, s['user_id'], force=True)
        conn.commit()
        return s['user_id'], True, 'kart'
    r = iyzico.checkout_result(token)
    ok = r['status'] == iyzico.ACTIVE and bool(r['ref'])
    conn.execute('UPDATE pay_sessions SET status = ?, iyz_ref = ?, form = NULL, updated_at = ? WHERE id = ?',
                 ('tamam' if ok else (r['status'].lower() or 'basarisiz'), r['ref'] or None, db.now(), s['id']))
    if ok:
        _activate(conn, s['user_id'], s['plan'], s['period'], r['ref'], r['customer'], iyzico.period_end(r['raw']))
    else:
        _log(conn, s['user_id'], 'odeme_basarisiz', r['ref'] or None, {'status': r['status']})
    conn.commit()
    return s['user_id'], ok, s['kind']


def _apply_status(conn, sub, st, pend, paid_now=False):
    """iyzico'dan okunan durumu aboneliğe işler."""
    now = time.time()
    if st == iyzico.ACTIVE:
        if not pend and paid_now:   # iyzico bitişi vermediyse: yeni dönem, eskisinin bittiği yerden
            pend = max(now, sub['period_end'] or now) + PERIODS[sub['period']][2] * 86400
        conn.execute('UPDATE subscriptions SET status = ?, unpaid_since = NULL, period_end = COALESCE(?, period_end), updated_at = ? WHERE user_id = ?',
                     (st, pend, db.now(), sub['user_id']))
    elif st == iyzico.UNPAID:
        conn.execute('UPDATE subscriptions SET status = ?, unpaid_since = COALESCE(unpaid_since, ?), updated_at = ? WHERE user_id = ?',
                     (st, now, db.now(), sub['user_id']))
    elif st in (iyzico.CANCELED, iyzico.EXPIRED):
        conn.execute('UPDATE subscriptions SET status = ?, canceled_at = COALESCE(canceled_at, ?), period_end = COALESCE(period_end, ?), '
                     'updated_at = ? WHERE user_id = ?', (st, db.now(), now, db.now(), sub['user_id']))


def owns(conn, ref):
    """Abonelik başvuru kodu bu merkezin mi (yoksa aynı iyzico hesabını kullanan başka bir sistemin mi)?"""
    return bool(ref and conn.execute('SELECT 1 FROM subscriptions WHERE iyz_ref = ? OR iyz_next_ref = ?', (ref, ref)).fetchone())


def event(conn, ev):
    """iyzico bildirimi. Gövdeye güvenilmez: abonelik durumu iyzico'dan yeniden sorulur. Dönüş: işlendi mi (False → iyzico yeniden denesin)."""
    ref = str(ev.get('subscriptionReferenceCode') or '')
    kind = str(ev.get('iyziEventType') or 'bildirim')[:60]
    sub = conn.execute('SELECT * FROM subscriptions WHERE iyz_ref = ? OR iyz_next_ref = ?', (ref, ref)).fetchone() if ref else None
    _log(conn, sub['user_id'] if sub else None, kind, ref or None, ev)
    conn.commit()
    if not sub:
        return True   # bizim olmayan / henüz kaydı oluşmamış abonelik: yeniden denetme
    try:
        r = iyzico.subscription(ref)
    except iyzico.IyzicoError:
        return False
    if ref == sub['iyz_next_ref']:
        if r['status'] != iyzico.ACTIVE:
            return True
        conn.execute('UPDATE subscriptions SET plan = COALESCE(next_plan, plan), iyz_ref = ?, iyz_next_ref = NULL, next_plan = NULL WHERE user_id = ?',
                     (ref, sub['user_id']))
        sub = conn.execute('SELECT * FROM subscriptions WHERE user_id = ?', (sub['user_id'],)).fetchone()
    elif r['status'] == iyzico.ACTIVE and sub['next_plan'] and not sub['iyz_next_ref'] and kind == 'subscription.order.success':
        conn.execute('UPDATE subscriptions SET plan = next_plan, next_plan = NULL WHERE user_id = ?', (sub['user_id'],))
    _apply_status(conn, sub, r['status'], r['period_end'], paid_now=kind == 'subscription.order.success')
    conn.commit()
    return True


def sync(conn, uid, force=False):
    """Bildirim kaçtıysa diye: dönemi geçmiş etkin abonelik iyzico'dan yeniden okunur (en çok 6 saatte bir)."""
    sub = conn.execute('SELECT * FROM subscriptions WHERE user_id = ?', (uid,)).fetchone()
    if not sub or not sub['iyz_ref'] or sub['status'] not in (iyzico.ACTIVE, iyzico.UNPAID):
        return
    now = time.time()
    stale = sub['status'] == iyzico.UNPAID or (sub['period_end'] and now > sub['period_end'] + 86400)
    if not force and (not stale or now - _checked.get(uid, 0) < 6 * 3600):
        return
    _checked[uid] = now
    try:
        r = iyzico.subscription(sub['iyz_ref'])
    except iyzico.IyzicoError:
        return
    _apply_status(conn, sub, r['status'], r['period_end'])
    conn.commit()


def cancel(conn, uid):
    """Yenilemeyi durdurur; paket ödenmiş dönemin sonuna dek açık kalır. Kart iyzico'da bir daha çekilmez."""
    sub = conn.execute('SELECT * FROM subscriptions WHERE user_id = ?', (uid,)).fetchone()
    if not sub or sub['status'] not in (iyzico.ACTIVE, iyzico.UNPAID):
        raise Hata(409, 'no_subscription', 'Etkin bir abonelik yok')
    iyzico.cancel(sub['iyz_ref'])
    if sub['iyz_next_ref']:
        try:
            iyzico.cancel(sub['iyz_next_ref'])
        except iyzico.IyzicoError:
            pass
    conn.execute('UPDATE subscriptions SET status = ?, canceled_at = ?, period_end = COALESCE(period_end, ?), next_plan = NULL, iyz_next_ref = NULL, '
                 'updated_at = ? WHERE user_id = ?', (iyzico.CANCELED, db.now(), time.time(), db.now(), uid))
    _log(conn, uid, 'abonelik_iptal', sub['iyz_ref'])
    conn.commit()


def change(conn, uid, key):
    """Paket değişimi (aynı dönem): yükseltme HEMEN, düşürme dönem sonunda. Dönüş: 'hemen' | 'donem_sonu'."""
    sub = conn.execute('SELECT * FROM subscriptions WHERE user_id = ?', (uid,)).fetchone()
    if not sub or sub['status'] != iyzico.ACTIVE:
        raise Hata(409, 'no_subscription', 'Paket değiştirmek için etkin bir abonelik gerekir')
    new, cur = _need_paid_plan(conn, key, sub['period']), plan(conn, sub['plan'])
    if key == sub['plan']:
        raise Hata(409, 'same_plan', 'Zaten bu pakettesiniz')
    up = new['sort'] > (cur['sort'] if cur else 0)
    ref = iyzico.upgrade(sub['iyz_ref'], ensure_refs(conn, key, sub['period']), now=up)
    if up:
        conn.execute('UPDATE subscriptions SET plan = ?, iyz_ref = ?, next_plan = NULL, iyz_next_ref = NULL, updated_at = ? WHERE user_id = ?',
                     (key, ref, db.now(), uid))
    else:
        conn.execute('UPDATE subscriptions SET next_plan = ?, iyz_next_ref = ?, updated_at = ? WHERE user_id = ?',
                     (key, ref if ref != sub['iyz_ref'] else None, db.now(), uid))
    _log(conn, uid, 'paket_yukseltildi' if up else 'paket_dusurme_planlandi', ref, {'plan': key})
    conn.commit()
    return 'hemen' if up else 'donem_sonu'


def card_update(conn, u, callback_url):
    sub = conn.execute('SELECT * FROM subscriptions WHERE user_id = ?', (u['id'],)).fetchone()
    if not sub or sub['status'] not in (iyzico.ACTIVE, iyzico.UNPAID):
        raise Hata(409, 'no_subscription', 'Etkin bir abonelik yok')
    f = iyzico.card_update_start(sub['iyz_ref'], callback_url)
    if not f['token']:
        raise Hata(502, 'payment_error', 'Kart güncelleme formu açılamadı')
    conn.execute("INSERT INTO pay_sessions (user_id, kind, plan, period, amount, token, form, consent_at, created_at, updated_at) "
                 "VALUES (?, 'kart', ?, ?, 0, ?, ?, ?, ?, ?)", (u['id'], sub['plan'], sub['period'], f['token'], f['form'], db.now(), db.now(), db.now()))
    conn.commit()
    return f


def grant(conn, uid, key, days, reason=''):
    if not plan(conn, key) or not 1 <= int(days) <= 3660:
        raise Hata(422, 'invalid', 'Paket ya da süre geçersiz')
    conn.execute('INSERT INTO grants (user_id, plan, until, reason, created_at) VALUES (?,?,?,?,?)',
                 (uid, key, time.time() + int(days) * 86400, (reason or '')[:200] or None, db.now()))
    _log(conn, uid, 'paket_verildi', None, {'plan': key, 'days': int(days), 'reason': reason})
    conn.commit()
