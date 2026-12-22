"""iyzico abonelik (v2) istemcisi — Skyrex üyelik merkezi. Tahsilat: SKYREX HAVACILIK TEKNOLOJİ A.Ş.

Resmî Python paketi abonelik API'sini desteklemediği için IYZWSv2 imzası burada üretilir, çağrılar urllib ile yapılır
(GÖKTUNGU'daki mk_iyzico.py ile aynı sözleşme).

İmza:  randomKey = <ms zaman damgası><rastgele>
       imza      = HEX(HMAC-SHA256(secretKey, randomKey + uri_yolu + gövde))
       Authorization: IYZWSv2 base64("apiKey:<k>&randomKey:<r>&signature:<imza>")  +  x-iyzi-rnd: <r>
uri_yolu sorgu dizesi HARİÇ yoldur; gövde GÖNDERİLEN baytların birebir kendisidir (bir kez serileştirilir).

Kart verisi bu servise HİÇ gelmez: kart, iyzico'nun ödeme formunda girilir. Anahtarlar yalnız ortamdan (.env) okunur, yanıtlarda dönmez.
SANDBOX'TA DOĞRULANACAKLAR (belgelerde açık değil): form sonucu sorgusunun yöntemi (GET, olmazsa POST denenir), dönem bitiş alanının adı
(orders[].endPeriod varsayıldı; yoksa dönem yerelde hesaplanır), yükseltmede ücret farkı davranışı."""
import base64
import hashlib
import hmac
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from . import settings

ACTIVE, PENDING, UNPAID, UPGRADED, CANCELED, EXPIRED = 'ACTIVE', 'PENDING', 'UNPAID', 'UPGRADED', 'CANCELED', 'EXPIRED'
TIMEOUT = 30
TRANSPORT = None   # testler: f(method, url, headers, body_bytes|None) -> (status, text)


class IyzicoError(Exception):
    def __init__(self, message, code='', raw=None):
        super().__init__(message)
        self.message, self.code, self.raw = message, code, raw


def configured():
    return bool(settings.IYZICO_API_KEY and settings.IYZICO_SECRET_KEY)


def status():
    """Arayüze / yöneticiye güvenli özet (anahtar dönmez)."""
    return {'provider': 'iyzico', 'enabled': configured(), 'mode': settings.IYZICO_MODE, 'sandbox': settings.IYZICO_MODE != 'canli',
            'signature_check': bool(settings.IYZICO_MERCHANT_ID)}


def auth_header(api_key, secret, path, body_text, rnd):
    sig = hmac.new(secret.encode(), (rnd + path + body_text).encode(), hashlib.sha256).hexdigest()
    return 'IYZWSv2 ' + base64.b64encode(f'apiKey:{api_key}&randomKey:{rnd}&signature:{sig}'.encode()).decode()


def _http(method, url, headers, data):
    if TRANSPORT:
        return TRANSPORT(method, url, headers, data)
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise IyzicoError(f'iyzico erişilemedi: {getattr(e, "reason", e)}', 'network')


def call(method, path, body=None, query=None):
    if not configured():
        raise IyzicoError('Ödeme altyapısı henüz yapılandırılmadı', 'not_configured')
    text = json.dumps(body, ensure_ascii=False, separators=(',', ':')) if body is not None else ''
    rnd = f'{int(time.time() * 1000)}{secrets.randbelow(10 ** 6):06d}'
    headers = {'Authorization': auth_header(settings.IYZICO_API_KEY, settings.IYZICO_SECRET_KEY, path, text, rnd), 'x-iyzi-rnd': rnd,
               'Content-Type': 'application/json', 'Accept': 'application/json'}
    url = settings.IYZICO_BASE + path + ('?' + urllib.parse.urlencode(query) if query else '')
    code, raw = _http(method, url, headers, text.encode() if body is not None else None)
    try:
        j = json.loads(raw)
    except ValueError:
        raise IyzicoError(f'iyzico yanıtı okunamadı (HTTP {code})', f'http_{code}', raw[:300])
    if not isinstance(j, dict) or j.get('status') == 'failure' or code >= 400:
        j = j if isinstance(j, dict) else {}
        raise IyzicoError(j.get('errorMessage') or f'iyzico işlemi başarısız (HTTP {code})', str(j.get('errorCode') or f'http_{code}'), j)
    return j


def _q(v):
    return urllib.parse.quote(str(v), safe='')


# ---------------- ürün ve ödeme planları ----------------
def product_create(name, description=''):
    d = call('POST', '/v2/subscription/products', {'locale': 'tr', 'name': name, 'description': description or name}).get('data') or {}
    if not d.get('referenceCode'):
        raise IyzicoError('Ürün referansı alınamadı', raw=d)
    return d['referenceCode']


def plan_create(product_ref, name, price, interval, trial_days=0):
    """interval: MONTHLY | YEARLY. iyzico'da plan FİYATI sonradan değişmez: fiyat değişirse yeni plan açılır."""
    body = {'locale': 'tr', 'name': name, 'price': f'{float(price):.2f}', 'currencyCode': 'TRY', 'paymentInterval': interval,
            'paymentIntervalCount': 1, 'planPaymentType': 'RECURRING'}
    if trial_days:
        body['trialPeriodDays'] = int(trial_days)
    d = call('POST', f'/v2/subscription/products/{_q(product_ref)}/pricing-plans', body).get('data') or {}
    if not d.get('referenceCode'):
        raise IyzicoError('Plan referansı alınamadı', raw=d)
    return d['referenceCode']


