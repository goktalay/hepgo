"""hepgo.com tanıtım SEO katmanı: ana sayfa (Türkçe + ?lang sunucu çevirisi), yalnız Türkçe içerik sayfaları, yasal sayfalar,
robots.txt / sitemap.xml, demo alan adları (noindex), yayınlanmaması gereken .md dosyaları ve kopya açılış sayfaları.

Çalıştırma (central/veilox_server içinde): <python> -m tests.test_seo
"""
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

os.environ.update(VEILOX_DATA_DIR=tempfile.mkdtemp(), VEILOX_ENV_FILE='/nonexistent', VEILOX_TENANTS='/nonexistent', VEILOX_CF_BASE='hepgo.com')

from fastapi.testclient import TestClient  # noqa: E402

from veilox import seo  # noqa: E402
from veilox.main import app  # noqa: E402

STATIC = Path(__file__).resolve().parent.parent / 'static'
OLD = re.compile(r'Türkbey|Turkbey|Veilox|Gökkubbe|Gokkubbe', re.I)


def head_of(html):
    return html[:html.index('</head>')]


def meta(html, name):
    m = re.search(rf'<meta name="{name}" content="([^"]*)">', html)
    return m.group(1) if m else None


def title(html):
    return re.search(r'<title>(.*?)</title>', html, re.S).group(1)


def canonical(html):
    m = re.findall(r'<link rel="canonical" href="([^"]*)">', html)
    assert len(m) == 1, m
    return m[0]


def ld(html):
    out = []
    for block in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S):
        data = json.loads(block)
        out += data if isinstance(data, list) else [data]
    return out


def visible(html):
    body = html[html.index('<body'):]
    return re.sub(r'<(script|style)\b.*?</\1>', ' ', body, flags=re.S)


