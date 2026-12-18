// İK › Aday puanı: adayın, bağlı olduğu ilana göre yapay zekâ uygunluk puanı (0–100).
// aiTag: liste rozeti · aiBox: aday panelindeki gerekçe kutusu · aiScoreModal: toplu puanlama · SORTS / sorter: aday sıralaması.
import { api } from '../api.js';
import { clear, fmtDateTime, h, modal, t, toast } from '../ui.js';

const cls = s => (s >= 75 ? 'hi' : s >= 50 ? 'mid' : 'lo');
export const aiTag = s => (s == null ? null : h('span', { class: `ai-score ${cls(s)}`, title: `AI puanı (ilana uygunluk): ${s} / 100` }, 'AI ', String(s)));

// Aday sıralaması (Aday Havuzu ve İlan Yönetimi › Bağlı Adaylar). Puanı olmayanlar puan sıralamasında sona düşer.
export const SORTS = [['new', 'Sırala: Başvuru tarihi (yeni → eski)'], ['old', 'Sırala: Başvuru tarihi (eski → yeni)'], ['ai', 'Sırala: AI puanı (yüksek → düşük)'],
  ['iv', 'Sırala: Mülakat puanı (yüksek → düşük)'], ['stage', 'Sırala: Aşama (ileri → geri)'], ['name', 'Sırala: Ad (A → Z)']];
export function sorter(key, stageIx = () => 0) {
  const when = e => e.applied_at || e.created_at || '';
  const newest = (a, b) => when(b).localeCompare(when(a)) || b.id - a.id;
  const desc = f => (a, b) => (f(a) == null) - (f(b) == null) || (f(b) ?? 0) - (f(a) ?? 0) || newest(a, b);
  return { new: newest, old: (a, b) => -newest(a, b), ai: desc(e => e.ai_score), iv: desc(e => e.iv_score),
    stage: (a, b) => stageIx(b) - stageIx(a) || newest(a, b), name: (a, b) => a.name.localeCompare(b.name, 'tr') }[key] || newest;
}

const MARK = { yes: ['✓', 'Karşılıyor'], partial: ['◐', 'Kısmen'], no: ['✕', 'Karşılamıyor'], unknown: ['?', 'Özette bilgi yok'] };
const score1 = (e, refresh = false) => api.post(`/api/hr/employees/${e.id}/ai-score`, { refresh });

// Aday panelindeki kutu. e: aday ayrıntısı (e.ai, e.job_post_id); again(): paneli yeniler.
export function aiBox(e, again) {
  if (!e.job_post_id || (e.status !== 'BASVURU' && e.status !== 'REDDEDILDI')) return null;
  const run = async (btn, refresh) => {
    btn.disabled = true; btn.textContent = 'Puanlanıyor…';
    try { const r = await score1(e, refresh); toast(t('AI puanı: {s} / 100', { s: r.score })); again?.(true); }
    catch (err) { toast(err.message, 'err'); btn.disabled = false; btn.textContent = refresh ? 'Yeniden Puanla' : 'AI ile Puanla'; }
  };
  const a = e.ai;
  if (!a) return h('div', { class: 'ai-box empty' }, h('b', null, 'AI puanı yok'), h('span', null, 'Adayın özeti, bağlı olduğu ilanın metniyle karşılaştırılıp 0–100 puanlanır.'),
    h('button', { class: 'btn sm primary', type: 'button', onclick: ev => run(ev.currentTarget, false) }, 'AI ile Puanla'));
  const d = a.data || {};
  const list = (title, rows, c) => rows?.length ? h('div', { class: `ai-col ${c}` }, h('small', null, title), h('ul', null, rows.map(x => h('li', null, x)))) : null;
  return h('details', { class: `ai-box ${cls(a.score)}`, open: a.stale ? true : null },
    h('summary', null, h('b', { class: `ai-big ${cls(a.score)}` }, String(a.score), h('small', null, ' / 100')),
      h('span', { class: 'ai-sum' }, h('b', null, 'AI puanı', a.post_title ? ` · ${a.post_title}` : ''), h('span', null, d.summary || '')),
      a.stale ? h('span', { class: 'badge yellow', title: 'Puan verildikten sonra ilan metni ya da Aday Özeti değişti' }, 'Güncel değil') : null,
      h('span', { class: 'ai-more' }, 'Gerekçe ▾')),
    h('div', { class: 'ai-body' },
      d.criteria?.length ? h('div', { class: 'ai-crit' }, d.criteria.map(c => h('div', { class: `ai-cr ${c.met}` },
        h('i', { title: MARK[c.met]?.[1] }, MARK[c.met]?.[0] || '?'), h('b', null, c.name), h('span', null, c.note || MARK[c.met]?.[1] || '')))) : null,
      h('div', { class: 'ai-cols' }, list('Güçlü yönler', d.strengths, 'ok'), list('Eksik / belirsiz', d.gaps, 'gap'), list('Mülakatta netleştirin', d.questions, 'q')),
      h('div', { class: 'ai-foot' },
        h('small', { class: 'muted' }, `Yapay zekâ ön değerlendirmesidir; yalnız Aday Özeti'ndeki mesleki bilgilere dayanır, adayın beyanını doğrulamaz ve karar yerine geçmez. ${fmtDateTime(a.created_at)}${a.by_name ? ` · ${a.by_name}` : ''}`),
        h('button', { class: 'btn sm', type: 'button', onclick: ev => run(ev.currentTarget, true) }, 'Yeniden Puanla'))));
}