# ---------------- abonelik akışı ----------------
def checkout_start(plan_ref, callback_url, customer, conversation_id=''):
    """Ödeme formu oturumu. Dönüş: {'token', 'form' (sayfaya gömülecek içerik), 'url' (varsa iyzico'nun barındırdığı sayfa)}."""
    d = call('POST', '/v2/subscription/checkoutform/initialize',
             {'locale': 'tr', 'conversationId': conversation_id, 'callbackUrl': callback_url, 'pricingPlanReferenceCode': plan_ref,
              'subscriptionInitialStatus': ACTIVE, 'customer': customer})
    d = d.get('data') if isinstance(d.get('data'), dict) else d
    if not d.get('token'):
        raise IyzicoError('Ödeme formu belirteci alınamadı', raw=d)
    return {'token': d['token'], 'form': d.get('checkoutFormContent') or '', 'url': d.get('payWithIyzicoPageUrl') or ''}


def checkout_result(token):
    """Form sonucu: {'status', 'ref' (abonelik), 'customer', 'raw'}. Yetki YALNIZ bu doğrulanmış sonuca göre verilir."""
    path = f'/v2/subscription/checkoutform/{_q(token)}'
    try:
        j = call('GET', path)
    except IyzicoError as e:
        if e.code not in ('http_404', 'http_405'):
            raise
        j = call('POST', path, {'locale': 'tr'})
    d = j.get('data') or {}
    return {'status': str(d.get('subscriptionStatus') or d.get('status') or '').upper(),
            'ref': d.get('referenceCode') or d.get('subscriptionReferenceCode') or '',
            'customer': d.get('customerReferenceCode') or '', 'raw': d}


def subscription(ref):
    d = call('GET', f'/v2/subscription/subscriptions/{_q(ref)}').get('data') or {}
    return {'status': str(d.get('subscriptionStatus') or d.get('status') or '').upper(), 'period_end': period_end(d),
            'plan_ref': d.get('pricingPlanReferenceCode') or '', 'raw': d}


def period_end(d):
    """Ödenmiş son dönemin bitişi (epoch saniye) — iyzico yanıtındaki siparişlerden; bulunamazsa None."""
    best = None
    for o in d.get('orders') or []:
        if str(o.get('orderStatus') or '').upper() not in ('SUCCESS', 'PAID', ''):
            continue
        v = o.get('endPeriod')
        try:
            v = float(v)
        except (TypeError, ValueError):
            continue
        v = v / 1000 if v > 10 ** 11 else v   # milisaniye → saniye
        best = v if best is None or v > best else best
    return best


def cancel(ref):
    return call('POST', f'/v2/subscription/subscriptions/{_q(ref)}/cancel', {'locale': 'tr'}).get('data') or {}


def upgrade(ref, new_plan_ref, now=True):
    """Aynı ürün içinde, aynı ödeme aralığındaki başka plana geçiş. Dönüş: yeni abonelik referansı (iyzico eskisini UPGRADED yapar)."""
    d = call('POST', f'/v2/subscription/subscriptions/{_q(ref)}/upgrade',
             {'locale': 'tr', 'newPricingPlanReferenceCode': new_plan_ref, 'upgradePeriod': 'NOW' if now else 'NEXT_PERIOD',
              'useTrial': False, 'resetRecurrenceCount': False}).get('data') or {}
    return d.get('referenceCode') or d.get('subscriptionReferenceCode') or ref


def retry(order_ref):
    return call('POST', '/v2/subscription/operation/retry', {'locale': 'tr', 'referenceCode': order_ref}).get('data') or {}


def card_update_start(sub_ref, callback_url):
    d = call('POST', '/v2/subscription/card-update/checkoutform/initialize',
             {'locale': 'tr', 'subscriptionReferenceCode': sub_ref, 'callbackUrl': callback_url})
    d = d.get('data') if isinstance(d.get('data'), dict) else d
    return {'token': d.get('token') or '', 'form': d.get('checkoutFormContent') or '', 'url': d.get('payWithIyzicoPageUrl') or ''}


# ---------------- bildirim imzası ----------------
def webhook_signature(event):
    """X-IYZ-SIGNATURE-V3 = HEX(HMAC-SHA256(secretKey, merchantId + secretKey + eventType + subscriptionRef + orderRef + customerRef))."""
    msg = (settings.IYZICO_MERCHANT_ID + settings.IYZICO_SECRET_KEY + str(event.get('iyziEventType') or '')
           + str(event.get('subscriptionReferenceCode') or '') + str(event.get('orderReferenceCode') or '')
           + str(event.get('customerReferenceCode') or ''))
    return hmac.new(settings.IYZICO_SECRET_KEY.encode(), msg.encode(), hashlib.sha256).hexdigest()


def webhook_ok(event, header):
    """İmza denetimi yalnız IYZICO_MERCHANT_ID tanımlıysa zorunludur (özellik iyzico'dan ayrıca açtırılır). Her durumda bildirime güvenilmez:
    abonelik durumu iyzico'dan yeniden sorulur."""
    if not settings.IYZICO_MERCHANT_ID:
        return True
    return bool(header) and hmac.compare_digest(str(header).lower(), webhook_signature(event))
