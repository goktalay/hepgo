// İK › Aday Özeti: her iş başvurusunda AYNI biçimde gösterilen tek ekran (başvuru listesinin sağ panelinde ve aday kaydında).
// Üstte kimlik şeridi (fotoğraf, başlık, iletişim, işlemler), altında künye kutucukları, özet, zaman çizgisinde deneyim ve eğitim,
// yetkinlik etiketleri, dil düzeyleri, sertifikalar, referanslar, projeler, dosyalar (yerinde önizleme) ve ön yazı.
// Şema sunucudan gelir (app/hr_profile.py). Kart süsleyicisine (katlanır başlık) takılmamak için .card / h2-h4 kullanılmaz.
import { api, fileUrl, upload } from '../api.js';
import { clear, confirmDialog, field, fmtDate, h, modal, t, toast, toastError } from '../ui.js';
import { openTerm, termChip } from './hr_terms.js';

let SCHEMA = null;
const schema = async () => (SCHEMA ??= await api.get('/api/hr/profile-schema'));
const ext = p => (String(p || '').split('.').pop() || '').toLowerCase();
const IMG = ['jpg', 'jpeg', 'png', 'webp'];
const range = (a, b) => [a, b].filter(Boolean).join(' – ');
const join = (...a) => a.filter(Boolean).join(' · ');
const href = v => (/^https?:\/\//i.test(v) ? v : `https://${v}`);
const initials = name => (name || '?').split(/\s+/).filter(Boolean).slice(0, 2).map(s => s[0].toLocaleUpperCase('tr')).join('');
const age = iso => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(iso || '')) return null;
  const d = new Date(iso), n = new Date();
  return n.getFullYear() - d.getFullYear() - (n < new Date(n.getFullYear(), d.getMonth(), d.getDate()) ? 1 : 0);
};
// "A, B (x, y), C" → ['A', 'B (x, y)', 'C']: parantez içindeki virgüller bölmez
const splitItems = s => String(s || '').split(/[,;](?![^(]*\))/).map(x => x.trim()).filter(Boolean);
// Dil düzeyi → 1..6 (bilinmiyorsa 0: çubuk çizilmez)
const langLevel = v => {
  const s = (v || '').toLocaleLowerCase('tr');
  const m = s.match(/\b([abc][12])\b/);
  if (m) return ['a1', 'a2', 'b1', 'b2', 'c1', 'c2'].indexOf(m[1]) + 1;
  if (/ana ?dil|native/.test(s)) return 6;
  if (/ileri|advanced|akıcı|profesyonel|upper/.test(s)) return 5;
  if (/iyi/.test(s)) return 4;
  if (/orta|intermediate/.test(s)) return 3;
  if (/temel|başlangıç|elementary/.test(s)) return 1;
  return 0;
};

export const candidateAvatar = (e, cls = '') => h('span', { class: `cand-av ${cls}` },
  e.photo_app ? h('img', { src: fileUrl(e.photo_app, cls ? 512 : 160), alt: '', loading: 'lazy' }) : initials(e.name));

// “İşlemler” açılır menüsü: items = [{ label, title, danger, onClick }]
function actionMenu(items) {
  const panel = h('div', { class: 'cand-menu', role: 'menu' }, items.map(it => {
    const b = h('button', { type: 'button', role: 'menuitem', class: `cand-menu-item ${it.danger ? 'danger' : ''}`, onclick: () => { panel.hidden = true; it.onClick(); } }, it.label);
    if (it.title) b.title = it.title;
    return b;
  }));
  panel.hidden = true;
  const close = () => { panel.hidden = true; };
  const btn = h('button', { class: 'btn sm primary', type: 'button', 'aria-haspopup': 'menu', onclick: ev => {
    ev.stopPropagation();
    panel.hidden = !panel.hidden;
    if (!panel.hidden) document.addEventListener('click', close, { once: true });
  } }, 'İşlemler ▾');
  return h('div', { class: 'cand-menu-wrap' }, btn, panel);
}

// opts.menu ([İşlemler menüsü öğeleri]) verilirse aşama eylemleri ve Düzenle tek açılır menüde toplanır.
// e: /api/hr/employees/{id} kaydı. opts: { reload, actions: [düğme…], full: tam kayıt bağlantısı gösterilsin mi }
const STAGE_LABEL = { BASVURU: 'Başvuru', IK: 'İK Mülakatı', TEKNIK: 'Teknik Mülakat', IDARI: 'İdari Mülakat', YONETIM: 'Yönetim Mülakatı', ONAY: 'Onay' };

