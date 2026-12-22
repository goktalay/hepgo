// İK › Mülakatlar: mülakat planlama formu (gün içi doluluk + katılımcı seçimi) ve Görüşme Takvimi (gün / hafta / ay / yıl).
// Aday bir mülakat aşamasına (İK, Teknik, İdari, Yönetim) geçirilirken aynı form kullanılır; takvim planlı mülakatları gösterir.
import { api } from '../api.js';
import { clear, field, fmtDate, fmtDateTime, h, modal, multiSelect, pageHead, pref, segmented, setPref, t, toast, toastError } from '../ui.js';

export const INTERVIEW_STAGES = ['IK', 'TEKNIK', 'IDARI', 'YONETIM'];
const STAGE_SHORT = { IK: 'İK', TEKNIK: 'Teknik', IDARI: 'İdari', YONETIM: 'Yönetim' };
const DAY_START = 8, DAY_END = 20;                    // takvim ve saat seçimi 08:00–20:00
const DOW = ['Pzt', 'Sal', 'Çar', 'Per', 'Cum', 'Cmt', 'Paz'];
const MONTHS = ['Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık'];
const pad = n => String(n).padStart(2, '0');
const iso = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
const parse = s => { const [y, m, d] = s.slice(0, 10).split('-').map(Number); return new Date(y, m - 1, d); };
const addDays = (d, n) => new Date(d.getFullYear(), d.getMonth(), d.getDate() + n);
const monday = d => addDays(d, -((d.getDay() + 6) % 7));
const mins = hm => Number(hm.slice(0, 2)) * 60 + Number(hm.slice(3, 5));
const hm = m => `${pad(Math.floor(m / 60))}:${pad(m % 60)}`;
const timeOf = s => s.slice(11, 16);
const dowOf = d => DOW[(d.getDay() + 6) % 7];
export const whenText = iv => `${fmtDate(iv.start_at)} ${dowOf(parse(iv.start_at))} ${timeOf(iv.start_at)}–${timeOf(iv.end_at)}`;

