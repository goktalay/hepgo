"""hepgo.com tanıtım sayfası (static/exp2) için SEO: ?lang=<dil> adresinde sunucu tarafı <html lang/dir>, başlık, açıklama ve
GÖVDE çevirisi (kit.js'in birim kuralıyla, aynı sözlükten: static/exp2/i18n/hepgo.<dil>.json; sayfa <html data-ssr-lang> ile
işaretlenir, kit.js böyle sayfayı yeniden çevirmez), canonical + hreflang, Open Graph / Twitter kartı, schema.org yapılandırılmış
verisi (Organization, WebSite, SoftwareApplication, FAQPage, BreadcrumbList), yalnız Türkçe içerik sayfaları
(static/exp2/sayfa/<slug>.html → /<slug>), robots.txt ve sitemap.xml."""
import html as _h
import json
import re
import time
from html.parser import HTMLParser
from pathlib import Path

BASE = 'https://www.hepgo.com'
LANGS = ('tr', 'en', 'fr', 'de', 'es', 'ar', 'zh', 'ru')
OG_LOCALE = {'tr': 'tr_TR', 'en': 'en_US', 'fr': 'fr_FR', 'de': 'de_DE', 'es': 'es_ES', 'ar': 'ar_AR', 'zh': 'zh_CN', 'ru': 'ru_RU'}
HREFLANG = {'zh': 'zh-Hans'}
_norm = lambda s: re.sub(r'\s+', ' ', s).strip()   # noqa: E731
_cache = {}


def _dict(i18n_dir: Path, lang):
    if lang == 'tr':
        return {}
    if lang not in _cache:
        try:
            _cache[lang] = json.loads((i18n_dir / f'hepgo.{lang}.json').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            _cache[lang] = {}
    return _cache[lang]


def _url(lang):
    return f'{BASE}/' if lang == 'tr' else f'{BASE}/?lang={lang}'


GA_ID = 'G-2ERBQVXYVK'   # Google Analytics (yalnız ana sayfa; ziyaretçi izin verince kit.js yükler)
LEGAL_NAME = 'Skyrex Havacılık Teknoloji A.Ş.'
EMAIL = 'info@skyrex.com.tr'
# Yalnız Türkçe içerik sayfaları: /<slug> → static/exp2/sayfa/<slug>.html (sitemap sırası)
PAGES = ('on-muhasebe-programi', 'stok-takip-programi', 'uretim-takip-programi', 'bakkal-programi', 'berber-randevu-programi',
         'lokanta-adisyon-programi', 'kucuk-isletme-yonetim-programi', 'karsilastirma')
LEGAL = {'/gizlilik': 'privacy', '/kullanim-sartlari': 'terms', '/beta-sozlesmesi': 'beta'}
FEATURES = ['Ön muhasebe: kasa, banka, cari hesap', 'Stok ve depo yönetimi', 'Satın alma', 'Satış yönetimi', 'Satış ekranı (POS)',
            'Üretim ve iş emri yönetimi', 'MRP', 'İnsan kaynakları', 'Saha yönetimi', 'Raporlar', 'Randevu ve rezervasyon',
            'Garson ve adisyon', 'Rol bazlı yetki kontrolü']
ORG = {'@type': 'Organization', '@id': f'{BASE}/#org', 'name': 'Hepgo', 'legalName': LEGAL_NAME, 'email': EMAIL, 'url': f'{BASE}/',
       'logo': f'{BASE}/static/img/hepgo-mark.png'}


# ---------- gövde çevirisi (kit.js walk/translate kuralının sunucu karşılığı) ----------
_INLINE = {'a', 'b', 'strong', 'em', 'i', 'kbd', 'code', 'span', 'br', 'small', 'sup', 'sub', 'u', 'mark', 'abbr', 'time', 's', 'q'}
_SKIP = {'script', 'style', 'svg', 'canvas', 'textarea', 'input', 'select', 'option', 'noscript', 'template', 'pre', 'iframe'}
_VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}
_ATTRS = ('title', 'alt', 'placeholder', 'aria-label')


class _El:
    __slots__ = ('tag', 'attrs', 'start', 'open_end', 'close_start', 'kids', 'parent')

    def __init__(self, tag, attrs, start, open_end, parent):
        self.tag, self.attrs, self.start, self.open_end, self.close_start, self.kids, self.parent = tag, attrs, start, open_end, None, [], parent


class _Tx:
    __slots__ = ('start', 'end', 'value')

    def __init__(self, start, value):
        self.start, self.end, self.value = start, None, value


