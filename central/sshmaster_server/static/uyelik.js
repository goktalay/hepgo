/* Skyrex üyelik — Üyeliğim sayfası (hesap.skyrex.com.tr/uyelik). Kart bilgisi bu sayfaya girilmez: ödeme iyzico'nun formunda yapılır. */
'use strict';
const $ = s => document.querySelector(s);
const root = $('#uy');
const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const qs = new URLSearchParams(location.search);
const money = v => Number(v).toLocaleString('tr-TR', { maximumFractionDigits: 2 });
const day = ts => (ts ? new Date(ts * 1000).toLocaleDateString('tr-TR', { day: 'numeric', month: 'long', year: 'numeric' }) : '');
const STATUS = { ACTIVE: ['Etkin', 'on'], UNPAID: ['Ödeme alınamadı', 'off'], CANCELED: ['İptal edildi', 'warn'], EXPIRED: ['Sona erdi', ''], PENDING: ['Bekliyor', 'warn'] };
let S = null, P = null, period = qs.get('donem') === 'yillik' ? 'yillik' : 'aylik', pick = qs.get('paket') || '';

async function api(path, opts = {}) {
  const r = await fetch(path, { method: opts.method || 'GET', credentials: 'same-origin',
    headers: { 'X-SSHM': '1', ...(opts.body ? { 'Content-Type': 'application/json' } : {}) }, body: opts.body ? JSON.stringify(opts.body) : undefined });
  const j = await r.json().catch(() => ({}));
  if (!r.ok) { const e = new Error(j.message || 'İşlem başarısız'); e.status = r.status; e.code = j.code; throw e; }
  return j;
}
const msg = (el, text, kind = 'err') => { el.innerHTML = text ? `<div class="msg ${kind}">${esc(text)}</div>` : ''; };

function rightText(k, r) {
  if (k === 'mt') return 'Tüm uygulamalar, tam erişim';
  if (k === 'hz') return `Günde ${money(r.token_gun)} token`;
  if (k === 'gt') return `Göktungu Başlangıç (${r.pilot || 1} pilot)`;
  if (k === 'hp') return !r.sirket ? 'Bu pakette erişim yok' : r.kullanici <= 1 ? 'Tek kullanıcılı şirket' : `${r.kullanici} kullanıcıya kadar şirket`;
  return '';
}

function headBox() {
  const s = S.subscription, p = S.plan;
  let line = 'Ücretsiz paket. Kart gerekmez.';
  if (S.kaynak === 'hediye') line = `Bu paket hesabınıza ${day(S.bitis)} tarihine kadar tanımlandı.`;
  else if (S.kaynak === 'abonelik' && s) {
    line = s.status === 'ACTIVE' ? `${s.period === 'yillik' ? 'Yıllık' : 'Aylık'} abonelik${s.period_end ? ` · sonraki ödeme ${day(s.period_end)}` : ''}`
      : s.status === 'CANCELED' ? `Abonelik iptal edildi; paketiniz ${day(s.period_end)} tarihine kadar açık.`
      : `Ödeme alınamadı. Kartınızı ${day(s.unpaid_until)} tarihine kadar güncellemezseniz paketiniz Ücretsiz'e döner.`;
    if (s.next_plan) line += ` Dönem sonunda ${esc((P.plans.find(x => x.key === s.next_plan) || {}).name || s.next_plan)} paketine geçilecek.`;
  }
  const st = s && S.kaynak === 'abonelik' ? STATUS[s.status] : null;
  const live = s && (s.status === 'ACTIVE' || s.status === 'UNPAID');
  return `<section class="box"><h2>${esc(p.name)} ${st ? `<span class="badge ${st[1]}">${st[0]}</span>` : ''}</h2>
    <p class="muted">${line}</p>
    <div class="prods">${Object.entries(S.products).map(([k, v]) => `<a href="${esc(v.site)}" target="_blank" rel="noopener"><b>${esc(v.ad)}</b>${esc(rightText(k, p.rights[k] || {}))}</a>`).join('')}</div>
    ${live ? `<div class="acts"><button class="btn sm" id="card">Kartı güncelle</button><button class="btn sm danger" id="cancel">Aboneliği iptal et</button></div>` : ''}
    <div id="hm"></div></section>`;
}