// ---------- Planlama formu
// staff: [{id, name, title}] (aktif personel). init: düzenlenen mülakat (yeniden planlama) ya da boş.
function interviewFields(staff, init = {}, { stages: stageOpts = [], preset = [] } = {}) {
  // mülakat tipleri: bir ya da birden çok (en az 1)
  const picked = new Set((init.stages || preset || []).filter(k => stageOpts.some(s => s[0] === k)));
  const typeBox = h('div', { class: 'iv-types' });
  const drawTypes = () => clear(typeBox, stageOpts.map(([k, label]) => h('button', { type: 'button', class: `cand-stagechip st-${k} ${picked.has(k) ? 'on' : 'off'}`, 'aria-pressed': picked.has(k),
    onclick: () => { if (picked.has(k)) picked.delete(k); else picked.add(k); drawTypes(); } }, picked.has(k) ? '✓ ' : '', label)));
  drawTypes();
  const tomorrow = addDays(new Date(), 1);
  const date = h('input', { class: 'input', type: 'date', value: init.start_at ? init.start_at.slice(0, 10) : iso(tomorrow) });
  const time = h('input', { class: 'input', type: 'time', step: 300, value: init.start_at ? timeOf(init.start_at) : '' });
  const dur = h('select', { class: 'input' }, [30, 45, 60, 90, 120, 180].map(n => h('option', { value: n }, n < 60 ? `${n} dakika` : n % 60 ? `${Math.floor(n / 60)} saat ${n % 60} dk` : `${n / 60} saat`)));
  dur.value = init.start_at ? String(mins(timeOf(init.end_at)) - mins(timeOf(init.start_at))) : '60';
  if (!dur.value) dur.value = '60';
  let who = (init.attendees || []).map(a => a.id);
  const chips = h('div', { class: 'iv-who' });
  const drawChips = () => clear(chips, who.length ? who.map(id => h('span', null, staff.find(s => s.id === id)?.name || `#${id}`)) : h('small', { class: 'muted' }, 'Henüz katılımcı seçilmedi'));
  const ms = multiSelect('Katılımcılar', staff.map(s => [s.id, s.name, s.title || '']), who, v => { who = v; drawChips(); drawSlots(); });
  const loc = h('input', { class: 'input', placeholder: 'ör. Toplantı Odası 2 / çevrim içi', value: init.location || '' });
  const note = h('textarea', { class: 'input', rows: 2, placeholder: 'Mülakatla ilgili not (isteğe bağlı)' }, init.note || '');
  const slots = h('div', { class: 'iv-slots' }), dayList = h('div', { class: 'iv-daylist' });
  let dayIvs = [], token = 0;
  // seçilen saat + süre, verilen mülakatla kesişiyor mu
  const overlaps = (iv, start, len) => mins(timeOf(iv.start_at)) < start + len && mins(timeOf(iv.end_at)) > start;
  const conflictOf = (start, len) => dayIvs.find(iv => iv.id !== init.id && overlaps(iv, start, len)
    && (iv.employee_id === init.employee_id || iv.attendees.some(a => who.includes(a.id))));
  function drawSlots() {
    const len = Number(dur.value), sel = time.value ? mins(time.value) : null;
    const btns = [];
    for (let m = DAY_START * 60; m + 30 <= DAY_END * 60; m += 30) {
      const others = dayIvs.filter(iv => iv.id !== init.id && overlaps(iv, m, 30));
      const bad = conflictOf(m, len), late = m + len > DAY_END * 60 + 240;
      btns.push(h('button', { type: 'button', disabled: Boolean(bad) || late,
        class: `iv-slot ${bad ? 'bad' : others.length ? 'busy' : ''} ${sel === m ? 'on' : ''}`,
        title: bad ? `Çakışma: ${bad.candidate} · ${bad.stage_label} (${timeOf(bad.start_at)}–${timeOf(bad.end_at)})`
          : others.length ? `Bu saatte ${others.length} mülakat var: ${others.map(o => `${o.candidate} (${o.attendees.map(a => a.name).join(', ')})`).join(' · ')}` : 'Boş',
        onclick: () => { time.value = hm(m); drawSlots(); } }, hm(m)));
    }
    clear(slots, btns);
    const c = sel != null ? conflictOf(sel, len) : null;
    warn.textContent = c ? `Seçilen saat çakışıyor: ${c.candidate} · ${c.stage_label} ${timeOf(c.start_at)}–${timeOf(c.end_at)}` : '';
    clear(dayList, dayIvs.filter(iv => iv.id !== init.id).length
      ? dayIvs.filter(iv => iv.id !== init.id).map(iv => h('div', { class: `iv-dayrow st-${iv.stage}` }, h('b', null, `${timeOf(iv.start_at)}–${timeOf(iv.end_at)}`),
        h('em', { class: `cand-stagetag st-${iv.stage}` }, iv.stage_label), h('span', null, iv.candidate), h('small', null, iv.attendees.map(a => a.name).join(', '))))
      : h('small', { class: 'muted' }, 'Bu gün için planlı başka mülakat yok.'));
  }
  const warn = h('div', { class: 'iv-warn' });
  async function loadDay() {
    if (!date.value) return;
    const my = ++token;
    try {
      const rows = await api.get(`/api/hr/interviews?start=${date.value}&end=${iso(addDays(parse(date.value), 1))}`);
      if (my === token) { dayIvs = rows; drawSlots(); }
    } catch (err) { if (my === token) { dayIvs = []; drawSlots(); } }
  }
  date.addEventListener('change', loadDay);
  time.addEventListener('change', drawSlots);
  dur.addEventListener('change', drawSlots);
  drawChips(); drawSlots(); loadDay();
  const el = h('div', { class: 'iv-form' },
    stageOpts.length ? field('Mülakat tipi * (bir ya da birden çok seçilebilir)', typeBox) : null,
    h('div', { class: 'iv-row' }, field('Tarih *', date), field('Saat *', time), field('Süre', dur)),
    h('div', { class: 'iv-legend' }, h('span', null, h('i', { class: 'iv-slot' }), 'Boş'), h('span', null, h('i', { class: 'iv-slot busy' }), 'Başka mülakat var'),
      h('span', null, h('i', { class: 'iv-slot bad' }), 'Seçilen katılımcı / aday meşgul'), h('span', null, h('i', { class: 'iv-slot on' }), 'Seçilen saat')),
    slots, warn,
    h('div', { class: 'iv-sub' }, 'O günün mülakatları'), dayList,
    field('Mülakata katılacak personel *', h('div', null, ms, chips)), field('Yer', loc), field('Not', note));
  const value = () => {
    if (!date.value || !time.value) throw new Error('Mülakat tarihini ve saatini seçin');
    if (!who.length) throw new Error('Mülakata katılacak en az bir personel seçin');
    const types = stageOpts.map(s => s[0]).filter(k => picked.has(k));
    if (stageOpts.length && !types.length) throw new Error('En az bir mülakat tipi seçin');
    return { start_at: `${date.value}T${time.value.slice(0, 5)}`, duration_min: Number(dur.value), attendee_ids: who, location: loc.value, note: note.value,
      stages: types.length ? types : null };
  };
  return { el, value };
}

