// Ortak yardımcılar: simgeler, biçimler, tarayıcıda saklanan tercihler. Kaynak: masterui deposu web/
export const $ = (q, e = document) => e.querySelector(q); export const $$ = (q, e = document) => [...e.querySelectorAll(q)];
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]);
export const TOUCH = matchMedia('(pointer: coarse)').matches;
const I = {
  desk: '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M8.5 20h7M12 16.5V20"/>', shell: '<rect x="3" y="4.5" width="18" height="15" rx="2.5"/><path d="M7 9.5l3 2.5-3 2.5M12.5 15h4.5"/>',
  restart: '<path d="M4 12a8 8 0 1 0 2.6-5.9M4 4v4.5h4.5"/>', power: '<path d="M12 3v9M6.6 6.6a8 8 0 1 0 10.8 0"/>', exit: '<path d="M10 4H5a1 1 0 0 0-1 1v14a1 1 0 0 0 1 1h5M15 8l4 4-4 4M19 12H9"/>', back: '<path d="M15 5l-7 7 7 7"/>',
  keys: '<rect x="2.5" y="6" width="19" height="12" rx="2.5"/><path d="M6.5 10h.01M10 10h.01M13.5 10h.01M17 10h.01M8 14.2h8"/>', up: '<path d="M12 4v11M7 10.5l5 5 5-5M5 20h14"/>',
  fit: '<path d="M4 9V5.5A1.5 1.5 0 0 1 5.5 4H9M15 4h3.5A1.5 1.5 0 0 1 20 5.5V9M20 15v3.5a1.5 1.5 0 0 1-1.5 1.5H15M9 20H5.5A1.5 1.5 0 0 1 4 18.5V15"/>',
  home: '<path d="M4 11.5 12 4l8 7.5M6.5 10v9.5h11V10"/>', cam: '<rect x="3" y="6.5" width="12.5" height="11" rx="2.5"/><path d="M15.5 10.5 21 7.5v9l-5.5-3"/>', files: '<path d="M3.5 7a2 2 0 0 1 2-2h4l2 2.5h7a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
  mon: '<path d="M3 12h3.5l2.5-6 4 12 2.5-6H21"/>', call: '<path d="M6 3.5h3l1.5 4.5-2 1.5a12 12 0 0 0 6 6l1.5-2 4.5 1.5v3a2 2 0 0 1-2.2 2A16.5 16.5 0 0 1 4 5.700a2 2 0 0 1 2-2.2z"/>',
  gear: '<circle cx="12" cy="12" r="3"/><path d="M12 2.8v2.4M12 18.8v2.400M4.2 6.200l1.900 1.400M17.900 16.400l1.900 1.400M2.800 12h2.400M18.800 12h2.400M4.200 17.800l1.900-1.400M17.900 7.600l1.900-1.400"/>',
  file: '<path d="M6.500 3.500h7l4.500 4.500v11a1.500 1.500 0 0 1-1.500 1.500h-10A1.500 1.500 0 0 1 5 19V5a1.500 1.500 0 0 1 1.500-1.500z"/><path d="M13.500 3.500V8H18"/>', img: '<rect x="3.500" y="4.500" width="17" height="15" rx="2.500"/><circle cx="9" cy="10" r="1.700"/><path d="m5 17.500 4.500-4 3.500 3 2.500-2.200 3.500 3.200"/>',
  film: '<rect x="3.500" y="4.500" width="17" height="15" rx="2.500"/><path d="m10 9 5 3-5 3z"/>', note: '<path d="M9 17.500V6l10-2v11.500"/><circle cx="6.500" cy="17.500" r="2.500"/><circle cx="16.500" cy="15.500" r="2.500"/>',
  drive: '<rect x="3" y="13" width="18" height="6.500" rx="2"/><path d="M5.500 13 7.500 5h9l2 8M7 16.300h.010M10 16.300h4"/>', down: '<path d="M12 4v11M7 10.500l5 5 5-5M5 20h14"/>', chev: '<path d="m9 6 6 6-6 6"/>', x: '<path d="M6 6l12 12M18 6 6 18"/>',
  refresh: '<path d="M20 12a8 8 0 1 1-2.600-5.900M20 4v4.500h-4.500"/>', arrowUp: '<path d="M12 19V6M6.500 11.500 12 6l5.500 5.500"/>', mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.500 11.500a6.500 6.500 0 0 0 13 0M12 18v3"/>', micOff: '<path d="M9 9V6a3 3 0 0 1 6 0v5M5.500 11.500a6.500 6.500 0 0 0 10.500 5.100M12 18v3M4 4l16 16"/>',
  camOff: '<path d="M15.500 13v2a2.500 2.500 0 0 1-2.500 2.500H5.500A2.500 2.500 0 0 1 3 15V9a2.500 2.500 0 0 1 2.500-2.500M10 6.500h3a2.500 2.500 0 0 1 2.500 2.500v1.500L21 7.500v9M4 4l16 16"/>', hang: '<path d="M3 13.500c5-4.700 13-4.700 18 0l-2 2.500-3.500-1.500v-2.300a11 11 0 0 0-7 0v2.300L5 16z"/>',
  vol: '<path d="M4 9.500v5h3.500l5 4v-13l-5 4zM16 9a4.500 4.500 0 0 1 0 6M18.500 6.500a8 8 0 0 1 0 11"/>', mute: '<path d="M4 9.500v5h3.500l5 4v-13l-5 4zM16.500 9.500l4 5M20.500 9.500l-4 5"/>', full: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>', eye: '<path d="M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z"/><circle cx="12" cy="12" r="2.800"/>',
  cpu: '<rect x="6.500" y="6.500" width="11" height="11" rx="2"/><path d="M9.500 3v3.500M14.500 3v3.500M9.500 17.500V21M14.500 17.500V21M3 9.500h3.500M3 14.500h3.500M17.500 9.500H21M17.500 14.500H21"/>', lock: '<rect x="5" y="10.500" width="14" height="9.500" rx="2.500"/><path d="M8 10.500V8a4 4 0 0 1 8 0v2.500"/>',
  check: '<path d="m5 12.500 4.500 4.500L19 7.500"/>', warn: '<path d="M12 4 2.800 19.500h18.400zM12 10v4.500M12 17h.010"/>', pause: '<path d="M8 5v14M16 5v14"/>', search: '<circle cx="11" cy="11" r="6.500"/><path d="m16 16 4.500 4.500"/>',
};
I.globe = '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3.500 3 14.500 0 18M12 3c-3 3.500-3 14.500 0 18"/>';
export const icon = (k, cls = '') => `<svg viewBox="0 0 24 24" aria-hidden="true"${cls ? ` class="${cls}"` : ''}>${I[k] || I.file}</svg>`;
export const bytes = (n, lang = 'tr') => { n = Number(n) || 0; const u = ['B', 'KB', 'MB', 'GB', 'TB']; let i = 0; while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; } return `${n.toLocaleString(lang, { maximumFractionDigits: i === 0 ? 0 : n < 10 ? 2 : n < 100 ? 1 : 0 })} ${u[i]}`; };
export const speed = (n, lang) => `${bytes(n, lang)}/s`; export const clock = (s, lang = 'tr') => { s = Math.max(0, Math.round(s)); const d = Math.floor(s / 86400); const h = Math.floor((s % 86400) / 3600); const m = Math.floor((s % 3600) / 60); const [D, H, M] = lang === 'tr' ? ['g', 'sa', 'dk'] : ['d', 'h', 'min']; return d ? `${d} ${D} ${h} ${H}` : h ? `${h} ${H} ${m} ${M}` : `${m} ${M}`; };
export const when = (ms, lang) => (ms ? new Date(ms).toLocaleString(lang, { dateStyle: 'medium', timeStyle: 'short' }) : '');
export const newer = (a, b) => { const p = (v) => String(v).split(/[.-]/).map((x) => parseInt(x, 10) || 0); const [x, y] = [p(a), p(b)]; for (let i = 0; i < 3; i++) if ((x[i] || 0) !== (y[i] || 0)) return (x[i] || 0) > (y[i] || 0); return false; };

