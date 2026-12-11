"""Hepgo Yer Kontrol Köprüsü (Windows masaüstü programı).

Hepgo kullanıcı adı / şifresiyle giriş yapılır; "Dronlar" ve "Kameralar" bölümlerinde sihirbazla kayıt eklenir (kayıtlar Hepgo'da tutulur:
/api/gcs/…). Karttaki ▶ ile o kaydın köprüsü çalışır: dron → kopru_core.Bridge (MAVLink ↔ /ws/drone/bridge), kamera → goruntu_core.VideoBridge
(ffmpeg → /ws/drone/video). Kayıt Hepgo › Yer Kontrol modülünde kendiliğinden çevrimiçi görünür. Bağlantı koparsa yeniden denenir.

Yapı: motor (bu dosya) yalnız 127.0.0.1'de dinleyen, belirteç korumalı küçük bir HTTP sunucusu açar; arayüz (arayuz.html) onu kullanır.
Pencere: pywebview (WebView2); açılamazsa varsayılan tarayıcı. Pencere kapatılınca program sistem tepsisine çekilir (pystray), köprüler çalışmayı sürdürür.

Komut satırı:  yer_kontrol.py [--tarayici] [--duman] [--veri DİZİN]
  --duman : pencere açmadan motoru ve yerel arayüz sunucusunu sınar (CI), 0 / 1 ile çıkar.
"""
import argparse
import asyncio
import collections
import http.cookiejar
import json
import os
import re
import secrets
import socket
import sys
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

_BURASI = Path(getattr(sys, '_MEIPASS', None) or Path(__file__).resolve().parent)
for _p in (_BURASI, _BURASI.parent / 'dron_koprusu'):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import goruntu_core  # noqa: E402
import kopru_core  # noqa: E402
from sabit import VERSION  # noqa: E402

AD = 'Hepgo Yer Kontrol Köprüsü'
VARSAYILAN_SUNUCU = 'caymaz.app'
SERI_SN = 180            # çizgi grafik penceresi (sn)
YENIDEN_SN = 3           # dron hattı koptuğunda yeniden deneme aralığı


def veri_dizini(ozel=None):
    if ozel:
        d = Path(ozel)
    elif sys.platform == 'win32':
        d = Path(os.environ.get('APPDATA') or Path.home()) / 'HepgoYerKontrol'
    else:
        d = Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'hepgo-yer-kontrol'
    d.mkdir(parents=True, exist_ok=True)
    return d


def ffmpeg_yolu():
    ad = 'ffmpeg.exe' if sys.platform == 'win32' else 'ffmpeg'
    for aday in (_BURASI / 'yuk' / ad, Path(sys.executable).resolve().parent / ad, _BURASI / ad):
        if aday.is_file():
            return str(aday)
    return ad


def seri_portlar():
    try:
        from serial.tools import list_ports
        return [{'ad': p.device, 'aciklama': (p.description or '')[:80]} for p in sorted(list_ports.comports(), key=lambda x: x.device)]
    except Exception:   # noqa: BLE001
        return []


# ======================================================================
class HepgoHata(Exception):
    def __init__(self, kod, mesaj):
        super().__init__(mesaj)
        self.kod = kod


