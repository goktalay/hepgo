// İK › İlan Yönetimi: Kariyer.net, Eleman Online, LinkedIn vb. platformlarda açılan iş ilanlarının kaydı ve "İçeri Al".
// Bu platformların işverenlere açık bir API'si yok: ilan açma/kapama ve başvuru çekme platformdan kendiliğinden yapılamaz.
// "İçeri Al", platformun işveren panelinden indirilen CV'leri toplu alır; her CV okunur ve aday ilana bağlı olarak
// Aday Havuzu'na eklenir (aynı aday ikinci kez açılmaz; var olan kayıt ilana bağlanır).
import { api, upload } from '../api.js';
import { clear, field, fmtDate, h, matches, modal, pref, selectInput, setPref, t, toast } from '../ui.js';
import { SORTS, aiScoreModal, aiTag, sorter } from './hr_aiscore.js';
import { scoreTag } from './hr_interviews.js';
import { candidateAvatar } from './hr_profile.js';

const pad = n => String(n).padStart(2, '0');
const today = () => { const d = new Date(); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const daysTo = iso => Math.round((new Date(`${iso}T00:00`) - new Date(`${today()}T00:00`)) / 86400000);
const STATUS_CLS = { YAYINDA: 'green', TASLAK: 'yellow', KAPALI: 'gray' };
const PLAT_CLS = { 'Kariyer.net': 'kn', 'Eleman Online': 'eo', LinkedIn: 'li' };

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
  const salary = h('input', { class: 'input', value: v.salary || '', maxlength: 120, placeholder: 'ör. ₺40.000 - ₺50.000 (net, aylık)' });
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
      h('div', { class: 'jp-form' }, field('İlan başlığı *', title), field('Pozisyon', position), field('Birim', department), field('Yer', loc), field('Maaş', salary), field('Durum', status)),
      field('Açıklama', desc),
      h('div', { class: 'jp-chhead' }, h('b', null, 'Yayınlandığı platformlar'), h('button', { class: 'btn sm', type: 'button', onclick: () => addRow() }, '+ Platform ekle')),
      rows,
      h('p', { class: 'small muted' }, '“Başvuru sayısı” işveren panelinde gördüğünüz sayıdır; içeri alınanlarla karşılaştırmak için elle girilir.')),
    actions: [{ label: 'Vazgeç' }, { label: 'Kaydet', class: 'primary', onClick: async () => {
      const body = { title: title.value, position: position.value, department: department.value, location: loc.value, salary: salary.value, description: desc.value, status: status.value,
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

// ---------- İlan listesi: Aday Havuzu ile aynı düzen: solda ilanlar, sağda seçilen ilanın ayrıntısı ve ilana bağlı adaylar.
// m: İK meta; people: tüm personel/aday listesi (job_post_id ile); openCandidate(e): adayı Aday Havuzu'nda açar;
// refresh(): aday listesini yeniler (içeri alımdan sonra); ui: süzgeçlerin ve “+ Yeni İlan” düğmesinin yerleşeceği üst satır öğeleri
// ({ bar, count, addBtn }); verilmezse kendi satırını kurar.
export function jobPostsView({ m, people = [], openCandidate, refresh, ui = null }) {
  const root = h('div', { class: 'jp' });
  const q = h('input', { class: 'input', type: 'search', placeholder: 'İlan ara…', style: { width: '200px' } });
  const st = selectInput(Object.entries(m.job_statuses), { all: 'Durum: Tümü' });
  const pl = selectInput(m.job_platforms.map(p => [p, p]), { all: 'Platform: Tümü' });
  const count = ui?.count || h('span', { class: 'muted', style: { fontSize: '12.5px' } });
  const side = h('div', { class: 'cand-list' }), panel = h('div', { class: 'cand-panel' });
  let posts = [], sel = Number(pref('hr.jp.sel', 0)) || null;
  const load = async () => { posts = await api.get('/api/hr/job-posts'); draw(); };
  const bodyOf = (p, over = {}) => ({ title: p.title, position: p.position, department: p.department, location: p.location, salary: p.salary, description: p.description, status: p.status,
    channels: p.channels.map(c => ({ id: c.id, platform: c.platform, url: c.url, ref_no: c.ref_no, published_at: c.published_at, expires_at: c.expires_at, applicants: c.applicants })), ...over });
  const setStatus = async (p, status) => {
    await api.put(`/api/hr/job-posts/${p.id}`, bodyOf(p, { status }));
    toast(status === 'KAPALI' ? 'İlan kapatıldı' : 'İlan yeniden açıldı');
    load();
  };
  const remove = p => modal({
    title: 'İlanı Sil', body: h('p', null, t('“{title}” kaydı silinsin mi? (Platformdaki ilan bundan etkilenmez.)', { title: p.title })),
    actions: [{ label: 'Vazgeç' }, { label: 'Sil', class: 'danger', onClick: async () => { await api.del(`/api/hr/job-posts/${p.id}`); toast('İlan silindi'); load(); } }],
  });
  const stages = Object.entries(m.app_stages || {});
  const candState = e => e.status === 'BASVURU' ? h('em', { class: `cand-stagetag st-${e.app_stage || 'BASVURU'}` }, (m.app_stages || {})[e.app_stage] || 'Başvuru')
    : e.status === 'REDDEDILDI' ? h('span', { class: 'badge red' }, 'Reddedildi') : h('span', { class: 'badge green' }, 'İşe alındı');
  const rank = e => e.status === 'BASVURU' ? 0 : e.status === 'REDDEDILDI' ? 2 : 1;
  const stageIx = e => Math.max(0, stages.findIndex(([k]) => k === e.app_stage));
  const sortSel = selectInput(SORTS, { all: null, value: pref('hr.jp.sort', 'new') });
  sortSel.addEventListener('change', () => { setPref('hr.jp.sort', sortSel.value); open(sel); });
  const candidatesOf = p => people.filter(e => e.job_post_id === p.id)
    .sort((a, b) => rank(a) - rank(b) || sorter(sortSel.value, stageIx)(a, b));   // bekleyenler önce, sonra seçilen sıralama
  const info = (label, value, cls = '') => h('div', { class: `jp-inf ${cls}` }, h('small', null, label), h('b', null, value || '—'));
  const detail = p => {
    const c = p.counts, cands = candidatesOf(p);
    const platApplicants = p.channels.reduce((a, ch) => a + (ch.applicants || 0), 0);
    const gap = platApplicants > c.total ? platApplicants - c.total : 0;
    return h('div', { class: 'jp-detail' },
      h('div', { class: `jp-card ${p.status === 'KAPALI' ? 'closed' : ''}` },
        h('div', { class: 'jp-top' },
          h('div', { class: 'jp-title' }, h('b', null, p.title), h('span', { class: `badge ${STATUS_CLS[p.status] || 'gray'}` }, p.status_label)),
          h('div', { class: 'jp-acts' },
            p.status !== 'KAPALI' ? h('button', { class: 'btn primary sm', type: 'button', title: 'Platformdan indirilen CV’leri toplu al', onclick: () => cvUploadModal(m, { post: p, done: r => { if (r.added || r.dup) refresh?.(); else load(); } }) }, '↓ İçeri Al') : null,
            h('button', { class: 'btn sm', type: 'button', onclick: () => postForm(m, p, load) }, 'Düzenle'),
            p.status === 'KAPALI' ? h('button', { class: 'btn sm', type: 'button', onclick: () => setStatus(p, 'YAYINDA') }, 'Yeniden Aç')
              : h('button', { class: 'btn sm', type: 'button', onclick: () => setStatus(p, 'KAPALI') }, 'Kapat'),
            !c.total ? h('button', { class: 'btn sm', type: 'button', onclick: () => remove(p) }, 'Sil') : null)),
        h('div', { class: 'jp-infos' }, info('Maaş', p.salary, 'sal'), info('Yer', p.location), info('Birim', p.department),
          info('Pozisyon', p.position || p.title), p.closed_at ? info('Kapanış', fmtDate(p.closed_at)) : null),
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
          gap ? h('span', { class: 'badge yellow', title: 'Platformda görünen başvuru sayısı, buraya alınan adaylardan fazla' }, t('{n} başvuru içeri alınmamış', { n: gap })) : null),
        p.description ? h('details', { class: 'jp-desc' }, h('summary', null, 'İlan metni'), h('div', null, p.description)) : null),
      h('div', { class: 'jp-cands' },
        h('div', { class: 'jp-cands-h' }, h('b', null, t('Bağlı Adaylar ({n})', { n: cands.length })), h('span', { class: 'spacer' }), cands.length ? sortSel : null,
          cands.length ? h('button', { class: 'btn sm primary', type: 'button', title: 'Bu ilana bağlı adayları ilan metnine göre yapay zekâ ile puanla',
            onclick: () => aiScoreModal(cands, { title: `AI ile Puanla · ${p.title}`, done: () => refresh?.() }) }, '✦ AI ile Puanla') : null),
        cands.length ? h('div', { class: 'jp-candlist' }, cands.map(e => h('button', { type: 'button', class: `cand-item st-${e.app_stage || 'BASVURU'}`, title: e.status === 'BASVURU' || e.status === 'REDDEDILDI' ? 'Aday Havuzu’nda aç' : 'Personel kaydını aç',
          onclick: () => openCandidate?.(e) },
          candidateAvatar(e),
          h('span', { class: 'cand-item-t' }, h('b', null, e.name), h('small', null, e.profile_headline || e.position || e.email || '—'),
            h('span', { class: 'cand-item-m' }, candState(e), fmtDate(e.applied_at || e.created_at), aiTag(e.ai_score), scoreTag(e.iv_score), e.cv_file ? h('i', null, 'CV') : null,
              e.source && e.source !== 'Doğrudan başvuru' ? h('i', null, e.source) : null)))))
          : h('div', { class: 'cand-empty' }, p.status === 'KAPALI' ? 'Bu ilana bağlı aday yok. Aday Havuzu’nda adayı açıp “İlana Bağla” ile bu ilana bağlayabilirsiniz.'
            : 'Bu ilana bağlı aday yok. “İçeri Al” ile platformdan indirdiğiniz CV’leri alın ya da Aday Havuzu’nda adayı “İlana Bağla” ile bağlayın.')));
  };
  const open = id => {
    sel = id; setPref('hr.jp.sel', id);
    for (const el of side.children) el.classList?.toggle('on', Number(el.dataset.id) === id);
    const p = posts.find(x => x.id === id);
    clear(panel, p ? detail(p) : null);
  };
  const draw = () => {
    const rows = posts.filter(p => (!st.value || p.status === st.value) && (!pl.value || p.channels.some(c => c.platform === pl.value))
      && matches(q.value, p.title, p.position, p.department, p.location, p.salary, ...p.channels.map(c => c.ref_no)));
    count.textContent = t('{n} ilan', { n: rows.length });
    if (!rows.length) {
      clear(panel);
      return clear(side, h('div', { class: 'cand-empty' }, posts.length ? 'Süzgece uyan ilan yok' : 'Henüz kayıtlı ilan yok. “+ Yeni İlan” ile platformlarda açtığınız ilanları ekleyin.'));
    }
    clear(side, rows.map(p => h('button', { type: 'button', class: `cand-item jp-item ${p.status === 'KAPALI' ? 'closed' : ''}`, 'data-id': p.id,
      onclick: () => { open(p.id); if (window.innerWidth < 1000) panel.scrollIntoView({ behavior: 'smooth' }); } },
      h('span', { class: 'cand-item-t' }, h('b', null, p.title),
        h('small', null, [p.location, p.department].filter(Boolean).join(' · ') || '—'),
        h('span', { class: 'jp-item-sal' }, h('small', null, 'Maaş'), p.salary || '—'),
        h('span', { class: 'cand-item-m' }, h('span', { class: `badge ${STATUS_CLS[p.status] || 'gray'}` }, p.status_label),
          h('u', null, t('{n} aday', { n: p.counts.total })), [...new Set(p.channels.map(c => c.platform))].map(x => h('i', null, x)))))));
    if (!rows.some(p => p.id === sel)) sel = rows[0].id;
    open(sel);
  };
  for (const el of [q, st, pl]) el.addEventListener(el === q ? 'input' : 'change', draw);
  const newPost = () => postForm(m, null, load);
  if (ui) { clear(ui.bar, st, pl, q); ui.addBtn.onclick = newPost; }
  clear(root,
    ui ? null : h('div', { class: 'filters' }, st, pl, q, h('span', { class: 'spacer' }), count,
      h('button', { class: 'btn primary', type: 'button', onclick: newPost }, '+ Yeni İlan')),
    h('div', { class: 'cand-layout' }, side, panel));
  load();
  return root;
}