export function candidateView(e, opts = {}) {
  const root = h('div', { class: 'cand' }, h('div', { class: 'cand-empty' }, 'Yükleniyor…'));
  schema().then(S => draw(root, e, S, opts)).catch(err => clear(root, h('div', { class: 'cand-empty' }, err.message)));
  return root;
}

const sec = (title, body, n, cls = '') => h('div', { class: `cand-sec ${cls}` },
  h('div', { class: 'cand-h' }, h('span', null, title), n ? h('i', null, n) : null), body);

function timeline(rows, map) {
  return h('ol', { class: 'cand-tl' }, rows.map(r => {
    const m = map(r);
    const desc = m.desc ? h('p', { class: 'cand-tl-desc clamp', title: 'Tamamını görmek için tıklayın', onclick: ev => ev.currentTarget.classList.toggle('clamp') }, m.desc) : null;
    return h('li', null, h('span', { class: 'cand-tl-dot' }),
      h('div', { class: 'cand-tl-when' }, m.when || '—'),
      h('div', { class: 'cand-tl-body' }, h('b', null, m.title || '—'), m.sub ? h('div', { class: 'cand-tl-sub' }, m.sub) : null,
        m.tags?.length ? h('div', { class: 'cand-tags sm' }, m.tags.map(x => termChip(x))) : null, desc));
  }));
}

