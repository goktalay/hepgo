// İK › İlan Bulutu: ilanlar ve onlara bağlı adaylar, dönen 3B bir bulutta. Her ilan bir düğüm (etiket), her aday fotoğrafıyla
// (yoksa baş harfleriyle) ilanının çevresinde durur; çizgiler aday–ilan bağını gösterir. İlana bağlı olmayan adaylar ayrı kümede toplanır.
// Sürükle: döndür · tekerlek: yakınlaş · adaya tıkla: Aday Havuzu'nda aç · ilana tıkla: İlan Yönetimi'nde aç.
// Çizim düz <canvas> üzerinde perspektif izdüşümle yapılır (ek kitaplık yok).
import { api, fileUrl } from '../api.js';
import { clear, h, pref, selectInput, setPref, t } from '../ui.js';

const STAGE_COLOR = { BASVURU: '#94a3b8', IK: '#2dd4bf', TEKNIK: '#4aa3f0', IDARI: '#a78bfa', YONETIM: '#fb923c', ONAY: '#4ade80' };
const POST_COLOR = { YAYINDA: '#34d399', TASLAK: '#fbbf24', KAPALI: '#94a3b8' };
const initials = name => (name || '?').trim().split(/\s+/).filter(Boolean).map(w => w[0]).slice(0, 2).join('').toLocaleUpperCase('tr');
// Küre üzerine eşit dağılım (Fibonacci sarmalı)
function sphere(n, r) {
  if (n === 1) return [[0, 0, 0]];
  const g = Math.PI * (3 - Math.sqrt(5)), out = [];
  for (let i = 0; i < n; i++) {
    const y = 1 - (i / (n - 1)) * 2, rad = Math.sqrt(1 - y * y), a = g * i;
    out.push([Math.cos(a) * rad * r, y * r, Math.sin(a) * rad * r]);
  }
  return out;
}

