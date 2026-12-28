"""Ürün siteleri için SEO: dile göre sunucu tarafı başlık/açıklama ve gövde çevirisi, canonical + hreflang (8 dil), Open Graph /
Twitter kartı, schema.org yapılandırılmış verisi (SoftwareApplication, BreadcrumbList, FAQPage …), robots.txt ve sitemap.xml.

Türkçe kaynak dildir (parametresiz adres); o sayfada metinler tarayıcıda kit.js ile çevrilir. ?lang=<dil> adresinde <html lang/dir>,
<title>, açıklama, sosyal etiketler VE gövde metni sunucuda aynı sözlükten (static/i18n/<site>.<dil>.json) çevrilir; arama motorları
betik çalıştırmadan çevrilmiş sayfayı görür. Bu sayfalar <html data-ssr-lang="<dil>"> taşır: kit.js gövdeyi yeniden çevirmez, dil
değişince ?lang=<dil> adresine gider."""
import html as _h
import json
import re
import time
from html.parser import HTMLParser

from . import settings

LANGS = ('tr', 'en', 'fr', 'de', 'es', 'ar', 'zh', 'ru')
OG_LOCALE = {'tr': 'tr_TR', 'en': 'en_US', 'fr': 'fr_FR', 'de': 'de_DE', 'es': 'es_ES', 'ar': 'ar_AR', 'zh': 'zh_CN', 'ru': 'ru_RU'}
HREFLANG = {'zh': 'zh-Hans'}
PRODUCTS = {   # site → (ad, schema.org applicationCategory)
    'sm': ('SSH Master', 'DeveloperApplication'),
    'fm': ('FTP Masters', 'UtilitiesApplication'),
    'sq': ('SQL Master', 'DeveloperApplication'),
    'np': ('Notepad Master', 'DeveloperApplication'),
    'cv': ('Convert Master', 'MultimediaApplication'),
}
LEGAL_NAME = 'Skyrex Havacılık Teknoloji Anonim Şirketi'
# Araç tanıtım sayfaları (mastertool.download): slug → (kod, ad, schema.org applicationCategory); main.TOOLS ile aynı küme
TOOL_PAGES = {
    'ip-tools': ('ip', 'IP Tools', 'DeveloperApplication'),
    'file-search': ('fs', 'File Search', 'UtilitiesApplication'),
    'quick-preview': ('qp', 'Quick Preview', 'UtilitiesApplication'),
    'master-3d': ('m3', 'Master 3D', 'DesignApplication'),
    'social-download': ('sd', 'Social Download', 'MultimediaApplication'),
    'master-process': ('mp', 'Master Process', 'DeveloperApplication'),
    'master-download': ('md', 'Master Download', 'UtilitiesApplication'),
    'video-master': ('vm', 'Video Master', 'DeveloperApplication'),
    'master-planner': ('mpl', 'Master Planner', 'UtilitiesApplication'),
}
TOOL_CATS = {k: c for k, _, c in TOOL_PAGES.values()}
TOOL_PATHS = {'master-download': '/master-download', 'video-master': '/video-master', 'master-ui': '/master-ui', 'master-planner': '/master-planner'}   # kökte yayımlanan araç sayfaları (main.TOOLS[..]['path'])
# Karşılaştırma sayfaları (mastertool.download/alternatif/<slug>): slug → (adı geçen ürün, bizim ürün: site kodu ya da araç slug'ı)
ALT_PAGES = {
    'process-explorer': ('Process Explorer', 'master-process'),
    'putty': ('PuTTY', 'sm'),
    'filezilla': ('FileZilla', 'fm'),
    'dbeaver': ('DBeaver', 'sq'),
    'everything': ('Everything', 'file-search'),
    'quicklook': ('QuickLook', 'quick-preview'),
    'idm': ('IDM', 'master-download'),
    'advanced-ip-scanner': ('Advanced IP Scanner', 'ip-tools'),
    'handbrake': ('HandBrake', 'cv'),
    'notepad-plus-plus': ('Notepad++', 'np'),
}
_norm = lambda s: re.sub(r'\s+', ' ', s).strip()   # noqa: E731
_cache = {}


_YIL_RE = re.compile(r'(<span id="yil">)\d+(</span>)')


def _dict(site, lang):
    if lang == 'tr':
        return {}
    key = (site, lang)
    if key not in _cache:
        try:
            d = json.loads((settings.STATIC_DIR / 'i18n' / f'{site}.{lang}.json').read_text(encoding='utf-8'))
            # alt bilgideki yıl tarayıcıda betikle dolar (sözlük anahtarı yıllı); sunucudaki kaynakta boş → yılsız eş anahtar
            for k in [k for k in d if _YIL_RE.search(k)]:
                d.setdefault(_YIL_RE.sub(r'\1\2', k), _YIL_RE.sub(r'\1\2', d[k]))
            _cache[key] = d
        except (OSError, ValueError):
            _cache[key] = {}
    return _cache[key]


def _shots(site, tool=None):
    """static/<site>/shots/shots.json (tools/shots.py üretir; araçta <kod>.shots.json) — yapılandırılmış veride ekran görüntüleri."""
    key = ('shots', site, tool)
    if key not in _cache:
        try:
            _cache[key] = json.loads((settings.STATIC_DIR / site / 'shots' / (f'{tool}.shots.json' if tool else 'shots.json')).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            _cache[key] = []
    return _cache[key]


def _t(d, s):
    return d.get(_norm(_h.unescape(s)), _h.unescape(s))


def base(site):
    return settings.SITE_URLS[site].rstrip('/')

# ---------------- gövde çevirisi (sunucuda; kit.js'in walk / unitKey / translate kuralının birebir karşılığı) ----------------
# Metin birimi: doğrudan metin taşıyan ve yalnız satır içi öğeler içeren en dış öğe — anahtar, tarayıcının innerHTML'i gibi
# serileştirilip boşlukları sadeleştirilmiş içeriktir; diğer öğelerde tek tek metin düğümleri. SKIP etiketleri, data-noi18n ve
# translate="no" atlanır. title / alt / placeholder / aria-label öznitelikleri de aynı sözlükten çevrilir.
_INLINE = {'a', 'b', 'strong', 'em', 'i', 'kbd', 'code', 'span', 'br', 'small', 'sup', 'sub', 'u', 'mark', 'abbr', 'time', 's', 'q'}
_SKIP = {'script', 'style', 'svg', 'canvas', 'textarea', 'input', 'select', 'option', 'noscript', 'template', 'pre', 'iframe'}
_ATTRS = ('title', 'alt', 'placeholder', 'aria-label')
_VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'track', 'wbr'}
_PCLOSE = {'address', 'article', 'aside', 'blockquote', 'details', 'div', 'dl', 'fieldset', 'figcaption', 'figure', 'footer', 'form', 'h1', 'h2',
           'h3', 'h4', 'h5', 'h6', 'header', 'hr', 'main', 'nav', 'ol', 'p', 'pre', 'section', 'table', 'ul'}