// Mülakat Planla (iv yoksa) ya da mevcut mülakatı yeniden planlama. stages: [[key, label]] seçilebilir mülakat tipleri;
// preset: önceden işaretli tipler. Tek mülakat birden çok tipi kapsayabilir; en az bir tip seçilir.
export function interviewPlanModal({ candidate, stages = [], preset = [], staff, iv, done }) {
  const f = interviewFields(staff, iv ? { ...iv } : { employee_id: candidate.id }, { stages, preset });
  modal({
    title: t('{name} · Mülakat Planla', { name: candidate.name }), wide: true,
    body: h('div', null, h('p', { class: 'small muted', style: { marginTop: 0 } },
      'Tek mülakat birden çok tipi kapsayabilir (ör. İK ve Teknik birlikte). En az bir tip seçin; aday, seçilen en ileri tipin aşamasına geçer. '
      + 'Seçilen katılımcılar mülakatı Kişisel › Mülakatlarım bölümünde görür, yorum ve 1–5 puan yazar.'), f.el),
    actions: [{ label: 'Vazgeç' }, { label: iv ? 'Yeniden Planla' : 'Mülakatı Planla', class: 'primary', onClick: async () => {
      if (iv) await api.put(`/api/hr/interviews/${iv.id}`, f.value());
      else await api.post(`/api/hr/employees/${candidate.id}/interviews`, f.value());
      toast('Mülakat planlandı');
      done?.();
    } }],
  });
}

export async function cancelInterview(iv, done) {
  modal({
    title: 'Mülakatı iptal et',
    body: h('p', { style: { margin: 0 } }, t('{name} · {stage} ({when}) iptal edilecek; katılımcıların takviminden ve Mülakatlarım listesinden kalkar. Aday bu mülakatla geldiği aşamadaysa aşaması geri alınır (başka planlı mülakatı yoksa Başvuru’ya döner).', { name: iv.candidate, stage: iv.stage_label, when: whenText(iv) })),
    actions: [{ label: 'Vazgeç' }, { label: 'İptal Et', class: 'danger', onClick: async () => { await api.del(`/api/hr/interviews/${iv.id}`); toast('Mülakat iptal edildi'); done?.(); } }],
  });
}

