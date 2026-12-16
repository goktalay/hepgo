// İK › İlan Yönetimi: Kariyer.net, Eleman Online, LinkedIn vb. platformlarda açılan iş ilanlarının kaydı ve "İçeri Al".
// Bu platformların işverenlere açık bir API'si yok: ilan açma/kapama ve başvuru çekme platformdan kendiliğinden yapılamaz.
// "İçeri Al", platformun işveren panelinden indirilen CV'leri toplu alır; her CV okunur ve aday ilana bağlı olarak
// Aday Havuzu'na eklenir (aynı aday ikinci kez açılmaz; var olan kayıt ilana bağlanır).
import { api, upload } from '../api.js';
import { clear, field, fmtDate, h, matches, modal, selectInput, t, toast } from '../ui.js';

const pad = n => String(n).padStart(2, '0');
const today = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const daysTo = iso => Math.round((new Date(`${iso}T00:00`) - new Date(`${today()}T00:00`)) / 86400000);
const STATUS_CLS = { YAYINDA: 'green', TASLAK: 'yellow', KAPALI: 'gray' };
const PLAT_CLS = { 'Kariyer.net': 'kn', 'Eleman Online': 'eo', LinkedIn: 'li' };
const API_NOTE = 'Kariyer.net, Eleman Online ve LinkedIn işverenlere açık bir API sunmuyor (LinkedIn yalnız anlaşmalı yazılım ortaklarına açık). '
  + 'Bu yüzden ilanı platformda açıp kapatmak ve başvuruları platformdan kendiliğinden çekmek mümkün değil; ilanlar burada kayıt altına alınır, '
  + 'başvurular “İçeri Al” ile platformdan indirilen CV’lerden toplu alınır.';

// Kanalın (platform satırı) yayın durumu: bitiş tarihine göre uyarı
function channelState(ch) {
  if (!ch.expires_at) return null;
  const n = daysTo(ch.expires_at);
  if (n < 0) return ['red', 'Süresi doldu'];
  if (n <= 5) return ['yellow', n === 0 ? 'Bugün bitiyor' : t('{n} gün kaldı', { n })];
  return null;
}

// ---------- CV Yükle / İçeri Al (ortak): seçilen her CV sırayla sunucuya gönderilir; sunucu CV'yi okuyup aday kaydını,
// Türkçe Aday Özeti'ni ve (varsa) fotoğrafını oluşturur. post verilirse adaylar o ilana bağlanır.
export function cvUploadModal(m, { post = null, done = null } = {}) {
  const file = h('input', { class: 'input', type: 'file', multiple: true, accept: '.pdf,.doc,.docx,.odt,.rtf,.txt,.jpg,.jpeg,.png,.webp' });
  const plats = post ? [...new Set(post.channels.map(c => c.platform))] : [];
  const source = selectInput((post && plats.length ? [...plats, ...m.sources.filter(s => !plats.includes(s))] : m.sources).map(s => [s, s]), { all: null });
  source.value = post && plats.length ? plats[0] : 'Doğrudan başvuru';
  const position = h('input', { class: 'input', placeholder: post ? (post.position || post.title) : 'Boş bırakılırsa CV’de yazan kullanılır' });
  const log = h('div', { class: 'cv-up-log' }), prog = h('div', { class: 'small muted', style: { marginTop: '8px' } });
  let busy = false, lastId = null, done_n = 0;
  const line = (name, text, cls = '') => { const el = h('div', { class: `cv-up-row ${cls}` }, h('b', null, name), h('span', null, text)); log.appendChild(el); return el; };
  const run = async () => {
    const files = [...file.files];
    if (!files.length) throw new Error('En az bir CV dosyası seçin');
    if (busy) return true;
    busy = true;
    clear(log);
    let i = 0, dup = 0, fail = 0;
    for (const f of files) {
      prog.textContent = t('{i} / {n} okunuyor…', { i: ++i, n: files.length });
      const row = line(f.name, 'Okunuyor… (bir dakikayı bulabilir)');
      try {
        const fd = new FormData();
        fd.append('file', f); fd.append('source', source.value); fd.append('position', position.value);
        if (post) fd.append('job_post_id', post.id);
        const r = await upload('/api/hr/applications/from-cv', fd);
        lastId = r.id; done_n++;
        row.className = 'cv-up-row ok';
        row.lastChild.textContent = t('Eklendi: {name}', { name: r.name }) + (r.photo ? ' · fotoğraf alındı' : '') + (r.warnings?.length ? ` · not: ${r.warnings.join(' · ')}` : '');
      } catch (err) {
        if (/zaten kayıtlı/.test(err.message || '')) dup++; else fail++;
        row.className = 'cv-up-row err';
        row.lastChild.textContent = err.message || 'Yüklenemedi';
      }
    }
    busy = false;
    file.value = '';
    prog.textContent = t('Bitti: {a} aday eklendi', { a: done_n }) + (dup ? t(' · {n} zaten kayıtlı', { n: dup }) : '') + (fail ? t(' · {n} okunamadı', { n: fail }) : '');
    if (done_n) toast(t('{n} aday eklendi', { n: done_n }));
    done?.({ added: done_n, lastId, dup });
    done_n = 0;
    return true;   // pencere açık kalır: sonuçlar görünsün, yeni dosya eklenebilsin
  };
  modal({
    title: post ? `İçeri Al · ${post.title}` : 'CV Yükle',
    body: h('div', null,
      post ? h('p', { class: 'small muted', style: { marginTop: 0 } },
        'Platformun işveren panelinden bu ilana gelen başvuruların CV’lerini indirin (Kariyer.net ve Eleman Online’da başvuru listesinden toplu indirilebilir; LinkedIn’de adayın özgeçmişi tek tek indirilir) ve hepsini birden burada seçin. '
        + 'Her CV yapay zekâ ile okunur; aday bu ilana bağlı olarak Aday Havuzu’na eklenir. Daha önce eklenmiş aday ikinci kez açılmaz.')
        : h('p', { class: 'small muted', style: { marginTop: 0 } }, 'CV dosyası yapay zekâ ile okunur; aday kaydı, Türkçe Aday Özeti ve varsa fotoğrafı kendiliğinden oluşturulur. CV’de yazmayan bilgi eklenmez; oluşan özeti kontrol edip düzeltebilirsiniz.'),
      field('CV dosyaları (PDF, Word ya da resim) *', file), field(post ? 'Başvuruların geldiği platform' : 'Başvuru kaynağı', source), field('Başvurduğu pozisyon', position), prog, log),
    actions: [{ label: 'Kapat' }, { label: post ? 'İçeri Al' : 'Yükle ve Oku', class: 'primary', onClick: run }],
  });
}