_IMPLIED = {'li': ('li',), 'dt': ('dt', 'dd'), 'dd': ('dt', 'dd'), 'tr': ('tr', 'td', 'th'), 'td': ('td', 'th'), 'th': ('td', 'th'),
            'option': ('option',), 'tbody': ('tr', 'td', 'th', 'thead', 'tbody'), 'thead': ('tr', 'td', 'th', 'tbody')}
_IMPLIED_STOP = {'li': ('ul', 'ol'), 'dt': ('dl',), 'dd': ('dl',), 'tr': ('table', 'thead', 'tbody', 'tfoot'), 'td': ('tr', 'table'),
                 'th': ('tr', 'table'), 'option': ('select',), 'tbody': ('table',), 'thead': ('table',)}
_ATTR_RE = re.compile(r"""([^\s"'<>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?""")
_esc_text = lambda s: s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;').replace('\xa0', '&nbsp;')   # noqa: E731
_esc_attr = lambda s: s.replace('&', '&amp;').replace('"', '&quot;').replace('\xa0', '&nbsp;')   # noqa: E731


class _El:
    __slots__ = ('tag', 'attrs', 'kids', 'tag_at', 'tag_text', 'in_at', 'in_end', 'parent')

    def __init__(self, tag, attrs, tag_at, tag_text, parent):
        self.tag, self.attrs, self.kids, self.tag_at, self.tag_text, self.parent = tag, attrs, [], tag_at, tag_text, parent
        self.in_at = tag_at + len(tag_text)
        self.in_end = None