class Hepgo:
    """Hepgo oturumu (çerez) + /api/gcs çağrıları."""

    def __init__(self):
        self.taban = None
        self.alan = None
        self.kullanici = None
        self.meta = None
        self._ac = None

    @staticmethod
    def coz(sunucu):
        """'caymaz.app' → ('https://caymaz.app', 'caymaz.app'); 'http://127.0.0.1:8791' (geliştirme) olduğu gibi."""
        s = (sunucu or '').strip().rstrip('/')
        if not s:
            raise HepgoHata(400, 'Sunucu adresi gerekli')
        if not s.lower().startswith(('http://', 'https://')):
            s = 'https://' + s
        alan = s.split('://', 1)[1].split('/', 1)[0]
        return s.split('://', 1)[0] + '://' + alan, alan

    def cagir(self, yol, govde=None, yontem=None, sure=20):
        if not self._ac:
            raise HepgoHata(401, 'Oturum açılmadı')
        veri = json.dumps(govde).encode() if govde is not None else None
        istek = urllib.request.Request(self.taban + yol, data=veri, method=yontem or ('POST' if veri is not None else 'GET'),
                                       headers={'Content-Type': 'application/json', 'User-Agent': 'HepgoYerKontrol/' + VERSION})
        try:
            with self._ac.open(istek, timeout=sure) as y:
                metin = y.read().decode('utf-8', 'replace')
                return json.loads(metin) if metin else None
        except urllib.error.HTTPError as e:
            try:
                ayrinti = json.loads(e.read().decode('utf-8', 'replace')).get('detail')
            except Exception:   # noqa: BLE001
                ayrinti = None
            raise HepgoHata(e.code, ayrinti if isinstance(ayrinti, str) else 'Sunucu hatası ({})'.format(e.code)) from None
        except (urllib.error.URLError, socket.timeout, TimeoutError, OSError) as e:
            raise HepgoHata(0, 'Sunucuya ulaşılamadı: {}'.format(getattr(e, 'reason', e))) from None

    def giris(self, sunucu, kullanici, sifre):
        self.taban, self.alan = self.coz(sunucu)
        self._ac = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        try:
            self.cagir('/api/auth/login', {'username': kullanici, 'password': sifre})
            self.meta = self.cagir('/api/gcs/meta')
        except HepgoHata as e:
            self._ac = None
            if e.kod in (401, 403) and 'gcs' not in str(e).lower():
                raise HepgoHata(e.kod, str(e) if e.kod == 401 else 'Bu kullanıcının Yer Kontrol modülü yetkisi yok') from None
            if e.kod == 404:
                raise HepgoHata(404, 'Bu sunucuda Yer Kontrol modülü yok') from None
            raise
        self.kullanici = (self.meta.get('user') or {}).get('name') or kullanici
        if self.taban.startswith('http://'):   # geliştirme sunucusu: köprü çekirdekleri de şifresiz WS kullansın
            os.environ['HEPGO_KOPRU_URL'] = 'ws://{}/ws/drone/bridge'.format(self.alan)
            os.environ['HEPGO_GORUNTU_URL'] = 'ws://{}/ws/drone/video'.format(self.alan)
        else:
            os.environ.pop('HEPGO_KOPRU_URL', None)
            os.environ.pop('HEPGO_GORUNTU_URL', None)

    def cikis(self):
        try:
            if self._ac:
                self.cagir('/api/auth/logout', {}, sure=5)
        except HepgoHata:
            pass
        self._ac = self.meta = self.kullanici = None

    @property
    def acik(self):
        return self._ac is not None


# ======================================================================
class Is:
    """Çalışan bir köprü (dron ya da kamera): kendi iş parçacığı + asyncio döngüsü, durum ve çizgi grafik serisi."""
    tur = '?'

    def __init__(self, kayit_id, ad):
        self.id, self.ad = kayit_id, ad
        self.basladi = time.time()
        self.sunucu = ('baglaniyor', '')        # (durum, ayrıntı)
        self.hat = ('bekliyor', '')
        self.kopma = 0                           # bu çalıştırmada kopma sayısı (sunucu ya da hat)
        self.bagli_s = 0.0                       # toplam bağlı geçen süre
        self._bagli_beri = None
        self.seri = collections.deque(maxlen=SERI_SN)   # (epoch, değer, durum: 2 bağlı / 1 kısmi / 0 kopuk)
        self.gunluk = collections.deque(maxlen=200)
        self.durdu = False
        self.olumcul = None
        self._son_sayac = 0
        self._ip = None

    def yaz(self, metin):
        self.gunluk.append((time.time(), str(metin)[:300]))

    def baslat(self):
        self._ip = threading.Thread(target=self._kos, daemon=True, name='{}-{}'.format(self.tur, self.id))
        self._ip.start()

    def _kos(self):
        try:
            asyncio.run(self._ana())
        except Exception as e:   # noqa: BLE001
            self.olumcul = self.olumcul or '{}: {}'.format(type(e).__name__, e)
            self.yaz('Köprü durdu: ' + self.olumcul)
        finally:
            self.durdu = True
            self._bagli(False)

    def _bagli(self, evet):
        if evet and self._bagli_beri is None:
            self._bagli_beri = time.time()
        elif not evet and self._bagli_beri is not None:
            self.bagli_s += time.time() - self._bagli_beri
            self._bagli_beri = None
            self.kopma += 0 if self.durdu else 1

    def sayac(self):
        return 0

    def seviye(self):
        return 0

    def ornekle(self):
        s = self.sayac()
        self.seri.append((int(time.time()), max(0, s - self._son_sayac), self.seviye()))
        self._son_sayac = s
        self._bagli(self.seviye() == 2)

    def ozet(self):
        return {'calisiyor': not self.durdu, 'basladi': self.basladi, 'sure_s': int(time.time() - self.basladi),
                'bagli_s': int(self.bagli_s + (time.time() - self._bagli_beri if self._bagli_beri else 0)), 'kopma': self.kopma,
                'sunucu': self.sunucu[0], 'sunucu_ayrinti': self.sunucu[1], 'hat': self.hat[0], 'hat_ayrinti': self.hat[1], 'seviye': self.seviye(),
                'hata': self.olumcul, 'seri': [[v, sv] for _, v, sv in self.seri], 'gunluk': [[int(t), m] for t, m in list(self.gunluk)[-40:]]}