// ---------- Talep edilen maaş aralığı: herhangi bir görüşmede bir kez girilir; İK ve adayın tüm mülakatlarının katılımcıları görür
const money = v => `₺${Number(v).toLocaleString('tr-TR')}`;
export const salaryText = s => !s ? '' : [[s.min, s.max].filter(v => v != null).map(money).join(' – ') || null, s.note].filter(Boolean).join(' · ');
// save(body) → Promise; done(): kayıttan sonra
export function salaryAskModal({ name, value, save, done }) {
  const v = value || {};
  const lo = h('input', { class: 'input', type: 'number', min: 0, step: 1000, value: v.min ?? '', placeholder: 'ör. 45000' });
  const hi = h('input', { class: 'input', type: 'number', min: 0, step: 1000, value: v.max ?? '', placeholder: 'ör. 55000' });
  const note = h('input', { class: 'input', maxlength: 200, value: v.note || '', placeholder: 'ör. net, aylık · yol ve yemek hariç' });
  const num = el => (el.value.trim() === '' ? null : Math.round(Number(el.value)));
  modal({
    title: t('{name} · Talep Edilen Maaş', { name }),
    body: h('div', null,
      h('p', { class: 'small muted', style: { marginTop: 0 } }, 'Adayın görüşmede söylediği maaş beklentisi. Bir kez girilir; İK ve adayın tüm mülakatlarının katılımcıları görür, gerekirse düzeltebilir.'),
      h('div', { class: 'sal-form' }, field('En az (₺)', lo), field('En çok (₺)', hi)), field('Not', note)),
    actions: [{ label: 'Vazgeç' }, value ? { label: 'Sil', class: 'danger', onClick: async () => { await save({}); toast('Talep edilen maaş silindi'); done?.(); } } : null,
      { label: 'Kaydet', class: 'primary', onClick: async () => {
        const body = { min: num(lo), max: num(hi), note: note.value };
        if (body.min == null && body.max == null && !note.value.trim()) throw new Error('Tutar ya da not girin');
        await save(body); toast('Talep edilen maaş kaydedildi'); done?.();
      } }].filter(Boolean),
  });
}
// Gösterim satırı: değer + kim/ne zaman girdi + Gir/Düzenle düğmesi
export const salaryRow = (s, onEdit, extra = null) => h('div', { class: `sal-ask ${s ? '' : 'none'}` },
  h('small', null, 'Talep edilen maaş aralığı'), h('b', null, s ? salaryText(s) : 'Girilmedi'),
  s ? h('span', null, [s.by_name, s.at ? fmtDateTime(s.at) : null].filter(Boolean).join(' · ')) : extra,
  h('button', { class: 'btn sm', type: 'button', onclick: onEdit }, s ? 'Düzenle' : 'Gir'));

// ---------- Değerlendirme (puan ve yorumlar)
export const scoreTag = (s, title = 'Mülakat puanı') => s == null ? null
  : h('span', { class: `iv-score s${Math.round(s)}`, title: `${title}: ${Number(s).toFixed(1)} / 5` }, '★ ', Number(s).toFixed(1));

// Kim hangi yorumda kaç puan vermiş: mülakat → katılımcı → yorumlar
export function evaluationModal(name, ev) {
  modal({
    title: t('{name} · Mülakat Değerlendirmesi', { name }), wide: true,
    body: h('div', { class: 'iv-eval' },
      h('div', { class: 'iv-eval-top' }, ev.score != null ? h('b', { class: `iv-big s${Math.round(ev.score)}` }, Number(ev.score).toFixed(1), h('small', null, ' / 5')) : h('b', { class: 'iv-big' }, '—'),
        h('div', null, h('div', null, t('{p} değerlendirici · {n} yorum', { p: ev.evaluators, n: ev.count })),
          h('small', { class: 'muted' }, 'Sistem puanı: önce her değerlendiricinin kendi puanlarının ortalaması alınır, sonra değerlendiricilerin ortalaması hesaplanır.'))),
      ev.interviews.map(iv => h('div', { class: 'iv-eval-iv' },
        h('div', { class: 'iv-eval-h' }, iv.stages.map(k => h('em', { class: `cand-stagetag st-${k}` }, STAGE_SHORT[k] || k)), h('b', null, whenText(iv)), scoreTag(iv.score, 'Bu mülakatın puanı')),
        iv.people.map(p => h('div', { class: 'iv-eval-p' },
          h('div', { class: 'iv-eval-ph' }, h('b', null, p.name), p.avg != null ? scoreTag(p.avg, 'Kişinin ortalaması') : h('small', { class: 'muted' }, 'henüz değerlendirme yazmadı')),
          p.comments.map(c => h('div', { class: 'iv-eval-c' }, h('b', { class: `iv-pt s${c.score}` }, `${c.score}/5`), h('p', null, c.comment), h('small', { class: 'muted' }, fmtDateTime(c.created_at))))))))),
    actions: [{ label: 'Kapat' }],
  });
}

