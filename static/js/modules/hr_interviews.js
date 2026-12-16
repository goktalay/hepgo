// İK › Mülakatlar: mülakat planlama formu (gün içi doluluk + katılımcı seçimi) ve Görüşme Takvimi (gün / hafta / ay / yıl).
// Aday bir mülakat aşamasına (Teknik, İdari, Yönetim) geçirilirken aynı form kullanılır; takvim planlı mülakatları gösterir.
import { api } from '../api.js';
import { clear, field, fmtDate, h, modal, multiSelect, pref, segmented, setPref, t, toast, toastError } from '../ui.js';

export const INTERVIEW_STAGES = ['TEKNIK', 'IDARI', 'YONETIM'];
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
function interviewFields(staff, init = {}) {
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
    h('div', { class: 'iv-row' }, field('Tarih *', date), field('Saat *', time), field('Süre', dur)),
    h('div', { class: 'iv-legend' }, h('span', null, h('i', { class: 'iv-slot' }), 'Boş'), h('span', null, h('i', { class: 'iv-slot busy' }), 'Başka mülakat var'),
      h('span', null, h('i', { class: 'iv-slot bad' }), 'Seçilen katılımcı / aday meşgul'), h('span', null, h('i', { class: 'iv-slot on' }), 'Seçilen saat')),
    slots, warn,
    h('div', { class: 'iv-sub' }, 'O günün mülakatları'), dayList,
    field('Mülakata katılacak personel *', h('div', null, ms, chips)), field('Yer', loc), field('Not', note));
  const value = () => {
    if (!date.value || !time.value) throw new Error('Mülakat tarihini ve saatini seçin');
    if (!who.length) throw new Error('Mülakata katılacak en az bir personel seçin');
    return { start_at: `${date.value}T${time.value.slice(0, 5)}`, duration_min: Number(dur.value), attendee_ids: who, location: loc.value, note: note.value };
  };
  return { el, value };
}

// Aşama geçişinde mülakat planı: onSave(plan) çağrılır (plan sunucuya aşama isteğiyle birlikte gider).
export function interviewStageModal({ candidate, stageLabel, staff, intro, onSave }) {
  const f = interviewFields(staff, { employee_id: candidate.id });
  modal({
    title: t('{name} · {stage}', { name: candidate.name, stage: stageLabel }), wide: true,
    body: h('div', null, intro ? h('p', { class: 'small muted', style: { marginTop: 0 } }, intro) : null, f.el),
    actions: [{ label: 'Vazgeç' }, { label: 'Mülakatı Planla', class: 'primary', onClick: async () => { await onSave(f.value()); } }],
  });
}

// Bulunduğu aşama için yeni plan (iv yoksa) ya da mevcut mülakatı yeniden planlama.
export function interviewPlanModal({ candidate, stageLabel, staff, iv, done }) {
  const f = interviewFields(staff, iv ? { ...iv } : { employee_id: candidate.id });
  modal({
    title: t('{name} · {stage}', { name: candidate.name, stage: stageLabel }), wide: true, body: f.el,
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
    body: h('p', { style: { margin: 0 } }, t('{name} · {stage} ({when}) iptal edilecek. Adayın aşaması değişmez.', { name: iv.candidate, stage: iv.stage_label, when: whenText(iv) })),
    actions: [{ label: 'Vazgeç' }, { label: 'İptal Et', class: 'danger', onClick: async () => { await api.del(`/api/hr/interviews/${iv.id}`); toast('Mülakat iptal edildi'); done?.(); } }],
  });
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
  const shown = () => rows.filter(r => types.has(r.stage));
  const byDay = () => { const m = new Map(); for (const r of shown()) { const k = r.start_at.slice(0, 10); if (!m.has(k)) m.set(k, []); m.get(k).push(r); } return m; };

  function detail(iv) {
    modal({
      title: t('{name} · {stage}', { name: iv.candidate, stage: iv.stage_label }),
      body: h('div', { class: 'iv-detail' },
        h('div', null, h('b', null, 'Zaman'), h('span', null, whenText(iv))),
        iv.position ? h('div', null, h('b', null, 'Pozisyon'), h('span', null, iv.position)) : null,
        h('div', null, h('b', null, 'Katılımcılar'), h('span', null, iv.attendees.map(a => a.name).join(', ') || '—')),
        iv.location ? h('div', null, h('b', null, 'Yer'), h('span', null, iv.location)) : null,
        iv.note ? h('div', null, h('b', null, 'Not'), h('span', null, iv.note)) : null),
      actions: [{ label: 'İptal Et', class: 'danger', onClick: () => { cancelInterview(iv, load); } },
        { label: 'Yeniden Planla', onClick: () => { interviewPlanModal({ candidate: { id: iv.employee_id, name: iv.candidate }, stageLabel: iv.stage_label, staff, iv, done: load }); } },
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