class DronIsi(Is):
    tur = 'dron'

    def __init__(self, kayit, alan, anahtar):
        super().__init__(kayit['id'], kayit['name'])
        self.tanim = self.yerel_tanim(kayit['link'])
        self.kopru = kopru_core.Bridge('{}/{}'.format(alan, anahtar), ui=self._ui, link_spec=self.tanim, version='yk-' + VERSION)
        self._son_deneme = 0.0
        self.paket = 0
        self.arac = None

    @staticmethod
    def yerel_tanim(link):
        """Hepgo kaydındaki bağlantı → kopru_core tanımı. UDP: yerel portu dinler; UDPCI (UDP istemci): karşı adrese bağlanır."""
        t = link.get('type')
        if t == 'serial':
            return {'type': 'serial', 'serial': link.get('serial'), 'baud': int(link.get('baud') or 57600)}
        if t == 'tcp':
            return {'type': 'tcp', 'host': link.get('host') or '127.0.0.1', 'port': int(link.get('port') or 5760)}
        if t == 'udpci':
            return {'type': 'udp', 'mode': 'out', 'host': link.get('host') or '127.0.0.1', 'port': int(link.get('port') or 14550)}
        return {'type': 'udp', 'mode': 'in', 'host': '0.0.0.0', 'port': int(link.get('port') or 14550)}

    def _ui(self, olay, *a):
        if olay == 'server':
            self.sunucu = (a[0], str(a[1]) if len(a) > 1 else '')
            if a[0] == 'fatal':
                self.olumcul = self.sunucu[1]
            self.yaz('Sunucu: {} {}'.format(*self.sunucu))
        elif olay == 'link':
            self.hat = (a[0], str(a[1]) if len(a) > 1 else '')
            self.yaz('Dron hattı: {} {}'.format(*self.hat))
        elif olay == 'stats':
            self.paket = int(a[0].get('rx') or 0)
            self.arac = a[0].get('drone')
        elif olay == 'log':
            self.yaz(a[0] if a else '')

    def sayac(self):
        m = self.kopru.mav
        return m.rx if m is not None else self.paket

    def seviye(self):
        m = self.kopru.mav
        veri = m is not None and m.running and time.time() - (m.last_rx or 0) < 5
        if self.sunucu[0] == 'connected' and veri:
            return 2
        return 1 if (self.sunucu[0] == 'connected' or veri) else 0

    def ornekle(self):
        super().ornekle()
        # Hat açılamadı / koptu: köprü sunucuya bağlı kalır, hattı burada yeniden deneriz ("bağlantı koparsa tekrar bağlanmaya çalışmaya devam eder").
        if self.durdu or self.kopru.stopped or self.kopru.loop is None:
            return
        m = self.kopru.mav
        kopuk = self.hat[0] in ('error', 'lost', 'closed') or m is None or not m.running
        if kopuk and time.time() - self._son_deneme >= YENIDEN_SN:
            self._son_deneme = time.time()
            self.kopru.open_link_threadsafe(self.tanim)

    async def _ana(self):
        await self.kopru.run()

    def durdur(self):
        self.durdu = True
        self.kopru.stop()

    def ozet(self):
        o = super().ozet()
        o.update(paket=self.sayac(), arac=self.arac, hat_metin=kopru_core.link_text(self.tanim))
        return o