// ---------- Kişisel › Mülakatlarım: katılımcısı olduğum mülakatlar; yorum (birkaç satır) + 1–5 puan
export async function renderMyInterviews(view) {
  const rows = await api.get('/api/me/interviews');
  const again = () => renderMyInterviews(view);
  const card = iv => {
    const text = h('textarea', { class: 'input', rows: 3, maxlength: 2000, placeholder: 'Adayla ilgili yorumunuz (birkaç satır)…' });
    let score = 0;
    const pts = h('div', { class: 'iv-pts' });
    const drawPts = () => clear(pts, [1, 2, 3, 4, 5].map(n => h('button', { type: 'button', class: `iv-ptbtn s${n} ${score === n ? 'on' : ''}`, 'aria-pressed': score === n,
      title: ['Çok zayıf', 'Zayıf', 'Orta', 'İyi', 'Çok iyi'][n - 1], onclick: () => { score = n; drawPts(); } }, String(n))));
    drawPts();
    const save = h('button', { class: 'btn primary sm', type: 'button', onclick: async () => {
      try {
        if (!score) throw new Error('1 ile 5 arasında bir puan seçin');
        if (text.value.trim().length < 3) throw new Error('Yorumunuzu yazın');
        save.disabled = true;
        await api.post(`/api/me/interviews/${iv.id}/feedback`, { score, comment: text.value });
        toast('Değerlendirmeniz kaydedildi');
        again();
      } catch (err) { save.disabled = false; toastError(err); }
    } }, iv.my_feedback.length ? 'Yorum Ekle' : 'Değerlendirmeyi Kaydet');
    const del = c => modal({ title: 'Yorumu sil', body: h('p', { style: { margin: 0 } }, 'Bu yorumunuz ve puanı silinsin mi?'),
      actions: [{ label: 'Vazgeç' }, { label: 'Sil', class: 'danger', onClick: async () => { await api.del(`/api/me/interviews/${iv.id}/feedback/${c.id}`); toast('Yorum silindi'); again(); } }] });
    return h('div', { class: `iv-my st-${iv.stage}` },
      h('div', { class: 'iv-my-h' }, h('b', null, iv.candidate), iv.stages.map(k => h('em', { class: `cand-stagetag st-${k}` }, STAGE_SHORT[k] || k)),
        h('span', { class: `badge ${iv.started ? (iv.pending ? 'yellow' : 'green') : 'blue'}` }, iv.started ? (iv.pending ? 'Değerlendirmeniz bekleniyor' : 'Değerlendirildi') : 'Yaklaşan mülakat')),
      h('div', { class: 'iv-my-m' }, h('span', null, h('b', null, 'Zaman: '), whenText(iv)), iv.location ? h('span', null, h('b', null, 'Yer: '), iv.location) : null,
        iv.position ? h('span', null, h('b', null, 'Pozisyon: '), iv.position) : null,
        h('span', null, h('b', null, 'Katılımcılar: '), iv.attendees.map(a => a.name).join(', '))),
      iv.headline ? h('div', { class: 'iv-my-head' }, iv.headline) : null,
      salaryRow(iv.salary_ask, () => salaryAskModal({ name: iv.candidate, value: iv.salary_ask, save: b => api.put(`/api/me/interviews/${iv.id}/salary-ask`, b), done: again })),
      iv.summary ? h('details', { class: 'iv-my-sum' }, h('summary', null, 'Aday özeti'), h('p', null, iv.summary)) : null,
      iv.note ? h('div', { class: 'iv-my-note' }, h('b', null, 'İK notu: '), iv.note) : null,
      iv.my_feedback.length ? h('div', { class: 'iv-my-fb' }, iv.my_feedback.map(c => h('div', { class: 'iv-eval-c' }, h('b', { class: `iv-pt s${c.score}` }, `${c.score}/5`), h('p', null, c.comment),
        h('small', { class: 'muted' }, fmtDateTime(c.created_at)), h('button', { class: 'btn sm', type: 'button', onclick: () => del(c) }, 'Sil')))) : null,
      iv.started ? h('div', { class: 'iv-my-form' }, text, h('div', { class: 'iv-my-act' }, h('span', { class: 'small muted' }, 'Puan (1 çok zayıf – 5 çok iyi):'), pts, h('span', { class: 'spacer' }), save))
        : h('div', { class: 'small muted' }, 'Yorum ve puan, mülakat saatinden sonra yazılabilir.'));
  };
  const wait = rows.filter(r => r.pending), done = rows.filter(r => !r.pending);
  const kids = [pageHead('Mülakatlarım', { back: '#/', sub: 'Katılımcısı olduğunuz mülakatlar ve değerlendirmeleriniz' }),
    h('div', { class: 'stat-strip' },
      h('div', { class: 'stat' }, h('span', { class: 'v' }, wait.filter(r => !r.started).length), h('span', { class: 'l' }, 'Yaklaşan mülakat')),
      h('div', { class: 'stat' }, h('span', { class: 'v' }, wait.filter(r => r.started).length), h('span', { class: 'l' }, 'Değerlendirmenizi bekleyen')),
      h('div', { class: 'stat' }, h('span', { class: 'v' }, done.length), h('span', { class: 'l' }, 'Değerlendirdiğiniz'))),
    h('h3', { class: 'iv-my-title' }, t('Bekleyen Mülakatlar ({n})', { n: wait.length })),
    ...(wait.length ? wait.map(card) : [h('div', { class: 'card empty' }, 'Bekleyen mülakatınız yok.')])];
  if (done.length) kids.push(h('h3', { class: 'iv-my-title' }, t('Değerlendirdiklerim ({n})', { n: done.length })), ...done.map(card));
  clear(view, ...kids);
}