class _Tree(HTMLParser):
    """Kaynak konumlarını saklayan küçük ağaç kurucu (standart kütüphane; yalnız çeviri birimlerini bulmak için).
    Metin düğümü: [başlangıç, bitiş, çözülmüş metin]."""

    def __init__(self, src):
        super().__init__(convert_charrefs=False)
        self.ls = [0] + [m.end() for m in re.finditer('\n', src)]
        self.root = _El('#root', {}, 0, '', None)
        self.cur = self.root
        self.feed(src)
        self.close()
        e = self.cur
        while e:
            if e.in_end is None:
                e.in_end = len(src)
            e = e.parent

    def _at(self):
        ln, col = self.getpos()
        return self.ls[ln - 1] + col

    def _close(self, at):
        self.cur.in_end = at
        self.cur = self.cur.parent or self.root

    def _close_to(self, e, at):
        while self.cur is not e:
            self._close(at)
        self._close(at)

    def _open(self, tag, attrs, leaf):
        at = self._at()
        if tag in _PCLOSE:   # açık <p>, blok başlayınca kapanır
            e = self.cur
            while e is not self.root and e.tag in _INLINE:
                e = e.parent
            if e.tag == 'p':
                self._close_to(e, at)
        if tag in _IMPLIED:   # <li>, <td> … kapanış etiketi yazılmamışsa
            e, hit = self.cur, None
            while e is not self.root and e.tag not in _IMPLIED_STOP[tag]:
                if e.tag in _IMPLIED[tag]:
                    hit = e
                e = e.parent
            if hit:
                self._close_to(hit, at)
        el = _El(tag, dict(attrs), at, self.get_starttag_text() or '', self.cur)
        self.cur.kids.append(el)
        if leaf or tag in _VOID:
            el.in_end = el.in_at
        else:
            self.cur = el

    def handle_starttag(self, tag, attrs):
        self._open(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._open(tag, attrs, True)

    def handle_endtag(self, tag):
        e = self.cur
        while e is not self.root and e.tag != tag:
            e = e.parent
        if e is not self.root:   # eşi olmayan kapanış yok sayılır
            self._close_to(e, self._at())

    def _text(self, raw, value):
        at = self._at()
        k = self.cur.kids
        if k and isinstance(k[-1], list) and k[-1][1] == at:   # bitişik parçalar (metin + karakter başvurusu) tek düğüm
            k[-1][1] = at + len(raw)
            k[-1][2] += value
        else:
            k.append([at, at + len(raw), value])

    def handle_data(self, data):
        self._text(data, data)

    def handle_entityref(self, name):
        raw = f'&{name};' if self.rawdata[self._at() + len(name) + 1:self._at() + len(name) + 2] == ';' else f'&{name}'
        self._text(raw, _h.unescape(raw))

    def handle_charref(self, name):
        raw = f'&#{name};' if self.rawdata[self._at() + len(name) + 2:self._at() + len(name) + 3] == ';' else f'&#{name}'
        self._text(raw, _h.unescape(raw))


def _inner(el):
    """Tarayıcının innerHTML serileştirmesi (anahtarlar sözlüğe tarayıcıdan çıkarıldığı için aynı biçim)."""
    out = []
    for k in el.kids:
        if isinstance(k, list):
            out.append(_esc_text(k[2]))
        else:
            out.append('<' + k.tag + ''.join(f' {a}="{_esc_attr(v or "")}"' for a, v in k.attrs.items()) + '>')
            if k.tag not in _VOID:
                out.append(_inner(k) + f'</{k.tag}>')
    return ''.join(out)


def _all_inline(el):
    return all(not isinstance(k, _El) or (k.tag in _INLINE and _all_inline(k)) for k in el.kids)


def _off(el):
    return 'data-noi18n' in el.attrs or el.attrs.get('translate') == 'no'


def _walk(el, units, texts):
    if el.tag in _SKIP or _off(el):
        return
    if any(isinstance(k, list) and k[2].strip() for k in el.kids) and _all_inline(el):
        units.append(el)
        return
    for k in el.kids:
        if isinstance(k, list):
            if k[2].strip():
                texts.append(k)
        else:
            _walk(k, units, texts)


def _attr_els(el, out, off=False):
    off = off or _off(el)
    if not off:
        out.extend((el, a) for a in _ATTRS if (el.attrs.get(a) or '').strip())
    for k in el.kids:
        if isinstance(k, _El):
            _attr_els(k, out, off)


def _find(el, tag):
    for k in el.kids:
        if isinstance(k, _El):
            if k.tag == tag:
                return k
            r = _find(k, tag)
            if r is not None:
                return r
    return None


def _collect(page):
    """Sayfanın <body> ağacı → (birim öğeleri, metin düğümleri, (öğe, öznitelik) çiftleri)."""
    body = _find(_Tree(page).root, 'body')
    units, texts, attrs = [], [], []
    if body is not None:
        _walk(body, units, texts)
        _attr_els(body, attrs)
    return units, texts, attrs


def page_keys(page):
    """Sayfa gövdesindeki çeviri anahtarları (kit.js collect ile aynı küme; başlık / açıklama hariç)."""
    units, texts, attrs = _collect(page)
    keys = [_norm(_inner(e)) for e in units] + [_norm(t[2]) for t in texts] + [_norm(e.attrs[a]) for e, a in attrs]
    return [k for k in dict.fromkeys(keys) if k]


def translate_body(page, d):
    """Gövde metnini ve title / alt / placeholder / aria-label özniteliklerini sözlükle çevirir; sözlükte olmayan birim Türkçe kalır.
    Dönüş (html, çevrilen birim sayısı, toplam birim sayısı)."""
    if not d:
        return page, 0, 0
    units, texts, attrs = _collect(page)
    edits, hit = [], 0
    for e in units:
        v = d.get(_norm(_inner(e)))
        if v is not None:
            hit += 1
            edits.append((e.in_at, e.in_end, v))
    for t in texts:
        k = _norm(t[2])
        v = d.get(k)
        if v is not None:
            hit += 1
            edits.append((t[0], t[1], _esc_text(t[2].replace(k, v) if k in t[2] else t[2].replace(t[2].strip(), v))))
    by_el = {}
    for e, a in attrs:
        v = d.get(_norm(e.attrs[a]))
        if v is not None:
            hit += 1
            by_el.setdefault(id(e), (e, {}))[1][a] = v
    for e, repl in by_el.values():
        m0 = re.match(r'<[^\s/>]+', e.tag_text)
        rest, out, pos = e.tag_text[m0.end():], [], 0
        for m in _ATTR_RE.finditer(rest):
            if m.group(1).lower() in repl:
                out.append(rest[pos:m.start()] + f'{m.group(1)}="{_esc_attr(repl.pop(m.group(1).lower()))}"')
                pos = m.end()
        edits.append((e.tag_at, e.in_at, m0.group(0) + ''.join(out) + rest[pos:]))
    edits.sort(key=lambda x: x[0])
    out, pos = [], 0
    for a, b, v in edits:
        if a >= pos:   # çevrilmiş bir birimin içindeki öznitelik düzenlemesi atlanır (birim bütün olarak değişti)
            out += [page[pos:a], v]
            pos = b
    out.append(page[pos:])
    return ''.join(out), hit, len(units) + len(texts) + len(attrs)


def coverage(site, page, lang):
    """(çevrilen birim, toplam birim) — rapor ve testler için."""
    _, hit, total = translate_body(page, _dict(site, lang))
    return hit, total



def _url(site, lang):
    return f'{base(site)}/' if lang == 'tr' else f'{base(site)}/?lang={lang}'


def tool_url(slug):
    return base('mt') + TOOL_PATHS.get(slug, f'/araclar/{slug}')


def product_url(key):
    """Ürün adresi: site kodu (sm, fm …) kendi alan adı, araç slug'ı portal yolu."""
    return tool_url(key) if key in TOOL_PAGES else f'{base(key)}/'


def product_name(key):
    return TOOL_PAGES[key][1] if key in TOOL_PAGES else PRODUCTS[key][0]


def _org():
    return {'@type': 'Organization', 'name': 'Mastertool', 'legalName': LEGAL_NAME, 'url': f'{base("mt")}/'}


def _more_os(rel):
    """Windows dışında indirilebilir dosyası olan sistemler (main.EXTRA_FILES türleri)."""
    kinds = {f['kind'] for f in (rel or {}).get('files') or []}
    return [n for n, ks in (('macOS', {'mac-arm64', 'mac-x64'}), ('Ubuntu 22.04', {'ubuntu'}), ('Android 8', {'android'})) if kinds & ks]


def _app_ld(name, cat, url, desc, image, rel, lang):
    d = {'@context': 'https://schema.org', '@type': 'SoftwareApplication', 'name': name, 'description': desc, 'url': url, 'image': image,
         'operatingSystem': ', '.join(['Windows 10, Windows 11'] + _more_os(rel)), 'applicationCategory': cat, 'inLanguage': list(LANGS),
         'softwareRequirements': ' · '.join(['Windows 10 / 11 (x64)'] + _more_os(rel)), 'isAccessibleForFree': True,
         'offers': {'@type': 'Offer', 'price': '0', 'priceCurrency': 'TRY', 'availability': 'https://schema.org/InStock', 'url': url},
         'publisher': _org()}
    if rel and rel.get('version'):
        d['softwareVersion'] = rel['version']
        if rel.get('size'):
            d['fileSize'] = f"{round(rel['size'] / 1e6)} MB"
        if rel.get('date'):
            d['dateModified'] = str(rel['date'])[:10]
    return d


def _crumbs(items):
    """BreadcrumbList: [(ad, adres), …]."""
    return {'@context': 'https://schema.org', '@type': 'BreadcrumbList',
            'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': n, 'item': u} for i, (n, u) in enumerate(items)]}


_QA_RE = re.compile(r'<div class="qa">\s*<h3>(.*?)</h3>\s*<p>(.*?)</p>\s*</div>', re.S)
_plain = lambda s: _norm(_h.unescape(re.sub(r'<[^>]+>', '', s)))   # noqa: E731