function consentHtml() {
  return `<label class="chk"><input type="checkbox" id="c1"><span><a href="/on-bilgilendirme" target="_blank">Ön Bilgilendirme Formu</a>'nu ve
    <a href="/mesafeli-satis" target="_blank">Mesafeli Satış Sözleşmesi</a>'ni okudum, onaylıyorum.</span></label>
    <label class="chk"><input type="checkbox" id="c2"><span>Hizmetin hemen başlamasını istiyorum; hizmet başladığında cayma hakkımın sona ereceğini ve
    aboneliğin seçtiğim dönemde, ben iptal edene kadar kendiliğinden yenileneceğini biliyorum.</span></label>`;
}

function buyBox() {
  const s = S.subscription, live = s && (s.status === 'ACTIVE' || s.status === 'UNPAID');
  const paid = P.plans.filter(x => x.monthly > 0);
  if (!paid.length) return '';
  if (live && s.status !== 'ACTIVE') return '';
  if (live) period = s.period;
  const list = paid.filter(x => !live || x.key !== s.plan);
  if (!list.length) return '';
  if (!list.some(x => x.key === pick)) pick = list[list.length - 1].key;
  const b = S.billing || {};
  const cards = list.map(x => `<label class="${x.key === pick ? 'on' : ''}"><input type="radio" name="pl" value="${esc(x.key)}" ${x.key === pick ? 'checked' : ''}>
    <b>${esc(x.name)}</b><br>${money(period === 'yillik' ? x.yearly : x.monthly)} ₺ / ${period === 'yillik' ? 'yıl' : 'ay'} <span class="muted small">KDV dahil</span>
    <div class="small muted">${['hz', 'gt', 'hp'].map(k => esc(rightText(k, x.rights[k] || {}))).join(' · ')}</div></label>`).join('');
  const off = !S.payment.enabled ? '<div class="msg info">Ödeme altyapısı açılış aşamasında; çok yakında buradan abone olabileceksiniz.</div>' : '';
  const form = live ? '' : `<h2>Fatura bilgileri</h2>
    <div class="row2"><div><label>Ad</label><input id="b_name" maxlength="50" value="${esc(b.name || '')}" autocomplete="given-name"></div>
    <div><label>Soyad</label><input id="b_surname" maxlength="50" value="${esc(b.surname || '')}" autocomplete="family-name"></div>
    <div><label>Cep telefonu</label><input id="b_gsm" maxlength="20" value="${esc(b.gsm || '')}" placeholder="05xx xxx xx xx" autocomplete="tel" inputmode="tel"></div>
    <div><label>T.C. kimlik no (şirketler için vergi no)</label><input id="b_identity" maxlength="11" inputmode="numeric" placeholder="${esc(b.identity_mask || '')}"></div></div>
    <label>Adres</label><input id="b_address" maxlength="300" value="${esc(b.address || '')}" autocomplete="street-address">
    <div class="row2"><div><label>İl</label><input id="b_city" maxlength="50" value="${esc(b.city || '')}" autocomplete="address-level1"></div>
    <div><label>Şirket unvanı (isteğe bağlı)</label><input id="b_company" maxlength="150" value="${esc(b.company || '')}"></div></div>
    <label>Vergi dairesi (isteğe bağlı)</label><input id="b_tax_office" maxlength="80" value="${esc(b.tax_office || '')}">
    <p class="hint">Bu bilgiler faturanız ve ödeme güvenliği için ödeme kuruluşu iyzico'ya iletilir. Kart bilgileriniz bir sonraki adımda iyzico'nun güvenli formuna girilir.</p>
    <p class="hs-iyz"><img src="/hs/img/iyzico-ile-ode.png" alt="iyzico ile Öde" width="176" height="26"></p>`;
  return `<section class="box"><h2>${live ? 'Paketi değiştir' : 'Paket seç'}</h2>${off}
    ${live ? '' : `<div class="seg"><button type="button" data-p="aylik" class="${period === 'aylik' ? 'on' : ''}">Aylık</button><button type="button" data-p="yillik" class="${period === 'yillik' ? 'on' : ''}">Yıllık (2 ay bizden)</button></div>`}
    <div class="pick">${cards}</div>${live ? '<p class="hint">Üst pakete geçiş hemen, alt pakete geçiş dönem sonunda uygulanır.</p>' : ''}${form}${consentHtml()}
    <button class="btn primary block" id="go" ${S.payment.enabled ? '' : 'disabled'}>${live ? 'Paketi değiştir' : 'Güvenli ödemeye geç'}</button><div id="bm"></div></section>`;
}