// ---------- İlan formu
function postForm(m, post, done) {
  const v = post || { status: 'YAYINDA', channels: [] };
  const title = h('input', { class: 'input', value: v.title || '', placeholder: 'ör. Mekanik Tasarım Mühendisi' });
  const position = h('input', { class: 'input', value: v.position || '', placeholder: 'Adaya yazılacak pozisyon (boşsa ilan başlığı)' });
  const department = h('input', { class: 'input', value: v.department || '' });
  const loc = h('input', { class: 'input', value: v.location || '', placeholder: 'ör. Ankara / hibrit' });
  const status = selectInput(Object.entries(m.job_statuses), { all: null, value: v.status });
  const desc = h('textarea', { class: 'input', rows: 4, placeholder: 'İlan metni / aranan nitelikler (isteğe bağlı)' }, v.description || '');
  const rows = h('div', { class: 'jp-chrows' });
  const chans = [];
  const addRow = (c = {}) => {
    const r = { id: c.id || null,
      platform: selectInput(m.job_platforms.map(p => [p, p]), { all: null, value: c.platform || m.job_platforms.find(p => !chans.some(x => x.platform.value === p)) || m.job_platforms[0] }),
      url: h('input', { class: 'input', type: 'url', value: c.url || '', placeholder: 'İlan bağlantısı (https://…)' }),
      ref: h('input', { class: 'input', value: c.ref_no || '', placeholder: 'İlan no' }),
      pub: h('input', { class: 'input', type: 'date', value: c.published_at || (c.id ? '' : today()) }),
      exp: h('input', { class: 'input', type: 'date', value: c.expires_at || '' }),
      n: h('input', { class: 'input', type: 'number', min: 0, value: c.applicants ?? '', placeholder: '—' }) };
    r.el = h('div', { class: 'jp-chrow' },
      field('Platform', r.platform), field('İlan bağlantısı', r.url), field('İlan no', r.ref), field('Yayın', r.pub), field('Bitiş', r.exp),
      field('Başvuru sayısı', r.n),
      h('button', { class: 'btn sm', type: 'button', title: 'Platformu kaldır', onclick: () => { chans.splice(chans.indexOf(r), 1); r.el.remove(); } }, '✕'));
    chans.push(r); rows.appendChild(r.el);
  };
  (v.channels.length ? v.channels : [{}]).forEach(addRow);
  modal({
    title: post ? 'İlanı Düzenle' : 'Yeni İlan', wide: true,
    body: h('div', null,
      h('div', { class: 'jp-form' }, field('İlan başlığı *', title), field('Pozisyon', position), field('Birim', department), field('Yer', loc), field('Durum', status)),
      field('Açıklama', desc),
      h('div', { class: 'jp-chhead' }, h('b', null, 'Yayınlandığı platformlar'), h('button', { class: 'btn sm', type: 'button', onclick: () => addRow() }, '+ Platform ekle')),
      rows,
      h('p', { class: 'small muted' }, '“Başvuru sayısı” işveren panelinde gördüğünüz sayıdır; içeri alınanlarla karşılaştırmak için elle girilir.')),
    actions: [{ label: 'Vazgeç' }, { label: 'Kaydet', class: 'primary', onClick: async () => {
      const body = { title: title.value, position: position.value, department: department.value, location: loc.value, description: desc.value, status: status.value,
        channels: chans.map(r => ({ id: r.id, platform: r.platform.value, url: r.url.value, ref_no: r.ref.value, published_at: r.pub.value || null, expires_at: r.exp.value || null,
          applicants: r.n.value === '' ? null : Number(r.n.value) })) };
      if (post) await api.put(`/api/hr/job-posts/${post.id}`, body); else await api.post('/api/hr/job-posts', body);
      toast('İlan kaydedildi');
      done();
    } }],
  });
}

