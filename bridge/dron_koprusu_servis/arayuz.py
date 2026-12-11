"""Hepgo Köprü Servisi — yerel web arayüzü (tek sayfa; dış kaynak yüklemez)."""

SAYFA = r"""<!doctype html>
<html lang="tr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>HEPGO Dron Köprüsü</title>
<style>
:root{--bg:#0f1720;--kart:#18232f;--cizgi:#2a3948;--yazi:#e6edf3;--soluk:#93a4b5;--mavi:#3b82f6;--yesil:#22c55e;--sari:#eab308;--kirmizi:#ef4444}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--yazi);font:14px/1.45 system-ui,Segoe UI,Roboto,sans-serif}
header{display:flex;align-items:center;gap:12px;padding:14px 20px;border-bottom:1px solid var(--cizgi);flex-wrap:wrap}
header h1{font-size:17px;margin:0}header .sag{margin-left:auto;color:var(--soluk);font-size:12px}
main{max-width:1100px;margin:0 auto;padding:18px 20px 60px}
.kart{background:var(--kart);border:1px solid var(--cizgi);border-radius:10px;padding:14px 16px;margin-bottom:14px}
.kart h2{font-size:14px;margin:0 0 10px;display:flex;align-items:center;gap:8px}
.satir{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.soluk{color:var(--soluk)}.kucuk{font-size:12px}
input,select{background:#0f1720;color:var(--yazi);border:1px solid var(--cizgi);border-radius:6px;padding:6px 8px;font:inherit}
input:focus,select:focus{outline:1px solid var(--mavi)}
.izgara select,.izgara input{width:100%;max-width:100%}
button{background:#22303f;color:var(--yazi);border:1px solid var(--cizgi);border-radius:6px;padding:6px 12px;font:inherit;cursor:pointer}
button:hover{border-color:var(--mavi)}button.ana{background:var(--mavi);border-color:var(--mavi);color:#fff}
button.tehlike{color:#fca5a5}button:disabled{opacity:.5;cursor:default}
.rozet{display:inline-block;padding:1px 8px;border-radius:999px;font-size:12px;border:1px solid var(--cizgi);white-space:nowrap}
.rozet.y{color:var(--yesil);border-color:#14532d;background:#0b2a17}.rozet.s{color:var(--sari);border-color:#713f12;background:#2a2008}
.rozet.k{color:#fca5a5;border-color:#7f1d1d;background:#2a0d0d}.rozet.g{color:var(--soluk)}
.hat{border:1px solid var(--cizgi);border-radius:8px;padding:12px;margin-bottom:10px}
.hat .bas{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:8px}
.hat .bas b{font-size:14px}.izgara{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px 16px}
label{display:block;font-size:12px;color:var(--soluk);margin-bottom:2px}
table{border-collapse:collapse;width:100%}td,th{padding:6px 8px;border-bottom:1px solid var(--cizgi);text-align:left;font-size:13px}
th{color:var(--soluk);font-weight:500}
#gunluk{background:#0b1118;border:1px solid var(--cizgi);border-radius:8px;padding:8px 10px;height:220px;overflow:auto;font:12px/1.5 ui-monospace,Consolas,monospace;white-space:pre-wrap}
#uyari{display:none;background:#2a0d0d;border:1px solid #7f1d1d;color:#fca5a5;padding:8px 12px;border-radius:8px;margin-bottom:12px}
#bilgi{display:none;background:#0b2a17;border:1px solid #14532d;color:#86efac;padding:8px 12px;border-radius:8px;margin-bottom:12px}
.gizli{display:none!important}
</style></head><body>
<header><h1>HEPGO Dron Köprüsü Servisi</h1><span id="ustRozet" class="rozet g">bağlanıyor…</span>
<span class="sag" id="ustBilgi"></span></header>
<main>
<div id="uyari"></div><div id="bilgi"></div>

<div id="girisKart" class="kart gizli"><h2>Giriş</h2>
<div class="satir"><input id="girisParola" type="password" placeholder="Arayüz parolası" autocomplete="current-password">
<button class="ana" id="girisBtn">Giriş yap</button></div></div>

<div id="icerik" class="gizli">
<div class="kart"><h2>Köprü kodu <span id="kodRozet" class="rozet g"></span></h2>
<div class="soluk kucuk" style="margin-bottom:8px">HEPGO › Saha Yönetimi › Dron Yönetimi › Dron Köprüleri'nde köprü ekleyince (ya da "Kodu yenile" deyince) verilen kodu buraya yapıştırın.
Tek kod bütün bağlantılar ve kameralar için kullanılır. Kod kaydedildikten sonra buradan okunamaz.</div>
<div class="satir"><input id="kod" type="password" style="flex:1;min-width:260px" placeholder="alan-adı/anahtar" autocomplete="off" spellcheck="false">
<button class="ana" id="kodBtn">Kaydet ve bağlan</button><button class="tehlike gizli" id="kodSil">Kodu sil</button></div></div>

<div class="kart"><h2>Bağlantılar <span class="soluk kucuk" id="hatSay"></span><span style="margin-left:auto"></span>
<button id="hatEkle">+ Bağlantı ekle</button></h2>
<div class="soluk kucuk" style="margin-bottom:10px">Her bağlantı ayrı bir hattır (seri port / UDP / TCP). 1. hat köprünün kendisidir; eklediğiniz hatlar HEPGO'da
"&lt;köprü adı&gt; · Hat 2, Hat 3…" adıyla ayrı köprü olarak görünür ve uçuşun bağlantı ayarında köprü olarak seçilir. Bağlantıyı buradan tanımlayabilir
ya da boş bırakıp HEPGO Canlı Uçuş'taki "Bağlan" düğmesiyle (uçuşta seçilen ayarla) açtırabilirsiniz.</div>
<div id="hatlar"></div></div>

<div class="kart"><h2>Kameralar <span id="vidRozet" class="rozet g"></span></h2>
<div class="soluk kucuk" style="margin-bottom:8px">Kameralar HEPGO › Dron Yönetimi › Kameralar'da tanımlanır ve bu köprüye bağlanır; burada yalnız durumları görünür.
Birden çok kamera aynı anda taşınır. Yayın, biri izlemeye başlayınca açılır.</div>
<div id="kameralar"></div>
<div class="satir kucuk soluk" style="margin-top:8px"><span id="ffmpegBilgi"></span></div></div>

<div class="kart"><h2>Ayarlar</h2>
<div class="izgara">
<div><label>Web arayüzü portu</label><input id="aPort" type="number" min="1024" max="65535" style="width:120px"></div>
<div><label>Ağdaki diğer cihazlardan erişim</label><select id="aAg"><option value="0">Kapalı (yalnız bu bilgisayar)</option><option value="1">Açık (parola zorunlu)</option></select></div>
<div><label>Arayüz parolası <span id="aParolaDurum"></span></label><input id="aParola" type="password" placeholder="değiştirmek için yazın (en az 8)" autocomplete="new-password"></div>
<div><label>Görüntü köprüsü</label><select id="aGor"><option value="1">Açık</option><option value="0">Kapalı</option></select></div>
<div><label>ffmpeg yolu (boş = kurulumla gelen)</label><input id="aFfmpeg" style="width:100%" placeholder="otomatik" spellcheck="false"></div>
</div>
<div class="satir" style="margin-top:10px"><button class="ana" id="ayarBtn">Ayarları kaydet</button>
<button id="parolaSil" class="gizli">Parolayı kaldır</button><button id="cikisBtn" class="gizli">Çıkış</button></div></div>

<div class="kart"><h2>Günlük</h2><div id="gunluk"></div></div>
</div></main>
<script>
"use strict";
var D=null,sonG=0,kirli={},ayarKirli=false,ilk=true;
function $(i){return document.getElementById(i)}
function el(t,o,c){var e=document.createElement(t);if(o)for(var k in o){if(k==="text")e.textContent=o[k];else if(k==="cls")e.className=o[k];else if(k.slice(0,2)==="on")e.addEventListener(k.slice(2),o[k]);else e.setAttribute(k,o[k])}
(c||[]).forEach(function(x){if(x!=null)e.appendChild(typeof x==="string"?document.createTextNode(x):x)});return e}
function uyar(m){var u=$("uyari");u.textContent=m||"";u.style.display=m?"block":"none";if(m)setTimeout(function(){if(u.textContent===m)u.style.display="none"},9000)}
function bilgi(m){var u=$("bilgi");u.textContent=m||"";u.style.display=m?"block":"none";if(m)setTimeout(function(){if(u.textContent===m)u.style.display="none"},5000)}
function ist(yol,govde){return fetch(yol,govde===undefined?{credentials:"same-origin"}:{method:"POST",credentials:"same-origin",
headers:{"Content-Type":"application/json","X-Hepgo-Kopru":"1"},body:JSON.stringify(govde||{})}).then(function(r){return r.json().then(function(j){
if(r.status===401&&j.giris){girisGoster(true);throw new Error("Giriş gerekli")}if(!r.ok)throw new Error(j.hata||("Hata "+r.status));return j})})}
function yap(yol,govde,tamam){return ist(yol,govde).then(function(j){uyar("");if(tamam)bilgi(tamam);ilk=true;yenile();return j}).catch(function(e){uyar(e.message)})}
function girisGoster(a){$("girisKart").classList.toggle("gizli",!a);$("icerik").classList.toggle("gizli",a)}
var SUNUCU={connected:["Sunucuya bağlı","y"],connecting:["Bağlanıyor…","s"],retry:["Yeniden deniyor","s"],fatal:["Hata","k"],stopped:["Durdu","g"],
bekliyor:["Bekliyor","g"],kod_yok:["Kod yok","g"]};
var BAG={open:["Dron bağlantısı açık","y"],lost:["Bağlantı koptu","k"],error:["Bağlantı hatası","k"],closed:["Kapalı","g"],kapali:["Kapalı","g"]};
function rozet(harita,d){var x=harita[d]||[d||"—","g"];return el("span",{cls:"rozet "+x[1],text:x[0]})}

function hatCiz(h){
  var k=kirli[h.no]||{},b=k.b||h.yerel.baglanti||{type:""},tur=b.type||"";
  var kutu=el("div",{cls:"hat"});
  var adI=el("input",{value:k.ad!==undefined?k.ad:h.ad,placeholder:"ad (ör. RFD900, GSM)",style:"width:170px",oninput:function(){isaret(h.no).ad=adI.value}});
  kutu.appendChild(el("div",{cls:"bas"},[el("b",{text:"Hat "+h.no}),adI,rozet(SUNUCU,h.sunucu.durum),rozet(BAG,h.baglanti.acik?"open":h.baglanti.durum),
    h.site_adi?el("span",{cls:"soluk kucuk",text:"HEPGO'da: "+h.site_adi+(h.oturum?" · oturum #"+h.oturum:"")}):null]));
  var ayr=[];if(h.sunucu.ayrinti&&h.sunucu.durum!=="connected")ayr.push(h.sunucu.ayrinti);
  if(h.baglanti.acik&&h.baglanti.metin)ayr.push(h.baglanti.metin);else if(h.baglanti.ayrinti)ayr.push(h.baglanti.ayrinti);
  if(h.sayac.dron)ayr.push("dron sysid "+h.sayac.dron);
  if(h.baglanti.acik)ayr.push("alınan "+(h.sayac.rx||0)+" · gönderilen "+(h.sayac.tx||0)+(h.sayac.son_veri_sn!=null?" · son veri "+h.sayac.son_veri_sn+" sn önce":" · veri bekleniyor"));
  if(ayr.length)kutu.appendChild(el("div",{cls:"soluk kucuk",style:"margin-bottom:8px",text:ayr.join(" · ")}));
  var turS=el("select",{onchange:function(){isaret(h.no).b={type:turS.value};ciz()}},[["","Yerel tanım yok (HEPGO'dan açılır)"],["serial","Seri port (USB / telemetri radyosu)"],["udp","UDP"],["tcp","TCP"]]
    .map(function(o){var e=el("option",{value:o[0],text:o[1]});if(o[0]===tur)e.selected=true;return e}));
  var alan=el("div",{cls:"izgara"},[el("div",null,[el("label",{text:"Bağlantı türü"}),turS])]);
  function gir(ad,anahtar,ek){var i=el("input",Object.assign({value:b[anahtar]!==undefined&&b[anahtar]!==null?b[anahtar]:""},ek||{}));
    i.addEventListener("input",function(){var x=isaret(h.no);x.b=x.b||JSON.parse(JSON.stringify(b));x.b[anahtar]=i.value});alan.appendChild(el("div",null,[el("label",{text:ad}),i]));return i}
  if(tur==="serial"){
    var ps=el("select",{onchange:function(){var x=isaret(h.no);x.b=x.b||JSON.parse(JSON.stringify(b));x.b.serial=ps.value}});
    var liste=(D.portlar||[]).map(function(p){return p.ad});if(b.serial&&liste.indexOf(b.serial)<0)liste.unshift(b.serial);
    if(!liste.length)ps.appendChild(el("option",{value:"",text:"(seri port bulunamadı)"}));
    liste.forEach(function(p){var a=(D.portlar||[]).filter(function(q){return q.ad===p})[0];var o=el("option",{value:p,text:p+(a&&a.aciklama?" — "+a.aciklama:"")});if(p===b.serial)o.selected=true;ps.appendChild(o)});
    if(!b.serial&&liste.length){b.serial=liste[0]}
    alan.appendChild(el("div",null,[el("label",{text:"Seri port"}),ps]));
    var bs=el("select",{onchange:function(){var x=isaret(h.no);x.b=x.b||JSON.parse(JSON.stringify(b));x.b.baud=+bs.value}});
    [57600,115200,230400,460800,921600,38400,19200,9600].forEach(function(v){var o=el("option",{value:v,text:v});if(+(b.baud||57600)===v)o.selected=true;bs.appendChild(o)});
    alan.appendChild(el("div",null,[el("label",{text:"Baud"}),bs]));
  }else if(tur==="udp"){gir("Dinleme adresi","host",{placeholder:"0.0.0.0"});gir("Port","port",{type:"number",placeholder:"14550"})}
  else if(tur==="tcp"){gir("Adres","host",{placeholder:"192.168.1.10"});gir("Port","port",{type:"number",placeholder:"5760"})}
  if(tur){var oto=el("select",{onchange:function(){isaret(h.no).oto=oto.value==="1"}},[["1","Açılışta otomatik bağlan"],["0","Elle / HEPGO'dan"]].map(function(o){
    var e=el("option",{value:o[0],text:o[1]});if((k.oto!==undefined?k.oto:h.yerel.oto)===(o[0]==="1"))e.selected=true;return e}));
    alan.appendChild(el("div",null,[el("label",{text:"Başlatma"}),oto]))}
  var mp=el("input",{value:k.mp!==undefined?k.mp:h.yerel.mp_udp,placeholder:"kapalı (ör. 0.0.0.0:"+(14550+h.no)+")",oninput:function(){isaret(h.no).mp=mp.value}});
  alan.appendChild(el("div",null,[el("label",{text:"Yerel Mission Planner (UDP)"}),mp]));
  kutu.appendChild(alan);
  var dug=el("div",{cls:"satir",style:"margin-top:10px"});
  dug.appendChild(el("button",{cls:kirli[h.no]?"ana":"",text:"Kaydet",onclick:function(){kaydet(h,b)}}));
  if(h.baglanti.acik)dug.appendChild(el("button",{text:"Bağlantıyı kes",onclick:function(){yap("/api/hat-kes",{no:h.no},"Bağlantı kapatıldı")}}));
  else if(h.yerel.baglanti&&h.sunucu.durum!=="kod_yok")dug.appendChild(el("button",{text:"Bağlan",onclick:function(){yap("/api/hat-baglan",{no:h.no},"Bağlantı açıldı")}}));
  if(h.bitti||h.sunucu.durum==="fatal")dug.appendChild(el("button",{text:"Sunucuya yeniden bağlan",onclick:function(){yap("/api/hat-yeniden",{no:h.no})}}));
  if(h.no!==1)dug.appendChild(el("button",{cls:"tehlike",text:"Hattı sil",onclick:function(){if(confirm("Hat "+h.no+" silinsin mi?")){delete kirli[h.no];yap("/api/hat-sil",{no:h.no},"Hat silindi")}}}));
  kutu.appendChild(dug);return kutu}
function isaret(no){if(!kirli[no])kirli[no]={};return kirli[no]}
function kaydet(h,b){var k=kirli[h.no]||{},g={no:h.no};
  if(k.ad!==undefined)g.ad=k.ad;if(k.mp!==undefined)g.mp_udp=k.mp;if(k.oto!==undefined)g.oto=k.oto;
  var bb=k.b||b;g.baglanti=bb&&bb.type?bb:null;
  ist("/api/hat",g).then(function(){delete kirli[h.no];uyar("");bilgi("Hat "+h.no+" kaydedildi");ilk=true;yenile()}).catch(function(e){uyar(e.message)})}

function ciz(){
  if(!D)return;var ae=document.activeElement,odak=ae&&(ae.tagName==="INPUT"||ae.tagName==="SELECT")&&ae.closest&&ae.closest("#hatlar");
  var bagli=D.hatlar.filter(function(h){return h.sunucu.durum==="connected"}).length;
  $("ustRozet").className="rozet "+(bagli?"y":D.kod.tanimli?"s":"g");
  $("ustRozet").textContent=D.kod.tanimli?(bagli+" / "+D.hatlar.length+" hat sunucuya bağlı"):"köprü kodu bekleniyor";
  $("ustBilgi").textContent="sürüm "+D.surum+" · "+D.cihaz;
  $("kodRozet").className="rozet "+(D.kod.tanimli?"y":"s");$("kodRozet").textContent=D.kod.tanimli?"tanımlı · "+D.kod.alan:"girilmedi";
  $("kodSil").classList.toggle("gizli",!D.kod.tanimli);
  $("hatSay").textContent="("+D.hatlar.length+" / "+D.max_hat+")";$("hatEkle").disabled=D.hatlar.length>=D.max_hat;
  if(!odak||ilk){var hk=$("hatlar");hk.textContent="";D.hatlar.forEach(function(h){hk.appendChild(hatCiz(h))})}
  var g=D.goruntu,v=g.canli,kk=$("kameralar");kk.textContent="";
  var VS={bagli:["Görüntü sunucusuna bağlı","y"],connected:["Görüntü sunucusuna bağlı","y"]};
  if(!g.etkin){$("vidRozet").className="rozet g";$("vidRozet").textContent="kapalı"}
  else if(!v){$("vidRozet").className="rozet g";$("vidRozet").textContent="kod bekleniyor"}
  else{var x=VS[v.sunucu];$("vidRozet").className="rozet "+(x?x[1]:"s");$("vidRozet").textContent=x?x[0]:(v.sunucu||"—")+(v.ayrinti?" · "+v.ayrinti:"")}
  if(v&&v.kameralar.length){var t=el("table",null,[el("tr",null,["Kamera","Durum","İzleniyor","Ayrıntı"].map(function(s){return el("th",{text:s})}))]);
    v.kameralar.forEach(function(c){var o=c.olcum||{};t.appendChild(el("tr",null,[el("td",{text:(c.ad||"")+" (#"+c.id+")"}),el("td",{text:c.durum||"—"}),el("td",{text:c.istek?"evet":"hayır"}),
      el("td",{cls:"soluk",text:[c.ayrinti,o.fps?o.fps+" fps":"",o.kbps?o.kbps+" kb/sn":""].filter(Boolean).join(" · ")})]))});kk.appendChild(t)}
  else kk.appendChild(el("div",{cls:"soluk",text:g.etkin?"Bu köprüye bağlı kamera yok (HEPGO › Dron Yönetimi › Kameralar'dan ekleyin).":"Görüntü köprüsü kapalı."}));
  var ar=v&&v.araclar;$("ffmpegBilgi").textContent="ffmpeg: "+(ar?(ar.ffmpeg?"hazır":"BULUNAMADI — kamera yayını yapılamaz"):"—")+" ("+g.ffmpeg_bulunan+")";
  if(!ayarKirli||ilk){$("aPort").value=D.ayar.port;$("aAg").value=D.ayar.ag?"1":"0";$("aGor").value=g.etkin?"1":"0";$("aFfmpeg").value=g.ffmpeg||""}
  $("aParolaDurum").textContent=D.ayar.parola_var?"(tanımlı)":"(yok)";$("parolaSil").classList.toggle("gizli",!D.ayar.parola_var);$("cikisBtn").classList.toggle("gizli",!D.ayar.parola_var);
  var gl=$("gunluk"),dipte=gl.scrollTop+gl.clientHeight>=gl.scrollHeight-8;
  D.gunluk.forEach(function(s){gl.appendChild(document.createTextNode(s.t+"  "+s.m+"\n"));sonG=Math.max(sonG,s.i)});
  while(gl.childNodes.length>600)gl.removeChild(gl.firstChild);if(dipte)gl.scrollTop=gl.scrollHeight;ilk=false}
function yenile(){return ist("/api/durum?g="+sonG).then(function(j){D=j;girisGoster(false);ciz()}).catch(function(e){
  if(e.message!=="Giriş gerekli"){$("ustRozet").className="rozet k";$("ustRozet").textContent="servise ulaşılamıyor"}})}
["aPort","aAg","aGor","aFfmpeg","aParola"].forEach(function(i){$(i).addEventListener("input",function(){ayarKirli=true})});
$("girisBtn").onclick=function(){ist("/api/giris",{parola:$("girisParola").value}).then(function(){$("girisParola").value="";uyar("");yenile()}).catch(function(e){uyar(e.message)})};
$("girisParola").addEventListener("keydown",function(e){if(e.key==="Enter")$("girisBtn").click()});
$("kodBtn").onclick=function(){var k=$("kod").value.trim();if(!k){uyar("Köprü kodunu yapıştırın");return}yap("/api/kod",{kod:k},"Kod kaydedildi; bağlanılıyor").then(function(){$("kod").value=""})};
$("kodSil").onclick=function(){if(confirm("Köprü kodu silinsin mi? Bütün bağlantılar kapanır."))yap("/api/kod-sil",{},"Kod silindi")};
$("hatEkle").onclick=function(){yap("/api/hat",{},"Yeni hat eklendi; türünü seçip kaydedin").then(function(){ilk=true})};
$("ayarBtn").onclick=function(){var g={port:+$("aPort").value,ag:$("aAg").value==="1",etkin:$("aGor").value==="1",ffmpeg:$("aFfmpeg").value.trim()};
  if($("aParola").value)g.parola=$("aParola").value;
  ist("/api/ayar",g).then(function(j){ayarKirli=false;$("aParola").value="";uyar("");
    if(j.http_degisti){bilgi("Kaydedildi; arayüz yeni adresle açılıyor…");setTimeout(function(){location.href=location.protocol+"//"+location.hostname+":"+j.port+"/"},1800)}else{bilgi("Ayarlar kaydedildi");yenile()}}).catch(function(e){uyar(e.message)})};
$("parolaSil").onclick=function(){if(confirm("Parola kaldırılsın mı? Ağdan erişim de kapanır."))ist("/api/ayar",{parola_sil:true,ag:false}).then(function(j){bilgi("Parola kaldırıldı");ayarKirli=false;
  if(j.http_degisti)setTimeout(function(){location.reload()},1800);else yenile()}).catch(function(e){uyar(e.message)})};
$("cikisBtn").onclick=function(){ist("/api/cikis",{}).then(function(){location.reload()})};
yenile();setInterval(yenile,1500);
</script></body></html>
"""