function draw(root, e, S, opts) {
  const reload = opts.reload || (() => {});
  const p = e.profile || {};
  const files = [e.cv_file ? { key: 'cv', path: e.cv_file, name: e.cv_name || 'CV', label: 'Özgeçmiş (CV)', kind: 'cv' } : null,
    ...(e.app_files || []).filter(f => f.kind !== 'photo').map(f => ({ key: `f${f.id}`, id: f.id, path: f.path, name: f.file_name || f.title || 'Dosya',
      label: f.title || S.file_kinds[f.kind] || 'Ek', kind: f.kind }))].filter(Boolean);
  for (const w of p.works || []) {   // örnek çalışma satırı → dosyasına açıklama olarak bağlanır
    const f = w.file && files.find(x => x.name === w.file || x.path === w.file);
    if (f) { f.desc = w.description; f.label = w.title || f.label; f.work = true; }
  }
  const links = (p.works || []).filter(w => w.url && !files.some(x => x.work && x.label === w.title));

  // ---- kimlik şeridi
  const photoIn = h('input', { type: 'file', hidden: true, accept: '.jpg,.jpeg,.png,.webp' });
  photoIn.addEventListener('change', async () => {
    if (!photoIn.files[0]) return;
    const fd = new FormData(); fd.append('file', photoIn.files[0]); fd.append('kind', 'photo'); fd.append('title', 'Fotoğraf');
    try { await upload(`/api/hr/employees/${e.id}/app-files`, fd); toast('Fotoğraf güncellendi'); reload(); } catch (err) { toastError(err); }
  });
  const av = candidateAvatar(e, 'xl');
  av.title = 'Fotoğrafı değiştir'; av.classList.add('click'); av.addEventListener('click', () => photoIn.click());
  const contact = [
    p.phone || e.phone ? h('a', { href: `tel:${(p.phone || e.phone).replace(/[^\d+]/g, '')}` }, h('i', null, '☎'), p.phone || e.phone) : null,
    p.email || e.email ? h('a', { href: `mailto:${p.email || e.email}` }, h('i', null, '✉'), p.email || e.email) : null,
    p.city ? h('span', null, h('i', null, '⌂'), p.city) : null,
    p.linkedin ? h('a', { href: href(p.linkedin), target: '_blank', rel: 'noopener noreferrer' }, h('i', null, 'in'), 'LinkedIn') : null,
    p.website ? h('a', { href: href(p.website), target: '_blank', rel: 'noopener noreferrer' }, h('i', null, '↗'), p.website.replace(/^https?:\/\/(www\.)?/, '')) : null,
  ].filter(Boolean);
  const status = e.status === 'REDDEDILDI' ? h('span', { class: 'cand-state red' }, 'Reddedildi') : e.status === 'BASVURU' ? h('span', { class: `cand-state st-${e.app_stage || 'BASVURU'}` }, STAGE_LABEL[e.app_stage] || 'Başvuru') : null;
  const hero = h('div', { class: 'cand-hero' }, av, photoIn,
    h('div', { class: 'cand-id' },
      h('div', { class: 'cand-name' }, e.name, status),
      p.headline ? h('div', { class: 'cand-headline' }, p.headline) : null,
      h('div', { class: 'cand-pills' }, [p.kind, p.position || e.position].filter(Boolean).map(x => h('span', null, x))),
      contact.length ? h('div', { class: 'cand-contact' }, contact) : null),
    h('div', { class: 'cand-actions' },
      opts.menu ? actionMenu([...opts.menu, { label: 'Düzenle', onClick: () => editModal(e, S, reload) }]) : null,
      opts.actions || null,
      opts.menu ? null : h('button', { class: 'btn sm ghost', type: 'button', onclick: () => editModal(e, S, reload) }, 'Düzenle'),
      opts.full ? h('a', { class: 'btn sm ghost', href: `#/hr/${e.id}`, title: 'Adresler, geçmiş ve kayıt bilgileri' }, 'Tüm kayıt') : null));

  // ---- künye kutucukları
  const yas = age(p.birth_date);
  const facts = [
    ['Doğum tarihi', p.birth_date ? (/^\d{4}-\d{2}-\d{2}$/.test(p.birth_date) ? `${fmtDate(p.birth_date)}${yas != null ? ` · ${yas} yaş` : ''}` : p.birth_date) : null],
    ['Doğum yeri', p.birth_place], ['Askerlik', p.military], ['Ehliyet', p.driving], ['Medeni durum', p.marital],
    ['Müsaitlik', p.availability], ['Ücret beklentisi', p.salary_expectation],
    ['Başvuru', join(fmtDate(e.applied_at), e.source)], ['TC Kimlik No', e.tc_no],
  ].filter(x => x[1]);

  // ---- bölümler
  const exp = (p.experience || []).length ? sec('Deneyim', timeline(p.experience, r => ({ when: range(r.start, r.end), title: r.title, sub: join(r.company, r.location), desc: r.description })), p.experience.length) : null;
  const edu = (p.education || []).length ? sec('Eğitim', timeline(p.education, r => ({ when: range(r.start, r.end), title: r.school, sub: join(r.department, r.degree),
    tags: [r.gpa ? `Ortalama ${r.gpa}` : null].filter(Boolean), desc: r.note })), p.education.length) : null;
  const skills = (p.skills || []).length ? sec('Yetkinlikler', h('div', { class: 'cand-skills' }, p.skills.map(r => h('div', null,
    r.group ? h('div', { class: 'cand-sub' }, r.group) : null, h('div', { class: 'cand-tags' }, splitItems(r.items).map(x => termChip(x, r.group || ''))))))) : null;
  const langs = (p.languages || []).length ? sec('Diller', h('div', { class: 'cand-langs' }, p.languages.map(r => {
    const lv = langLevel(r.level);
    return h('div', null, h('b', null, r.name || '—'), h('span', { class: 'cand-lang-lv' }, r.level || ''),
      lv ? h('span', { class: 'cand-meter', title: r.level }, [1, 2, 3, 4, 5, 6].map(i => h('i', { class: i <= lv ? 'on' : '' }))) : null);
  }))) : null;
  const certs = (p.certificates || []).length ? sec('Sertifikalar', h('ul', { class: 'cand-certs' }, p.certificates.map(r => h('li', null,
    r.name ? h('button', { type: 'button', class: 'term-link', title: 'Bu belge hakkında bilgi', onclick: () => openTerm(r.name, 'Sertifikalar') }, r.name) : h('b', null, '—'),
    join(r.issuer, r.year) ? h('span', null, join(r.issuer, r.year)) : null))), p.certificates.length) : null;
  const refs = (p.references || []).length ? sec('Referanslar', h('div', { class: 'cand-refs' }, p.references.map(r => h('div', { class: 'cand-ref' },
    h('span', { class: 'cand-av sm' }, initials(r.name)),
    h('div', null, h('b', null, r.name || '—'), h('div', { class: 'cand-tl-sub' }, join(r.title, r.company)),
      h('div', { class: 'cand-ref-c' }, r.phone ? h('a', { href: `tel:${r.phone.replace(/[^\d+]/g, '')}` }, r.phone) : null, r.email ? h('a', { href: `mailto:${r.email}` }, r.email) : null))))), p.references.length) : null;
  const projects = (p.projects || []).length ? sec('Projeler', h('div', { class: 'cand-projects' }, p.projects.map(r => h('div', { class: 'cand-project' },
    h('div', { class: 'cand-project-h' }, h('b', null, r.name || '—'), r.year ? h('span', null, r.year) : null),
    r.role ? h('div', { class: 'cand-tl-sub' }, r.role) : null, r.description ? h('p', null, r.description) : null))), p.projects.length, 'wide') : null;

  // ---- dosyalar: kutucuklar + yerinde önizleme
  const viewer = h('div', { class: 'cand-viewer', hidden: true });
  const tiles = h('div', { class: 'cand-files' });
  let cur = null;
  const drawTiles = () => clear(tiles, files.map(f => h('button', { type: 'button', class: `cand-file ${f === cur ? 'on' : ''}`, onclick: () => showFile(f === cur ? null : f) },
    h('span', { class: `cand-ext x-${IMG.includes(ext(f.path)) ? 'img' : ext(f.path)}` }, ext(f.path).toUpperCase().slice(0, 4)),
    h('span', { class: 'cand-file-t' }, h('b', null, f.label), h('small', null, f.desc || f.name)),
    h('span', { class: 'cand-file-go' }, f === cur ? 'Kapat' : 'Önizle'))),
    links.map(w => h('a', { class: 'cand-file link', href: href(w.url), target: '_blank', rel: 'noopener noreferrer' },
      h('span', { class: 'cand-ext x-link' }, '↗'), h('span', { class: 'cand-file-t' }, h('b', null, w.title || w.url), h('small', null, w.description || w.url.replace(/^https?:\/\//, ''))),
      h('span', { class: 'cand-file-go' }, 'Aç'))));
  const showFile = f => {
    cur = f; drawTiles();
    viewer.hidden = !f;
    if (!f) return clear(viewer);
    const x = ext(f.path);
    const head = h('div', { class: 'cand-viewer-h' }, h('b', null, f.name), h('span', { style: { flex: 1 } }),
      h('a', { class: 'btn sm', href: fileUrl(f.path), target: '_blank', rel: 'noopener' }, 'Yeni sekmede aç'),
      f.id ? h('button', { class: 'btn sm danger-text', type: 'button', onclick: async () => {
        if (!await confirmDialog('Eki sil', t('“{n}” silinsin mi?', { n: f.name }), { okLabel: 'Sil', danger: true })) return;
        try { await api.del(`/api/hr/employees/${e.id}/app-files/${f.id}`); reload(); } catch (err) { toastError(err); }
      } }, 'Sil') : null,
      h('button', { class: 'btn sm', type: 'button', onclick: () => showFile(null) }, '✕'));
    if (IMG.includes(x)) clear(viewer, head, h('img', { class: 'cand-img', src: fileUrl(f.path, 1600), alt: f.name }));
    else if (x === 'pdf') clear(viewer, head, h('iframe', { class: 'cand-frame', title: f.name, src: fileUrl(f.path) }));
    else {   // Word vb.: sunucu PDF'e çevirir; çevrilemezse boş çerçeve yerine açık bir uyarı
      const box = h('div', { class: 'cand-empty' }, 'Önizleme hazırlanıyor…');
      clear(viewer, head, box);
      fetch(`/api/hr/employees/${e.id}/preview?path=${encodeURIComponent(f.path)}`, { credentials: 'same-origin' })
        .then(r => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
        .then(bl => { if (cur === f) clear(viewer, head, h('iframe', { class: 'cand-frame', title: f.name, src: URL.createObjectURL(bl) })); })
        .catch(() => { if (cur === f) clear(box, 'Bu dosya türü burada önizlenemiyor. “Yeni sekmede aç” ile indirip açabilirsiniz.'); });
    }
    viewer.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
  };
  const cvIn = h('input', { type: 'file', hidden: true, accept: '.pdf,.doc,.docx,.odt,.jpg,.jpeg,.png' });
  cvIn.addEventListener('change', async () => {
    if (!cvIn.files[0]) return;
    const fd = new FormData(); fd.append('file', cvIn.files[0]);
    try { await upload(`/api/hr/employees/${e.id}/cv`, fd); toast('CV yüklendi'); reload(); } catch (err) { toastError(err); }
  });
  drawTiles();
  const fileSec = h('div', { class: 'cand-sec wide' },
    h('div', { class: 'cand-h' }, h('span', null, 'Dosyalar ve örnek çalışmalar'), files.length + links.length ? h('i', null, files.length + links.length) : null,
      h('span', { style: { flex: 1 } }),
      h('button', { class: 'btn sm', type: 'button', onclick: () => cvIn.click() }, e.cv_file ? 'CV değiştir' : 'CV yükle'), cvIn,
      h('button', { class: 'btn sm', type: 'button', onclick: () => fileModal(e, S, reload) }, '＋ Ek dosya')),
    files.length + links.length ? tiles : h('div', { class: 'cand-empty' }, 'Bu başvuruda yüklü dosya yok.'), viewer);

  const cover = p.cover_letter ? sec('Ön yazı (e-posta metni)', h('p', { class: 'cand-letter clamp', title: 'Tamamını görmek için tıklayın',
    onclick: ev => ev.currentTarget.classList.toggle('clamp') }, p.cover_letter), null, 'wide') : null;
  const empty = !Object.keys(p).length;

  clear(root, hero,
    facts.length ? h('div', { class: 'cand-facts' }, facts.map(([k, v]) => h('div', null, h('small', null, k), h('b', null, v)))) : null,
    empty ? h('div', { class: 'cand-empty' }, 'Bu başvuru için aday özeti henüz doldurulmamış. “Düzenle” ile bilgileri girebilirsiniz.') : null,
    p.summary ? h('div', { class: 'cand-summary' }, p.summary) : null,
    h('div', { class: 'cand-grid' },
      exp || edu ? h('div', { class: 'cand-col' }, exp, edu) : null,
      skills || langs || certs || refs ? h('div', { class: 'cand-col' }, skills, langs, certs, refs) : null),
    projects, fileSec, cover,
    p.notes ? sec('Notlar', h('p', { class: 'cand-note' }, p.notes), null, 'wide') : null,
    p.mail ? h('div', { class: 'cand-foot' }, 'E-posta kaynağı: ', join(p.mail.mailbox, p.mail.from, p.mail.date ? fmtDate(p.mail.date) : '', p.mail.subject ? `“${p.mail.subject}”` : '')) : null);
}

function fileModal(e, S, reload) {
  const kind = h('select', { class: 'input' }, Object.entries(S.file_kinds).filter(([k]) => k !== 'photo').map(([k, v]) => h('option', { value: k }, v)));
  const title = h('input', { class: 'input', placeholder: 'ör. Roket uçuş bilgisayarı sunumu' });
  const file = h('input', { class: 'input', type: 'file', accept: '.pdf,.doc,.docx,.odt,.jpg,.jpeg,.png,.webp,.zip' });
  modal({
    title: t('{name} · Ek dosya', { name: e.name }), body: h('div', null, field('Tür', kind), field('Başlık', title), field('Dosya', file)),
    actions: [{ label: 'Vazgeç' }, { label: 'Yükle', class: 'primary', onClick: async () => {
      if (!file.files[0]) throw new Error('Dosya seçin');
      const fd = new FormData(); fd.append('file', file.files[0]); fd.append('kind', kind.value); fd.append('title', title.value);
      await upload(`/api/hr/employees/${e.id}/app-files`, fd); reload();
    } }],
  });
}

// Düzenleme: tek satırlık alanlar kutu; bölümler "satır başına bir kayıt, alanlar | ile ayrılır" biçiminde metin kutusu.
function editModal(e, S, reload) {
  const p = e.profile || {};
  const LONG = ['summary', 'cover_letter', 'notes'];
  const sc = Object.fromEntries(Object.keys(S.scalars).map(k => [k, LONG.includes(k)
    ? h('textarea', { class: 'input', rows: k === 'cover_letter' ? 5 : 3 }, p[k] || '') : h('input', { class: 'input', value: p[k] || '' })]));
  const ls = Object.fromEntries(Object.entries(S.lists).map(([k, def]) => [k, h('textarea', { class: 'input mono', rows: Math.max(2, Math.min(8, (p[k] || []).length + 1)), spellcheck: false },
    (p[k] || []).map(r => def.fields.map(([f]) => (r[f] || '').replace(/\s*\n\s*/g, ' ').replaceAll('|', '/')).join(' | ').replace(/( \| )+$/, '')).join('\n'))]));
  modal({
    title: t('{name} · Aday Özeti', { name: e.name }), wide: true,
    body: h('div', null,
      h('div', { class: 'form-grid' }, Object.keys(S.scalars).filter(k => !LONG.includes(k)).map(k => field(S.scalars[k], sc[k]))),
      LONG.map(k => field(S.scalars[k], sc[k])),
      Object.entries(S.lists).map(([k, def]) => field(def.title, ls[k], `Her satır bir kayıt: ${def.fields.map(f => f[1]).join(' | ')}`))),
    actions: [{ label: 'Vazgeç' }, { label: 'Kaydet', class: 'primary', onClick: async () => {
      const out = { mail: p.mail };
      for (const k of Object.keys(S.scalars)) out[k] = sc[k].value;
      for (const [k, def] of Object.entries(S.lists)) {
        out[k] = ls[k].value.split('\n').map(l => l.trim()).filter(Boolean).map(l => {
          const parts = l.split('|').map(x => x.trim());
          return Object.fromEntries(def.fields.map(([f], i) => [f, parts[i] || '']));
        });
      }
      await api.put(`/api/hr/employees/${e.id}/profile`, { profile: out }); toast('Aday özeti kaydedildi'); reload();
    } }],
  });
}