// Toplu puanlama. cands: aday listesi satırları (job_post_id, ai_score, has_profile); done(): en az bir puan yazıldıysa çağrılır.
export function aiScoreModal(cands, { title = 'AI ile Puanla', done } = {}) {
  const live = cands.filter(e => e.status === 'BASVURU' || e.status === 'REDDEDILDI');
  const linked = live.filter(e => e.job_post_id), unlinked = live.length - linked.length;
  const missing = linked.filter(e => e.ai_score == null);
  const all = h('input', { type: 'checkbox' });
  const prog = h('div', { class: 'ai-prog' }), bar = h('div', { class: 'ai-bar' }, h('i')), log = h('div', { class: 'cv-up-log' });
  let busy = false, stop = false, wrote = 0;
  const target = () => (all.checked ? linked : missing);
  const info = () => { prog.textContent = t('{n} aday puanlanacak', { n: target().length }); };
  all.addEventListener('change', info); info();
  const run = async () => {
    if (busy) { stop = true; return true; }
    const todo = target();
    if (!todo.length) { toast(linked.length ? 'Puanlanacak aday yok; hepsinin puanı var' : 'İlana bağlı aday yok', 'err'); return true; }
    busy = true; stop = false; all.disabled = true; clear(log);
    let i = 0, ok = 0, fail = 0;
    const tick = () => { prog.textContent = t('{d} / {n} puanlandı', { d: ok + fail, n: todo.length }) + (fail ? t(' · {f} hata', { f: fail }) : ''); bar.firstChild.style.width = `${Math.round((ok + fail) / todo.length * 100)}%`; };
    tick();
    const worker = async () => {
      while (i < todo.length && !stop) {
        const e = todo[i++];
        try { const r = await score1(e, all.checked); e.ai_score = r.score; ok++; if (!r.cached) wrote++; }
        catch (err) { fail++; log.appendChild(h('div', { class: 'cv-up-row err' }, h('b', null, e.name), h('span', null, err.message))); if (/anahtarı|yoğun/.test(err.message)) stop = true; }
        tick();
      }
    };
    await Promise.all([worker(), worker(), worker()]);   // üç aday aynı anda
    busy = false; all.disabled = false;
    prog.textContent = (stop && ok + fail < todo.length ? 'Durduruldu: ' : 'Bitti: ') + t('{d} aday puanlandı', { d: ok }) + (fail ? t(' · {f} hata', { f: fail }) : '');
    if (ok) toast(t('{n} aday puanlandı', { n: ok }));
    return true;   // pencere açık kalır: sonuç görünsün
  };
  modal({
    title,
    body: h('div', null,
      h('p', { class: 'small muted', style: { marginTop: 0 } }, 'Her adayın Aday Özeti, bağlı olduğu ilanın metniyle yapay zekâ tarafından karşılaştırılır ve 0–100 arası uygunluk puanı ile gerekçesi kaydedilir. '
        + 'Modele yalnız mesleki bilgiler gider (eğitim, deneyim, yetkinlik, belge, dil); ad, iletişim, doğum tarihi, medeni durum ve fotoğraf gönderilmez. Puan ön eleme içindir, karar yerine geçmez.'),
      h('div', { class: 'ai-counts' }, h('span', null, 'İlana bağlı', h('b', null, String(linked.length))), h('span', null, 'Puanı olan', h('b', null, String(linked.length - missing.length))),
        h('span', null, 'Puansız', h('b', null, String(missing.length))), unlinked ? h('span', { class: 'warn', title: 'İlana bağlı olmayan aday puanlanamaz; adayı açıp “İlana Bağla” ile ilanını seçin' }, 'İlana bağlı değil', h('b', null, String(unlinked))) : null),
      h('label', { class: 'ai-all' }, all, ' Puanı olanları da yeniden puanla'), prog, bar, log),
    actions: [{ label: 'Kapat' }, { label: 'Puanla / Durdur', class: 'primary', onClick: run }],
    onClose: () => { stop = true; if (wrote) done?.(); },
  });
}
