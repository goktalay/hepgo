"""Skyrex üyelik merkezi testleri (hesap.skyrex.com.tr): paketler, ödeme akışı (sahte iyzico), bildirimler, iptal, paket değişimi,
tek giriş kodu, ürün yetki ucu, hediye paket, sayfalar. Gerçek iyzico'ya İSTEK GİTMEZ (iyzico.TRANSPORT sahtedir).
Çalıştırma (central/sshmaster_server içinde): ../../.venv/bin/python -m tests.test_uyelik"""
import base64
import hashlib
import hmac
import json
import os
import re
import sqlite3
import tempfile
import time
import urllib.parse

D = tempfile.mkdtemp()
os.environ.update(SSHM_DATA_DIR=D, SSHM_ENV_FILE=os.path.join(D, 'yok.env'), VEILOX_ENV_FILE=os.path.join(D, 'yok2.env'), SSHM_MAIL_TEST='1',
                  SSHM_CENTRAL_SECRET='merkez-gizli', MT_PORTAL_LIVE='1', IYZICO_API_KEY='test-api', IYZICO_SECRET_KEY='test-gizli',
                  IYZICO_MERCHANT_ID='M1', HURZEKA_UYELIK_SECRET='hz-gizli', GOKTUNGU_UYELIK_SECRET='gt-gizli')
HS = {'Host': 'hesap.skyrex.com.tr'}
W = {'X-SSHM': '1', **HS}
ADMIN = {'X-Central-Secret': 'merkez-gizli'}
TCKN = '10000000146'
BILL = {'name': 'Ayşe', 'surname': 'Yılmaz', 'gsm': '0532 111 22 33', 'identity': TCKN, 'address': 'Atatürk Cad. No: 1 Çankaya', 'city': 'Ankara'}


def auth_hash(password, kdf):
    pw = password.encode()
    master = hashlib.pbkdf2_hmac('sha256', pw, base64.b64decode(kdf['salt']), kdf['iter'], 32)
    return base64.b64encode(hashlib.pbkdf2_hmac('sha256', master, pw, 1, 32)).decode()


class FakeIyzico:
    """iyzico abonelik API'sinin testte gereken kadarı; her isteğin IYZWSv2 imzasını da doğrular."""
    def __init__(self):
        self.calls, self.plans, self.subs, self.forms, self.n, self.fail = [], {}, {}, {}, 0, False

    def ref(self, p):
        self.n += 1
        return f'{p}-{self.n}'

    def __call__(self, method, url, headers, data):
        u = urllib.parse.urlsplit(url)
        body = data.decode() if data else ''
        raw = base64.b64decode(headers['Authorization'].split(' ', 1)[1]).decode()
        parts = dict(x.split(':', 1) for x in raw.split('&'))
        want = hmac.new(b'test-gizli', (parts['randomKey'] + u.path + body).encode(), hashlib.sha256).hexdigest()
        assert parts['apiKey'] == 'test-api' and parts['signature'] == want and headers['x-iyzi-rnd'] == parts['randomKey'], 'imza'
        assert u.netloc == 'sandbox-api.iyzipay.com', u.netloc
        j = json.loads(body) if body else {}
        self.calls.append((method, u.path, j))
        if self.fail:
            return 500, json.dumps({'status': 'failure', 'errorMessage': 'bakım', 'errorCode': '1'})
        ok = lambda d: (200, json.dumps({'status': 'success', 'data': d}))
        if u.path == '/v2/subscription/products':
            return ok({'referenceCode': self.ref('urun')})
        if u.path.endswith('/pricing-plans'):
            r = self.ref('plan'); self.plans[r] = j; return ok({'referenceCode': r})
        if u.path == '/v2/subscription/checkoutform/initialize':
            t = self.ref('tok'); self.forms[t] = j
            return 200, json.dumps({'status': 'success', 'token': t, 'checkoutFormContent': '<script>/*iyzico formu*/</script>'})
        if u.path == '/v2/subscription/card-update/checkoutform/initialize':
            return 200, json.dumps({'status': 'success', 'token': self.ref('kart'), 'checkoutFormContent': '<script>/*kart*/</script>'})
        mm = re.fullmatch(r'/v2/subscription/checkoutform/(.+)', u.path)
        if mm:
            f = self.forms[mm.group(1)]
            if f.get('_odenmedi'):
                return ok({'subscriptionStatus': 'PENDING'})
            r = f.setdefault('_sub', self.ref('abn'))
            self.subs.setdefault(r, {'status': 'ACTIVE', 'plan': f['pricingPlanReferenceCode'], 'end': None})
            return ok({'referenceCode': r, 'subscriptionStatus': 'ACTIVE', 'customerReferenceCode': 'mus-1'})
        mm = re.fullmatch(r'/v2/subscription/subscriptions/([^/]+)(/cancel|/upgrade)?', u.path)
        if mm:
            s = self.subs[mm.group(1)]
            if mm.group(2) == '/cancel':
                s['status'] = 'CANCELED'; return ok({})
            if mm.group(2) == '/upgrade':
                if j['upgradePeriod'] == 'NOW':
                    s['status'] = 'UPGRADED'
                r = self.ref('abn'); self.subs[r] = {'status': 'ACTIVE' if j['upgradePeriod'] == 'NOW' else 'PENDING', 'plan': j['newPricingPlanReferenceCode'], 'end': None}
                return ok({'referenceCode': r})
            d = {'subscriptionStatus': s['status'], 'pricingPlanReferenceCode': s['plan']}
            if s['end']:
                d['orders'] = [{'orderStatus': 'SUCCESS', 'endPeriod': int(s['end'] * 1000)}]
            return ok(d)
        return 404, json.dumps({'status': 'failure', 'errorMessage': 'yok', 'errorCode': '404'})


