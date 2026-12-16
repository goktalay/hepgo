// İK › Aday Özeti: her iş başvurusunda AYNI biçimde gösterilen tek ekran. Solda CV'den çıkarılmış yapılandırılmış bilgiler
// (kimlik, eğitim, deneyim, projeler, yetkinlikler, diller, sertifikalar, referanslar, örnek çalışmalar, ön yazı),
// sağda seçilen dosyanın (CV / ek) önizlemesi. Şema sunucudan gelir (app/hr_profile.py).
import { api, fileUrl, upload } from '../api.js';
import { clear, confirmDialog, field, fmtDate, h, modal, t, toast, toastError } from '../ui.js';

let SCHEMA = null;
const schema = async () => (SCHEMA ??= await api.get('/api/hr/profile-schema'));
const ext = p => (String(p || '').split('.').pop() || '').toLowerCase();
const IMG = ['jpg', 'jpeg', 'png', 'webp'];
const range = (a, b) => [a, b].filter(Boolean).join(' – ');
const link = v => (/^(https?:\/\/|www\.)/i.test(v) ? h('a', { href: v.startsWith('http') ? v : `https://${v}`, target: '_blank', rel: 'noopener noreferrer' }, v) : v);

// Bölüm satırlarının tek biçimli gösterimi
const ROW = {
  education: r => [h('b', null, r.school || '—'), r.department ? ` · ${r.department}` : '', r.degree ? h('span', { class: 'badge gray' }, r.degree) : null,
    h('div', { class: 'small muted' }, [range(r.start, r.end), r.gpa ? `Ortalama: ${r.gpa}` : '', r.note].filter(Boolean).join(' · '))],
  experience: r => [h('b', null, r.title || '—'), r.company ? ` · ${r.company}` : '',
    h('div', { class: 'small muted' }, [range(r.start, r.end), r.location].filter(Boolean).join(' · ')), r.description ? h('div', { class: 'ap-desc' }, r.description) : null],
  projects: r => [h('b', null, r.name || '—'), r.role ? ` · ${r.role}` : '', r.year ? h('span', { class: 'small muted' }, ` (${r.year})`) : null,
    r.description ? h('div', { class: 'ap-desc' }, r.description) : null],
  skills: r => [r.group ? h('b', null, `${r.group}: `) : null, r.items || ''],
  languages: r => [h('b', null, r.name || '—'), r.level ? ` · ${r.level}` : ''],
  certificates: r => [h('b', null, r.name || '—'), [r.issuer, r.year].filter(Boolean).length ? h('span', { class: 'small muted' }, ` · ${[r.issuer, r.year].filter(Boolean).join(' · ')}`) : null],
  references: r => [h('b', null, r.name || '—'), [r.title, r.company].filter(Boolean).length ? ` · ${[r.title, r.company].filter(Boolean).join(', ')}` : '',
    [r.phone, r.email].filter(Boolean).length ? h('div', { class: 'small muted' }, [r.phone, r.email].filter(Boolean).join(' · ')) : null],
};
const ORDER = ['education', 'experience', 'projects', 'skills', 'languages', 'certificates', 'references'];
const KV = ['kind', 'position', 'birth_date', 'birth_place', 'city', 'phone', 'email', 'linkedin', 'website', 'military', 'driving', 'marital', 'availability', 'salary_expectation'];

export function profileTab(e, reload) {
  const root = h('div', { class: 'ap-wrap' }, h('div', { class: 'card empty' }, 'Yükleniyor…'));
  schema().then(S => draw(root, e, S, reload)).catch(err => clear(root, h('div', { class: 'card empty' }, err.message)));
  return root;
}