// Adayı ilana bağlama penceresi (Aday Havuzu'ndan çağrılır)
export async function linkPostModal(e, done) {
  const posts = await api.get('/api/hr/job-posts');
  const sel = selectInput(posts.map(p => [p.id, `${p.title} (${p.status_label})`]), { all: 'İlana bağlı değil', value: e.job_post_id || '' });
  modal({
    title: `${e.name} · İlan`,
    body: h('div', null, posts.length ? field('Başvurduğu ilan', sel) : h('p', { class: 'muted' }, 'Henüz kayıtlı ilan yok. Önce İlan Yönetimi bölümünden ilanı ekleyin.')),
    actions: [{ label: 'Vazgeç' }, posts.length ? { label: 'Kaydet', class: 'primary', onClick: async () => {
      await api.post(`/api/hr/employees/${e.id}/job-post`, { job_post_id: sel.value ? Number(sel.value) : null });
      toast('Kaydedildi'); done?.();
    } } : null].filter(Boolean),
  });
}

// ---------- İlan listesi
// m: İK meta; openPool(postId): Aday Havuzu'nu o ilana süzülmüş açar; refresh(): aday listesini yeniler (içeri alımdan sonra)
export function jobPostsView({ m, openPool, refresh }) {
  const root = h('div', { class: 'jp' });
  const q = h('input', { class: 'input', type: 'search', placeholder: 'İlan ara…', style: { width: '200px' } });
  const st = selectInput(Object.entries(m.job_statuses), { all: 'Durum: Tümü' });
  const pl = selectInput(m.job_platforms.map(p => [p, p]), { all: 'Platform: Tümü' });
  const count = h('span', { class: 'muted', style: { fontSize: '12.5px' } });
  const list = h('div', { class: 'jp-list' });
  let posts = [];
  const load = async () => { posts = await api.get('/api/hr/job-posts'); draw(); };
  const setStatus = async (p, status) => {
    await api.put(`/api/hr/job-posts/${p.id}`, { title: p.title, position: p.position, department: p.department, location: p.location, description: p.description, status,
      channels: p.channels.map(c => ({ id: c.id, platform: c.platform, url: c.url, ref_no: c.ref_no, published_at: c.published_at, expires_at: c.expires_at, applicants: c.applicants })) });
    toast(status === 'KAPALI' ? 'İlan kapatıldı' : 'İlan yeniden açıldı');
    load();
  };
  const remove = p => modal({
    title: 'İlanı Sil', body: h('p', null, t('“{title}” kaydı silinsin mi? (Platformdaki ilan bundan etkilenmez.)', { title: p.title })),
    actions: [{ label: 'Vazgeç' }, { label: 'Sil', class: 'danger', onClick: async () => { await api.del(`/api/hr/job-posts/${p.id}`); toast('İlan silindi'); load(); } }],
  });
  const stages = Object.entries(m.app_stages || {});
  const card = p => {
    const c = p.counts;
    const platApplicants = p.channels.reduce((a, ch) => a + (ch.applicants || 0), 0);
    const gap = platApplicants > c.total ? platApplicants - c.total : 0;
    return h('div', { class: `jp-card ${p.status === 'KAPALI' ? 'closed' : ''}` },
      h('div', { class: 'jp-top' },
        h('div', { class: 'jp-title' }, h('b', null, p.title), h('span', { class: `badge ${STATUS_CLS[p.status] || 'gray'}` }, p.status_label),
          h('small', null, [p.position && p.position !== p.title ? p.position : null, p.department, p.location].filter(Boolean).join(' · '))),
        h('div', { class: 'jp-acts' },
          p.status !== 'KAPALI' ? h('button', { class: 'btn primary sm', type: 'button', title: 'Platformdan indirilen CV’leri toplu al', onclick: () => cvUploadModal(m, { post: p, done: r => { load(); if (r.added) refresh?.(); } }) }, '↓ İçeri Al') : null,
          h('button', { class: 'btn sm', type: 'button', disabled: !c.total, onclick: () => openPool(p.id) }, t('Adayları Gör ({n})', { n: c.total })),
          h('button', { class: 'btn sm', type: 'button', onclick: () => postForm(m, p, load) }, 'Düzenle'),
          p.status === 'KAPALI' ? h('button', { class: 'btn sm', type: 'button', onclick: () => setStatus(p, 'YAYINDA') }, 'Yeniden Aç')
            : h('button', { class: 'btn sm', type: 'button', onclick: () => setStatus(p, 'KAPALI') }, 'Kapat'),
          !c.total ? h('button', { class: 'btn sm', type: 'button', onclick: () => remove(p) }, 'Sil') : null)),
      h('div', { class: 'jp-chans' }, p.channels.length ? p.channels.map(ch => {
        const s = p.status === 'KAPALI' ? null : channelState(ch);
        return h('div', { class: `jp-chan ${PLAT_CLS[ch.platform] || ''}` },
          h('b', null, ch.platform),
          ch.url ? h('a', { href: ch.url, target: '_blank', rel: 'noopener noreferrer' }, 'İlanı aç ↗') : h('small', { class: 'muted' }, 'bağlantı yok'),
          ch.ref_no ? h('small', null, `No: ${ch.ref_no}`) : null,
          h('small', null, [ch.published_at ? `Yayın ${fmtDate(ch.published_at)}` : null, ch.expires_at ? `Bitiş ${fmtDate(ch.expires_at)}` : null].filter(Boolean).join(' · ') || 'tarih girilmemiş'),
          s ? h('span', { class: `badge ${s[0]}` }, s[1]) : null,
          h('small', null, [ch.applicants != null ? t('platformda {n} başvuru', { n: ch.applicants }) : null, t('içeri alınan {n}', { n: ch.imported || 0 }),
            ch.last_import_at ? `son alım ${fmtDate(ch.last_import_at)}` : null].filter(Boolean).join(' · ')));
      }) : h('small', { class: 'muted' }, 'Platform eklenmemiş — “Düzenle” ile yayınlandığı platformları girin.')),
      h('div', { class: 'jp-stats' },
        h('span', { class: 'jp-stat' }, 'Toplam aday', h('b', null, String(c.total))),
        stages.map(([k, label]) => h('span', { class: `cand-stagetag st-${k}` }, `${label} ${c.stages[k] || 0}`)),
        c.rejected ? h('span', { class: 'jp-stat' }, 'Reddedilen', h('b', null, String(c.rejected))) : null,
        c.hired ? h('span', { class: 'jp-stat ok' }, 'İşe alınan', h('b', null, String(c.hired))) : null,
        gap ? h('span', { class: 'badge yellow', title: 'Platformda görünen başvuru sayısı, buraya alınan adaylardan fazla' }, t('{n} başvuru içeri alınmamış', { n: gap })) : null));
  };
  const draw = () => {
    const rows = posts.filter(p => (!st.value || p.status === st.value) && (!pl.value || p.channels.some(c => c.platform === pl.value))
      && matches(q.value, p.title, p.position, p.department, p.location, ...p.channels.map(c => c.ref_no)));
    count.textContent = t('{n} ilan', { n: rows.length });
    clear(list, rows.length ? rows.map(card) : h('div', { class: 'cand-empty' }, posts.length ? 'Süzgece uyan ilan yok' : 'Henüz kayıtlı ilan yok. “+ Yeni İlan” ile platformlarda açtığınız ilanları ekleyin.'));
  };
  for (const el of [q, st, pl]) el.addEventListener(el === q ? 'input' : 'change', draw);
  clear(root,
    h('div', { class: 'filters' }, st, pl, q, h('span', { class: 'spacer' }), count,
      h('button', { class: 'btn primary', type: 'button', onclick: () => postForm(m, null, load) }, '+ Yeni İlan')),
    h('div', { class: 'jp-note' }, h('b', null, 'Platform bağlantısı: '), API_NOTE),
    list);
  load();
  return root;
}