class KameraIsi(Is):
    tur = 'kamera'

    def __init__(self, kayit, alan, anahtar, araclar):
        super().__init__(kayit['id'], kayit['name'])
        self.kamera_id = kayit.get('camera_id')
        self.kopru = goruntu_core.VideoBridge(alan, anahtar, araclar, ui=self._ui, always=True, version='yk-' + VERSION)
        self.kam = ('bekliyor', '')

    def _ui(self, olay, *a):
        if olay == 'video':
            durum, ayrinti = str(a[0]), str(a[1]) if len(a) > 1 else ''
            if durum.startswith('#'):
                self.kam = (durum.split(' ', 1)[1] if ' ' in durum else durum, goruntu_core.redact(ayrinti))
                self.hat = self.kam
            else:
                self.sunucu = ({'bagli': 'connected', 'baglaniyor': 'connecting', 'yeniden': 'retry', 'hata': 'fatal'}.get(durum, durum), goruntu_core.redact(ayrinti))
                if durum == 'hata':
                    self.olumcul = ayrinti
            self.yaz('Görüntü: {} {}'.format(durum, goruntu_core.redact(ayrinti)))
        elif olay == 'log':
            self.yaz(goruntu_core.redact(a[0] if a else ''))

    def sayac(self):
        return int(self.kopru.sent or 0)

    def seviye(self):
        if self.sunucu[0] == 'connected' and self.kam[0] == 'canli':
            return 2
        return 1 if self.sunucu[0] == 'connected' else 0

    async def _ana(self):
        await self.kopru.run()

    def durdur(self):
        self.durdu = True
        self.kopru.stop()

    def ozet(self):
        o = super().ozet()
        o.update(paket=self.sayac(), kamera=self.kam[0], kamera_ayrinti=self.kam[1])
        return o