def main():
    from fastapi.testclient import TestClient
    from sshm import iyzico, mailer, settings, uyelik
    from sshm.main import app
    fake = FakeIyzico()
    iyzico.TRANSPORT = fake

    def db():
        c = sqlite3.connect(os.path.join(D, 'sshm.db')); c.row_factory = sqlite3.Row
        return c

    def sign(ev):
        return {'X-IYZ-SIGNATURE-V3': iyzico.webhook_signature(ev)}

    assert uyelik.tckn_ok(TCKN) and not uyelik.tckn_ok('12345678901') and uyelik.vkn_ok('7721766628') and not uyelik.vkn_ok('7721766629')

    with TestClient(app, base_url='https://hesap.skyrex.com.tr', follow_redirects=False) as c:
        # ---- sayfalar: yalnız hs hostunda; yasal sayfalar şirket bilgisiyle dolu; ödeme logoları ve bağlantılar alt bilgide
        r = c.get('/', headers=HS)
        assert r.status_code == 200 and 'Tek hesap, dört ürün' in r.text and '249 ₺' in r.text and '990 ₺' in r.text and '2.490 ₺' in r.text, r.text[:300]
        for slug, must in (('hakkimizda', 'MERSİS'), ('teslimat-iade', 'Cayma hakkı'), ('mesafeli-satis', 'Tüketici Hakem'), ('on-bilgilendirme', 'iyzico'),
                           ('gizlilik', 'Veri sorumlusu'), ('iletisim', 'info@skyrex.com.tr'), ('paketler', 'Gold')):
            r = c.get(f'/{slug}', headers=HS)
            assert r.status_code == 200 and must in r.text and '{{' not in r.text and 'Skyrex Havacılık' in r.text and '7721766628' in r.text, (slug, r.text[:200])
            assert 'iyzico ile Öde' in r.text and 'Visa' in r.text and 'Mastercard' in r.text and 'href="/mesafeli-satis"' in r.text
            assert "script-src 'self'" in r.headers['content-security-policy']
        assert 'Silver' in c.get('/mesafeli-satis', headers=HS).text and 'goktungu.com üzerinden' in c.get('/on-bilgilendirme', headers=HS).text
        for path in ('/paketler', '/uyelik', '/hakkimizda', '/mesafeli-satis', '/sso/yetki?urun=hz'):   # başka sitede bu sayfalar yok
            assert c.get(path, headers={'Host': 'mastertool.download'}).status_code in (400, 404), path
        assert 'Mastertool' in c.get('/gizlilik', headers={'Host': 'mastertool.download'}).text    # eski gizlilik sayfası yerinde
        assert c.get('/uyelik.js', headers=HS).status_code == 200 and c.get('/uyelik.css', headers=HS).status_code == 200
        assert c.get('/favicon.svg', headers=HS).status_code == 200 and c.get('/brand/hs.png', headers=HS).status_code == 200
        assert c.get('/giris', headers=HS).status_code == 200   # portala yönlenmez
        r = c.get('/hesabim', headers=HS)                       # Hesabım paneli: oturum yoksa girişe (tests/test_panel.py)
        assert r.status_code == 303 and r.headers['location'] == '/giris?next=%2Fhesabim', r.headers
        r = c.get('/uyelik?paket=gold', headers=HS)             # eski adres → panelin Üyelik bölümü (sorgu korunur) → oturum yoksa giriş
        assert r.status_code == 303 and r.headers['location'] == '/hesabim/uyelik?paket=gold', r.headers
        r = c.get('/hesabim/uyelik?paket=gold', headers=HS)
        assert r.status_code == 303 and r.headers['location'] == '/giris?next=%2Fhesabim%2Fuyelik%3Fpaket%3Dgold', r.headers

        # ---- kayıt hs üzerinden: e-posta Skyrex markalı, bağlantı hesap.skyrex.com.tr'ye
        k = c.post('/api/mt/auth/prelogin', json={'email': 'ayse@test.com'}, headers=HS).json()['kdf']
        r = c.post('/api/mt/auth/register', json={'name': 'Ayşe Yılmaz', 'email': 'ayse@test.com', 'auth_hash': auth_hash('Sifre-1234', k), 'brand': 'hs'}, headers=HS)
        assert r.status_code == 200, r.text
        mail = mailer.OUTBOX[-1]
        assert mail['from_name'] == 'Skyrex Hesap' and 'Skyrex Hesap' in mail['subject'] and 'https://hesap.skyrex.com.tr/dogrula/' in mail['text'], mail
        assert 'Hürzeka' in mail['text'] and 'Mastertool hesab' not in mail['text']
        tok = re.search(r'/dogrula/([\w-]+)', mail['text']).group(1)
        r = c.get(f'/dogrula/{tok}', headers=HS)
        assert r.status_code == 303 and r.headers['location'].startswith('/hesabim'), r.headers
        assert c.cookies.get('sm_session')

        # ---- paketler ve başlangıç durumu: ücretsiz
        p = c.get('/api/uyelik/paketler', headers=HS).json()
        assert [x['key'] for x in p['plans']] == ['ucretsiz', 'silver', 'gold'] and p['payment'] == {'provider': 'iyzico', 'enabled': True, 'mode': 'sinav', 'sandbox': True, 'signature_check': True}
        assert p['plans'][1]['rights']['gt'] == {'paket': 'baslangic', 'pilot': 1} and p['plans'][2]['rights']['hz']['token_gun'] == 1500000
        assert c.get('/api/uyelik/durum').status_code == 200
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['plan']['key'] == 'ucretsiz' and st['kaynak'] == 'ucretsiz' and st['subscription'] is None and st['billing'] is None, st
        assert c.get('/uyelik', headers=HS).headers['location'] == '/hesabim/uyelik' and c.get('/hesabim/uyelik', headers=HS).status_code == 200
        assert c.get('/hesabim', headers=HS).status_code == 200

        # ---- ödeme başlatma: onay, fatura bilgisi, paket denetimi
        assert c.post('/api/uyelik/odeme/baslat', json={'plan': 'silver', 'period': 'aylik', 'billing': BILL, 'onay': True}, headers=HS).json()['code'] == 'csrf'
        assert c.post('/api/uyelik/odeme/baslat', json={'plan': 'silver', 'period': 'aylik', 'billing': BILL}, headers=W).json()['code'] == 'consent_required'
        assert c.post('/api/uyelik/odeme/baslat', json={'plan': 'ucretsiz', 'period': 'aylik', 'billing': BILL, 'onay': True}, headers=W).json()['code'] == 'invalid_plan'
        assert c.post('/api/uyelik/odeme/baslat', json={'plan': 'silver', 'period': 'haftalik', 'billing': BILL, 'onay': True}, headers=W).json()['code'] == 'invalid_plan'
        bad = c.post('/api/uyelik/odeme/baslat', json={'plan': 'silver', 'period': 'aylik', 'billing': {**BILL, 'identity': '12345678901'}, 'onay': True}, headers=W)
        assert bad.status_code == 422 and bad.json()['code'] == 'invalid_billing', bad.text
        assert not fake.calls   # geçersiz istekler iyzico'ya gitmedi
        r = c.post('/api/uyelik/odeme/baslat', json={'plan': 'silver', 'period': 'aylik', 'billing': BILL, 'onay': True}, headers=W)
        assert r.status_code == 200 and r.json()['url'].startswith('/odeme/form/tok-'), r.text
        form_url = r.json()['url']
        ptoken = form_url.rsplit('/', 1)[1]
        # iyzico'da tek ürün + plan açıldı; müşteri gövdesi doğru
        assert [x[1] for x in fake.calls][:2] == ['/v2/subscription/products', '/v2/subscription/products/urun-1/pricing-plans']
        plan_ref = fake.calls[1][2]
        assert plan_ref['price'] == '249.00' and plan_ref['paymentInterval'] == 'MONTHLY' and plan_ref['currencyCode'] == 'TRY', plan_ref
        init = fake.calls[2][2]
        assert init['callbackUrl'] == 'https://hesap.skyrex.com.tr/odeme/sonuc' and init['subscriptionInitialStatus'] == 'ACTIVE'
        assert init['customer']['identityNumber'] == TCKN and init['customer']['gsmNumber'] == '+905321112233' and init['customer']['email'] == 'ayse@test.com'
        assert init['customer']['billingAddress'] == {'contactName': 'Ayşe Yılmaz', 'city': 'Ankara', 'country': 'Turkey', 'address': 'Atatürk Cad. No: 1 Çankaya'}
        # form sayfası: yalnız sahibine, iyzico'ya izinli CSP ile; ödeme doğrulanmadan paket AÇILMAZ
        r = c.get(form_url, headers=HS)
        assert r.status_code == 200 and 'iyzipay-checkout-form' in r.text and '/*iyzico formu*/' in r.text and '249 ₺' in r.text
        assert 'iyzipay.com' in r.headers['content-security-policy']
        assert c.get('/api/uyelik/durum', headers=HS).json()['plan']['key'] == 'ucretsiz'
        b = c.get('/api/uyelik/durum', headers=HS).json()['billing']
        assert b['identity_mask'] == '********146' and 'identity' not in b and b['gsm'] == '+905321112233', b
        row = db().execute('SELECT * FROM pay_sessions').fetchone()
        assert row['consent_at'] and row['amount'] == 249 and row['status'] == 'baslatildi'

        # ---- dönüş: çerezsiz POST (siteler arası), sonuç iyzico'dan doğrulanır
        mailer.OUTBOX.clear()
        anon = TestClient(app, base_url='https://hesap.skyrex.com.tr', follow_redirects=False)
        assert anon.post('/odeme/sonuc', data={'token': 'uydurma'}, headers=HS).headers['location'] == '/uyelik?odeme=hata'
        r = anon.post('/odeme/sonuc', data={'token': ptoken}, headers=HS)
        assert r.status_code == 303 and r.headers['location'] == '/uyelik?odeme=ok', r.headers
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['plan']['key'] == 'silver' and st['kaynak'] == 'abonelik' and st['subscription']['status'] == 'ACTIVE' and st['subscription']['period'] == 'aylik', st
        assert 30 * 86400 < st['bitis'] - time.time() < 32 * 86400
        assert len(mailer.OUTBOX) == 1 and 'Silver paketiniz açıldı' in mailer.OUTBOX[0]['subject'] and '249,00 TL' in mailer.OUTBOX[0]['text']
        assert anon.post('/odeme/sonuc', data={'token': ptoken}, headers=HS).headers['location'] == '/uyelik?odeme=ok' and len(mailer.OUTBOX) == 1   # yineleme
        assert c.get(form_url, headers=HS).status_code == 302   # form bir daha açılmaz
        assert db().execute('SELECT form FROM pay_sessions').fetchone()[0] is None
        sub_ref = db().execute('SELECT iyz_ref FROM subscriptions').fetchone()[0]
        assert c.post('/api/uyelik/odeme/baslat', json={'plan': 'gold', 'period': 'aylik', 'billing': BILL, 'onay': True}, headers=W).json()['code'] == 'has_subscription'

        # ---- ürün yetki ucu ve tek giriş
        HZ = {'X-Uyelik-Urun': 'hz', 'X-Uyelik-Secret': 'hz-gizli', **HS}
        assert c.get('/api/uyelik/ic/uye?email=ayse@test.com', headers=HS).status_code == 403
        assert c.get('/api/uyelik/ic/uye?email=ayse@test.com', headers={**HZ, 'X-Uyelik-Secret': 'yanlis'}).status_code == 403
        assert c.get('/api/uyelik/ic/uye?email=ayse@test.com', headers={'X-Uyelik-Urun': 'hp', 'X-Uyelik-Secret': '', **HS}).status_code == 403   # gizlisi tanımsız ürün
        e = c.get('/api/uyelik/ic/uye?email=ayse@test.com', headers=HZ).json()
        assert e['paket']['key'] == 'silver' and e['hak']['token_gun'] == 300000 and 'code' in e['hak']['ozellikler'] and e['user']['email'] == 'ayse@test.com', e
        assert c.get('/api/uyelik/ic/uye?email=yok@test.com', headers=HZ).status_code == 404
        don = 'https://hurzeka.com/api/skyrex/donus'
        assert c.get('/sso/yetki', params={'urun': 'hz', 'donus': 'https://kotu.example/x', 'durum': 's1'}, headers=HS).status_code == 400
        assert c.get('/sso/yetki', params={'urun': 'gt', 'donus': don, 'durum': 's1'}, headers=HS).status_code == 400   # başka ürünün adresi
        r = anon.get('/sso/yetki', params={'urun': 'hz', 'donus': don, 'durum': 's1'}, headers=HS)
        assert r.status_code == 302 and r.headers['location'].startswith('/giris?next=%2Fsso%2Fyetki%3Furun%3Dhz'), r.headers
        r = c.get('/sso/yetki', params={'urun': 'hz', 'donus': don, 'durum': 's1'}, headers=HS)
        q = urllib.parse.parse_qs(urllib.parse.urlsplit(r.headers['location']).query)
        assert r.status_code == 302 and r.headers['location'].startswith(don + '?') and q['durum'] == ['s1'], r.headers
        kod = q['kod'][0]
        GT = {'X-Uyelik-Urun': 'gt', 'X-Uyelik-Secret': 'gt-gizli', **HS}
        assert c.post('/api/uyelik/ic/kod', json={'kod': kod}, headers=GT).status_code == 400     # kod başka ürüne verilmiş
        e = c.post('/api/uyelik/ic/kod', json={'kod': kod}, headers=HZ)
        assert e.status_code == 200 and e.json()['user']['email'] == 'ayse@test.com' and e.json()['paket']['key'] == 'silver', e.text
        assert c.post('/api/uyelik/ic/kod', json={'kod': kod}, headers=HZ).status_code == 400     # tek kullanımlık
        assert c.get('/api/uyelik/ic/uye?email=ayse@test.com', headers=GT).json()['hak'] == {'paket': 'baslangic', 'pilot': 1}

        # ---- bildirimler: imzasız / yanlış imzalı reddedilir; gövdeye değil iyzico'ya güvenilir
        ev = {'iyziEventType': 'subscription.order.failure', 'subscriptionReferenceCode': sub_ref, 'orderReferenceCode': 'o1', 'customerReferenceCode': 'mus-1'}
        assert c.post('/api/uyelik/bildirim', json=ev, headers=HS).status_code == 403
        assert c.post('/api/uyelik/bildirim', json=ev, headers={**HS, 'X-IYZ-SIGNATURE-V3': 'a' * 64}).status_code == 403
        assert c.post('/api/uyelik/bildirim', json=ev, headers={**HS, **sign(ev)}).status_code == 200     # iyzico hâlâ ACTIVE diyor
        assert c.get('/api/uyelik/durum', headers=HS).json()['subscription']['status'] == 'ACTIVE'
        fake.subs[sub_ref]['status'] = 'UNPAID'
        assert c.post('/api/uyelik/bildirim', json=ev, headers={**HS, **sign(ev)}).json() == {'ok': True}
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['subscription']['status'] == 'UNPAID' and st['plan']['key'] == 'silver' and st['subscription']['unpaid_until'] > time.time() + 6 * 86400, st
        conn = db(); conn.execute('UPDATE subscriptions SET unpaid_since = ?', (time.time() - 8 * 86400,)); conn.commit()
        # ---- bizim olmayan abonelik (GÖKTUNGU'nun kendi aboneliği): olay, imzasıyla birlikte aktarılır; aktarım başarısızsa iyzico yeniden dener
        from sshm import settings as st, uyelik_api as ua
        sent = []

        class R:
            status = 200
            def __enter__(self): return self
            def __exit__(self, *a): return False
        def opener(req, timeout=0):
            sent.append((req.full_url, req.data, req.get_header('X-iyz-signature-v3')))
            if 'bozuk' in req.full_url:
                raise OSError('x')
            return R()
        other = {'iyziEventType': 'subscription.order.success', 'subscriptionReferenceCode': 'baska-sistem-ref', 'orderReferenceCode': 'o9', 'customerReferenceCode': 'c9'}
        assert c.post('/api/uyelik/bildirim', json=other, headers={**HS, **sign(other)}).json() == {'ok': True} and not sent
        old = (st.IYZICO_RELAY_URLS, ua.RELAY_OPEN)
        st.IYZICO_RELAY_URLS, ua.RELAY_OPEN = ('https://goktungu.test/api/genel/iyzico_bildirim',), opener
        r = c.post('/api/uyelik/bildirim', json=other, headers={**HS, **sign(other)})
        assert r.status_code == 200 and len(sent) == 1 and json.loads(sent[0][1]) == other and sent[0][2] == sign(other)['X-IYZ-SIGNATURE-V3']
        assert c.post('/api/uyelik/bildirim', json=ev, headers={**HS, **sign(ev)}).status_code == 200 and len(sent) == 1   # bizim abonelik aktarılmaz
        st.IYZICO_RELAY_URLS = ('https://bozuk.test/x',)
        assert c.post('/api/uyelik/bildirim', json=other, headers={**HS, **sign(other)}).status_code == 503
        st.IYZICO_RELAY_URLS, ua.RELAY_OPEN = old
        fake.fail = True   # iyzico yanıt vermezken: bildirim yeniden denensin diye 503, yetki uydurulmaz
        ok_ev = {**ev, 'iyziEventType': 'subscription.order.success', 'orderReferenceCode': 'o2'}
        assert c.post('/api/uyelik/bildirim', json=ok_ev, headers={**HS, **sign(ok_ev)}).status_code == 503
        assert c.get('/api/uyelik/ic/uye?email=ayse@test.com', headers=HZ).json()['paket']['key'] == 'ucretsiz'    # ek süre doldu
        fake.fail = False
        fake.subs[sub_ref].update(status='ACTIVE', end=time.time() + 40 * 86400)
        assert c.post('/api/uyelik/bildirim', json=ok_ev, headers={**HS, **sign(ok_ev)}).status_code == 200
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['plan']['key'] == 'silver' and st['subscription']['status'] == 'ACTIVE' and 39 * 86400 < st['bitis'] - time.time() < 41 * 86400, st
        other = {'iyziEventType': 'subscription.order.success', 'subscriptionReferenceCode': 'baskasi', 'orderReferenceCode': 'x', 'customerReferenceCode': 'y'}
        assert c.post('/api/uyelik/bildirim', json=other, headers={**HS, **sign(other)}).status_code == 200
        assert c.post('/api/uyelik/bildirim', content=b'bozuk', headers=HS).status_code == 400

        # ---- paket değişimi: yükseltme hemen (aynı ürün, aynı dönem), düşürme dönem sonunda
        assert c.post('/api/uyelik/degistir', json={'plan': 'gold'}, headers=W).json()['code'] == 'consent_required'
        assert c.post('/api/uyelik/degistir', json={'plan': 'silver', 'onay': True}, headers=W).json()['code'] == 'same_plan'
        r = c.post('/api/uyelik/degistir', json={'plan': 'gold', 'onay': True}, headers=W)
        assert r.json() == {'when': 'hemen'}, r.text
        up = [x for x in fake.calls if x[1].endswith('/upgrade')][-1]
        assert up[2]['upgradePeriod'] == 'NOW' and fake.plans[up[2]['newPricingPlanReferenceCode']]['price'] == '990.00'
        assert len([x for x in fake.calls if x[1] == '/v2/subscription/products']) == 1   # ikinci ürün açılmadı
        e = c.get('/api/uyelik/ic/uye?email=ayse@test.com', headers=GT).json()
        assert e['paket']['key'] == 'gold' and e['hak']['paket'] == 'baslangic'
        gold_ref = db().execute('SELECT iyz_ref FROM subscriptions').fetchone()[0]
        assert gold_ref != sub_ref and fake.subs[sub_ref]['status'] == 'UPGRADED'
        assert c.post('/api/uyelik/degistir', json={'plan': 'silver', 'onay': True}, headers=W).json() == {'when': 'donem_sonu'}
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['plan']['key'] == 'gold' and st['subscription']['next_plan'] == 'silver', st
        nxt = db().execute('SELECT iyz_next_ref FROM subscriptions').fetchone()[0]
        fake.subs[nxt]['status'] = 'ACTIVE'
        nev = {'iyziEventType': 'subscription.order.success', 'subscriptionReferenceCode': nxt, 'orderReferenceCode': 'o3', 'customerReferenceCode': 'mus-1'}
        assert c.post('/api/uyelik/bildirim', json=nev, headers={**HS, **sign(nev)}).status_code == 200
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['plan']['key'] == 'silver' and st['subscription']['next_plan'] is None and st['subscription']['status'] == 'ACTIVE', st

        # ---- kart güncelleme formu ve iptal: paket dönem sonuna dek açık, sonra ücretsiz
        r = c.post('/api/uyelik/kart', headers=W)
        assert r.status_code == 200 and r.json()['url'].startswith('/odeme/form/kart-'), r.text
        assert 'Kart güncelleme' in c.get(r.json()['url'], headers=HS).text
        assert anon.post('/odeme/sonuc', data={'token': r.json()['url'].rsplit('/', 1)[1]}, headers=HS).headers['location'] == '/uyelik?odeme=kart'
        assert c.post('/api/uyelik/iptal', headers=HS).json()['code'] == 'csrf'
        r = c.post('/api/uyelik/iptal', headers=W)
        assert r.status_code == 200 and r.json()['subscription']['status'] == 'CANCELED', r.text
        assert fake.subs[nxt]['status'] == 'CANCELED'
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['plan']['key'] == 'silver' and st['kaynak'] == 'abonelik' and st['bitis'] > time.time(), st
        assert c.post('/api/uyelik/iptal', headers=W).json()['code'] == 'no_subscription'
        conn = db(); conn.execute('UPDATE subscriptions SET period_end = ?', (time.time() - 60,)); conn.commit()
        assert c.get('/api/uyelik/durum', headers=HS).json()['plan']['key'] == 'ucretsiz'

        # ---- hediye / geçiş paketi (yönetim) ve yeniden abonelik (yıllık)
        assert c.post('/api/sm/admin/uyelik/hediye', json={'email': 'ayse@test.com', 'plan': 'gold', 'days': 60}, headers=HS).status_code == 403
        assert c.post('/api/sm/admin/uyelik/hediye', json={'email': 'ayse@test.com', 'plan': 'gold', 'days': 60, 'reason': 'geçiş'}, headers=ADMIN).json() == {'ok': True}
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['plan']['key'] == 'gold' and st['kaynak'] == 'hediye' and 59 * 86400 < st['bitis'] - time.time() < 61 * 86400, st
        r = c.post('/api/uyelik/odeme/baslat', json={'plan': 'silver', 'period': 'yillik', 'billing': BILL, 'onay': True}, headers=W)
        assert r.status_code == 200, r.text
        assert fake.plans[fake.calls[-1][2]['pricingPlanReferenceCode']]['paymentInterval'] == 'YEARLY'
        assert anon.post('/odeme/sonuc', data={'token': r.json()['url'].rsplit('/', 1)[1]}, headers=HS).headers['location'] == '/uyelik?odeme=ok'
        st = c.get('/api/uyelik/durum', headers=HS).json()
        assert st['plan']['key'] == 'gold' and st['subscription']['plan'] == 'silver' and st['subscription']['period'] == 'yillik', st   # hediye üstte
        a = c.get('/api/sm/admin/uyelik', headers=ADMIN).json()
        assert a['counts'] == {'silver': 1} and len(a['grants']) == 1 and a['subscriptions'][0]['email'] == 'ayse@test.com', a
        assert c.delete(f"/api/sm/admin/uyelik/hediye/{a['grants'][0]['id']}", headers=ADMIN).json() == {'ok': True}
        assert c.get('/api/uyelik/durum', headers=HS).json()['plan']['key'] == 'silver'

        # ---- fiyat değişimi: yeni iyzico planı açılır; yönetim uçları iç anahtar ister
        assert c.put('/api/sm/admin/uyelik/paket/gold', json={'monthly': 1}, headers=HS).status_code == 403
        assert c.put('/api/sm/admin/uyelik/paket/ucretsiz', json={'monthly': 5}, headers=ADMIN).status_code == 422
        r = c.put('/api/sm/admin/uyelik/paket/gold', json={'monthly': 1190}, headers=ADMIN)
        assert r.json()['monthly'] == 1190, r.text
        refs = c.post('/api/sm/admin/uyelik/iyzico-kur', headers=ADMIN).json()['refs']
        assert set(refs) == {'silver/aylik', 'silver/yillik', 'gold/aylik', 'gold/yillik'} and fake.plans[refs['gold/aylik']]['price'] == '1190.00', refs
        assert '1.190 ₺' in c.get('/paketler', headers=HS).text

        # ---- ödenmemiş form: paket açılmaz
        conn = db(); conn.execute('DELETE FROM subscriptions'); conn.commit()
        r = c.post('/api/uyelik/odeme/baslat', json={'plan': 'gold', 'period': 'aylik', 'billing': BILL, 'onay': True}, headers=W)
        t2 = r.json()['url'].rsplit('/', 1)[1]
        fake.forms[t2]['_odenmedi'] = True
        assert anon.post('/odeme/sonuc', data={'token': t2}, headers=HS).headers['location'] == '/uyelik?odeme=hata'
        assert c.get('/api/uyelik/durum', headers=HS).json()['plan']['key'] == 'ucretsiz'

        # ---- anahtarlar hiçbir yanıtta yok
        for path in ('/api/uyelik/paketler', '/api/uyelik/durum'):
            assert 'test-gizli' not in c.get(path, headers=HS).text and 'test-api' not in c.get(path, headers=HS).text
        assert 'test-gizli' not in json.dumps(a) and not [1 for r in db().execute('SELECT body FROM pay_events') if r[0] and TCKN in r[0]]
    print('test_uyelik: TAMAM')


if __name__ == '__main__':
    main()
