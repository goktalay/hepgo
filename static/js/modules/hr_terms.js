// İK › Aday Özeti: adayın bildirdiği yetkinlik / belge / araç etiketine tıklanınca sağdan açılan bilgi paneli.
// Açıklama sunucuda yapay zekâ ile üretilir (yalnız etiket ve başlığı gönderilir, adaya ait bilgi gitmez) ve saklanır;
// aynı etiket ikinci kez sorulduğunda hazır gelir. Panel adayın beyanını doğrulamaz, konuyu tanıtır.
import { api } from '../api.js';
import { clear, fmtDateTime, h, onLeave } from '../ui.js';

let panel = null;
const close = () => { panel?.remove(); panel = null; document.removeEventListener('keydown', onKey); };
function onKey(ev) { if (ev.key === 'Escape') close(); }

export function openTerm(term, group = '') {
  close();
  const body = h('div', { class: 'term-body' });
  panel = h('aside', { class: 'term-panel', role: 'dialog', 'aria-label': term },
    h('div', { class: 'term-head' },
      h('div', { class: 'term-head-t' }, group ? h('small', null, group) : null, h('b', null, term)),
      h('button', { class: 'x-btn', type: 'button', 'aria-label': 'Kapat', onclick: close }, '×')),
    body);
  document.body.appendChild(panel);
  document.addEventListener('keydown', onKey);
  onLeave(close);   // sayfa değişince panel kapanır
  const mine = panel;
  const load = async (refresh = false) => {
    clear(body, h('div', { class: 'term-wait' }, h('span', { class: 'term-spin' }), refresh ? 'Açıklama yeniden hazırlanıyor…' : 'Açıklama hazırlanıyor…'));
    let r;
    try { r = await api.post('/api/hr/term-info', { term, group, refresh }); }
    catch (err) {
      if (panel !== mine) return;
      return clear(body, h('div', { class: 'term-err' }, err.message || 'Açıklama alınamadı'),
        h('button', { class: 'btn sm', type: 'button', onclick: () => load(refresh) }, 'Yeniden dene'));
    }
    if (panel !== mine) return;   // bu arada başka etiket açıldı
    const d = r.data;
    const sec = (title, node) => (node ? h('section', null, h('h4', null, title), node) : null);
    clear(body,
      d.kind ? h('span', { class: 'term-kind' }, d.kind) : null,
      d.unknown ? h('div', { class: 'term-unknown' }, d.summary || 'Bu etiket için güvenilir bir açıklama üretilemedi.')
        : [sec('Nedir?', h('p', null, d.summary)),
          sec('İşe alımda ne anlama gelir?', d.relevance ? h('p', null, d.relevance) : null),
          sec('Mülakatta sorulabilir', d.questions?.length ? h('ul', null, d.questions.map(x => h('li', null, x))) : null),
          sec('Nasıl doğrulanır?', d.verify ? h('p', null, d.verify) : null),
          sec('İlgili konular', d.related?.length ? h('div', { class: 'cand-tags' }, d.related.map(x => termChip(x, group))) : null)],
      h('div', { class: 'term-foot' },
        h('small', null, 'Bu açıklama yapay zekâ ile üretilmiştir; konuyu tanıtır, adayın beyanını doğrulamaz. Hatalı olabilir.'
          + (r.created_at ? ` Üretildi: ${fmtDateTime(r.created_at)}.` : '')),
        h('button', { class: 'btn sm', type: 'button', onclick: () => load(true) }, 'Yeniden üret')));
  };
  load();
}

// Tıklanabilir etiket (görünüm .cand-tags içindeki etiketlerle aynı)
export const termChip = (text, group = '') => h('button', { type: 'button', class: 'term-chip', title: 'Bu konu hakkında bilgi', onclick: ev => { ev.stopPropagation(); openTerm(text, group); } }, text);