# ======================================================================
class Motor:
    def __init__(self, dizin):
        self.dizin = dizin
        self.ayar_yolu = dizin / 'ayar.json'
        self.ayar = {'sunucu': VARSAYILAN_SUNUCU, 'kullanici': ''}
        try:
            self.ayar.update(json.loads(self.ayar_yolu.read_text('utf-8')))
        except Exception:   # noqa: BLE001
            pass
        self.hepgo = Hepgo()
        self.isler = {}                    # ('dron'|'kamera', id) → Is
        self.kayitlar = {'dron': [], 'kamera': []}
        self.liste_hata = None
        self.kilit = threading.RLock()
        self.belirtec = secrets.token_urlsafe(24)
        self.araclar = None
        self.pencere = None                # arayüzden "tepsiye çek" / "kapat" için geri çağrılar
        self.kapaniyor = threading.Event()
        # uzaktan yönetim (web'den başlat / durdur / kapat): program kimliği kalıcıdır, komutlar ayrı iş parçacığında uygulanır
        if not re.match(r'^[A-Za-z0-9_-]{16,64}$', str(self.ayar.get('ornek') or '')):
            self.ayar['ornek'] = secrets.token_urlsafe(24)
            self.ayar_yaz()
        self.uzak_sonuc = []               # sunucuya bildirilecek komut sonuçları
        self.uzak_gorulen = set()          # uygulanmaya başlanan komut numaraları (yineleme önleme)
        self.uzak_gunluk = collections.deque(maxlen=20)
        self.uzak_hata = None
        self._veda = False
        threading.Thread(target=self._dongu, daemon=True, name='yk-dongu').start()

    def ayar_yaz(self):
        try:
            self.ayar_yolu.write_text(json.dumps(self.ayar, ensure_ascii=False, indent=1), 'utf-8')
        except OSError:
            pass

    # ---- arka plan: örnekleme (1 sn) + kayıt listesini yenileme (3 sn) ----
    def _dongu(self):
        n = 0
        while not self.kapaniyor.wait(1.0):
            n += 1
            for i in list(self.isler.values()):
                try:
                    i.ornekle()
                except Exception:   # noqa: BLE001
                    pass
            if n % 3 == 0 and self.hepgo.acik:
                self.listele(sessiz=True)
                self.yokla()

    # ---- uzaktan yönetim: sunucuyu yokla, web'den verilen komutları uygula ----
    def _yoklama_govdesi(self, veda=False):
        with self.kilit:
            calisan = [{'tur': t, 'id': k} for (t, k), i in self.isler.items() if not i.durdu]
            sonuc = list(self.uzak_sonuc)
        return {'inst': self.ayar['ornek'], 'host': socket.gethostname()[:60], 'ver': VERSION, 'running': calisan, 'results': sonuc, 'bye': veda}, sonuc

    def yokla(self):
        govde, sonuc = self._yoklama_govdesi()
        try:
            y = self.hepgo.cagir('/api/gcs/program/poll', govde, sure=8) or {}
            self.uzak_hata = None
        except HepgoHata as e:      # eski sunucu (404) ya da ağ hatası: köprüler etkilenmez
            self.uzak_hata = str(e)
            return
        with self.kilit:
            self.uzak_sonuc = [x for x in self.uzak_sonuc if x not in sonuc]
        for c in y.get('cmds') or []:
            n = c.get('n')
            if not isinstance(n, int) or n in self.uzak_gorulen:
                continue
            self.uzak_gorulen.add(n)
            threading.Thread(target=self._uzak_uygula, args=(c,), daemon=True, name='yk-uzak').start()

    def _uzak_uygula(self, c):
        cmd, tur, kid, hata = c.get('cmd'), c.get('tur'), c.get('id'), None
        ad = {'start': 'başlat', 'stop': 'durdur', 'restart': 'yeniden başlat', 'exit': 'programı kapat'}.get(cmd, str(cmd))
        try:
            if cmd == 'exit':
                self.uzak_gunluk.append((time.time(), 'Uzaktan komut: programı kapat'))
                self.veda()
                (self.pencere or {}).get('cik', self.kapat)()
                return
            if tur not in ('dron', 'kamera') or not isinstance(kid, int):
                raise HepgoHata(400, 'Komut geçersiz')
            if cmd == 'start':
                self.baslat(tur, kid)
            elif cmd == 'stop':
                self.durdur(tur, kid)
            elif cmd == 'restart':
                self.yenile(tur, kid)
            else:
                raise HepgoHata(400, 'Bilinmeyen komut')
        except Exception as e:   # noqa: BLE001
            hata = str(e) or type(e).__name__
        self.uzak_gunluk.append((time.time(), 'Uzaktan komut: {} · {} #{}{}'.format(ad, tur, kid, ' — ' + hata if hata else '')))
        with self.kilit:
            self.uzak_sonuc.append({'n': c['n'], 'ok': hata is None, 'error': hata})
        if self.hepgo.acik and not self.kapaniyor.is_set():
            self.yokla()            # sonucu bir sonraki tura bırakmadan bildir

    def veda(self):
        """Kapanırken sunucuya haber ver: web'de program hemen çevrimdışı görünsün (en iyi çaba)."""
        if self._veda or not self.hepgo.acik:
            return
        self._veda = True
        try:
            self.hepgo.cagir('/api/gcs/program/poll', self._yoklama_govdesi(veda=True)[0], sure=3)
        except HepgoHata:
            pass

    def listele(self, sessiz=False):
        try:
            m = self.hepgo.meta or {}
            d = self.hepgo.cagir('/api/gcs/drones') if m.get('drones') else []
            k = self.hepgo.cagir('/api/gcs/cameras') if m.get('cameras') else []
            self.kayitlar = {'dron': d, 'kamera': k}
            self.liste_hata = None
        except HepgoHata as e:
            self.liste_hata = str(e)
            if e.kod == 401:       # oturum süresi doldu: köprüler anahtarla çalışmayı sürdürür, arayüz yeniden giriş ister
                self.hepgo._ac = None
            if not sessiz:
                raise

    # ---- oturum ----
    def giris(self, sunucu, kullanici, sifre):
        self.hepgo.giris(sunucu or self.ayar.get('sunucu') or VARSAYILAN_SUNUCU, kullanici, sifre)
        self.ayar.update(sunucu=sunucu or self.ayar.get('sunucu') or VARSAYILAN_SUNUCU, kullanici=kullanici)
        self.ayar_yaz()
        self.listele(sessiz=True)

    def cikis(self):
        for a in list(self.isler):
            self.durdur(*a)
        self.veda()
        self._veda = False
        self.hepgo.cikis()
        self.kayitlar = {'dron': [], 'kamera': []}

    # ---- köprüler ----
    def _kayit(self, tur, kid):
        for r in self.kayitlar.get(tur) or []:
            if r['id'] == kid:
                return r
        raise HepgoHata(404, 'Kayıt bulunamadı')

    def baslat(self, tur, kid):
        with self.kilit:
            eski = self.isler.get((tur, kid))
            if eski and not eski.durdu:
                return
            self.listele(sessiz=True)
            r = self._kayit(tur, kid)
            if tur == 'dron':
                a = self.hepgo.cagir('/api/gcs/drones/{}/key'.format(kid))
                i = DronIsi({**r, 'link': a.get('link') or r['link']}, self.hepgo.alan, a['key'])
            else:
                a = self.hepgo.cagir('/api/gcs/cameras/{}/key'.format(kid))
                if self.araclar is None:
                    self.araclar = goruntu_core.Tools(ffmpeg=ffmpeg_yolu())
                i = KameraIsi(r, self.hepgo.alan, a['key'], self.araclar)
            self.isler[(tur, kid)] = i
            i.baslat()

    def durdur(self, tur, kid):
        with self.kilit:
            i = self.isler.pop((tur, kid), None)
        if i:
            i.durdur()

    def yenile(self, tur, kid):
        self.durdur(tur, kid)
        time.sleep(0.6)
        self.baslat(tur, kid)

    def kaydet(self, tur, govde, kid=None):
        yol = '/api/gcs/{}'.format('drones' if tur == 'dron' else 'cameras') + ('/{}'.format(kid) if kid else '')
        r = self.hepgo.cagir(yol, govde, 'PUT' if kid else 'POST')
        self.listele(sessiz=True)
        if kid and (tur, kid) in self.isler:      # çalışan köprü yeni ayarla yeniden başlasın
            threading.Thread(target=self.yenile, args=(tur, kid), daemon=True).start()
        return r

    def sil(self, tur, kid):
        self.durdur(tur, kid)
        self.hepgo.cagir('/api/gcs/{}/{}'.format('drones' if tur == 'dron' else 'cameras', kid), yontem='DELETE')
        self.listele(sessiz=True)

    def durum(self):
        def satirlar(tur):
            out = []
            for r in self.kayitlar.get(tur) or []:
                i = self.isler.get((tur, r['id']))
                out.append({**r, 'is': i.ozet() if i else None})
            return out
        return {'surum': VERSION, 'giris': self.hepgo.acik, 'kullanici': self.hepgo.kullanici, 'sunucu': self.hepgo.alan or self.ayar.get('sunucu'),
                'ayar': {'sunucu': self.ayar.get('sunucu') or VARSAYILAN_SUNUCU, 'kullanici': self.ayar.get('kullanici') or ''},
                'meta': self.hepgo.meta, 'liste_hata': self.liste_hata, 'calisan': sum(1 for i in self.isler.values() if not i.durdu),
                'dronlar': satirlar('dron'), 'kameralar': satirlar('kamera'), 'tepsi': bool(self.pencere and self.pencere.get('tepsi')),
                'uzak': {'acik': self.hepgo.acik and self.uzak_hata is None, 'hata': self.uzak_hata, 'gunluk': [[int(t), m] for t, m in self.uzak_gunluk]}}

    def aygitlar(self):
        return {'portlar': seri_portlar(), 'usb': goruntu_core.usb_devices(ffmpeg_yolu()), 'ffmpeg': bool(self._ffmpeg_var())}

    @staticmethod
    def _ffmpeg_var():
        import shutil
        y = ffmpeg_yolu()
        return Path(y).is_file() or shutil.which(y)

    def kapat(self):
        self.kapaniyor.set()
        self.veda()
        for i in list(self.isler.values()):
            try:
                i.durdur()
            except Exception:   # noqa: BLE001
                pass