function draw(root, e, S, reload) {
  const p = e.profile || {};
  const files = [e.cv_file ? { key: 'cv', path: e.cv_file, name: e.cv_name || 'CV', label: 'CV' } : null,
    ...(e.app_files || []).map(f => ({ key: `f${f.id}`, id: f.id, path: f.path, name: f.file_name || f.title || 'Dosya', label: f.title || S.file_kinds[f.kind] || 'Ek', kind: f.kind }))].filter(Boolean);
  let cur = files[0] || null;
  const pane = h('div', { class: 'ap-preview' });
  const tabs = h('div', { class: 'ap-files' });
  const showFile = f => {
    cur = f;
    clear(tabs, files.map(x => h('button', { type: 'button', class: `btn sm ${x === cur ? 'primary' : ''}`, title: x.name, onclick: () => showFile(x) }, x.label)));
    if (!f) return clear(pane, h('div', { class: 'card empty' }, 'Bu başvuruda yüklü dosya yok. “CV yükle” ya da “Ek dosya” ile ekleyebilirsiniz.'));
    const x = ext(f.path), dl = h('a', { class: 'btn sm', href: fileUrl(f.path), target: '_blank', rel: 'noopener' }, 'Yeni sekmede aç');
    const head = h('div', { class: 'ap-preview-head' }, h('b', { class: 'ap-fname' }, f.name), h('span', { class: 'spacer', style: { flex: 1 } }), dl,
      f.id ? h('button', { class: 'btn sm danger-text', type: 'button', onclick: async () => {
        if (!await confirmDialog('Eki sil', t('“{n}” silinsin mi?', { n: f.name }), { okLabel: 'Sil', danger: true })) return;
        try { await api.del(`/api/hr/employees/${e.id}/app-files/${f.id}`); reload(); } catch (err) { toastError(err); }
      } }, 'Sil') : null);
    if (IMG.includes(x)) return clear(pane, head, h('img', { class: 'ap-img', src: fileUrl(f.path, 1600), alt: f.name }));
    if (x === 'pdf') return clear(pane, head, h('iframe', { class: 'ap-frame', title: f.name, src: fileUrl(f.path) }));
    // Word vb.: sunucu PDF'e çevirir; çevrilemezse boş çerçeve yerine açık bir uyarı gösterilir
    const box = h('div', { class: 'card empty' }, 'Önizleme hazırlanıyor…');
    clear(pane, head, box);
    fetch(`/api/hr/employees/${e.id}/preview?path=${encodeURIComponent(f.path)}`, { credentials: 'same-origin' })
      .then(r => (r.ok ? r.blob() : Promise.reject(new Error(String(r.status)))))
      .then(bl => { if (cur === f) clear(pane, head, h('iframe', { class: 'ap-frame', title: f.name, src: URL.createObjectURL(bl) })); })
      .catch(() => { if (cur === f) clear(box, 'Bu dosya türü burada önizlenemiyor. “Yeni sekmede aç” ile indirip açabilirsiniz.'); });
  };

  const sec = (title, body, n) => h('section', { class: 'ap-sec' }, h('h4', null, title, n ? h('span', { class: 'ap-count' }, n) : null), body);
  const kv = KV.filter(k => p[k]).map(k => [h('dt', null, S.scalars[k]), h('dd', null, k === 'birth_date' && /^\d{4}-\d{2}-\d{2}$/.test(p[k]) ? fmtDate(p[k]) : link(p[k]))]);
  const works = (p.works || []).map(w => {
    const f = w.file && files.find(x => x.path === w.file || x.name === w.file);
    return h('li', { class: f ? 'ap-work has-file' : 'ap-work', onclick: f ? () => showFile(f) : null, title: f ? 'Önizlemek için tıklayın' : '' },
      h('b', null, w.title || (f && f.name) || '—'), f ? h('span', { class: 'badge blue' }, 'Önizle') : null,
      w.description ? h('div', { class: 'ap-desc' }, w.description) : null, w.url ? h('div', { class: 'small' }, link(w.url)) : null);
  });
  const empty = !Object.keys(p).length;
  const left = h('div', { class: 'ap-info card card-pad' },
    h('div', { class: 'ap-head' },
      h('div', null, h('h3', null, e.name), p.headline ? h('div', { class: 'muted' }, p.headline) : null),
      h('span', { class: 'spacer', style: { flex: 1 } }),
      h('button', { class: 'btn sm', type: 'button', onclick: () => editModal(e, S, reload) }, 'Düzenle')),
    empty ? h('p', { class: 'muted' }, 'Bu başvuru için aday özeti henüz doldurulmamış. “Düzenle” ile bilgileri girebilirsiniz.') : null,
    p.summary ? sec('Özet', h('p', { class: 'ap-text' }, p.summary)) : null,
    kv.length ? sec('Kimlik ve iletişim', h('dl', { class: 'hr-kv' }, kv)) : null,
    ORDER.filter(k => (p[k] || []).length).map(k => sec(S.lists[k].title, h('ul', { class: 'ap-list' }, p[k].map(r => h('li', null, ROW[k](r)))), p[k].length)),
    works.length ? sec(S.lists.works.title, h('ul', { class: 'ap-list' }, works), works.length) : null,
    p.cover_letter ? sec('Ön yazı (e-posta metni)', h('p', { class: 'ap-text' }, p.cover_letter)) : null,
    p.notes ? sec('Notlar', h('p', { class: 'ap-text' }, p.notes)) : null,
    p.mail ? h('p', { class: 'small muted ap-mail' }, [p.mail.mailbox ? `Kaynak: ${p.mail.mailbox}` : '', p.mail.from, p.mail.date ? fmtDate(p.mail.date) : '', p.mail.subject ? `“${p.mail.subject}”` : ''].filter(Boolean).join(' · ')) : null);

  const cvIn = h('input', { type: 'file', hidden: true, accept: '.pdf,.doc,.docx,.odt,.jpg,.jpeg,.png' });
  cvIn.addEventListener('change', async () => {
    if (!cvIn.files[0]) return;
    const fd = new FormData(); fd.append('file', cvIn.files[0]);
    try { await upload(`/api/hr/employees/${e.id}/cv`, fd); toast('CV yüklendi'); reload(); } catch (err) { toastError(err); }
  });
  const right = h('div', { class: 'ap-side card card-pad' },
    h('div', { class: 'ap-side-head' }, h('b', null, 'Dosyalar'), h('span', { class: 'spacer', style: { flex: 1 } }),
      h('button', { class: 'btn sm', type: 'button', onclick: () => cvIn.click() }, e.cv_file ? 'CV değiştir' : 'CV yükle'), cvIn,
      h('button', { class: 'btn sm', type: 'button', onclick: () => fileModal(e, S, reload) }, '＋ Ek dosya')),
    tabs, pane);
  clear(root, left, right);
  showFile(cur);
}

function fileModal(e, S, reload) {
  const kind = h('select', { class: 'input' }, Object.entries(S.file_kinds).map(([k, v]) => h('option', { value: k }, v)));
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
