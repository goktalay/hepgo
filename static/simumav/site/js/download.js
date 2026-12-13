// SIMUMAV masaüstü (Windows, Unreal) kurulumu: üst bant "İndir" düğmesi / #indir → sinematik tanıtım diyaloğu (css/download.css).
// Sürüm bilgisi download.json (aynı köken; CSP connect-src 'self'). Kurulum Inno Setup disk dilimli: Simumav-Kurulum.exe + N adet .bin,
// hepsi aynı klasörde olmalı. Manifestte `web` varsa ana düğme yalnız küçük web kurulumunu indirir; o, dilimleri GitHub'dan kendisi
// indirip asıl kurulumu çalıştırır. Yoksa (eski manifest) tüm dosyalar sırayla indirilir. 17 dosya her durumda "elle indirme"de durur.
export const FALLBACK = { version: '0.1.0', tag: 'v0.1.0-cb08835', repo: 'goktalay/simumav-indir', exe: 'Simumav-Kurulum.exe', parts: 16, bytes: 32609010881, date: '2026-12-13', web: 'Simumav-Web-Kurulum.exe', webBytes: 2105092 };
const GAP_MS = 2500;   // ardışık indirmeler arası: önceki yönlendirme indirmeye dönüşmeden yeni gezinme onu iptal etmesin

export const fileNames = m => {
  const stem = m.exe.replace(/\.exe$/i, '');
  return [m.exe, ...Array.from({ length: m.parts }, (_, i) => `${stem}-${i + 1}.bin`)];
};
export const assetUrl = (m, name) => `https://github.com/${m.repo}/releases/download/${encodeURIComponent(m.tag)}/${encodeURIComponent(name)}`;
export const releaseUrl = m => `https://github.com/${m.repo}/releases/tag/${encodeURIComponent(m.tag)}`;
export const fmtGB = (bytes, lang) => `${(bytes / 1e9).toLocaleString(lang || 'tr', { maximumFractionDigits: 1 })} GB`;
export const fill = (s, vars) => String(s).replace(/\{(\w+)\}/g, (m, k) => (k in vars ? vars[k] : m));
export function validManifest(m) {
  return !!m && typeof m.repo === 'string' && /^[\w.-]+\/[\w.-]+$/.test(m.repo) && typeof m.tag === 'string' && m.tag.length < 80
    && typeof m.exe === 'string' && /^[\w.-]+\.exe$/i.test(m.exe) && Number.isInteger(m.parts) && m.parts >= 0 && m.parts < 100
    && (m.web === undefined || (typeof m.web === 'string' && /^[\w.-]+\.exe$/i.test(m.web)));
}

export function initDownload({ t, lang, track = () => {}, base = '' }) {
  const dlg = document.getElementById('dl'), open = document.getElementById('dl-open');
  if (!dlg || !open) return null;
  let man = FALLBACK, busy = false, lastFocus = null;
  const q = s => dlg.querySelector(s);
  const prog = q('.dl-progress i'), status = q('#dl-status'), list = q('.dl-list'), go = q('#dl-go');

  const render = () => {
    const names = fileNames(man), n = names.length, size = fmtGB(man.bytes || 0, lang());
    q('#dl-ver').textContent = fill(t('dl.version'), { v: man.version });
    q('#dl-size').textContent = man.web
      ? fill(t('dl.sizeWeb'), { mb: Math.max(1, Math.round((man.webBytes || 0) / 1e6)), size })
      : fill(t('dl.size'), { size, n });
    // web kurulum: indirilen dilimler + kurulu oyun aynı anda diskte durur (kurulum bitince dilimler silinir)
    q('#dl-req').textContent = fill(t('dl.req'), { size: fmtGB((man.bytes || 0) * (man.web ? 2.05 : 1.05), lang()) });
    q('#dl-count').textContent = String(n);
    q('#dl-gh').href = releaseUrl(man);
    go.href = assetUrl(man, man.web || man.exe);   // ana düğme gerçek bağlantı: sağ tık › bağlantıyı kopyala ile paylaşılabilir
    list.replaceChildren(...names.map((name, i) => {
      const li = document.createElement('li'), a = document.createElement('a');
      a.href = assetUrl(man, name); a.rel = 'noopener'; a.dataset.i = String(i);
      const nm = document.createElement('span'); nm.textContent = name;
      const sz = document.createElement('span'); sz.textContent = i === 0 ? 'EXE' : `${i}/${n - 1}`;
      a.append(nm, sz); li.append(a);
      a.addEventListener('click', () => { a.classList.add('done'); track('download_file', { i }); });
      return li;
    }));
  };

  fetch(`${base}download.json`, { cache: 'no-cache' }).then(r => (r.ok ? r.json() : null)).then(m => { if (validManifest(m)) { man = { ...FALLBACK, ...m }; render(); } }).catch(() => {});
  render();
  document.addEventListener('simumav:lang', render);

  const show = () => {
    if (!dlg.hidden) return;
    lastFocus = document.activeElement;
    dlg.hidden = false;
    dlg.classList.remove('play'); void dlg.offsetWidth; dlg.classList.add('play');   // her açılışta animasyon baştan
    document.body.classList.add('modal-open');
    q('.dl-x').focus({ preventScroll: true });
    track('download_open', { version: man.version });
  };
  const hide = () => {
    if (dlg.hidden) return;
    dlg.hidden = true; document.body.classList.remove('modal-open');
    if (location.hash === '#indir') history.replaceState(null, '', location.pathname + location.search);
    lastFocus?.focus?.({ preventScroll: true });
  };
  open.addEventListener('click', show);
  dlg.querySelectorAll('[data-dl-close]').forEach(b => b.addEventListener('click', hide));
  dlg.addEventListener('keydown', e => {
    if (e.key === 'Escape') { e.preventDefault(); hide(); return; }
    if (e.key !== 'Tab') return;   // odak diyalogda kalsın
    const f = [...dlg.querySelectorAll('a[href], button:not([disabled]), summary')].filter(el => el.offsetParent !== null);
    if (!f.length) return;
    if (e.shiftKey && document.activeElement === f[0]) { e.preventDefault(); f[f.length - 1].focus(); }
    else if (!e.shiftKey && document.activeElement === f[f.length - 1]) { e.preventDefault(); f[0].focus(); }
  });
  const fromHash = () => { if (location.hash === '#indir') show(); };
  addEventListener('hashchange', fromHash); fromHash();

  go.addEventListener('click', async e => {
    if (man.web) {   // bağlantı kendisi indirir (varsayılan davranış)
      track('download_start', { files: 1, web: true, version: man.version });
      prog.style.width = '100%';
      status.textContent = t('dl.webDone');
      return;
    }
    e.preventDefault();
    if (busy) return;
    busy = true; go.setAttribute('aria-disabled', 'true');
    const names = fileNames(man), n = names.length;
    track('download_start', { files: n, version: man.version });
    for (let i = 0; i < n; i++) {
      status.textContent = fill(t('dl.starting'), { i: i + 1, n });
      prog.style.width = `${Math.round(((i + 1) / n) * 100)}%`;
      const a = document.createElement('a');
      a.href = assetUrl(man, names[i]); a.rel = 'noopener'; a.hidden = true;
      document.body.append(a); a.click(); a.remove();
      list.querySelector(`a[data-i="${i}"]`)?.classList.add('done');
      if (i < n - 1) await new Promise(r => setTimeout(r, GAP_MS));
    }
    status.textContent = t('dl.done');
    busy = false; go.removeAttribute('aria-disabled');
  });
  return { show, hide, manifest: () => man };
}