class _Tree(HTMLParser):
    """Kaynak konumlarını saklayan sade DOM (yalnız iyi biçimli sayfa için; tarayıcının hata onarımı taklit edilmez)."""

    def __init__(self, src):
        super().__init__(convert_charrefs=True)
        self.src = src
        self._lines = [0]
        for m in re.finditer('\n', src):
            self._lines.append(m.end())
        self.root = _El('#root', [], 0, 0, None)
        self.cur = self.root
        self._open_text = None
        self.feed(src)
        self.close()
        self._mark(len(src))

    def _off(self):
        line, col = self.getpos()
        return self._lines[line - 1] + col

    def _mark(self, off):   # açık metin düğümünü bu konumda bitir
        if self._open_text is not None:
            self._open_text.end = off
            self._open_text = None

    def handle_starttag(self, tag, attrs, leaf=False):
        off = self._off()
        self._mark(off)
        el = _El(tag, attrs, off, off + len(self.get_starttag_text()), self.cur)
        self.cur.kids.append(el)
        if leaf or tag in _VOID:
            el.close_start = el.open_end
        else:
            self.cur = el

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs, leaf=True)

    def handle_endtag(self, tag):
        off = self._off()
        self._mark(off)
        e = self.cur
        while e is not self.root and e.tag != tag:
            e = e.parent
        if e is self.root:
            return
        while self.cur is not e:        # kapatılmamış iç öğeler burada biter
            self.cur.close_start = off
            self.cur = self.cur.parent
        e.close_start = off
        self.cur = e.parent

    def handle_data(self, data):
        off = self._off()
        if self._open_text is not None and self.cur.kids and self.cur.kids[-1] is self._open_text:
            self._open_text.value += data
            return
        self._mark(off)
        t = _Tx(off, data)
        self.cur.kids.append(t)
        self._open_text = t

    def handle_comment(self, data):
        self._mark(self._off())

    def handle_decl(self, decl):
        self._mark(self._off())


def _esc_text(s):
    return s.replace('&', '&amp;').replace('\xa0', '&nbsp;').replace('<', '&lt;').replace('>', '&gt;')


def _esc_attr(s):
    return s.replace('&', '&amp;').replace('\xa0', '&nbsp;').replace('"', '&quot;')


def _inner(el):   # tarayıcının innerHTML dizgileştirmesi (sözlük anahtarları bu biçimdedir)
    out = []
    for k in el.kids:
        if isinstance(k, _Tx):
            out.append(_esc_text(k.value))
        else:
            out.append('<' + k.tag + ''.join(f' {n}="{_esc_attr(v or "")}"' for n, v in k.attrs) + '>')
            if k.tag not in _VOID:
                out.append(_inner(k) + f'</{k.tag}>')
    return ''.join(out)


def _attr(el, name):
    for n, v in el.attrs:
        if n == name:
            return v or ''
    return None


def _descendants(el):
    for k in el.kids:
        if isinstance(k, _El):
            yield k
            yield from _descendants(k)


def _noi18n(el):
    return _attr(el, 'data-noi18n') is not None or _attr(el, 'translate') == 'no'


def _walk(el, units, texts):
    if el.tag in _SKIP or _noi18n(el):
        return
    has_text = any(isinstance(k, _Tx) and k.value.strip() for k in el.kids)
    if has_text and all(d.tag in _INLINE for d in _descendants(el)):
        units.append(el)
        return
    for k in el.kids:
        if isinstance(k, _El):
            _walk(k, units, texts)
        elif k.value.strip():
            texts.append(k)


def translate_body(page, d):
    """<body> içindeki metin birimlerini ve title/alt/placeholder/aria-label özniteliklerini d sözlüğüyle çevirir.
    Dönen: (sayfa, çevrilen birim sayısı, toplam birim sayısı, karşılığı olmayan anahtarlar)."""
    tree = _Tree(page)
    body = next((e for e in _descendants(tree.root) if e.tag == 'body'), None)
    if body is None:
        return page, 0, 0, []
    units, texts, edits, missing = [], [], [], []
    _walk(body, units, texts)
    done = total = 0
    unit_ranges = []
    for e in units:
        total += 1
        v = d.get(_norm(_inner(e)))
        if v is None:
            missing.append(_norm(_inner(e)))
            continue
        done += 1
        edits.append((e.open_end, e.close_start, v))
        unit_ranges.append((e.open_end, e.close_start))
    for n in texts:
        total += 1
        k = _norm(n.value)
        if k not in d or k not in n.value:
            missing.append(k)
            continue
        done += 1
        edits.append((n.start, n.end, _esc_text(n.value.replace(k, d[k]))))
    for e in _descendants(body):
        if any(a <= e.start < b for a, b in unit_ranges):
            continue
        p, blocked = e, False
        while p is not None and not blocked:
            blocked = _noi18n(p)
            p = p.parent
        if blocked:
            continue
        tag = page[e.start:e.open_end]
        new = tag
        for a in _ATTRS:
            val = _attr(e, a)
            if val is None or not val.strip():
                continue
            total += 1
            k = _norm(val)
            if k not in d:
                missing.append(k)
                continue
            done += 1
            new = re.sub(r'(\s' + re.escape(a) + r'\s*=\s*)("[^"]*"|\'[^\']*\')', lambda m, v=d[k]: m.group(1) + '"' + _esc_attr(v) + '"',
                         new, count=1, flags=re.I)
        if new != tag:
            edits.append((e.start, e.open_end, new))
    for a, b, v in sorted(edits, reverse=True):
        page = page[:a] + v + page[b:]
    return page, done, total, missing


