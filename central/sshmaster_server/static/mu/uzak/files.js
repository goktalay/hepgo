// Dosyalar: bilgisayarın klasörlerinde gezme, önizleme ve indirme. Yalnız okur; bilgisayarda hiçbir şeyi değiştirmez. Sözleşme: src/remote/fsweb.js
import { t, lang } from './texts.js'; import { $, esc, icon, bytes, when, prefs } from './ui.js';
const MB = 1024 * 1024; const TEXT = 256 * 1024; const AUTO = 24 * MB; const BLOB_MAX = 2048 * MB; const DISK_FROM = 256 * MB; const MAX_FILES = 20000; const PAR = 2;
const EXT = { img: ['png', 'jpg', 'jpeg', 'gif', 'webp', 'bmp', 'ico', 'avif', 'svg'], video: ['mp4', 'webm', 'm4v', 'mov'], audio: ['mp3', 'wav', 'ogg', 'm4a', 'flac', 'aac', 'opus'], pdf: ['pdf'],
  text: ['txt', 'md', 'log', 'json', 'js', 'mjs', 'ts', 'tsx', 'jsx', 'css', 'html', 'htm', 'xml', 'yml', 'yaml', 'ini', 'conf', 'cfg', 'csv', 'tsv', 'py', 'sh', 'bat', 'cmd', 'ps1', 'c', 'h', 'cpp', 'hpp', 'cs', 'java', 'go', 'rs', 'rb', 'php', 'sql', 'toml', 'env', 'gitignore', 'srt', 'reg', 'lua', 'kt', 'swift', 'vue'] };