// ---------- Görüşme Takvimi
// stages: [[key, label]] (yalnız mülakat aşamaları); staff: aktif personel; openCandidate(id): aday havuzunda adayı açar.
export function interviewCalendar({ stages, staff, openCandidate }) {
  let view = pref('hr.cal.view', 'week'), cur = new Date(), rows = [], token = 0;
  let types = new Set(String(pref('hr.cal.types', '') || '').split(',').filter(k => stages.some(s => s[0] === k)));
  if (!types.size) types = new Set(stages.map(s => s[0]));
  const title = h('div', { class: 'ivc-title' }), grid = h('div', { class: 'ivc-body' }), total = h('span', { class: 'muted', style: { fontSize: '12.5px' } });
  const today = iso(new Date());

  const range = () => {
    if (view === 'day') return [cur, addDays(cur, 1)];
    if (view === 'week') { const s = monday(cur); return [s, addDays(s, 7)]; }
    if (view === 'month') { const s = monday(new Date(cur.getFullYear(), cur.getMonth(), 1)); return [s, addDays(s, 42)]; }
    return [new Date(cur.getFullYear(), 0, 1), new Date(cur.getFullYear() + 1, 0, 1)];
  };
  const step = n => {
    cur = view === 'day' ? addDays(cur, n) : view === 'week' ? addDays(cur, 7 * n) : view === 'month' ? new Date(cur.getFullYear(), cur.getMonth() + n, 1) : new Date(cur.getFullYear() + n, cur.getMonth(), 1);
    load();
  };
  const go = (d, v) => { cur = d; view = v; setPref('hr.cal.view', v); viewSeg.replaceWith(viewSeg = makeSeg()); load(); };
  const shown = () => rows.filter(r => (r.stages || [r.stage]).some(k => types.has(k)));
  const byDay = () => { const m = new Map(); for (const r of shown()) { const k = r.start_at.slice(0, 10); if (!m.has(k)) m.set(k, []); m.get(k).push(r); } return m; };

  function detail(iv) {
    modal({
      title: t('{name} · {stage}', { name: iv.candidate, stage: iv.stage_label }),
      body: h('div', { class: 'iv-detail' },
        h('div', null, h('b', null, 'Zaman'), h('span', null, whenText(iv))),
        iv.position ? h('div', null, h('b', null, 'Pozisyon'), h('span', null, iv.position)) : null,
        h('div', null, h('b', null, 'Katılımcılar'), h('span', null, iv.attendees.map(a => a.name).join(', ') || '—')),
        iv.location ? h('div', null, h('b', null, 'Yer'), h('span', null, iv.location)) : null,
        iv.note ? h('div', null, h('b', null, 'Not'), h('span', null, iv.note)) : null,
        h('div', null, h('b', null, 'Değerlendirme'), h('span', null, iv.feedback_count ? [scoreTag(iv.score), ` ${iv.feedback_count} yorum`] : 'henüz yorum yok',
          iv.waiting?.length && iv.start_at <= `${iso(new Date())}T${pad(new Date().getHours())}:${pad(new Date().getMinutes())}` ? ` · bekleyen: ${iv.waiting.join(', ')}` : ''))),
      actions: [{ label: 'İptal Et', class: 'danger', onClick: () => { cancelInterview(iv, load); } },
        { label: 'Yeniden Planla', onClick: () => { interviewPlanModal({ candidate: { id: iv.employee_id, name: iv.candidate }, stages, staff, iv, done: load }); } },
        'spacer', { label: 'Kapat' }, { label: 'Adayı Aç', class: 'primary', onClick: () => { openCandidate(iv.employee_id); } }],
    });
  }
  const chip = (iv, cls = '') => h('button', { type: 'button', class: `ivc-ev st-${iv.stage} ${cls}`, title: `${iv.candidate} · ${iv.stage_label}\n${whenText(iv)}\n${iv.attendees.map(a => a.name).join(', ')}`,
    onclick: ev => { ev.stopPropagation(); detail(iv); } }, h('b', null, timeOf(iv.start_at)), h('span', null, iv.candidate), cls ? h('small', null, iv.stage_label) : null);

  function drawTime(days) {
    const map = byDay(), H = 52;
    const hours = []; for (let x = DAY_START; x < DAY_END; x++) hours.push(x);
    const cols = days.map(d => {
      const list = (map.get(iso(d)) || []).slice().sort((a, b) => a.start_at.localeCompare(b.start_at));
      // kesişen mülakatlar yan yana şeritlere dağıtılır
      const lanes = [];
      for (const iv of list) { let i = lanes.findIndex(end => end <= iv.start_at); if (i < 0) { i = lanes.length; lanes.push(''); } lanes[i] = iv.end_at; iv._lane = i; }
      const n = Math.max(1, lanes.length);
      return h('div', { class: `ivc-col ${iso(d) === today ? 'today' : ''}` }, hours.map(() => h('div', { class: 'ivc-cell', style: { height: `${H}px` } })),
        list.map(iv => {
          const a = Math.max(mins(timeOf(iv.start_at)), DAY_START * 60), b = Math.min(mins(timeOf(iv.end_at)), DAY_END * 60);
          const el = chip(iv, 'blk');
          Object.assign(el.style, { top: `${(a - DAY_START * 60) / 60 * H}px`, height: `${Math.max(22, (b - a) / 60 * H - 2)}px`, left: `calc(${iv._lane * 100 / n}% + 2px)`, width: `calc(${100 / n}% - 4px)` });
          return el;
        }));
    });
    clear(grid, h('div', { class: `ivc-time ${days.length === 1 ? 'one' : ''}` },
      h('div', { class: 'ivc-thead' }, h('div', { class: 'ivc-gut' }), days.map(d => h('button', { type: 'button', class: `ivc-dh ${iso(d) === today ? 'today' : ''}`, onclick: () => go(d, 'day') }, h('small', null, dowOf(d)), h('b', null, `${d.getDate()} ${MONTHS[d.getMonth()].slice(0, 3)}`)))),
      h('div', { class: 'ivc-tbody' }, h('div', { class: 'ivc-gut' }, hours.map(x => h('div', { style: { height: `${H}px` } }, `${pad(x)}:00`))), cols)));
  }
  function drawMonth() {
    const map = byDay(), s = range()[0], cells = [];
    for (let i = 0; i < 42; i++) {
      const d = addDays(s, i), list = map.get(iso(d)) || [];
      cells.push(h('div', { class: `ivc-mcell ${d.getMonth() !== cur.getMonth() ? 'out' : ''} ${iso(d) === today ? 'today' : ''}`, onclick: () => go(d, 'day') },
        h('div', { class: 'ivc-mnum' }, d.getDate()), list.slice(0, 3).map(iv => chip(iv)), list.length > 3 ? h('small', { class: 'ivc-more' }, `+${list.length - 3} mülakat`) : null));
    }
    clear(grid, h('div', { class: 'ivc-month' }, DOW.map(x => h('div', { class: 'ivc-mh' }, x)), cells));
  }
  function drawYear() {
    const map = byDay(), y = cur.getFullYear();
    clear(grid, h('div', { class: 'ivc-year' }, MONTHS.map((name, mi) => {
      const s = monday(new Date(y, mi, 1)), cells = [];
      let count = 0;
      for (let i = 0; i < 42; i++) {
        const d = addDays(s, i), inM = d.getMonth() === mi, list = inM ? map.get(iso(d)) || [] : [];
        count += list.length;
        const st = list.length ? (new Set(list.map(x => x.stage)).size === 1 ? `st-${list[0].stage}` : 'mix') : '';
        cells.push(h('button', { type: 'button', disabled: !inM, class: `ivc-yd ${inM ? '' : 'out'} ${st} ${list.length ? 'has' : ''} ${iso(d) === today ? 'today' : ''}`,
          title: list.length ? `${fmtDate(iso(d))}: ${list.length} mülakat` : '', onclick: () => go(d, 'day') }, inM ? d.getDate() : ''));
      }
      return h('div', { class: 'ivc-ym' }, h('button', { type: 'button', class: 'ivc-ymh', onclick: () => go(new Date(y, mi, 1), 'month') }, name, count ? h('i', null, count) : null),
        h('div', { class: 'ivc-ygrid' }, DOW.map(x => h('span', null, x[0])), cells));
    })));
  }
  function draw() {
    const [a, b] = range(), last = addDays(b, -1);
    title.textContent = view === 'day' ? `${cur.getDate()} ${MONTHS[cur.getMonth()]} ${cur.getFullYear()}, ${dowOf(cur)}`
      : view === 'week' ? `${a.getDate()} ${MONTHS[a.getMonth()]} – ${last.getDate()} ${MONTHS[last.getMonth()]} ${last.getFullYear()}`
        : view === 'month' ? `${MONTHS[cur.getMonth()]} ${cur.getFullYear()}` : String(cur.getFullYear());
    const inView = view === 'month' ? shown().filter(r => parse(r.start_at).getMonth() === cur.getMonth()) : shown();
    total.textContent = `${inView.length} mülakat`;
    if (view === 'day') drawTime([cur]);
    else if (view === 'week') drawTime([0, 1, 2, 3, 4, 5, 6].map(i => addDays(a, i)));
    else if (view === 'month') drawMonth();
    else drawYear();
    for (const el of filter.children) el.classList.toggle('on', types.has(el.dataset.k));
  }
  async function load() {
    const [a, b] = range(), my = ++token;
    draw();
    try {
      const r = await api.get(`/api/hr/interviews?start=${iso(a)}&end=${iso(b)}`);
      if (my === token) { rows = r; draw(); }
    } catch (err) { if (my === token) toastError(err); }
  }
  const filter = h('div', { class: 'cand-stagecounts', style: { margin: 0 } }, stages.map(([k, label]) => h('button', { type: 'button', class: `cand-stagechip st-${k}`, 'data-k': k,
    title: 'Bu mülakat tipini göster / gizle', onclick: () => { types.has(k) ? types.delete(k) : types.add(k); if (!types.size) types = new Set(stages.map(s => s[0])); setPref('hr.cal.types', [...types].join(',')); draw(); } }, label)));
  const makeSeg = () => segmented([['day', 'Gün'], ['week', 'Hafta'], ['month', 'Ay'], ['year', 'Yıl']], view, v => { view = v; setPref('hr.cal.view', v); load(); });
  let viewSeg = makeSeg();
  const el = h('div', { class: 'ivc' },
    h('div', { class: 'filters ivc-bar' }, h('button', { class: 'btn sm', type: 'button', onclick: () => step(-1), 'aria-label': 'Önceki' }, '‹'),
      h('button', { class: 'btn sm', type: 'button', onclick: () => { cur = new Date(); load(); } }, 'Bugün'),
      h('button', { class: 'btn sm', type: 'button', onclick: () => step(1), 'aria-label': 'Sonraki' }, '›'), title, h('span', { class: 'spacer' }), total, viewSeg),
    h('div', { class: 'filters ivc-bar' }, h('span', { class: 'muted', style: { fontSize: '12.5px' } }, 'Mülakat tipi:'), filter), grid);
  load();
  return el;
}
