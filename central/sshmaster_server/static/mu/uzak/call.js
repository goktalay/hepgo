// Görüntülü görüşme: bilgisayarın başındaki kişiyle. Arama o bilgisayarda çalar; yanıtlanmadan oradaki kamera ve mikrofon açılmaz. Ses ve görüntü kaydedilmez.
import { t } from './texts.js'; import { $, esc, icon } from './ui.js'; import { deviceName } from './link.js';
export function call(s) {
  s.body.innerHTML = `<div class="call"><div class="stage"><video class="peer" autoplay playsinline disablepictureinpicture></video><p class="cmsg" hidden></p><video class="self" autoplay playsinline muted disablepictureinpicture hidden></video></div>
    <div class="lobby"><span class="big">${icon('call')}</span><h2>${esc(t('call.title', { name: s.d.name }))}</h2><p class="dim">${esc(t('call.text'))}</p><p class="err" role="alert"></p><button class="btn primary big" data-t="dial">${icon('call')}${esc(t('call.dial'))}</button></div>
    <div class="cbar" hidden><span class="ctime">00:00</span><button class="cbtn" data-t="cmic" aria-pressed="true"></button><button class="cbtn" data-t="ccam" aria-pressed="true"></button><button class="cbtn end" data-t="hang" aria-label="${esc(t('call.hang'))}" title="${esc(t('call.hang'))}">${icon('hang')}</button></div></div>`;
  const E = { peer: $('.peer', s.body), self: $('.self', s.body), lobby: $('.lobby', s.body), bar: $('.cbar', s.body), msg: $('.cmsg', s.body), err: $('.err', s.body), time: $('.ctime', s.body) }; let local = null; let far = { cam: false, mic: false }; let t0 = 0; let tick = 0; s.wants = false;
  const tr = (k) => local && local.getTracks().find((x) => x.kind === k); const tell = () => s.send({ k: 'st', cam: !!(tr('video') && tr('video').enabled), mic: !!(tr('audio') && tr('audio').enabled) });
  const draw = () => { const b = (sel, k, on, has) => { const e = $(sel, s.body); e.innerHTML = icon(k === 'mic' ? (on ? 'mic' : 'micOff') : on ? 'cam' : 'camOff'); e.disabled = !has; e.setAttribute('aria-pressed', String(!!on)); const n = t(has ? (on ? `call.${k}On` : `call.${k}Off`) : `call.${k}None`); e.title = n; e.setAttribute('aria-label', n); }; const a = tr('audio'); const v = tr('video'); b('[data-t=cmic]', 'mic', a && a.enabled, !!a); b('[data-t=ccam]', 'cam', v && v.enabled, !!v); E.self.hidden = !(v && v.enabled); E.msg.hidden = !s.live || far.cam; E.msg.textContent = t('call.peerNoCam'); };
  const free = () => { if (local) local.getTracks().forEach((x) => x.stop()); local = null; E.self.srcObject = null; E.peer.srcObject = null; clearInterval(tick); t0 = 0; E.bar.hidden = true; E.lobby.hidden = false; };
  async function dial() {
    E.err.textContent = ''; const M = navigator.mediaDevices; if (!M || !M.getUserMedia) { E.err.textContent = t('call.noMedia'); return; }
    try { local = await M.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true }, video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' } }); } catch { try { local = await M.getUserMedia({ audio: true }); } catch { E.err.textContent = t('call.denied'); return; } }
    const v = tr('video'); if (v) { E.self.srcObject = new MediaStream([v]); E.self.hidden = false; } E.lobby.hidden = true; far = { cam: false, mic: false };
    s.open({ name: deviceName() }, (ch) => { ch.onmessage = (e) => { let m; try { m = JSON.parse(e.data); } catch { return; } if (m && m.k === 'st') { far = { cam: m.cam === true, mic: m.mic === true }; draw(); } }; }, (st) => { E.peer.srcObject = st; E.peer.play().catch(() => {}); }, local);
  }
  s.connect = dial; s.up = () => { t0 = Date.now(); E.bar.hidden = false; tell(); draw(); tick = setInterval(() => { const n = Math.floor((Date.now() - t0) / 1000); E.time.textContent = `${String(Math.floor(n / 60)).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`; }, 500); };
  s.down = () => { free(); s.wants = false; };
  s.tool = (a) => { if (a === 'dial') dial(); else if (a === 'hang') { if (s.link) s.link.close(); else free(); s.say(''); } else if (a === 'cmic' || a === 'ccam') { const x = tr(a === 'cmic' ? 'audio' : 'video'); if (x) { x.enabled = !x.enabled; tell(); draw(); } } };
  s.leave = () => false; s.busy = () => s.live; s.stop = free; draw();
  s.test = { get far() { return far; }, peerTracks: () => (E.peer.srcObject ? E.peer.srcObject.getTracks().map((x) => x.kind) : []) };
}