# ======================================================================
def sunucu_kur(motor):
    sayfa = (_BURASI / 'arayuz.html').read_bytes()

    class Isleyici(BaseHTTPRequestHandler):
        server_version = 'YerKontrol'
        protocol_version = 'HTTP/1.1'

        def log_message(self, *a):   # noqa: D401 — sessiz
            pass

        def _yaz(self, kod, govde, tip='application/json; charset=utf-8'):
            veri = govde if isinstance(govde, bytes) else json.dumps(govde, ensure_ascii=False).encode()
            self.send_response(kod)
            self.send_header('Content-Type', tip)
            self.send_header('Content-Length', str(len(veri)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.end_headers()
            self.wfile.write(veri)

        def _yetkili(self):
            # yalnız bu bilgisayardan + belirteçle (başka site / başka kullanıcı yerel portu kullanamasın)
            ev = (self.headers.get('Host') or '').split(':')[0]
            return ev in ('127.0.0.1', 'localhost') and secrets.compare_digest(self.headers.get('X-YK') or '', motor.belirtec)

        def do_GET(self):   # noqa: N802
            yol = self.path.split('?')[0]
            if yol == '/':
                if self.path.split('?t=')[-1] != motor.belirtec:
                    return self._yaz(403, b'Yetkisiz', 'text/plain; charset=utf-8')
                return self._yaz(200, sayfa, 'text/html; charset=utf-8')
            if yol == '/logo.ico':
                return self._yaz(200, (_BURASI / 'yer_kontrol.ico').read_bytes(), 'image/x-icon')
            if not self._yetkili():
                return self._yaz(403, {'hata': 'Yetkisiz'})
            self._is('GET', yol, None)

        def do_POST(self):   # noqa: N802
            if not self._yetkili():
                return self._yaz(403, {'hata': 'Yetkisiz'})
            try:
                n = int(self.headers.get('Content-Length') or 0)
                govde = json.loads(self.rfile.read(n).decode('utf-8') or '{}') if 0 < n <= 200000 else {}
            except (ValueError, UnicodeDecodeError):
                return self._yaz(400, {'hata': 'Geçersiz istek'})
            self._is('POST', self.path.split('?')[0], govde)

        def _is(self, yontem, yol, g):
            try:
                p = [x for x in yol.split('/') if x]
                if p[:1] != ['api']:
                    return self._yaz(404, {'hata': 'Bulunamadı'})
                p = p[1:]
                if yontem == 'GET' and p == ['durum']:
                    return self._yaz(200, motor.durum())
                if yontem == 'GET' and p == ['aygitlar']:
                    return self._yaz(200, motor.aygitlar())
                if yontem != 'POST':
                    return self._yaz(404, {'hata': 'Bulunamadı'})
                if p == ['giris']:
                    motor.giris(str(g.get('sunucu') or ''), str(g.get('kullanici') or '').strip(), str(g.get('sifre') or ''))
                elif p == ['cikis']:
                    motor.cikis()
                elif p == ['pencere'] and motor.pencere:
                    f = motor.pencere.get(str(g.get('islem')))
                    if callable(f):
                        f()
                elif len(p) == 1 and p[0] in ('dron', 'kamera'):
                    return self._yaz(200, {'ok': True, 'kayit': motor.kaydet(p[0], g)})
                elif len(p) == 3 and p[0] in ('dron', 'kamera') and p[1].isdigit():
                    kid = int(p[1])
                    if p[2] in ('baslat', 'durdur', 'yenile', 'sil'):
                        getattr(motor, p[2])(p[0], kid)
                    elif p[2] == 'kaydet':
                        motor.kaydet(p[0], g, kid)
                    else:
                        return self._yaz(404, {'hata': 'Bulunamadı'})
                else:
                    return self._yaz(404, {'hata': 'Bulunamadı'})
                return self._yaz(200, {'ok': True})
            except HepgoHata as e:
                return self._yaz(e.kod if 400 <= e.kod < 600 else 502, {'hata': str(e)})
            except Exception as e:   # noqa: BLE001
                return self._yaz(500, {'hata': '{}: {}'.format(type(e).__name__, e)})

    s = ThreadingHTTPServer(('127.0.0.1', 0), Isleyici)
    s.daemon_threads = True
    threading.Thread(target=s.serve_forever, daemon=True, name='yk-http').start()
    return s


def tepsi_kur(motor, goster, cik):
    """Sistem tepsisi simgesi (pystray). Kurulamazsa None (pencere kapatılınca program kapanır)."""
    try:
        import pystray
        from PIL import Image
        resim = Image.open(str(_BURASI / 'yer_kontrol.ico'))
        menu = pystray.Menu(pystray.MenuItem('Göster', lambda *_: goster(), default=True),
                            pystray.MenuItem(lambda *_: 'Çalışan köprü: {}'.format(sum(1 for i in motor.isler.values() if not i.durdu)), None, enabled=False),
                            pystray.Menu.SEPARATOR, pystray.MenuItem('Çıkış', lambda *_: cik()))
        simge = pystray.Icon('hepgo-yer-kontrol', resim, AD, menu)
        simge.run_detached()
        return simge
    except Exception as e:   # noqa: BLE001
        print('Tepsi simgesi kurulamadı:', e)
        return None


def tek_ornek(dizin, adres=None):
    """Program zaten açıksa onun penceresini öne getirip True döner. adres verilirse bu örneği kaydeder."""
    dosya = dizin / 'calisiyor.json'
    if adres is None:
        try:
            b = json.loads(dosya.read_text('utf-8'))
            istek = urllib.request.Request('http://127.0.0.1:{}/api/pencere'.format(b['port']), data=b'{"islem":"goster"}', method='POST',
                                           headers={'Content-Type': 'application/json', 'X-YK': b['belirtec']})
            with urllib.request.urlopen(istek, timeout=2) as y:
                return y.status == 200
        except Exception:   # noqa: BLE001
            return False
    try:
        dosya.write_text(json.dumps(adres), 'utf-8')
        if sys.platform != 'win32':
            os.chmod(dosya, 0o600)
    except OSError:
        pass
    return False


def duman(dizin):
    """CI: motor + yerel arayüz sunucusu ayakta mı, çekirdekler içe aktarılıyor mu?"""
    motor = Motor(dizin)
    s = sunucu_kur(motor)
    taban = 'http://127.0.0.1:{}'.format(s.server_address[1])
    with urllib.request.urlopen(taban + '/?t=' + motor.belirtec, timeout=5) as y:
        html = y.read().decode('utf-8')
    assert 'Yer Kontrol' in html and 'Dron Ekle' in html, 'arayüz sayfası eksik'
    try:
        urllib.request.urlopen(taban + '/api/durum', timeout=5)
        raise AssertionError('belirteçsiz istek kabul edildi')
    except urllib.error.HTTPError as e:
        assert e.code == 403, e.code
    with urllib.request.urlopen(urllib.request.Request(taban + '/api/durum', headers={'X-YK': motor.belirtec}), timeout=5) as y:
        d = json.loads(y.read().decode('utf-8'))
    assert d['surum'] == VERSION and d['giris'] is False, d
    with urllib.request.urlopen(urllib.request.Request(taban + '/api/aygitlar', headers={'X-YK': motor.belirtec}), timeout=30) as y:
        a = json.loads(y.read().decode('utf-8'))
    assert isinstance(a['portlar'], list) and isinstance(a['usb'], list), a
    t = DronIsi.yerel_tanim({'type': 'udpci', 'host': '127.0.0.1', 'port': 14551})
    assert t == {'type': 'udp', 'mode': 'out', 'host': '127.0.0.1', 'port': 14551}, t
    __import__('pymavlink.dialects.v20.ardupilotmega')   # PyInstaller paketinde lehçe var mı
    print('duman TAMAM · sürüm {} · ffmpeg {} · port {} · usb {}'.format(VERSION, 'var' if a['ffmpeg'] else 'yok', len(a['portlar']), len(a['usb'])))
    motor.kapat()
    s.shutdown()
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=AD)
    ap.add_argument('--tarayici', action='store_true', help='pencere yerine varsayılan tarayıcıda aç')
    ap.add_argument('--duman', action='store_true', help='pencere açmadan kendini sına (CI)')
    ap.add_argument('--veri', help='ayar dizini')
    args = ap.parse_args(argv)
    dizin = veri_dizini(args.veri)
    if args.duman:
        return duman(dizin)
    if tek_ornek(dizin):
        return 0
    motor = Motor(dizin)
    s = sunucu_kur(motor)
    port = s.server_address[1]
    adres = 'http://127.0.0.1:{}/?t={}'.format(port, motor.belirtec)
    tek_ornek(dizin, {'port': port, 'belirtec': motor.belirtec, 'pid': os.getpid()})
    bitti = threading.Event()

    def cik():
        motor.kapat()
        bitti.set()

    pencere = None
    if not args.tarayici:
        try:
            import webview
            pencere = webview.create_window(AD, adres, width=1240, height=800, min_size=(940, 620), background_color='#0b0f17')
        except Exception as e:   # noqa: BLE001
            print('Pencere açılamadı, tarayıcı kullanılacak:', e)
            pencere = None
    if pencere is None:
        motor.pencere = {'goster': lambda: webbrowser.open(adres), 'gizle': lambda: None, 'cik': cik, 'tepsi': False}
        simge = tepsi_kur(motor, lambda: webbrowser.open(adres), cik)
        motor.pencere['tepsi'] = bool(simge)
        webbrowser.open(adres)
        try:
            while not bitti.wait(1):
                pass
        except KeyboardInterrupt:
            cik()
        if simge:
            simge.stop()
        return 0

    import webview
    durum = {'cikis': False, 'simge': None}

    def goster():
        try:
            pencere.show()
            pencere.restore()
        except Exception:   # noqa: BLE001
            pass

    def gizle():
        if durum['simge']:
            pencere.hide()
        else:
            pencere.minimize()

    def tam_cik():
        durum['cikis'] = True
        cik()
        try:
            pencere.destroy()
        except Exception:   # noqa: BLE001
            pass

    def kapaniyor():
        # Pencere kapatma: çalışan köprü varsa ya da tepsi kuruluysa program tepside sürer; "Çıkış" tepsi menüsünde / arayüzde.
        if durum['cikis'] or not durum['simge']:
            return True
        pencere.hide()
        return False

    durum['simge'] = tepsi_kur(motor, goster, tam_cik)
    motor.pencere = {'goster': goster, 'gizle': gizle, 'cik': tam_cik, 'tepsi': bool(durum['simge'])}
    pencere.events.closing += kapaniyor
    try:
        webview.start()
    except Exception as e:   # noqa: BLE001 — WebView2 yok vb.: tarayıcıya düş
        print('Pencere başlatılamadı, tarayıcı kullanılacak:', e)
        webbrowser.open(adres)
        try:
            while not bitti.wait(1):
                pass
        except KeyboardInterrupt:
            pass
    motor.kapat()
    if durum['simge']:
        try:
            durum['simge'].stop()
        except Exception:   # noqa: BLE001
            pass
    return 0


if __name__ == '__main__':
    sys.exit(main())
