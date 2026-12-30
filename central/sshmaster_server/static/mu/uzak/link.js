// Master UI bilgisayarlarıyla konuşan katman: giriş, şifreleme, bilgisayar listesi, iletiler ve WebRTC oturumu. Arayüz app.js'tedir.
// Kaynak: masterui deposu web/. Şifre ve ondan türeyen anahtar bu tarayıcıdan çıkmaz; sunucu yalnız şifreli gövde görür (sözleşme: src/remote/core.js, devices.js).
const API = '/api/mu'; const enc = new TextEncoder(); const dec = new TextDecoder();
const b64 = (b) => { const a = new Uint8Array(b); let s = ''; for (let i = 0; i < a.length; i += 8192) s += String.fromCharCode(...a.subarray(i, i + 8192)); return btoa(s); };
const unb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
export const newId = () => [...crypto.getRandomValues(new Uint8Array(16))].map((x) => x.toString(16).padStart(2, '0')).join('');
const ID = /^[0-9a-f]{32}$/;
// Master UI'nin Android uygulaması içinde sayfa uygulamanın kendi dosyalarından açılır; istekler uygulamanın yerel köprüsünden geçer (android/bridge/uzak.js)
const HOST = globalThis.__muiHost || null; const send = HOST ? HOST.fetch : (u, o) => fetch(u, o);

export async function api(path, { method = 'POST', body, timeout = 20000, keepalive = false } = {}) {
  const c = new AbortController(); const t = setTimeout(() => c.abort(), timeout); let r;
  try { r = await send(API + path, { method, credentials: 'same-origin', keepalive, signal: c.signal, headers: { 'Content-Type': 'application/json', 'X-SSHM': '1' }, body: body ? JSON.stringify(body) : undefined }); const d = await r.json().catch(() => null); if (r.ok) return d; throw Object.assign(new Error((d && d.message) || String(r.status)), { status: r.status, code: (d && d.code) || '' }); } catch (e) { if (e.status) throw e; throw Object.assign(new Error('net'), { status: 0, code: 'net' }); } finally { clearTimeout(t); }
}

// ---- giriş: sunucuya şifre yerine ondan türeyen özet gider (hesap sayfasıyla aynı türetme)
const bits = async (raw, salt, iterations) => crypto.subtle.deriveBits({ name: 'PBKDF2', hash: 'SHA-256', salt, iterations }, await crypto.subtle.importKey('raw', raw, 'PBKDF2', false, ['deriveBits']), 256);
export async function login(email, password) {
  const { kdf } = await api('/auth/prelogin', { body: { email } }); const pw = enc.encode(password); const master = await bits(pw, unb64(kdf.salt), kdf.iter);
  const r = await api('/auth/login', { body: { email, auth_hash: b64(await bits(master, pw, 1)), client: 'web', device: `Web · ${deviceName()}` } });
  const base = await crypto.subtle.importKey('raw', master, 'HKDF', false, ['deriveKey']); new Uint8Array(master).fill(0);
  const key = await crypto.subtle.deriveKey({ name: 'HKDF', hash: 'SHA-256', salt: new Uint8Array(0), info: enc.encode('mui-remote-v1') }, base, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);   // dışarı verilemeyen anahtar
  return { key, email: (r.user && r.user.email) || email };
}
export function deviceName(ua = navigator.userAgent) {
  const os = /iPhone/.test(ua) ? 'iPhone' : /iPad/.test(ua) || (/Macintosh/.test(ua) && navigator.maxTouchPoints > 1) ? 'iPad' : /Android/.test(ua) ? (/Mobile/.test(ua) ? 'Android telefon' : 'Android tablet') : /Windows/.test(ua) ? 'Windows' : /Mac/.test(ua) ? 'Mac' : /CrOS/.test(ua) ? 'Chromebook' : /Linux/.test(ua) ? 'Linux' : 'Web';
  const br = /Edg/.test(ua) ? 'Edge' : /OPR/.test(ua) ? 'Opera' : /SamsungBrowser/.test(ua) ? 'Samsung Internet' : /Firefox|FxiOS/.test(ua) ? 'Firefox' : /Chrome|CriOS/.test(ua) ? 'Chrome' : /Safari/.test(ua) ? 'Safari' : ''; return [os, br].filter(Boolean).join(' · ');
}