// m: İK meta; people: tüm personel/aday listesi; openCandidate(e), openPost(id); ui.bar: süzgeçlerin yerleşeceği üst satır öğesi
export function jobCloudView({ m, people = [], openCandidate, openPost, ui = null }) {
  const who = selectInput([['BASVURU', 'Adaylar: Bekleyenler'], ['ALL', 'Adaylar: Tümü']], { all: null, value: pref('hr.cloud.who', 'BASVURU') });
  who.title = 'Tümü: reddedilen ve işe alınan adaylar da gösterilir';
  const which = selectInput([['ALL', 'İlanlar: Tümü'], ['YAYINDA', 'İlanlar: Yayında'], ['FULL', 'İlanlar: Adayı olanlar']], { all: null, value: pref('hr.cloud.posts', 'ALL') });
  const canvas = h('canvas', { class: 'jc-canvas' });
  const tip = h('div', { class: 'jc-tip' }); tip.hidden = true;
  const info = h('span', { class: 'muted', style: { fontSize: '12.5px' } });
  const stageLabels = m.app_stages || {};
  const legend = h('div', { class: 'jc-legend' },
    Object.entries(STAGE_COLOR).map(([k, c]) => h('span', null, h('i', { style: { background: c } }), stageLabels[k] || k)),
    h('span', null, h('i', { class: 'sq', style: { background: POST_COLOR.YAYINDA } }), 'Yayında ilan'),
    h('span', null, h('i', { class: 'sq', style: { background: POST_COLOR.KAPALI } }), 'Kapalı ilan'),
    h('span', { class: 'jc-help' }, 'Sürükle: döndür · Tekerlek: yakınlaş · Tıkla: aç'));
  const root = h('div', { class: 'jc' }, h('div', { class: 'jc-stage' }, canvas, tip, legend));
  const ctx = canvas.getContext('2d');
  let nodes = [], edges = [], extent = 300, posts = [];
  let yaw = 0.6, pitch = -0.25, zoom = 1, W = 0, H = 0, drag = null, hover = null, moved = false, idle = 0;
  const imgs = new Map();
  const photo = e => {
    if (!e.photo_app) return null;
    let im = imgs.get(e.id);
    if (!im) { im = new Image(); im.src = fileUrl(e.photo_app, 160); imgs.set(e.id, im); }
    return im.complete && im.naturalWidth ? im : null;
  };

  const build = () => {
    const shown = people.filter(e => who.value === 'ALL' ? (e.status === 'BASVURU' || e.status === 'REDDEDILDI' || e.job_post_id) : e.status === 'BASVURU');
    const by = new Map();
    for (const e of shown) { const k = e.job_post_id || 0; if (!by.has(k)) by.set(k, []); by.get(k).push(e); }
    let hubs = posts.filter(p => (which.value === 'ALL' || (which.value === 'YAYINDA' ? p.status === 'YAYINDA' : by.has(p.id))))
      .map(p => ({ kind: 'post', post: p, label: p.title, color: POST_COLOR[p.status] || POST_COLOR.KAPALI, members: by.get(p.id) || [] }));
    const known = new Set(hubs.map(x => x.post.id));
    const loose = shown.filter(e => !e.job_post_id || !known.has(e.job_post_id));
    if (loose.length) hubs.push({ kind: 'loose', label: 'İlana bağlı değil', color: '#64748b', members: loose });
    nodes = []; edges = [];
    const radii = hubs.map(x => (x.members.length ? 62 + 20 * Math.sqrt(x.members.length) : 0));
    const R = hubs.length > 1 ? Math.max(150, 60 + 34 * Math.sqrt(hubs.length) + Math.max(0, ...radii)) : 0;
    const centers = sphere(Math.max(hubs.length, 1), R);
    hubs.forEach((hub, i) => {
      const [cx, cy, cz] = centers[i];
      const hn = { ...hub, x: cx, y: cy, z: cz, n: hub.members.length };
      nodes.push(hn);
      sphere(hub.members.length, radii[i]).forEach(([dx, dy, dz], j) => {
        // tek aday: ilanın tam üstüne binmesin
        const off = hub.members.length === 1 ? [radii[i], 0, 0] : [dx, dy, dz];
        const pn = { kind: 'person', e: hub.members[j], x: cx + off[0], y: cy + off[1], z: cz + off[2] };
        nodes.push(pn); edges.push([hn, pn]);
      });
    });
    extent = Math.max(120, R + Math.max(0, ...radii) + 40);
    const np = nodes.filter(n => n.kind === 'person').length;
    info.textContent = t('{p} ilan · {n} aday', { p: hubs.filter(x => x.kind === 'post').length, n: np });
    empty.hidden = nodes.length > 0;
  };
  const empty = h('div', { class: 'jc-empty' }, 'Gösterilecek ilan ya da aday yok.'); empty.hidden = true;
  root.firstChild.appendChild(empty);

  const project = () => {
    const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
    const fit = Math.min(W, H) / 2 / extent * 0.92 * zoom, F = 900;
    const wide = Math.max(1, Math.min(1.7, W / H * 0.8));   // geniş ekranda bulut yatayda açılır
    for (const n of nodes) {
      const x1 = n.x * cy + n.z * sy, z1 = -n.x * sy + n.z * cy;
      const y2 = n.y * cp - z1 * sp, z2 = n.y * sp + z1 * cp;
      const k = F / (F + z2 * fit * 0.9);
      n.sx = W / 2 + x1 * fit * k * wide; n.sy = H / 2 + y2 * fit * k; n.k = k; n.depth = z2;
      n.r = n.kind === 'person' ? Math.max(9, Math.min(34, 21 * k * Math.sqrt(fit))) : 0;
    }
  };
  const draw = () => {
    ctx.setTransform(devicePixelRatio || 1, 0, 0, devicePixelRatio || 1, 0, 0);
    ctx.clearRect(0, 0, W, H);
    project();
    const fade = n => Math.max(0.28, Math.min(1, 0.62 + (n.k - 1) * 1.6));
    const hot = hover && (hover.kind === 'person' ? edges.find(([, p]) => p === hover)?.[0] : hover);
    ctx.lineWidth = 1;
    for (const [a, b] of edges) {
      const on = hot === a;
      ctx.strokeStyle = on ? 'rgba(125, 211, 252, .85)' : `rgba(148, 197, 255, ${0.16 * fade(b)})`;
      ctx.lineWidth = on ? 1.6 : 1;
      ctx.beginPath(); ctx.moveTo(a.sx, a.sy); ctx.lineTo(b.sx, b.sy); ctx.stroke();
    }
    // önce kişiler (arkadan öne), sonra ilan etiketleri: etiketler fotoğrafların altında kalmaz
    const rank = n => (n.kind === 'person' ? 0 : 1);
    for (const n of [...nodes].sort((a, b) => rank(a) - rank(b) || b.depth - a.depth)) {
      ctx.globalAlpha = n.kind === 'person' ? fade(n) : Math.max(0.6, fade(n));
      if (n.kind === 'person') {
        const e = n.e, col = e.status === 'REDDEDILDI' ? '#f87171' : e.status !== 'BASVURU' ? '#22c55e' : STAGE_COLOR[e.app_stage] || STAGE_COLOR.BASVURU;
        const im = photo(e), r = n.r + (hover === n ? 4 : 0);
        ctx.beginPath(); ctx.arc(n.sx, n.sy, r + 2.5, 0, Math.PI * 2); ctx.fillStyle = col; ctx.fill();
        ctx.save(); ctx.beginPath(); ctx.arc(n.sx, n.sy, r, 0, Math.PI * 2); ctx.clip();
        if (im) {
          const s = Math.min(im.naturalWidth, im.naturalHeight), ox = (im.naturalWidth - s) / 2, oy = Math.max(0, (im.naturalHeight - s) * 0.18);
          ctx.drawImage(im, ox, oy, s, s, n.sx - r, n.sy - r, r * 2, r * 2);
        } else {
          ctx.fillStyle = '#1d4f91'; ctx.fillRect(n.sx - r, n.sy - r, r * 2, r * 2);
          ctx.fillStyle = '#fff'; ctx.font = `700 ${Math.round(r * 0.8)}px system-ui, sans-serif`; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
          ctx.fillText(initials(e.name), n.sx, n.sy + 1);
        }
        ctx.restore();
      } else {
        const fs = Math.max(10, Math.min(16, 13 * n.k * Math.sqrt(Math.min(W, H) / 2 / extent * zoom + 0.35)));
        ctx.font = `700 ${fs}px system-ui, sans-serif`;
        const label = n.label.length > 34 ? `${n.label.slice(0, 33)}…` : n.label, cnt = String(n.n);
        const tw = ctx.measureText(label).width, cw = ctx.measureText(cnt).width + fs * 0.9, w = tw + cw + fs * 2.3, hh = fs * 2.1;
        n.bx = n.sx - w / 2; n.by = n.sy - hh / 2; n.bw = w; n.bh = hh;
        ctx.beginPath(); ctx.roundRect(n.bx, n.by, w, hh, hh / 2);
        ctx.fillStyle = hover === n ? 'rgba(30, 58, 110, .98)' : 'rgba(13, 27, 55, .92)'; ctx.fill();
        ctx.lineWidth = hover === n ? 2.4 : 1.6; ctx.strokeStyle = n.color; ctx.stroke();
        ctx.beginPath(); ctx.arc(n.bx + fs * 0.95, n.sy, fs * 0.3, 0, Math.PI * 2); ctx.fillStyle = n.color; ctx.fill();
        ctx.fillStyle = '#fff'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle'; ctx.fillText(label, n.bx + fs * 1.55, n.sy + 1);
        ctx.beginPath(); ctx.roundRect(n.bx + w - cw - fs * 0.45, n.sy - fs * 0.72, cw, fs * 1.44, fs * 0.72); ctx.fillStyle = 'rgba(255, 255, 255, .16)'; ctx.fill();
        ctx.fillStyle = '#fff'; ctx.textAlign = 'center'; ctx.fillText(cnt, n.bx + w - cw / 2 - fs * 0.45, n.sy + 1);
      }
    }
    ctx.globalAlpha = 1;
  };
  const hit = (x, y) => {
    const rank = n => (n.kind === 'person' ? 1 : 0);
    for (const n of [...nodes].sort((a, b) => rank(a) - rank(b) || a.depth - b.depth)) {   // üstte çizilen önce
      if (n.kind === 'person' ? Math.hypot(x - n.sx, y - n.sy) <= n.r + 3 : (x >= n.bx && x <= n.bx + n.bw && y >= n.by && y <= n.by + n.bh)) return n;
    }
    return null;
  };
  const size = () => {
    const r = canvas.getBoundingClientRect(), d = devicePixelRatio || 1;
    if (!r.width) return;
    W = r.width; H = r.height; canvas.width = Math.round(W * d); canvas.height = Math.round(H * d);
  };
  const pos = ev => { const r = canvas.getBoundingClientRect(); return [ev.clientX - r.left, ev.clientY - r.top]; };
  canvas.addEventListener('pointerdown', ev => { drag = { x: ev.clientX, y: ev.clientY }; moved = false; canvas.setPointerCapture(ev.pointerId); });
  canvas.addEventListener('pointermove', ev => {
    idle = 0;
    if (drag) {
      const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) moved = true;
      yaw += dx * 0.006; pitch = Math.max(-1.4, Math.min(1.4, pitch + dy * 0.006)); drag = { x: ev.clientX, y: ev.clientY };
      tip.hidden = true; return;
    }
    const [x, y] = pos(ev);
    hover = hit(x, y);
    canvas.style.cursor = hover ? 'pointer' : 'grab';
    if (!hover) { tip.hidden = true; return; }
    const e = hover.e;
    clear(tip, hover.kind === 'person'
      ? [h('b', null, e.name), h('small', null, e.profile_headline || e.position || '—'),
        h('small', null, e.status === 'REDDEDILDI' ? 'Reddedildi' : e.status !== 'BASVURU' ? 'İşe alındı' : (stageLabels[e.app_stage] || 'Başvuru'))]
      : [h('b', null, hover.label), hover.post ? h('small', null, [hover.post.status_label, hover.post.location, hover.post.salary].filter(Boolean).join(' · ')) : null,
        h('small', null, t('{n} aday', { n: hover.n }))]);
    tip.hidden = false;
    tip.style.left = `${Math.min(x + 14, W - 230)}px`; tip.style.top = `${Math.min(y + 14, H - 80)}px`;
  });
  const up = ev => {
    if (drag && !moved) {
      const [x, y] = pos(ev), n = hit(x, y);
      if (n?.kind === 'person') openCandidate?.(n.e);
      else if (n?.post) openPost?.(n.post.id);
    }
    drag = null;
  };
  canvas.addEventListener('pointerup', up);
  canvas.addEventListener('pointercancel', () => { drag = null; });
  canvas.addEventListener('pointerleave', () => { hover = null; tip.hidden = true; });
  canvas.addEventListener('wheel', ev => { ev.preventDefault(); idle = 0; zoom = Math.max(0.45, Math.min(4, zoom * (ev.deltaY < 0 ? 1.1 : 1 / 1.1))); }, { passive: false });
  const ro = new ResizeObserver(size); ro.observe(canvas);
  let started = false;
  const tick = () => {
    if (!canvas.isConnected) { if (started) { ro.disconnect(); return; } }   // görünüm kapandı: döngü biter
    else {
      started = true;
      if (!W) size();
      if (!drag && !hover && ++idle > 30) yaw += 0.0022;   // boşta yavaşça döner
      if (W) draw();
    }
    requestAnimationFrame(tick);
  };
  for (const [el, key] of [[who, 'hr.cloud.who'], [which, 'hr.cloud.posts']]) el.addEventListener('change', () => { setPref(key, el.value); build(); });
  if (ui) clear(ui.bar, which, who, info); else root.prepend(h('div', { class: 'filters' }, which, who, h('span', { class: 'spacer' }), info));
  api.get('/api/hr/job-posts').then(ps => { posts = ps; build(); });
  requestAnimationFrame(tick);
  return root;
}