def main():
    with TestClient(app, base_url='https://www.hepgo.com') as c:
        # --- ana sayfa (Türkçe)
        r = c.get('/')
        assert r.status_code == 200
        h = r.text
        assert title(h) == 'Hepgo: Ön Muhasebe, Stok ve ERP Programı | KOBİ ve Esnaf' and len(title(h)) <= 60
        assert len(meta(h, 'description')) <= 155 and 'Betada ücretsiz' in meta(h, 'description')
        assert canonical(h) == 'https://www.hepgo.com/'
        assert len(re.findall(r'<h1\b', h)) == 1 and 'aria-label="KOBİ ve esnaf için ERP: işletmenizi tek ekrandan yönetin"' in h
        assert 'data-ssr-lang' not in h and '<html lang="tr" dir="ltr">' in h
        assert not OLD.search(visible(h)), OLD.findall(visible(h))
        assert '1.000+' not in h and 'tstat' not in h and 'href="#"' not in h
        assert 'Beta programı açık: 100 koltuk' in h and 'fetchpriority="high"' in h
        for img in re.findall(r'<img\b[^>]*>', h):
            assert ' width="' in img and ' height="' in img, img
        for slug in seo.PAGES:
            assert f'href="/{slug}"' in h, slug          # iç bağlantı
        types = {d['@type']: d for d in ld(h)}
        assert types['Organization']['legalName'] == 'Skyrex Havacılık Teknoloji A.Ş.' and types['Organization']['email'] == 'info@skyrex.com.tr'
        assert types['SoftwareApplication']['featureList'] and types['SoftwareApplication']['publisher']
        qa = types['FAQPage']['mainEntity']
        assert len(qa) == 3
        flat = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h))
        for q in qa:                                        # SSS yapılandırılmış verisi görünür metinle birebir
            assert q['name'] in flat and q['acceptedAnswer']['text'] in flat, q['name']
        assert len(re.findall(r'hreflang=', head_of(h))) == len(seo.LANGS) + 1
        assert c.head('/').status_code == 200

        # --- ?lang=xx: gövde de sunucuda çevrilir
        src = (STATIC / 'exp2' / 'index.html').read_text(encoding='utf-8')
        for lang in seo.LANGS[1:]:
            r = c.get('/', params={'lang': lang})
            assert r.status_code == 200
            h = r.text
            assert f'<html lang="{lang}" dir="{"rtl" if lang == "ar" else "ltr"}" data-ssr-lang="{lang}">' in h, lang
            assert canonical(h) == f'https://www.hepgo.com/?lang={lang}'
            assert len(title(h)) <= 60 and len(meta(h, 'description')) <= 155, (lang, len(title(h)), len(meta(h, 'description')))
            assert title(h) != title(src)
            assert 'İşletmeler neden Hepgo seçiyor' not in h and 'Sıkça Sorulan' not in h, lang
            assert len(re.findall(r'<h1\b', h)) == 1
            ld(h)
            d = seo._dict(STATIC / 'exp2' / 'i18n', lang)
            _, done, total, missing = seo.translate_body(src, d)
            assert done / total >= 0.95, (lang, done, total, missing)
            # kit.js bu sayfada öznitelikleri yeniden tarar: çevrilmiş bir metin başka bir Türkçe anahtarla çakışıp yanlış çevrilmemeli
            clash = [v for v in d.values() if seo._norm(v) in d and d[seo._norm(v)] != v]
            assert not clash, (lang, clash)
        en = c.get('/', params={'lang': 'en'}).text
        assert 'Frequently Asked' in en or 'FAQ' in en
        assert 'ERP for SMEs and shops:' in en and 'aria-label="ERP for SMEs and shops: manage your business from a single screen"' in en
        assert c.get('/', params={'lang': 'xx'}).text.count('data-ssr-lang') == 0      # bilinmeyen dil → Türkçe

        # çeviri birim kuralı (kit.js ile aynı): satır içi öğeli blok tek birim, öznitelikler, atlanan öğeler
        page = ('<html><body><p>Merhaba <b>dünya</b></p><div><span>Bir</span><svg><text>Bir</text></svg> İki</div>'
                '<img alt="Resim"><p data-noi18n>Bir</p><script>var a="Bir";</script></body></html>')
        out, done, total, _ = seo.translate_body(page, {'Merhaba <b>dünya</b>': 'Hello <b>world</b>', 'Bir': 'One', 'İki': 'Two', 'Resim': 'Picture'})
        assert out == ('<html><body><p>Hello <b>world</b></p><div><span>One</span><svg><text>Bir</text></svg> Two</div>'
                       '<img alt="Picture"><p data-noi18n>Bir</p><script>var a="Bir";</script></body></html>'), out
        assert (done, total) == (4, 4)

        # --- içerik sayfaları
        for slug in seo.PAGES:
            r = c.get(f'/{slug}')
            assert r.status_code == 200, slug
            h = r.text
            assert len(title(h)) <= 60 and len(meta(h, 'description')) <= 155, slug
            assert canonical(h) == f'https://www.hepgo.com/{slug}'
            assert len(re.findall(r'<h1\b', h)) == 1, slug
            assert 'hreflang' not in h and 'mt-ga' not in h, slug
            assert not OLD.search(visible(h)), slug
            low = h.lower()
            assert 'e-fatura' not in low and 'e-arşiv' not in low and 'en iyi' not in low, slug
            art = re.sub(r'<[^>]+>', ' ', h[h.index('<article>'):h.index('</article>')])
            assert 500 <= len(art.split()) <= 900, (slug, len(art.split()))
            types = {d['@type']: d for d in ld(h)}
            assert types['BreadcrumbList']['itemListElement'][1]['item'] == f'https://www.hepgo.com/{slug}'
            flat = re.sub(r'\s+', ' ', re.sub(r'<[^>]+>', ' ', h))
            for q in types['FAQPage']['mainEntity']:
                assert q['name'] in flat and q['acceptedAnswer']['text'] in flat, (slug, q['name'])
            assert c.head(f'/{slug}').status_code == 200
        for s in ('bakkal', 'berber', 'lokanta'):
            page = c.get('/' + [p for p in seo.PAGES if p.startswith(s)][0]).text
            assert f'href="https://{s}-demo.hepgo.com/"' in page and 'Canlı demoyu aç' in page
        k = c.get('/karsilastirma').text
        assert 'Bu markalar sahiplerine aittir; Hepgo ile bağlantıları yoktur' in k and 'resmî sitelerine bakın' in k and 'beta aşamasındadır' in k

        # --- yasal sayfalar: Türkçe tek dilli başlık; İngilizce ikiz adres Türkçe adrese canonical verir
        for tr, en_, t in (('/gizlilik', '/privacy', 'Gizlilik Politikası | Hepgo'), ('/kullanim-sartlari', '/terms', 'Kullanım Şartları | Hepgo'),
                           ('/beta-sozlesmesi', '/beta-agreement', 'Beta Programı Sözleşmesi | Hepgo')):
            for path in (tr, en_):
                r = c.get(path)
                assert r.status_code == 200 and title(r.text) == t, path
                assert canonical(r.text) == f'https://www.hepgo.com{tr}', path
                assert 0 < len(meta(r.text, 'description')) <= 155 and len(re.findall(r'<h1\b', r.text)) == 1
            assert c.head(tr).status_code == 200

        # --- robots.txt / sitemap.xml
        r = c.get('/robots.txt')
        assert r.status_code == 200 and 'Sitemap: https://www.hepgo.com/sitemap.xml' in r.text and 'Disallow: /\n' not in r.text
        r = c.get('/sitemap.xml')
        assert r.status_code == 200
        ns = {'s': 'http://www.sitemaps.org/schemas/sitemap/0.9'}
        urls = ET.fromstring(r.text).findall('s:url', ns)
        locs = [u.find('s:loc', ns).text for u in urls]
        assert len(locs) == len(set(locs)) == len(seo.LANGS) + len(seo.PAGES) + 3, locs
        assert 'https://www.hepgo.com/' in locs and 'https://www.hepgo.com/?lang=en' in locs and 'https://www.hepgo.com/karsilastirma' in locs
        for u in urls:
            assert re.fullmatch(r'\d{4}-\d\d-\d\d', u.find('s:lastmod', ns).text), u.find('s:loc', ns).text
        assert c.head('/sitemap.xml').status_code == 200 and c.head('/robots.txt').status_code == 200

        # --- yayınlanmaması gereken dosyalar ve kopya açılış sayfaları
        for p in ('/static/exp2/AGENTS.md', '/static/exp2/README.md', '/static/exp2/CLAUDE.md', '/static/exp/README.md'):
            assert c.get(p).status_code == 404, p
        assert (STATIC / 'exp2' / 'AGENTS.md').exists()      # dosya silinmedi, yalnız sunulmuyor
        for p in ('/static/exp2/index.html', '/static/exp/index.html', '/static/landing.html'):
            r = c.get(p)
            assert r.status_code == 200 and r.headers['x-robots-tag'] == 'noindex' and 'rel="canonical"' in r.headers['link'], p
        assert 'x-robots-tag' not in c.get('/').headers and 'x-robots-tag' not in c.get('/static/exp2/seo.css').headers

    # --- demo alan adları dizine girmez
    for host in ('bakkal-demo.hepgo.com', 'berber-demo.hepgo.com', 'lokanta-demo.hepgo.com'):
        with TestClient(app, base_url=f'https://{host}') as dmo:
            r = dmo.get('/robots.txt')
            assert r.text == 'User-agent: *\nDisallow: /\n' and r.headers['x-robots-tag'] == 'noindex, nofollow', host
            assert dmo.get('/').headers['x-robots-tag'] == 'noindex, nofollow'
            assert dmo.get('/giris').headers['x-robots-tag'] == 'noindex, nofollow'
    with TestClient(app, base_url='https://ornek.hepgo.com') as firm:
        assert 'x-robots-tag' not in firm.get('/giris').headers        # firma alan adı demo sayılmaz
    print('SEO testleri geçti.')


if __name__ == '__main__':
    main()