// ---- "bu tarayıcıda açık kalsın": anahtar tarayıcının deposunda, okunamaz (extractable: false) biçimde durur
const db = () => new Promise((ok, no) => { const q = indexedDB.open('mui-uzak', 1); q.onupgradeneeded = () => q.result.createObjectStore('s'); q.onsuccess = () => ok(q.result); q.onerror = () => no(q.error); });
async function store(mode, fn) { const d = await db(); try { return await new Promise((ok, no) => { const t = d.transaction('s', mode); const q = fn(t.objectStore('s')); t.oncomplete = () => ok(q.result); t.onerror = t.onabort = () => no(t.error); }); } finally { d.close(); } }
export const saved = { get: () => store('readonly', (s) => s.get('oturum')).catch(() => null), put: (v) => store('readwrite', (s) => s.put(v, 'oturum')).catch(() => {}), clear: () => store('readwrite', (s) => s.delete('oturum')).catch(() => {}) };

// ---- bilgisayar listesi ve iletiler
// card: bu cihazın listede görünen bilgisi (verilmezse tarayıcı: yalnız bağlanan taraf). Master UI'nin Android uygulaması tableti bağlanılabilen bir cihaz olarak yazar (android/bridge/uzakhost.js)
export function createLink({ id, key, name = deviceName(), card = null, onList, onMessage, onState }) {
  let on = true; let sig = ''; let gen = 0; let wake = () => {}; let info = null; let fails = 0; const box = new Map(); const busy = new Set();
  const seal = async (o) => { const iv = crypto.getRandomValues(new Uint8Array(12)); const ct = new Uint8Array(await crypto.subtle.encrypt({ name: 'AES-GCM', iv }, key, enc.encode(JSON.stringify(o)))); const a = new Uint8Array(12 + ct.length); a.set(iv); a.set(ct, 12); return b64(a); };
  const open = async (s) => { try { const a = unb64(s); return JSON.parse(dec.decode(await crypto.subtle.decrypt({ name: 'AES-GCM', iv: a.subarray(0, 12) }, key, a.subarray(12)))); } catch { return null; } };
  async function rows(list) {
    const out = []; let bad = 0; for (const r of list || []) { const i = await open(r.info); if (!i) bad++; if (!i || typeof i.name !== 'string' || r.id === id || i.web) continue; out.push({ id: r.id, name: i.name.slice(0, 80), os: String(i.os || '').slice(0, 60), ver: String(i.ver || '').slice(0, 20), open: i.open === true, sh: i.sh === true, pw: i.pw === true, cam: i.cam === true, online: !!r.online, seen: (Number(r.seen) || 0) * 1000 }); }
    return { list: out.sort((a, b) => b.online - a.online || a.name.localeCompare(b.name)), hidden: bad > 0 && !out.length };
  }
  async function loop(g) {
    while (on && g === gen) {
      let pause = 150;
      try {
        if (!info) info = await seal(card ? card(name) : { name, os: 'Web', web: true, open: false, pw: false, sh: false });
        const r = await api('/devices/poll', { body: { id, info, sig, wait: true }, timeout: 40000 });
        for (const m of r.messages || []) { const d = await open(m.blob); if (d && d.from === m.from && d.to === id && Array.isArray(d.m)) for (const x of d.m) if (x && typeof x.k === 'string' && ID.test(x.sid || '')) try { onMessage(m.from, x); } catch (e) { console.warn('ileti', e.message); } }
        if (g !== gen || !on) return; fails = 0; sig = String(r.sig || ''); onState('ok'); onList(await rows(r.devices));
      } catch (e) { if (g !== gen || !on) return; sig = ''; if (e.status === 401 || e.status === 403) { on = false; onState('out', e); return; } if (++fails > 1) onState('offline'); pause = Math.min(30000, 1000 * 2 ** Math.min(5, fails)); }
      await Promise.race([new Promise((r) => { setTimeout(r, pause); }), new Promise((r) => { wake = r; })]);
    }
  }
  const kick = () => { if (!on) return; gen++; wake(); loop(gen); };
  async function flush(to) { if (busy.has(to)) return; busy.add(to); try { while ((box.get(to) || []).length) { const l = box.get(to); box.set(to, []); try { await api('/devices/send', { body: { id, to, blob: await seal({ from: id, to, m: l.map((x) => x.m) }) } }); l.forEach((x) => x.ok()); } catch (e) { l.forEach((x) => x.no(e)); } } } finally { busy.delete(to); } }
  return { id, kick, changed: () => { info = null; kick(); }, send: (to, m) => new Promise((ok, no) => { if (!box.has(to)) box.set(to, []); box.get(to).push({ m, ok, no }); flush(to); }), stop({ forget = false } = {}) { on = false; gen++; wake(); return api('/devices/bye', { body: { id, forget }, keepalive: true, timeout: 4000 }).catch(() => {}); } };
}