// ---- tercihler: yalnız bu tarayıcıda durur
const DEF = { theme: 'dark', accent: 'blue', tabs: 'right', labels: true, hidden: false, lang: 'auto', sound: true };
export const ACCENTS = { blue: '#4f8dff', teal: '#12b5a5', violet: '#8b6cf6', amber: '#e59a1f', rose: '#ec5f8a', green: '#35b56a' };
let cur = null; const subs = new Set();
export const prefs = { get() { if (!cur) { let v = {}; try { v = JSON.parse(localStorage.getItem('mui.ayar') || '{}') || {}; } catch { /* bozuk */ } cur = { ...DEF, ...v }; if (!ACCENTS[cur.accent]) cur.accent = DEF.accent; } return cur; },
  set(o) { cur = { ...prefs.get(), ...o }; try { localStorage.setItem('mui.ayar', JSON.stringify(cur)); } catch { /* dolu */ } apply(); for (const f of subs) f(cur); }, on(f) { subs.add(f); return () => subs.delete(f); } };
const sys = matchMedia('(prefers-color-scheme: light)');
export function apply() { const p = prefs.get(); const r = document.documentElement; const light = p.theme === 'light' || (p.theme === 'auto' && sys.matches); r.dataset.theme = light ? 'light' : 'dark'; r.style.setProperty('--accent', ACCENTS[p.accent]); const m = $('meta[name=theme-color]'); if (m) m.content = light ? '#f2f4f8' : '#0f131b'; }
sys.addEventListener('change', apply);
export function toast(text, kind = '') { let box = $('#toasts'); if (!box) { box = document.createElement('div'); box.id = 'toasts'; box.setAttribute('role', 'status'); document.body.append(box); } const e = document.createElement('p'); e.className = `toast ${kind}`; e.textContent = text; box.append(e); setTimeout(() => e.remove(), 5200); }