def _faq_ld(page):
    """Sayfadaki SSS bölümü (<div class="qa"><h3>soru</h3><p>yanıt</p></div>) → FAQPage; metin görünür metnin aynısıdır
    (çevrilmiş sayfada çevrilmiş hâli). Soru yoksa None."""
    qa = [(_plain(q), _plain(a)) for q, a in _QA_RE.findall(page)]
    if not qa:
        return None
    return {'@context': 'https://schema.org', '@type': 'FAQPage',
            'mainEntity': [{'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}} for q, a in qa]}


def _ld_tag(data):
    return '<script type="application/ld+json">' + json.dumps(data, ensure_ascii=False).replace('</', '<\\/') + '</script>'


def _jsonld(site, title, desc, lang, rel=None, page=''):
    faq = _faq_ld(page)
    if site == 'mt':
        items = [(n, f'{base(k)}/') for k, (n, _) in PRODUCTS.items()] + [(n, tool_url(s)) for s, (_, n, _) in TOOL_PAGES.items()] \
            + [('Master Tool', f'{base("mt")}/#master-tool')]
        data = [{'@context': 'https://schema.org', '@type': 'Organization', 'name': 'Mastertool', 'legalName': LEGAL_NAME, 'url': f'{base("mt")}/',
                 'logo': f'{base("mt")}/brand/mt.png'},
                {'@context': 'https://schema.org', '@type': 'WebSite', 'name': 'Mastertool', 'url': f'{base("mt")}/', 'inLanguage': list(LANGS)},
                {'@context': 'https://schema.org', '@type': 'ItemList', 'name': title,
                 'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': n, 'url': u} for i, (n, u) in enumerate(items)]},
                _app_ld('Master Tool', 'UtilitiesApplication', f'{base("mt")}/#master-tool', desc, f'{base("mt")}/og.png', rel, lang)]
        if faq:
            data.append(faq)
    else:
        name, cat = PRODUCTS[site]
        data = _app_ld(name, cat, _url(site, lang), desc, f'{base(site)}/og.png', rel, lang)
        shots = _shots(site)
        if shots:
            d = _dict(site, lang)
            data['screenshot'] = [{'@type': 'ImageObject', 'url': f'{base(site)}/shots/{x["stem"]}{"-en" if lang != "tr" and x.get("en") else ""}.webp', 'width': x['w'], 'height': x['h'],
                                   'caption': _t(d, x['title'])} for x in shots]
        if faq:
            data = [data, faq]
    return _ld_tag(data)


_body_cache = {}


def _body(site, page, lang):
    """Gövdesi çevrilmiş sayfa (içerik değişmedikçe önbellekten)."""
    key = (site, lang, hash(page))
    if key not in _body_cache:
        if len(_body_cache) > 400:
            _body_cache.clear()
        _body_cache[key] = translate_body(page, _dict(site, lang))[0]
    return _body_cache[key]


def _lang_links(page, lang):
    """Çevrilmiş sayfada site içi tanıtım bağlantıları aynı dilde kalır (?lang=<dil>): ana sayfa, araç / karşılaştırma sayfaları ve
    diğer ürün sitelerinin kökleri. Hesap sayfaları (giriş, Hesabım …) dokunulmaz."""
    if lang == 'tr':
        return page
    hosts = '|'.join(re.escape(base(k)) for k in ('mt', *PRODUCTS))
    rx = re.compile(r'(<a\b[^>]*?\shref=")((?:(?:' + hosts + r')/?|/)(?:araclar(?:/[a-z0-9-]+)?|alternatif/[a-z0-9-]+|master-download|video-master|master-planner'
                    r'|oyunlar/[a-z0-9-]+/tanitim/)?)(#[^"]*)?"')

    def sub(m):
        u = m[2]
        if u.startswith('http') and u.count('/') == 2:
            u += '/'
        return f'{m[1]}{u}?lang={lang}{m[3] or ""}"'
    i = page.find('<body')
    return page if i < 0 else page[:i] + rx.sub(sub, page[i:])


def render_index(site, page, lang, rel=None, links=True):
    """index.html → dile göre SEO etiketleriyle; Türkçe dışı dillerde gövde de sunucuda çevrilir (kit.js yeniden çevirmez:
    <html data-ssr-lang>). lang geçersizse Türkçe."""
    lang = lang if lang in LANGS else 'tr'
    d = _dict(site, lang)
    if lang != 'tr':
        page = _body(site, page, lang)
    m = re.search(r'<title>(.*?)</title>', page, re.S)
    title = _t(d, m.group(1)) if m else PRODUCTS.get(site, ('Mastertool',))[0]
    m = re.search(r'<meta name="description" content="([^"]*)">', page)
    desc = _t(d, m.group(1)) if m else ''
    m = re.search(r'<meta property="og:title" content="([^"]*)">', page)
    og_title = _t(d, m.group(1)) if m else title
    m = re.search(r'<meta property="og:description" content="([^"]*)">', page)
    og_desc = _t(d, m.group(1)) if m else desc
    esc = _h.escape
    ssr = f' data-ssr-lang="{lang}"' if lang != 'tr' else ''
    page = re.sub(r'<html lang="[^"]*"', f'<html lang="{lang}" dir="{"rtl" if lang == "ar" else "ltr"}"{ssr}', page, count=1)
    page = re.sub(r'<title>.*?</title>', lambda _: f'<title>{esc(title, False)}</title>', page, count=1, flags=re.S)
    page = re.sub(r'<meta name="description" content="[^"]*">', lambda _: f'<meta name="description" content="{esc(desc)}">', page, count=1)
    page = re.sub(r'<meta property="og:title" content="[^"]*">', lambda _: f'<meta property="og:title" content="{esc(og_title)}">', page, count=1)
    page = re.sub(r'<meta property="og:description" content="[^"]*">', lambda _: f'<meta property="og:description" content="{esc(og_desc)}">', page, count=1)
    page = re.sub(r'<meta property="og:url" content="[^"]*">', f'<meta property="og:url" content="{esc(_url(site, lang))}">', page, count=1)
    alts = ''.join(f'<link rel="alternate" hreflang="{HREFLANG.get(l, l)}" href="{esc(_url(site, l))}">' for l in LANGS)
    name = PRODUCTS.get(site, ('Mastertool',))[0]
    extra = (f'\n<link rel="canonical" href="{esc(_url(site, lang))}">{alts}'
             f'<link rel="alternate" hreflang="x-default" href="{esc(_url(site, "tr"))}">'
             f'\n<meta name="robots" content="index, follow, max-image-preview:large">'
             f'\n<meta name="theme-color" content="#0b0f17">'
             f'\n<link rel="apple-touch-icon" href="/logo.png">'
             f'\n<meta property="og:site_name" content="{esc(name)}">'
             f'<meta property="og:locale" content="{OG_LOCALE[lang]}">'
             + ''.join(f'<meta property="og:locale:alternate" content="{OG_LOCALE[l]}">' for l in LANGS if l != lang)
             + f'\n<meta property="og:image" content="{base(site)}/og.png"><meta property="og:image:width" content="1200">'
               f'<meta property="og:image:height" content="630"><meta property="og:image:type" content="image/png">'
               f'<meta property="og:image:alt" content="{esc(og_title)}">'
             f'\n<meta name="application-name" content="{esc(name)}"><meta name="apple-mobile-web-app-title" content="{esc(name)}">'
             f'<meta name="format-detection" content="telephone=no">'
             + (f'\n<meta name="mt-ga" content="{esc(settings.GA_IDS[site])}"><meta name="mt-privacy" content="/gizlilik">'
                if settings.GA_IDS.get(site) else '')
             + f'\n<meta name="twitter:card" content="summary_large_image"><meta name="twitter:title" content="{esc(og_title)}">'
             f'<meta name="twitter:description" content="{esc(og_desc)}"><meta name="twitter:image" content="{base(site)}/og.png">'
             f'\n{_jsonld(site, title, desc, lang, rel, page)}\n')
    if lang != 'tr':   # İngilizce arayüz görüntüsü olanlar sunucuda da değiştirilir (kit.js aynı kuralı tarayıcıda uygular)
        en = {x['stem'] for x in _shots(site) if x.get('en')}
        page = re.sub(r'/shots/([0-9a-z._-]+?)(-800)?\.webp', lambda m: f'/shots/{m[1]}-en{m[2] or ""}.webp' if m[1] in en else m[0], page)
    page = page.replace('</head>', extra + '</head>', 1)
    return _lang_links(page, lang) if links else page


def _subpage(page, lang, turl, rel=None):
    """Portal alt sayfası (araç / oyun tanıtımı, karşılaştırma): ana sayfa SEO'su, canonical / hreflang / og:url alt sayfanın adresine
    çevrilir. Dönüş (html, url_fn, description)."""
    out = render_index('mt', page, lang, rel, links=False)
    u = lambda l: turl if l == 'tr' else f'{turl}?lang={l}'   # noqa: E731
    out = re.sub(r'(href|content)="' + re.escape(base('mt')) + r'/(\?lang=([a-z]{2}))?"', lambda m: f'{m[1]}="{u(m[3] or "tr")}"', out)
    m = re.search(r'<meta name="description" content="([^"]*)">', out)
    return _lang_links(out, lang), u, (_h.unescape(m.group(1)) if m else '')


def _put_ld(out, ld):
    return re.sub(r'<script type="application/ld\+json">.*?</script>', lambda _: _ld_tag(ld), out, count=1, flags=re.S)


def _page_title(out):
    m = re.search(r'<title>(.*?)</title>', out, re.S)
    return _h.unescape(m.group(1)) if m else ''


def render_game(k, meta, page, lang):
    """Oyun tanıtım sayfası (mastertool.download/oyunlar/<slug>/tanitim/): schema.org VideoGame, tarayıcıda ücretsiz oynanır."""
    lang = lang if lang in LANGS else 'tr'
    out, u, desc = _subpage(page, lang, f'{base("mt")}/oyunlar/{meta["slug"]}/tanitim/')
    play = f'{base("mt")}/oyunlar/{meta["slug"]}/'
    ld = {'@context': 'https://schema.org', '@type': 'VideoGame', 'name': meta['name'], 'description': desc, 'url': u(lang),
          'image': f'{base("mt")}/brand/{k}-512.png', 'gamePlatform': ['Web browser', 'Android', 'iOS'], 'applicationCategory': 'Game',
          'operatingSystem': 'Any', 'genre': 'Arcade', 'playMode': 'SinglePlayer', 'inLanguage': list(LANGS), 'isAccessibleForFree': True,
          'offers': {'@type': 'Offer', 'price': '0', 'priceCurrency': 'TRY', 'availability': 'https://schema.org/InStock', 'url': play},
          'publisher': _org()}
    return _put_ld(out, ld)


def _index_url(lang):
    return f'{base("mt")}/araclar' + ('' if lang == 'tr' else f'?lang={lang}')


def render_tool(k, meta, page, lang, rel=None):
    """Araç tanıtım sayfası (mastertool.download/araclar/<slug>): ana sayfa SEO'su + adresler ve yapılandırılmış veri araca göre
    (SoftwareApplication + BreadcrumbList + varsa FAQPage)."""
    lang = lang if lang in LANGS else 'tr'
    page = page.replace('<!--MU-INDIR-->', _mu_cards(rel)) if k == 'mu' else page
    out, u, desc = _subpage(page, lang, base("mt") + (meta.get('path') or f'/araclar/{meta["slug"]}'), rel)
    d = _dict('mt', lang)
    ld = _app_ld(meta['name'], TOOL_CATS.get(k, 'UtilitiesApplication'), u(lang), desc, f'{base("mt")}/brand/{k}-512.png', rel, lang)
    ld['isPartOf'] = {'@type': 'SoftwareApplication', 'name': 'Master Tool', 'url': f'{base("mt")}/#master-tool'}
    shots = _shots('mt', k)
    if shots:
        ld['screenshot'] = [{'@type': 'ImageObject', 'url': f'{base("mt")}/shots/{x["stem"]}{"-en" if lang != "tr" and x.get("en") else ""}.webp',
                             'width': x['w'], 'height': x['h'], 'caption': _t(d, x['title'])} for x in shots]
    if lang != 'tr':   # araç görüntülerinin İngilizce sürümleri (ana sayfa işlevi yalnız portalın kendi listesine bakar)
        en = {x['stem'] for x in shots if x.get('en')}
        out = re.sub(r'/shots/([0-9a-z._-]+?)(-800)?\.webp', lambda m: f'/shots/{m[1]}-en{m[2] or ""}.webp' if m[1] in en and '-en' not in m[1] else m[0], out)
    data = [ld, _crumbs([('Mastertool', _url('mt', lang)), (_t(d, 'Araçlar'), _index_url(lang)), (meta['name'], u(lang))])]
    faq = _faq_ld(out)
    return _put_ld(out, data + [faq] if faq else data)


# Master UI indirme kartları: sistem, gereksinim, [(tür, düğme)], kurulum notu. Dosyası henüz yüklenmemiş tür "Yakında" görünür.
MU_OS = [
    ('Windows', 'Windows 10 ve 11, 64 bit', [('setup', 'Kurulum (.exe)'), ('portable', 'Taşınabilir sürüm (.exe)')],
     'Dosyayı çalıştırın ve Mastertool hesabınızla giriş yapın.'),
    ('Mac', 'Apple ve Intel işlemci', [('mac-arm64', 'Apple işlemci (.dmg)'), ('mac-x64', 'Intel işlemci (.dmg)')],
     'Uygulamayı Applications klasörüne sürükleyin. İlk açılışta Sistem Ayarları › Gizlilik ve Güvenlik bölümünden "Yine de Aç"ı seçin.'),
    ('Ubuntu', 'Ubuntu 22.04 ve üstü, 64 bit', [('ubuntu', 'Paket (.deb)')],
     'Dosyanın bulunduğu klasörde <code>sudo apt install ./Master-UI-*.deb</code> komutunu çalıştırın.'),
    ('Android', 'Android 8 ve üstü tablet', [('android', 'Uygulama (.apk)')],
     'Dosyayı tablette açın ve tarayıcıya uygulama yükleme izni verin.'),
]


def _mu_cards(rel, portal=''):
    """<!--MU-INDIR--> yerine geçen sistem kartları (Türkçe kaynak; gövde çevirisiyle birlikte çevrilir)."""
    have = {f['kind']: f for f in (rel or {}).get('files') or []}
    if rel and rel.get('version'):
        have['setup'] = {'version': rel['version'], 'size': rel.get('size')}
        if rel.get('portable'):
            have['portable'] = {'version': rel['version'], 'size': None}
    out = []
    for name, req, kinds, how in MU_OS:
        btns = ''
        for kind, label in kinds:
            f = have.get(kind)
            if f:
                meta = _h.escape(str(f['version'])) + (f' · {round(f["size"] / 1e6)} MB' if (f.get('size') or 0) >= 1e6 else '')
                btns += f'<a class="mu-b" href="{portal}/indir/al/mu/{kind}" rel="nofollow"><div><b>{label}</b></div><small data-noi18n>{meta}</small></a>'
            else:
                btns += f'<div class="mu-b off"><div><b>{label}</b></div><div><small>Yakında</small></div></div>'
        out.append(f'<div class="card"><h3 data-noi18n>{name}</h3><p>{req}</p>{btns}<p class="how">{how}</p></div>')
    return f'<div class="mu-os">{"".join(out)}</div>'


MU_DOWNLOAD = """  <section class="final" id="indir">
    <div class="wrap">
      <h2>Master UI'yi edinin</h2>
      <p class="sub" style="margin: 0 auto 28px">Master UI ücretsizdir ve Mastertool hesabıyla çalışır. Sisteminizi seçin; giriş yaptıktan sonra indirme başlar.</p>
      <!--MU-INDIR-->
      <div class="grid mu-dl">
        <div class="card"><h3>Bütün dosyalar</h3><p>Hesabım › Uygulamalar bölümünde her sistemin dosyası, sürüm notları ve SHA-256 değerleri durur.</p>
          <a class="store" href="{portal}/hesabim"><span><small>Hesabım › Uygulamalar</small><b>Hesabımı aç</b></span></a>{ver}</div>
        <div class="card"><h3>Master Tool ile kurun</h3><p>Windows'ta Master Tool, Mastertool uygulamalarını tek yerden kurar ve güncel tutar. Master UI'yi Uygulamalar bölümünden tek tıkla kurun.</p>
          <a class="store" href="{portal}#master-tool"><span><small data-noi18n>mastertool.download</small><b>Master Tool'u indirin</b></span></a></div>
        <div class="card"><h3>Hesabınız yok mu?</h3><p>Mastertool hesabı ücretsizdir; tek hesapla bütün Mastertool uygulamalarını kullanırsınız.</p>
          <a class="store" href="{portal}/kayit"><span><small data-noi18n>mastertool.download</small><b>Hesap oluşturun</b></span></a></div>
      </div>
    </div>
  </section>"""
MU_FOOTER = """<footer>
  <div class="wrap">
    <span data-noi18n>© <span id="yil"></span> Mastertool</span>
    <div>Master UI bir Mastertool uygulamasıdır.</div>
    <span class="sp"></span>
    <nav class="mu-fl"><a href="/uzak">Bilgisayarlarım</a><a href="{portal}" data-noi18n>Mastertool</a><a href="{portal}#master-tool" data-noi18n>Master Tool</a><a href="{portal}/araclar">Diğer Mastertool uygulamaları</a><a href="{portal}/giris">Giriş</a><a href="{portal}/kayit">Hesap oluştur</a><a href="/gizlilik">Gizlilik</a></nav>
  </div>
</footer>"""
MU_STYLE = ('<style>.brand img { width: 30px; height: 30px; border-radius: 8px; } .mu-dl { text-align: start; margin-top: 8px; } '
            '.mu-dl .card { display: flex; flex-direction: column; gap: 14px; } .mu-dl .card p { flex: 1; } .mu-dl .store { align-self: flex-start; } '
            '.mu-fl { display: flex; flex-wrap: wrap; gap: 6px 18px; } '
            '@media (max-width: 560px) { header.top a.navbtn[href^="/uzak"] { display: inline; margin: 0; font-size: 14px; font-weight: 600; } } '   # telefonda en çok bu gerekir
            '@media (max-width: 420px) { header.top .brand span { display: none; } } '
            '.mu-ver { margin: 0; font-size: 13px; color: var(--muted); } .mu-ver b { color: var(--head); }</style>')


def masterui_page(page, rel=None):
    """Portalın /master-ui sayfası (static/mt/araclar/master-ui.html) → masterui.app ana sayfası (Türkçe kaynak). İçerik aynı kalır;
    başlık markası Master UI olur, portal içi bağlantılar (giriş, kayıt, Hesabım, Master Tool) mastertool.download'a mutlak verilir,
    indirme bölümü ve alt bilgi bu siteye göre yazılır. Portal kökü bilerek eğik çizgisiz yazılır (_subpage yalnız '<portal>/' adresini çevirir)."""
    portal = base('mt')
    ver = (f'<p class="mu-ver"><span>Güncel sürüm</span> <b data-noi18n>{_h.escape(str(rel["version"]))}</b></p>' if rel and rel.get('version') else '')
    page = re.sub(r'<a class="brand" href="/">.*?</a>',
                  lambda _: '<a class="brand" href="/"><img src="/favicon.svg" alt="" width="30" height="30"><span data-noi18n>Master UI</span></a>', page, count=1, flags=re.S)
    page = re.sub(r'\s*<div class="crumb">.*?</div>', '', page, count=1, flags=re.S)
    page = re.sub(r'(<nav class="links">.*?)(</nav>)', lambda m: f'{m[1]}<a href="{portal}#master-tool" data-noi18n>Master Tool</a>{m[2]}', page, count=1, flags=re.S)
    page = page.replace('<a class="navbtn" href="/giris">Giriş</a>', '<a class="navbtn" href="/uzak">Bilgisayarlarım</a>', 1)
    page = re.sub(r'  <section class="final" id="indir">.*?</section>', lambda _: MU_DOWNLOAD.format(portal=portal, ver=ver).replace('<!--MU-INDIR-->', _mu_cards(rel, portal)), page, count=1, flags=re.S)
    page = re.sub(r'<footer>.*?</footer>', lambda _: MU_FOOTER.format(portal=portal), page, count=1, flags=re.S)
    page = re.sub(r'href="/(giris|kayit|hesabim)"', lambda m: f'href="{portal}/{m[1]}"', page)
    page = re.sub(r'href="/#([a-z-]+)"', lambda m: f'href="{portal}#{m[1]}"', page)
    return page.replace('</head>', MU_STYLE + '</head>', 1)


def render_masterui(page, lang, rel=None):
    """masterui.app ana sayfası: araç sayfasıyla aynı SEO (8 dil, sunucuda çevrilmiş gövde, sözlük mt), adresler ve görseller bu siteye göre."""
    lang = lang if lang in LANGS else 'tr'
    mt, mu = base('mt'), base('mu')
    out, u, desc = _subpage(masterui_page(page, rel), lang, f'{mu}/', rel)
    out = out.replace(f'content="{mt}/og.png"', f'content="{mu}/og.png"')
    out = re.sub(r'<meta property="og:site_name" content="[^"]*">', '<meta property="og:site_name" content="Master UI">', out, count=1)
    out = re.sub(r'<meta name="application-name" content="[^"]*"><meta name="apple-mobile-web-app-title" content="[^"]*">',
                 '<meta name="application-name" content="Master UI"><meta name="apple-mobile-web-app-title" content="Master UI">', out, count=1)
    out = re.sub(r'\n<meta name="mt-ga" content="[^"]*"><meta name="mt-privacy" content="[^"]*">', '', out, count=1)   # ölçüm kimliği portala aittir
    d = _dict('mt', lang)
    ld = _app_ld('Master UI', TOOL_CATS.get('mu', 'UtilitiesApplication'), u(lang), desc, f'{mu}/og.png', rel, lang)
    ld['isPartOf'] = {'@type': 'SoftwareApplication', 'name': 'Master Tool', 'url': f'{mt}/#master-tool'}
    shots = _shots('mt', 'mu')
    if shots:
        ld['screenshot'] = [{'@type': 'ImageObject', 'url': f'{mu}/shots/{x["stem"]}{"-en" if lang != "tr" and x.get("en") else ""}.webp',
                             'width': x['w'], 'height': x['h'], 'caption': _t(d, x['title'])} for x in shots]
    if lang != 'tr':
        en = {x['stem'] for x in shots if x.get('en')}
        out = re.sub(r'/shots/([0-9a-z._-]+?)(-800)?\.webp', lambda m: f'/shots/{m[1]}-en{m[2] or ""}.webp' if m[1] in en and '-en' not in m[1] else m[0], out)
    faq = _faq_ld(out)
    return _put_ld(out, [ld, faq] if faq else [ld])


def render_alt(slug, page, lang):
    """Karşılaştırma sayfası (mastertool.download/alternatif/<slug>): WebPage (about: bizim ürün) + BreadcrumbList (+ FAQPage)."""
    lang = lang if lang in LANGS else 'tr'
    rival, key = ALT_PAGES[slug]
    out, u, desc = _subpage(page, lang, f'{base("mt")}/alternatif/{slug}')
    d = _dict('mt', lang)
    title = _page_title(out)
    ld = {'@context': 'https://schema.org', '@type': 'WebPage', 'name': title, 'description': desc, 'url': u(lang), 'inLanguage': lang,
          'isPartOf': {'@type': 'WebSite', 'name': 'Mastertool', 'url': f'{base("mt")}/'},
          'about': {'@type': 'SoftwareApplication', 'name': product_name(key), 'url': product_url(key), 'operatingSystem': 'Windows 10, Windows 11',
                    'applicationCategory': TOOL_PAGES[key][2] if key in TOOL_PAGES else PRODUCTS[key][1]},
          'mentions': {'@type': 'SoftwareApplication', 'name': rival}, 'publisher': _org()}
    data = [ld, _crumbs([('Mastertool', _url('mt', lang)), (_t(d, 'Araçlar'), _index_url(lang)), (title, u(lang))])]
    faq = _faq_ld(out)
    return _put_ld(out, data + [faq] if faq else data)


def render_tools_index(page, lang):
    """Araç dizini (mastertool.download/araclar): CollectionPage + 13 ürünün ItemList'i + BreadcrumbList."""
    lang = lang if lang in LANGS else 'tr'
    out, u, desc = _subpage(page, lang, f'{base("mt")}/araclar')
    d = _dict('mt', lang)
    title = _page_title(out)
    items = [(n, f'{base(k)}/') for k, (n, _) in PRODUCTS.items()] + [(n, tool_url(s)) for s, (_, n, _) in TOOL_PAGES.items()]
    ld = {'@context': 'https://schema.org', '@type': 'CollectionPage', 'name': title, 'description': desc, 'url': u(lang), 'inLanguage': lang,
          'isPartOf': {'@type': 'WebSite', 'name': 'Mastertool', 'url': f'{base("mt")}/'}, 'publisher': _org(),
          'mainEntity': {'@type': 'ItemList', 'itemListElement': [{'@type': 'ListItem', 'position': i + 1, 'name': n, 'url': x}
                                                                  for i, (n, x) in enumerate(items)]}}
    return _put_ld(out, [ld, _crumbs([('Mastertool', _url('mt', lang)), (_t(d, 'Araçlar'), u(lang))])])


def tool_pages():
    """Yayındaki araç sayfaları (site haritası için): static/mt/araclar/<slug>.html var olanlar."""
    d = settings.STATIC_DIR / 'mt' / 'araclar'
    return sorted(f.stem for f in d.glob('*.html') if f.stem != 'index') if d.is_dir() else []


def alt_pages():
    """Yayındaki karşılaştırma sayfaları: static/mt/alternatif/<slug>.html var olan ve ALT_PAGES'te tanımlı olanlar."""
    d = settings.STATIC_DIR / 'mt' / 'alternatif'
    return sorted(f.stem for f in d.glob('*.html') if f.stem in ALT_PAGES) if d.is_dir() else []


def game_pages():
    """Yayındaki oyun tanıtım sayfaları (site haritası için): static/mt/oyunlar/<slug>/tanitim/index.html var olanlar."""
    d = settings.STATIC_DIR / 'mt' / 'oyunlar'
    return sorted(f.parent.parent.name for f in d.glob('*/tanitim/index.html')) if d.is_dir() else []


def robots(site):
    # /web/: tarayıcı sürümleri (oturum ister, dizine girmez); /uygulamalar: portal başlatıcısı (uygulama kabuğu)
    return (f'User-agent: *\nAllow: /\nDisallow: /api/\nDisallow: /hesabim\nDisallow: /indir/\nDisallow: /dogrula/\n'
            f'Disallow: /sifre-sifirla/\nDisallow: /web/\n' + ('Disallow: /uygulamalar\n' if site == 'mt' else 'Disallow: /uzak\n' if site == 'mu' else '')
            + f'\nSitemap: {base(site)}/sitemap.xml\n')


def _lastmod(date, path):
    """<lastmod>: sürüm tarihi (YYYY-AA-GG ile başlıyorsa), yoksa sayfa dosyasının değişim tarihi."""
    v = str(date or '')[:10]
    if not re.fullmatch(r'\d{4}-\d{2}-\d{2}', v):
        try:
            v = time.strftime('%Y-%m-%d', time.gmtime(path.stat().st_mtime))
        except OSError:
            return ''
    return f'<lastmod>{v}</lastmod>'


def sitemap(site, dates=None):
    """8 dil (hreflang), lastmod (sürüm tarihi; yoksa dosya tarihi), Türkçe adreste ekran görüntüleri (Google Görseller için
    image:image) ve gizlilik sayfası. dates: {uygulama kodu: son sürüm tarihi} (main.py veritabanından verir)."""
    e = _h.escape
    dates = dates or {}
    st = settings.STATIC_DIR

    def block(turl, prio, lastmod, imgs=''):
        u = lambda l: turl if l == 'tr' else f'{turl}?lang={l}'   # noqa: E731
        ta = ''.join(f'<xhtml:link rel="alternate" hreflang="{HREFLANG.get(l, l)}" href="{e(u(l))}"/>' for l in LANGS)
        ta += f'<xhtml:link rel="alternate" hreflang="x-default" href="{e(u("tr"))}"/>'
        return ''.join(f'<url><loc>{e(u(l))}</loc>{ta}{imgs if l == "tr" else ""}{lastmod}<changefreq>weekly</changefreq>'
                       f'<priority>{prio[0] if l == "tr" else prio[1]}</priority></url>' for l in LANGS)

    img = lambda b, shots: ''.join(f'<image:image><image:loc>{b}/shots/{x["stem"]}.webp</image:loc></image:image>' for x in shots)   # noqa: E731
    home, shots = (st / 'mt' / 'araclar' / 'master-ui.html', _shots('mt', 'mu')) if site == 'mu' else (st / site / 'index.html', _shots(site))
    urls = block(f'{base(site)}/', ('1.0', '0.8'), _lastmod(dates.get(site), home), img(base(site), shots))
    urls += f'<url><loc>{base(site)}/gizlilik</loc>{_lastmod(None, st / "legal" / "gizlilik.html")}<changefreq>yearly</changefreq><priority>0.2</priority></url>'
    if site == 'mt':   # araç dizini, araç, karşılaştırma ve oyun tanıtım sayfaları (8 dil)
        b = base('mt')
        if (st / 'mt' / 'araclar' / 'index.html').is_file():
            urls += block(f'{b}/araclar', ('0.9', '0.7'), _lastmod(None, st / 'mt' / 'araclar' / 'index.html'))
        for s in tool_pages():
            k = TOOL_PAGES.get(s, ('',))[0]
            urls += block(tool_url(s), ('0.9', '0.7'), _lastmod(dates.get(k), st / 'mt' / 'araclar' / f'{s}.html'), img(b, _shots('mt', k) if k else []))
        for s in alt_pages():
            urls += block(f'{b}/alternatif/{s}', ('0.8', '0.6'), _lastmod(None, st / 'mt' / 'alternatif' / f'{s}.html'))
        for s in game_pages():
            urls += block(f'{b}/oyunlar/{s}/tanitim/', ('0.9', '0.7'), _lastmod(None, st / 'mt' / 'oyunlar' / s / 'tanitim' / 'index.html'))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
            'xmlns:xhtml="http://www.w3.org/1999/xhtml" xmlns:image="http://www.google.com/schemas/sitemap-image/1.1">'
            f'{urls}</urlset>\n')