// ---- oturum: uzak masaüstü ('ask'), konsol ('sh'), kamera ('cam'), dosyalar ('fs'), sistem ('mon'), görüşme ('call'; local: gönderilecek kamera ve mikrofon). Bilgisayar offer gönderir, veri doğrudan akar
const AGAIN = 5000; const ANSWER = 20000; const WAIT = 55000; const LINK = 40000;
export function createSession({ link, to, kind, extra = {}, ice, local = null, onStage, onTrack = () => {}, onChannel, onEnd }) {
  const sid = newId(); let pc = null; let st = 'ask'; let timer = 0; let gone = 0; const early = []; let line = Promise.resolve(); const T = (ms, why) => { clearTimeout(timer); timer = setTimeout(() => end(why, true), ms); };
  const tell = (m) => link.send(to, { ...m, sid });
  function end(why, say) { if (st === 'end') return; st = 'end'; clearTimeout(timer); clearTimeout(gone); if (say) tell({ k: 'bye', why }).catch(() => {}); if (pc) { pc.onconnectionstatechange = null; pc.close(); } onEnd(why); }
  const ask = () => tell({ k: kind, ...extra }); onStage('ask'); T(ANSWER, 'silent'); ask().catch((e) => end(e.status === 404 ? 'away' : 'net')); for (const ms of [AGAIN, AGAIN * 2]) setTimeout(() => { if (st === 'ask') ask().catch(() => {}); }, ms);
  async function offer(m) {
    if (pc) return; st = 'link'; onStage('link'); T(LINK, 'link'); const p = pc = new RTCPeerConnection({ iceServers: ice });
    p.onicecandidate = (e) => { if (e.candidate) tell({ k: 'ice', c: e.candidate.toJSON() }).catch(() => {}); }; const got = new MediaStream(); p.ontrack = (e) => { try { e.receiver.jitterBufferTarget = 0; } catch { /* yok */ } if (!got.getTracks().includes(e.track)) got.addTrack(e.track); onTrack(e.streams[0] || got, e.track); };
    p.ondatachannel = (e) => { const ch = e.channel; ch.binaryType = 'arraybuffer'; ch.onclose = () => end('peer'); const up = () => { if (st !== 'link') return; st = 'on'; clearTimeout(timer); onStage('on'); }; onChannel(ch); if (ch.readyState === 'open') up(); else ch.onopen = up; };
    p.onconnectionstatechange = () => { clearTimeout(gone); if (p.connectionState === 'failed') end('link', true); else if (p.connectionState === 'disconnected') { onStage('weak'); gone = setTimeout(() => end('link', true), 15000); } else if (p.connectionState === 'connected' && st === 'on') onStage('on'); };
    await p.setRemoteDescription({ type: 'offer', sdp: String(m.sdp) }); if (local) for (const x of p.getTransceivers()) { const tr = local.getTracks().find((q) => q.kind === x.receiver.track.kind); if (tr) { await x.sender.replaceTrack(tr); x.direction = 'sendrecv'; } } for (const c of early.splice(0)) await p.addIceCandidate(c); await p.setLocalDescription(await p.createAnswer()); await tell({ k: 'answer', sdp: p.localDescription.sdp });
  }
  return { sid, to, close: (why = 'closed') => end(why, true), stats: () => pc && pc.getStats(),
    take(from, m) { if (from !== to || m.sid !== sid) return false; if (st === 'end') return true;
      if (m.k === 'wait') { if (st === 'ask') { st = 'wait'; onStage('wait'); T(WAIT, 'silent'); } } else if (m.k === 'no' || m.k === 'bye') end(String(m.why || 'peer').slice(0, 20)); else if (m.k === 'offer') line = line.then(() => offer(m)).catch((e) => { console.warn('bağlantı', e.message); end('link', true); }); else if (m.k === 'ice') line = line.then(() => (pc && pc.remoteDescription ? pc.addIceCandidate(m.c) : early.push(m.c))).catch((e) => console.warn('ice', e.message)); return true; } };
}