function render() {
  const o = qs.get('odeme');
  const top = o === 'ok' ? '<div class="msg ok">Ödemeniz alındı, paketiniz açıldı. Teşekkür ederiz.</div>'
    : o === 'kart' ? '<div class="msg ok">Kart bilgileriniz güncellendi.</div>'
    : o === 'hata' ? '<div class="msg err">Ödeme tamamlanamadı. Kartınızdan tahsilat yapılmadı; yeniden deneyebilirsiniz.</div>' : '';
  root.classList.remove('muted');
  root.innerHTML = `<p class="muted small">${esc(S.user.email)}</p>${top}${headBox()}${buyBox()}`;
  bind();
}

function bind() {
  const live = S.subscription && (S.subscription.status === 'ACTIVE' || S.subscription.status === 'UNPAID');
  root.querySelectorAll('[data-p]').forEach(b => { b.onclick = () => { period = b.dataset.p; render(); }; });
  root.querySelectorAll('input[name=pl]').forEach(r => { r.onchange = () => { pick = r.value; render(); }; });
  const cancel = $('#cancel'), card = $('#card'), go = $('#go');
  if (cancel) cancel.onclick = async () => {
    if (!confirm('Abonelik iptal edilsin mi? Paketiniz ödenmiş dönemin sonuna kadar açık kalır, kartınızdan yeniden ödeme alınmaz.')) return;
    cancel.disabled = true;
    try { await api('/api/uyelik/iptal', { method: 'POST' }); await load(); } catch (e) { cancel.disabled = false; msg($('#hm'), e.message); }
  };
  if (card) card.onclick = async () => {
    card.disabled = true;
    try { location.href = (await api('/api/uyelik/kart', { method: 'POST' })).url; } catch (e) { card.disabled = false; msg($('#hm'), e.message); }
  };
  if (go) go.onclick = async () => {
    const m = $('#bm');
    if (!$('#c1').checked || !$('#c2').checked) { msg(m, 'Devam etmek için iki onay kutusunu da işaretleyin.'); return; }
    go.disabled = true; msg(m, '');
    try {
      if (live) {
        const r = await api('/api/uyelik/degistir', { method: 'POST', body: { plan: pick, onay: true } });
        await load();
        msg($('#hm'), r.when === 'hemen' ? 'Paketiniz yükseltildi.' : 'Paket değişikliği dönem sonunda uygulanacak.', 'ok');
      } else {
        const billing = {};
        ['name', 'surname', 'gsm', 'identity', 'address', 'city', 'company', 'tax_office'].forEach(k => { billing[k] = $(`#b_${k}`).value.trim(); });
        location.href = (await api('/api/uyelik/odeme/baslat', { method: 'POST', body: { plan: pick, period, billing, onay: true } })).url;
      }
    } catch (e) { go.disabled = false; msg(m, e.message); }
  };
}

async function load() {
  try {
    [S, P] = await Promise.all([api('/api/uyelik/durum'), api('/api/uyelik/paketler')]);
  } catch (e) {
    if (e.status === 401 || e.status === 403) { location.href = `/giris?next=${encodeURIComponent('/uyelik' + location.search)}`; return; }
    root.textContent = e.message; return;
  }
  const lg = $('#hs-login');   // oturum açık: üstteki "Giriş" düğmesi "Çıkış" olur
  if (lg) { lg.textContent = 'Çıkış'; lg.classList.remove('primary'); lg.onclick = async ev => { ev.preventDefault(); await api('/api/mt/auth/logout', { method: 'POST' }).catch(() => {}); location.href = '/'; }; }
  render();
}
load();