# ---------- yapılandırılmış veri ----------
def _plain(s):
    return _norm(_h.unescape(re.sub(r'<[^>]+>', ' ', s)))


def faq(page):
    """Sayfadaki görünür SSS (ana sayfa: .acc akordeonu; içerik sayfaları: <details>) → [(soru, yanıt)] — metinle birebir."""
    out = [(_plain(q), _plain(a)) for q, a in re.findall(
        r'<button class="acc-head"[^>]*>(.*?)<svg.*?<div class="acc-body">(.*?)</div>', page, re.S)]
    out += [(_plain(q), _plain(a)) for q, a in re.findall(r'<details[^>]*>\s*<summary>(.*?)</summary>(.*?)</details>', page, re.S)]
    return [(q, a) for q, a in out if q and a]


def _faq_ld(page):
    qa = faq(page)
    return [{'@context': 'https://schema.org', '@type': 'FAQPage', 'mainEntity': [
        {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in qa]}] if qa else []


def _ld(items):
    return '\n<script type="application/ld+json">' + json.dumps(items, ensure_ascii=False).replace('</', '<\\/') + '</script>\n'


def _social(url, title, desc, locale, og_type='website'):
    esc = _h.escape
    return (f'\n<meta property="og:type" content="{og_type}"><meta property="og:site_name" content="Hepgo">'
            f'<meta property="og:url" content="{esc(url)}"><meta property="og:title" content="{esc(title)}">'
            f'<meta property="og:description" content="{esc(desc)}"><meta property="og:locale" content="{locale}">'
            f'\n<meta property="og:image" content="{BASE}/static/exp2/og.png"><meta property="og:image:width" content="1200">'
            f'<meta property="og:image:height" content="630"><meta property="og:image:type" content="image/png">'
            f'<meta property="og:image:alt" content="{esc(title)}">'
            '\n<meta name="application-name" content="Hepgo"><meta name="apple-mobile-web-app-title" content="Hepgo">'
            f'\n<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{esc(title)}">'
            f'<meta name="twitter:description" content="{esc(desc)}"><meta name="twitter:image" content="{BASE}/static/exp2/og.png">')


_HEAD_COMMON = ('\n<meta name="robots" content="index, follow, max-image-preview:large"><meta name="theme-color" content="#ffffff">'
                '\n<link rel="apple-touch-icon" href="/static/img/hepgo-mark.png">')
_body_cache = {}


def render(page, lang, i18n_dir: Path):
    lang = lang if lang in LANGS else 'tr'
    d = _dict(i18n_dir, lang)
    t = lambda s: d.get(_norm(_h.unescape(s)), _h.unescape(s))   # noqa: E731
    m = re.search(r'<title>(.*?)</title>', page, re.S)
    title = t(m.group(1)) if m else 'Hepgo'
    m = re.search(r'<meta name="description" content="([^"]*)">', page)
    desc = t(m.group(1)) if m else ''
    esc = _h.escape
    if lang != 'tr':   # gövde de sunucuda çevrilir; kit.js <html data-ssr-lang> görünce yeniden çevirmez
        key = (lang, hash(page))
        if key not in _body_cache:
            _body_cache.clear() if len(_body_cache) > 32 else None
            _body_cache[key] = translate_body(page, d)[0]
        page = _body_cache[key]
    ssr = f' data-ssr-lang="{lang}"' if lang != 'tr' else ''
    page = re.sub(r'<html lang="[^"]*"', f'<html lang="{lang}" dir="{"rtl" if lang == "ar" else "ltr"}"{ssr}', page, count=1)
    page = re.sub(r'<title>.*?</title>', lambda _: f'<title>{esc(title, False)}</title>', page, count=1, flags=re.S)
    page = re.sub(r'<meta name="description" content="[^"]*">', lambda _: f'<meta name="description" content="{esc(desc)}">', page, count=1)
    ld = [{'@context': 'https://schema.org', **ORG},
          {'@context': 'https://schema.org', '@type': 'WebSite', 'name': 'Hepgo', 'url': f'{BASE}/', 'inLanguage': list(LANGS),
           'publisher': {'@id': ORG['@id']}},
          {'@context': 'https://schema.org', '@type': 'SoftwareApplication', 'name': 'Hepgo', 'description': desc, 'url': _url(lang),
           'image': f'{BASE}/static/exp2/og.png', 'applicationCategory': 'BusinessApplication', 'operatingSystem': 'Web',
           'inLanguage': list(LANGS), 'featureList': FEATURES, 'publisher': {'@id': ORG['@id']},
           'offers': {'@type': 'Offer', 'price': '0', 'priceCurrency': 'TRY', 'description': 'Beta döneminde ücretsiz'}}] + _faq_ld(page)
    extra = (f'\n<link rel="canonical" href="{esc(_url(lang))}">'
             + ''.join(f'<link rel="alternate" hreflang="{HREFLANG.get(l, l)}" href="{esc(_url(l))}">' for l in LANGS)
             + f'<link rel="alternate" hreflang="x-default" href="{esc(_url("tr"))}">'
             + _HEAD_COMMON + _social(_url(lang), title, desc, OG_LOCALE[lang])
             + ''.join(f'<meta property="og:locale:alternate" content="{OG_LOCALE[l]}">' for l in LANGS if l != lang)
             + f'\n<meta name="mt-ga" content="{GA_ID}"><meta name="mt-privacy" content="/gizlilik">' + _ld(ld))
    return page.replace('</head>', extra + '</head>', 1)


def render_page(page, slug):
    """Yalnız Türkçe içerik sayfası: canonical, Open Graph / Twitter, BreadcrumbList ve (görünür SSS varsa) FAQPage. hreflang yok."""
    url = f'{BASE}/{slug}'
    m = re.search(r'<title>(.*?)</title>', page, re.S)
    title = _h.unescape(m.group(1)).strip() if m else 'Hepgo'
    m = re.search(r'<meta name="description" content="([^"]*)">', page)
    desc = _h.unescape(m.group(1)) if m else ''
    m = re.search(r'<h1[^>]*>(.*?)</h1>', page, re.S)
    h1 = _plain(m.group(1)) if m else title
    ld = [{'@context': 'https://schema.org', '@type': 'BreadcrumbList', 'itemListElement': [
              {'@type': 'ListItem', 'position': 1, 'name': 'Hepgo', 'item': f'{BASE}/'},
              {'@type': 'ListItem', 'position': 2, 'name': h1, 'item': url}]},
          {'@context': 'https://schema.org', '@type': 'WebPage', 'name': title, 'description': desc, 'url': url, 'inLanguage': 'tr',
           'isPartOf': {'@type': 'WebSite', 'name': 'Hepgo', 'url': f'{BASE}/'}, 'publisher': {**ORG}}] + _faq_ld(page)
    extra = (f'\n<link rel="canonical" href="{_h.escape(url)}">' + _HEAD_COMMON + _social(url, title, desc, 'tr_TR', 'article') + _ld(ld))
    return page.replace('</head>', extra + '</head>', 1)


def robots(demo=False):
    if demo:   # demo alt alan adları (bakkal-demo.hepgo.com …) dizine girmez
        return 'User-agent: *\nDisallow: /\n'
    return ('User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /panel\nDisallow: /giris\n\n'
            f'Sitemap: {BASE}/sitemap.xml\n')


def _lastmod(path: Path):
    try:
        return time.strftime('%Y-%m-%d', time.gmtime(path.stat().st_mtime))
    except OSError:
        return ''


def sitemap(static_dir: Path = None):
    """static_dir verilirse her adrese kaynak dosyasının değişme tarihi <lastmod> olarak yazılır."""
    lm = lambda rel: (f'<lastmod>{_lastmod(static_dir / rel)}</lastmod>' if static_dir and _lastmod(static_dir / rel) else '')   # noqa: E731
    alts = ''.join(f'<xhtml:link rel="alternate" hreflang="{HREFLANG.get(l, l)}" href="{_h.escape(_url(l))}"/>' for l in LANGS)
    alts += f'<xhtml:link rel="alternate" hreflang="x-default" href="{_h.escape(_url("tr"))}"/>'
    urls = ''.join(f'<url><loc>{_h.escape(_url(l))}</loc>{alts}{lm("exp2/index.html")}<changefreq>weekly</changefreq>'
                   f'<priority>{"1.0" if l == "tr" else "0.8"}</priority></url>' for l in LANGS)
    pages = ''.join(f'<url><loc>{BASE}/{s}</loc>{lm(f"exp2/sayfa/{s}.html")}<changefreq>monthly</changefreq><priority>0.7</priority></url>'
                    for s in PAGES if not static_dir or (static_dir / 'exp2' / 'sayfa' / f'{s}.html').exists())
    legal = ''.join(f'<url><loc>{BASE}{p}</loc>{lm(f"legal/{n}.html")}<changefreq>monthly</changefreq><priority>0.3</priority></url>'
                    for p, n in LEGAL.items())
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            f'xmlns:xhtml="http://www.w3.org/1999/xhtml">{urls}{pages}{legal}</urlset>\n')