const MIME = { png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', gif: 'image/gif', webp: 'image/webp', bmp: 'image/bmp', ico: 'image/x-icon', avif: 'image/avif', svg: 'image/svg+xml', mp4: 'video/mp4', webm: 'video/webm', m4v: 'video/mp4', mov: 'video/quicktime', mp3: 'audio/mpeg', wav: 'audio/wav', ogg: 'audio/ogg', m4a: 'audio/mp4', flac: 'audio/flac', aac: 'audio/aac', opus: 'audio/ogg', pdf: 'application/pdf' };
const extOf = (n) => { const i = n.lastIndexOf('.'); return i > 0 ? n.slice(i + 1).toLowerCase() : n.startsWith('.') ? n.slice(1).toLowerCase() : ''; }; export const typeOf = (n) => { const e = extOf(n); return Object.keys(EXT).find((k) => EXT[k].includes(e)) || ''; };
const icoOf = (x) => (x.d ? 'files' : { img: 'img', video: 'film', audio: 'note' }[typeOf(x.n)] || 'file'); const safe = (n) => String(n).replace(/[\\/:*?"<>|\u0000-\u001f]/g, '_').replace(/[. ]+$/, '') || '_';
const CRC = (() => { const T = new Uint32Array(256); for (let i = 0; i < 256; i++) { let c = i; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; T[i] = c >>> 0; } return (crc, b) => { let c = crc ^ -1; for (let i = 0; i < b.length; i++) c = T[(c ^ b[i]) & 255] ^ (c >>> 8); return (c ^ -1) >>> 0; }; })();

// ---- yol yardımcıları: ayraç bilgisayardan gelir ('\\' ya da '/')
export const paths = (sep) => {
  const root = (p) => (sep === '\\' ? /^[A-Za-z]:\\?$/.test(p) : p === '/'); const trim = (p) => (root(p) ? p : p.replace(sep === '\\' ? /\\+$/ : /\/+$/, ''));
  return { root, join: (p, n) => (p.endsWith(sep) ? p + n : p + sep + n), name: (p) => { const q = trim(p); return root(q) ? (sep === '\\' ? q.slice(0, 2) : '/') : q.slice(q.lastIndexOf(sep) + 1); },
    up: (p) => { const q = trim(p); if (root(q)) return ''; const i = q.lastIndexOf(sep); const r = q.slice(0, i); return sep === '\\' ? (/^[A-Za-z]:$/.test(r) ? r + sep : r) : r || '/'; },
    parts: (p) => { const out = []; let q = trim(p); while (q) { out.unshift(q); if (root(q)) break; const i = q.lastIndexOf(sep); const r = q.slice(0, i); q = sep === '\\' ? (/^[A-Za-z]:$/.test(r) ? r + sep : r) : r || '/'; } return out; } };
};

// ---- kanal: istekler numaralıdır; dosya verisi ikili parçalarla gelir ([u32 istek][veri])
function client() {
  let ch = null; let seq = 1; const wait = new Map(); const err = (code) => Object.assign(new Error(code), { code });
  const ask = (m, w) => new Promise((ok, no) => { if (!ch || ch.readyState !== 'open') { no(err('link')); return; } const q = seq++; wait.set(q, { ...w, ok, no }); ch.send(JSON.stringify({ ...m, q })); if (w.q) w.q(q); });
  function take(e) {
    if (typeof e.data !== 'string') { const q = new DataView(e.data).getUint32(0, true); const w = wait.get(q); if (w && w.data) w.data(new Uint8Array(e.data, 4)); return; }
    let m; try { m = JSON.parse(e.data); } catch { return; } const w = wait.get(m.q); if (!w) return;
    if (m.k === 'err') { wait.delete(m.q); w.no(err(String(m.code))); } else if (m.k === 'roots') { wait.delete(m.q); w.ok(m); } else if (m.k === 'ls') { w.items.push(...m.items); if (m.more) w.more = true; if (m.end) { wait.delete(m.q); w.ok({ items: w.items, more: !!w.more }); } }
    else if (m.k === 'file') { if (w.head) w.head(m); } else if (m.k === 'eof') { wait.delete(m.q); w.ok(); }
  }
  return { attach(c) { ch = c; c.onmessage = take; }, fail() { ch = null; for (const w of [...wait.values()]) w.no(err('link')); wait.clear(); }, get on() { return !!ch && ch.readyState === 'open'; },
    roots: () => ask({ k: 'roots' }, {}), ls: (p) => ask({ k: 'ls', p }, { items: [] }),
    get(p, { from = 0, max = 0, head, data }) { let q = 0; const done = ask({ k: 'get', p, from, max }, { head, data, q: (n) => { q = n; } }); return { done, cancel() { const w = wait.get(q); if (!w) return; wait.delete(q); if (ch && ch.readyState === 'open') ch.send(JSON.stringify({ k: 'stop', q })); w.no(err('stop')); } }; } };
}

export function files(s) {
  const C = client(); let P = paths('\\'); let roots = null; let at = ''; let list = []; let more = false; let pick = ''; let sort = { k: 'n', d: 1 }; let find = ''; let loadErr = ''; let busyLs = false; const tree = new Map();   // yol → { open, kids: [{ n, p }] | null }
  s.body.innerHTML = `<div class="fx"><div class="fx-bar"><button class="tool" data-t="up" aria-label="${esc(t('fx.up'))}" title="${esc(t('fx.up'))}">${icon('arrowUp')}</button><button class="tool" data-t="reload" aria-label="${esc(t('fx.reload'))}" title="${esc(t('fx.reload'))}">${icon('refresh')}</button><nav class="crumbs" aria-label="${esc(t('fx.path'))}"></nav><label class="find">${icon('search')}<input type="search" placeholder="${esc(t('fx.find'))}" aria-label="${esc(t('fx.find'))}"></label></div>
    <div class="fx-main"><div class="fx-tree" role="tree" aria-label="${esc(t('fx.tree'))}"></div><div class="fx-list" tabindex="0"></div><aside class="fx-view" hidden></aside></div><div class="fx-dl" hidden></div></div>`;
  const E = { tree: $('.fx-tree', s.body), list: $('.fx-list', s.body), view: $('.fx-view', s.body), crumbs: $('.crumbs', s.body), dl: $('.fx-dl', s.body), find: $('.find input', s.body) };
  const hiddenName = (n) => n.startsWith('.') || n.startsWith('$') || /^(desktop\.ini|thumbs\.db|ntuser\..*|pagefile\.sys|hiberfil\.sys|swapfile\.sys|dumpstack\.log.*)$/i.test(n); const seen = (l) => (prefs.get().hidden ? l : l.filter((x) => !hiddenName(x.n)));
  const errText = (e) => { const k = `fx.e.${e.code}`; return t(k) === k ? t('fx.e.fail') : t(k); };

  // ---- gezinme
  async function open(p, keep) {
    at = p; if (!keep) { pick = ''; find = ''; E.find.value = ''; } loadErr = ''; busyLs = true; list = []; more = false; draw(); if (!p) { busyLs = false; draw(); return; }
    try { const r = await C.ls(p); if (at !== p) return; list = r.items; more = r.more; const dirs = seen(list.filter((x) => x.d)).sort(byName); const n = tree.get(p) || { open: false }; n.kids = dirs.map((x) => ({ n: x.n, p: P.join(p, x.n) })); tree.set(p, n); } catch (e) { if (at !== p) return; loadErr = e.code === 'link' ? '' : errText(e); }
    busyLs = false; for (const q of P.parts(p).slice(0, -1)) { const n = tree.get(q) || { open: false, kids: null }; n.open = true; tree.set(q, n); } draw();
  }
  const byName = (a, b) => a.n.localeCompare(b.n, lang, { numeric: true, sensitivity: 'base' });
  async function toggle(p) { const n = tree.get(p) || { open: false, kids: null }; tree.set(p, n); n.open = !n.open; if (n.open && !n.kids) { n.busy = true; drawTree(); try { const r = await C.ls(p); n.kids = seen(r.items.filter((x) => x.d)).sort(byName).map((x) => ({ n: x.n, p: P.join(p, x.n) })); } catch { n.kids = []; } n.busy = false; } drawTree(); }
  const placeName = (k) => { const x = `fx.q.${k}`; return t(x) === x ? k : t(x); };
  function drawTree() {
    if (!roots) { E.tree.innerHTML = ''; return; } const row = (p, name, ic, depth) => { const n = tree.get(p); const o = n && n.open; return `<div class="tn${p === at ? ' sel' : ''}" role="treeitem" aria-expanded="${!!o}" style="--d:${depth}"><button class="tw${o ? ' open' : ''}" data-tw="${esc(p)}" aria-label="${esc(t('fx.expand'))}">${n && n.busy ? '<i class="spin"></i>' : icon('chev')}</button><button class="tl" data-nav="${esc(p)}" title="${esc(p)}">${icon(ic)}<span>${esc(name)}</span></button></div>${o && n.kids ? n.kids.map((k) => row(k.p, k.n, 'files', depth + 1)).join('') : ''}`; };
    E.tree.innerHTML = `<p class="tg">${esc(t('fx.quick'))}</p>${roots.quick.map((q) => row(q.p, placeName(q.k), q.k === 'home' ? 'home' : 'files', 0)).join('')}<p class="tg">${esc(t('fx.drives'))}</p>${roots.drives.map((d) => row(d.p, d.n, 'drive', 0)).join('')}`;
  }
  function rows() { let l = seen(list); if (find) { const f = find.toLocaleLowerCase(lang); l = l.filter((x) => x.n.toLocaleLowerCase(lang).includes(f)); } const k = sort.k; return l.sort((a, b) => (b.d - a.d) || sort.d * (k === 's' ? a.s - b.s : k === 'm' ? a.m - b.m : 0) || byName(a, b) * (k === 'n' ? sort.d : 1)); }
  function draw() {
    drawTree(); const parts = at ? P.parts(at) : []; E.crumbs.innerHTML = `<button data-nav="">${icon('desk')}<span>${esc(s.d.name)}</span></button>${parts.map((p, i) => `${icon('chev', 'sep')}<button data-nav="${esc(p)}"${i === parts.length - 1 ? ' aria-current="page"' : ''}>${esc(P.name(p))}</button>`).join('')}`; $('[data-t=up]', s.body).disabled = !at; E.crumbs.scrollLeft = E.crumbs.scrollWidth;
    if (!at) { E.list.innerHTML = roots ? `<div class="fx-home"><h3>${esc(t('fx.drives'))}</h3><div class="drives">${roots.drives.map((d) => { const used = d.total ? 1 - d.free / d.total : 0; return `<button class="drv" data-nav="${esc(d.p)}">${icon('drive')}<b>${esc(d.n)}</b><span class="meter${used > 0.9 ? ' hot' : ''}"><i style="width:${Math.round(used * 100)}%"></i></span><small>${d.total ? esc(t('fx.free', { a: bytes(d.free, lang), b: bytes(d.total, lang) })) : ''}</small></button>`; }).join('')}</div><h3>${esc(t('fx.quick'))}</h3><div class="quick">${roots.quick.map((q) => `<button class="drv q" data-nav="${esc(q.p)}">${icon(q.k === 'home' ? 'home' : 'files')}<b>${esc(placeName(q.k))}</b><small>${esc(q.p)}</small></button>`).join('')}</div></div>` : `<p class="load"><i class="spin"></i>${esc(t('fx.loading'))}</p>`; view(); return; }
    if (busyLs) { E.list.innerHTML = `<p class="load"><i class="spin"></i>${esc(t('fx.loading'))}</p>`; view(); return; } if (loadErr) { E.list.innerHTML = `<div class="empty"><h2>${esc(loadErr)}</h2></div>`; view(); return; }
    const l = rows(); const th = (k, n) => `<th data-sort="${k}" aria-sort="${sort.k === k ? (sort.d > 0 ? 'ascending' : 'descending') : 'none'}"><button>${esc(n)}</button></th>`;
    E.list.innerHTML = l.length ? `<table><thead><tr>${th('n', t('fx.name'))}${th('s', t('fx.size'))}${th('m', t('fx.date'))}<th></th></tr></thead><tbody>${l.map((x) => `<tr class="${x.d ? 'dir' : 'file'}${x.n === pick ? ' sel' : ''}${x.x ? ' na' : ''}" data-n="${esc(x.n)}" tabindex="-1"><td class="nm">${icon(icoOf(x))}<span>${esc(x.n)}</span></td><td class="sz">${x.d ? '' : esc(bytes(x.s, lang))}</td><td class="dt">${esc(when(x.m, lang))}</td><td class="ac"><button class="tool" data-dl="${esc(x.n)}" aria-label="${esc(t('fx.download'))}: ${esc(x.n)}" title="${esc(t('fx.download'))}">${icon('down')}</button></td></tr>`).join('')}</tbody></table>${more ? `<p class="note">${esc(t('fx.more'))}</p>` : ''}` : `<div class="empty"><h2>${esc(find ? t('fx.noMatch') : t('fx.empty'))}</h2></div>`; view();
  }

  // ---- önizleme
  let pv = null; const dropPv = () => { if (pv) { if (pv.get) pv.get.cancel(); if (pv.url) URL.revokeObjectURL(pv.url); pv = null; } };
  function view() {
    const x = pick && list.find((q) => q.n === pick); if (!x || !at) { dropPv(); E.view.hidden = true; E.view.innerHTML = ''; return; } const p = P.join(at, x.n); if (pv && pv.p === p) return; dropPv(); pv = { p }; E.view.hidden = false; const kind = x.d ? 'dir' : typeOf(x.n);
    E.view.innerHTML = `<header><b title="${esc(x.n)}">${esc(x.n)}</b><button class="tool" data-t="unpick" aria-label="${esc(t('close'))}">${icon('x')}</button></header><div class="pv">${x.d ? `<span class="big">${icon('files')}</span>` : `<span class="big">${icon(icoOf(x))}</span>`}</div>
      <dl><dt>${esc(t('fx.kind'))}</dt><dd>${esc(x.d ? t('fx.folder') : (extOf(x.n) ? `${extOf(x.n).toUpperCase()} ${t('fx.fileOf')}` : t('fx.file')))}</dd>${x.d ? '' : `<dt>${esc(t('fx.size'))}</dt><dd>${esc(bytes(x.s, lang))}</dd>`}<dt>${esc(t('fx.date'))}</dt><dd>${esc(when(x.m, lang))}</dd><dt>${esc(t('fx.where'))}</dt><dd class="wrap">${esc(p)}</dd></dl>
      <div class="row left">${x.d ? `<button class="btn small" data-nav="${esc(p)}">${esc(t('fx.open'))}</button>` : ''}<button class="btn small primary" data-dl="${esc(x.n)}">${icon('down')}${esc(x.d ? t('fx.dlFolder') : t('fx.download'))}</button></div>`;
    if (x.d || !kind || (kind === 'pdf' && window.__muiHost)) return; const box = $('.pv', E.view); const lim = { img: 40 * MB, video: 400 * MB, audio: 200 * MB, pdf: 60 * MB, text: Infinity }[kind]; if (x.s > lim) return;
    const load = () => {
      const cur = pv; const parts = []; let got = 0; const want = kind === 'text' ? Math.min(x.s, TEXT) : x.s; box.innerHTML = `<div class="pvload"><i class="spin"></i><span class="meter"><i></i></span></div>`; const bar = $('.meter i', box);
      cur.get = C.get(p, { max: kind === 'text' ? TEXT : 0, data: (b) => { parts.push(b.slice()); got += b.length; if (bar) bar.style.width = `${want ? Math.round((got / want) * 100) : 100}%`; } });
      cur.get.done.then(() => {
        if (pv !== cur) return; cur.get = null; const blob = new Blob(parts, { type: MIME[extOf(x.n)] || (kind === 'text' ? 'text/plain' : 'application/octet-stream') });
        if (kind === 'text') { blob.arrayBuffer().then((buf) => { if (pv !== cur) return; const pre = document.createElement('pre'); pre.textContent = new TextDecoder('utf-8', { fatal: false }).decode(buf); box.replaceChildren(pre); if (x.s > TEXT) { const n = document.createElement('p'); n.className = 'note'; n.textContent = t('fx.textCut', { n: bytes(TEXT, lang) }); box.append(n); } }); return; }
        cur.url = URL.createObjectURL(blob); const e = kind === 'img' ? Object.assign(new Image(), { alt: x.n }) : kind === 'pdf' ? Object.assign(document.createElement('iframe'), { title: x.n }) : Object.assign(document.createElement(kind), { controls: true, playsInline: true }); e.src = cur.url; box.replaceChildren(e);
      }).catch((e) => { if (pv !== cur || e.code === 'stop') return; cur.get = null; box.innerHTML = `<p class="note bad">${esc(errText(e))}</p>`; });
    };
    if (x.s > AUTO && kind !== 'text') { box.innerHTML = `<span class="big">${icon(icoOf(x))}</span><button class="btn small" data-t="preview">${esc(t('fx.preview', { n: bytes(x.s, lang) }))}</button>`; pv.load = load; } else load();
  }

  // ---- indirmeler: her iş bir ağaçtır (klasör → alt klasörler → dosyalar); aynı anda en çok iki dosya iner
  const jobs = []; let jid = 1; let running = 0; let paint = 0; const queue = [];
  const redraw = () => { if (paint) return; paint = setTimeout(() => { paint = 0; drawJobs(); }, 200); };
  const node = (name, dir, path, size = 0) => ({ name, dir, path, size, got: 0, st: 'wait', kids: [], open: false, err: '' });
  const sum = (n) => { if (!n.dir) return; let a = 0; let b = 0; let done = true; let fail = false; let run = false; for (const k of n.kids) { sum(k); a += k.size; b += k.got; if (k.st !== 'done') done = false; if (k.st === 'fail') fail = true; if (k.st === 'run') run = true; } n.size = a; n.got = b; if (n.st !== 'walk') n.st = fail && !run ? 'fail' : done ? 'done' : run || b > 0 ? 'run' : 'wait'; };
  const leaves = (n, out = []) => { if (n.dir) n.kids.forEach((k) => leaves(k, out)); else out.push(n); return out; };
  // Android uygulamasının içinde tarayıcının indirme yolu yoktur: dosya uygulamaya verilir, İndirilenler'e yazılır
  function save(blob, name) { const H = window.__muiHost; if (H) { H.save(blob, name).then((ok) => s.env.toast(t(ok ? 'fx.kept' : 'fx.keepFail', { name }), ok ? '' : 'bad')); return; } const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 120000); }
  // Tek dosya: tarayıcı izin veriyorsa büyük dosya doğrudan diske yazılır, yoksa bellekte toplanıp indirilir
  async function dlFile(x, p) {
    let handle = null; if (x.s >= DISK_FROM && window.showSaveFilePicker) { try { handle = await window.showSaveFilePicker({ suggestedName: x.n, id: 'mui-indir' }); } catch { return; } } else if (x.s > BLOB_MAX) { s.env.toast(t('fx.tooBig'), 'bad'); return; }
    const j = { id: jid++, name: x.n, kind: 'file', root: node(x.n, false, p, x.s), st: 'run', dest: handle ? 'disk' : 'blob', handle, open: false }; jobs.unshift(j); queue.push({ j, n: j.root }); pump(); redraw();
  }
  // Klasör: tarayıcı klasör seçtirebiliyorsa içine olduğu gibi iner; seçtiremiyorsa tek bir .zip dosyası olur
  async function dlDir(x, p) {
    let dir = null; if (window.showDirectoryPicker) { try { dir = await window.showDirectoryPicker({ mode: 'readwrite', id: 'mui-indir' }); } catch (e) { if (e.name === 'AbortError') return; s.env.toast(t('fx.noPick'), 'bad'); return; } } else s.env.toast(t('fx.zipNote'));
    const j = { id: jid++, name: x.n, kind: 'dir', root: node(x.n, true, p), st: 'walk', dest: dir ? 'disk' : 'zip', dir, open: true, count: 0 }; j.root.st = 'walk'; j.root.open = true; jobs.unshift(j); redraw();
    try { const walk = async (n) => { const r = await C.ls(n.path); if (j.st === 'stop') throw Object.assign(new Error('stop'), { code: 'stop' }); for (const e of r.items.sort((a, b) => (b.d - a.d) || byName(a, b))) { const k = node(e.n, !!e.d, P.join(n.path, e.n), e.d ? 0 : e.s); n.kids.push(k); if (!e.d && ++j.count > MAX_FILES) throw Object.assign(new Error('big'), { code: 'big' }); } redraw(); for (const k of n.kids) if (k.dir) await walk(k); }; await walk(j.root); } catch (e) { if (j.st !== 'stop') { j.st = 'fail'; j.root.st = 'fail'; j.err = errText(e); } redraw(); return; }
    j.root.st = 'wait'; j.st = 'run'; if (j.dest === 'zip') { j.zip = []; j.zipSize = 0; } const all = leaves(j.root); if (j.dest === 'zip' && all.reduce((a, n) => a + n.size, 0) > BLOB_MAX) { j.st = 'fail'; j.err = t('fx.zipBig'); redraw(); return; }
    if (!all.length) { await finish(j); redraw(); return; } for (const n of all) queue.push({ j, n }); pump(); redraw();
  }
  const dirOf = async (j, n) => { let h = await j.dir.getDirectoryHandle(safe(j.root.name), { create: true }); const rel = n.path.slice(j.root.path.length).split(P.join('a', 'b')[1]).filter(Boolean); for (const part of rel.slice(0, -1)) h = await h.getDirectoryHandle(safe(part), { create: true }); return { h, rel }; };
  function pump() {
    while (running < PAR && queue.length) {
      const { j, n } = queue.shift(); if (j.st === 'stop' || j.st === 'fail') continue; running++; n.st = 'run'; n.got = 0; redraw();
      (async () => {
        let w = null; const parts = []; let crc = 0; let line = Promise.resolve(); let bad = null;
        if (j.dest === 'disk') { const fh = j.kind === 'file' ? j.handle : await (await dirOf(j, n)).h.getFileHandle(safe(n.name), { create: true }); w = await fh.createWritable(); }
        const g = C.get(n.path, { head: (m) => { n.size = m.len; }, data: (b) => { n.got += b.length; if (w) { const c = b.slice(); line = line.then(() => w.write(c)).catch((e) => { bad = bad || e; }); } else { const c = b.slice(); parts.push(c); if (j.dest === 'zip') crc = CRC(crc, c); } redraw(); } }); n.get = g;
        try { await g.done; await line; if (bad) throw bad; if (w) await w.close(); else if (j.dest === 'zip') j.zip.push({ rel: n.path.slice(j.root.path.length).split(P.join('a', 'b')[1]).filter(Boolean).join('/'), parts, crc, size: n.got }); else save(new Blob(parts, { type: MIME[extOf(n.name)] || 'application/octet-stream' }), n.name); n.st = 'done'; n.size = n.got; }
        catch (e) { if (w) await w.abort().catch(() => {}); n.st = 'fail'; n.err = e.code === 'stop' ? t('fx.stopped') : e.code ? errText(e) : t('fx.e.write'); }
      })().catch((e) => { n.st = 'fail'; n.err = e && e.code ? errText(e) : t('fx.e.write'); }).finally(async () => { n.get = null; running--; sum(j.root); const all = leaves(j.root); if (j.st === 'run' && all.every((k) => k.st === 'done' || k.st === 'fail')) await finish(j); pump(); redraw(); });
    }
  }
  async function finish(j) {
    const all = leaves(j.root); const failed = all.filter((k) => k.st === 'fail').length;
    if (j.dest === 'zip' && j.zip.length) { const enc = new TextEncoder(); const out = []; const cd = []; let off = 0; for (const f of j.zip) { const name = enc.encode(`${safe(j.root.name)}/${f.rel}`); const h = new DataView(new ArrayBuffer(30)); h.setUint32(0, 0x04034b50, true); h.setUint16(4, 20, true); h.setUint16(6, 0x800, true); h.setUint32(14, f.crc, true); h.setUint32(18, f.size, true); h.setUint32(22, f.size, true); h.setUint16(26, name.length, true); out.push(h.buffer, name, ...f.parts);
      const c = new DataView(new ArrayBuffer(46)); c.setUint32(0, 0x02014b50, true); c.setUint16(4, 20, true); c.setUint16(6, 20, true); c.setUint16(8, 0x800, true); c.setUint32(16, f.crc, true); c.setUint32(20, f.size, true); c.setUint32(24, f.size, true); c.setUint16(28, name.length, true); c.setUint32(42, off, true); cd.push(c.buffer, name); off += 30 + name.length + f.size; }
      const size = cd.reduce((a, b) => a + b.byteLength, 0); const e = new DataView(new ArrayBuffer(22)); e.setUint32(0, 0x06054b50, true); e.setUint16(8, j.zip.length, true); e.setUint16(10, j.zip.length, true); e.setUint32(12, size, true); e.setUint32(16, off, true); save(new Blob([...out, ...cd, e.buffer], { type: 'application/zip' }), `${safe(j.root.name)}.zip`); j.zip = []; }
    if (j.dest === 'disk' && j.kind === 'dir' && !all.length) try { await j.dir.getDirectoryHandle(safe(j.root.name), { create: true }); } catch { /* yazılamadı */ }
    j.st = failed ? 'fail' : 'done'; if (failed) j.err = t('fx.someFailed', { n: failed }); sum(j.root); if (!j.root.dir) j.root.st = failed ? 'fail' : 'done';
  }
  function stopJob(j) { if (['done', 'fail', 'stop'].includes(j.st)) { jobs.splice(jobs.indexOf(j), 1); redraw(); return; } j.st = 'stop'; for (const n of leaves(j.root)) { if (n.get) n.get.cancel(); else if (n.st === 'wait') { n.st = 'fail'; n.err = t('fx.stopped'); } } sum(j.root); redraw(); }
  function retry(j) { if (j.dest === 'zip') j.zip = j.zip || []; j.st = 'run'; j.err = ''; for (const n of leaves(j.root)) if (n.st === 'fail') { n.st = 'wait'; n.err = ''; n.got = 0; queue.push({ j, n }); } sum(j.root); pump(); redraw(); }
  const pct = (n) => (n.size ? Math.min(100, Math.round((n.got / n.size) * 100)) : n.st === 'done' ? 100 : 0);
  function drawJobs() {
    E.dl.hidden = !jobs.length; if (!jobs.length) { E.dl.innerHTML = ''; return; } const live = jobs.filter((j) => ['run', 'walk'].includes(j.st)).length; let left = 1500;
    const row = (n, depth, j) => { if (left-- <= 0) return ''; const st = n.st; return `<li class="dn ${st}${n.dir ? ' dir' : ''}" style="--d:${depth}">${n.dir ? `<button class="tw${n.open ? ' open' : ''}" data-fold="${j.id}:${esc(n.path)}" aria-label="${esc(t('fx.expand'))}">${icon('chev')}</button>` : '<span class="tw"></span>'}${icon(n.dir ? 'files' : icoOf({ n: n.name }))}<span class="nm" title="${esc(n.path)}">${esc(n.name)}</span><span class="meter ${st}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct(n)}"><i style="width:${pct(n)}%"></i></span><small>${esc(n.err || (st === 'walk' ? t('fx.walking') : st === 'done' ? bytes(n.size, lang) : `${bytes(n.got, lang)} / ${bytes(n.size, lang)}`))}</small></li>${n.dir && n.open ? n.kids.map((k) => row(k, depth + 1, j)).join('') : ''}`; };
    E.dl.innerHTML = `<header><b>${esc(t('fx.downloads'))}</b><small>${esc(live ? t('fx.running', { n: live }) : t('fx.allDone'))}</small><button class="tool" data-t="dlclear">${esc(t('fx.clear'))}</button></header><div class="jobs">${jobs.map((j) => { sum(j.root); const all = j.kind === 'dir' ? leaves(j.root) : []; const done = all.filter((k) => k.st === 'done').length; const info = j.err || (j.st === 'walk' ? t('fx.walkingN', { n: j.count }) : j.kind === 'dir' ? t('fx.filesOf', { a: done, b: all.length }) : '') ;
      return `<section class="jb ${j.st}" data-job="${j.id}"><div class="jh">${j.kind === 'dir' ? `<button class="tw${j.open ? ' open' : ''}" data-jopen="${j.id}" aria-label="${esc(t('fx.expand'))}">${icon('chev')}</button>` : '<span class="tw"></span>'}${icon(j.kind === 'dir' ? 'files' : icoOf({ n: j.name }))}<b title="${esc(j.root.path)}">${esc(j.name)}${j.dest === 'zip' ? '.zip' : ''}</b><span class="meter ${j.st}" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${pct(j.root)}"><i style="width:${j.st === 'walk' ? 0 : pct(j.root)}%"></i></span><small>${esc([j.st === 'walk' ? '' : `${bytes(j.root.got, lang)} / ${bytes(j.root.size, lang)}`, info, j.st === 'done' ? t('fx.done') : j.st === 'stop' ? t('fx.stopped') : ''].filter(Boolean).join(' · '))}</small>
        ${j.st === 'fail' && leaves(j.root).some((k) => k.st === 'fail') ? `<button class="tool" data-jretry="${j.id}">${esc(t('fx.retry'))}</button>` : ''}<button class="tool" data-jstop="${j.id}" aria-label="${esc(['run', 'walk'].includes(j.st) ? t('cancel') : t('fx.remove'))}" title="${esc(['run', 'walk'].includes(j.st) ? t('cancel') : t('fx.remove'))}">${icon('x')}</button></div>${j.kind === 'dir' && j.open ? `<ul class="dtree">${j.root.kids.map((k) => row(k, 0, j)).join('')}${left <= 0 ? `<li class="note">${esc(t('fx.treeCut'))}</li>` : ''}</ul>` : ''}</section>`; }).join('')}</div>`;
  }

  // ---- tıklamalar ve klavye
  const item = (n) => list.find((x) => x.n === n); const dl = (n) => { const x = item(n); if (!x || !at) return; const p = P.join(at, x.n); if (x.d) dlDir(x, p); else dlFile(x, p); };
  s.body.addEventListener('click', (e) => {
    const q = (a) => e.target.closest(`[${a}]`); let b;
    if ((b = q('data-dl'))) { e.stopPropagation(); dl(b.dataset.dl); return; } if ((b = q('data-tw'))) { toggle(b.dataset.tw); return; } if ((b = q('data-nav'))) { open(b.dataset.nav); return; }
    if ((b = q('data-sort'))) { const k = b.dataset.sort; sort = { k, d: sort.k === k ? -sort.d : 1 }; draw(); return; } if ((b = q('data-jstop'))) { const j = jobs.find((x) => x.id === Number(b.dataset.jstop)); if (j) stopJob(j); return; } if ((b = q('data-jretry'))) { const j = jobs.find((x) => x.id === Number(b.dataset.jretry)); if (j) retry(j); return; }
    if ((b = q('data-jopen'))) { const j = jobs.find((x) => x.id === Number(b.dataset.jopen)); if (j) { j.open = !j.open; drawJobs(); } return; }
    if ((b = q('data-fold'))) { const i = b.dataset.fold.indexOf(':'); const j = jobs.find((x) => x.id === Number(b.dataset.fold.slice(0, i))); const p = b.dataset.fold.slice(i + 1); const f = (n) => { if (n.path === p) { n.open = !n.open; return true; } return n.dir && n.kids.some(f); }; if (j) { f(j.root); drawJobs(); } return; }
    const tr = e.target.closest('tr[data-n]'); if (tr) { const x = item(tr.dataset.n); if (!x) return; if (x.d && (e.detail > 1 || matchMedia('(pointer: coarse)').matches)) { open(P.join(at, x.n)); return; } pick = x.n; for (const r of E.list.querySelectorAll('tr.sel')) r.classList.remove('sel'); tr.classList.add('sel'); view(); }
  });
  s.body.addEventListener('dblclick', (e) => { const tr = e.target.closest('tr[data-n]'); const x = tr && item(tr.dataset.n); if (x && x.d) open(P.join(at, x.n)); });
  E.list.addEventListener('keydown', (e) => { const l = rows(); if (!l.length) return; const i = l.findIndex((x) => x.n === pick); const move = (n) => { e.preventDefault(); pick = l[Math.max(0, Math.min(l.length - 1, n))].n; draw(); const r = E.list.querySelector('tr.sel'); if (r) r.scrollIntoView({ block: 'nearest' }); }; if (e.key === 'ArrowDown') move(i + 1); else if (e.key === 'ArrowUp') move(i - 1); else if (e.key === 'Enter' && i >= 0 && l[i].d) open(P.join(at, l[i].n)); else if (e.key === 'Backspace' && at) open(P.up(at)); });
  E.find.addEventListener('input', () => { find = E.find.value.trim(); draw(); });
  s.tool = (a) => { if (a === 'up') open(P.up(at)); else if (a === 'reload') { if (at) open(at, true); else boot(); } else if (a === 'unpick') { pick = ''; draw(); } else if (a === 'preview' && pv && pv.load) pv.load(); else if (a === 'dlclear') { for (const j of [...jobs]) if (['done', 'fail', 'stop'].includes(j.st)) jobs.splice(jobs.indexOf(j), 1); drawJobs(); } };
  const unsub = prefs.on(() => { if (s.live) draw(); });

  // ---- oturum
  async function boot() { try { const r = await C.roots(); roots = { drives: r.drives || [], quick: r.quick || [] }; P = paths(r.sep === '/' ? '/' : '\\'); if (!at) { const h = roots.quick.find((q) => q.k === 'home'); await open(h ? h.p : ''); } else await open(at, true); } catch (e) { if (e.code !== 'link') { loadErr = errText(e); draw(); } } }
  s.connect = () => s.open({}, (ch) => C.attach(ch)); s.up = () => { boot(); for (const j of jobs) if (j.st === 'fail' && j.linkLost) { j.linkLost = false; retry(j); } };
  s.down = () => { C.fail(); dropPv(); for (const j of jobs) if (['run', 'walk'].includes(j.st)) j.linkLost = j.st === 'run'; }; s.leave = () => false; s.busy = () => jobs.some((j) => ['run', 'walk'].includes(j.st)); s.stop = () => { unsub(); C.fail(); dropPv(); clearTimeout(paint); };
  s.test = { get at() { return at; }, get list() { return list; }, get jobs() { return jobs; }, open, get roots() { return roots; } };
}
