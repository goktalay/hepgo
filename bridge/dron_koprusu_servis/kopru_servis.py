"""Hepgo Köprü Servisi — arka planda çalışan, PENCERESİZ dron köprüsü (Windows servisi / Linux systemd).

Masaüstü köprüden (bridge/dron_koprusu/dron_koprusu.py) farkı:
  - Pencere açmaz; yönetimi yerel bir web arayüzünden yapılır (varsayılan http://localhost:8765).
  - ÇOK BAĞLANTI: tek köprü koduyla 8 hatta kadar ayrı MAVLink bağlantısı (seri / UDP / TCP). Her hat sunucuya ayrı bağlanır;
    1. hat köprünün kendisidir, 2..8. hatlar sitede "<köprü adı> · Hat N" adıyla ayrı köprü olarak görünür (uçuşun bağlantı
    ayarında köprü olarak seçilir). Aynı dronun iki hattı (ör. RFD900 + GSM) ya da ayrı dronlar aynı servisten taşınır.
  - ÇOK KAMERA: görüntü çekirdeği (goruntu_core) aynı kodla açılır; kameralar siteden (Dron Yönetimi › Kameralar) tanımlanır.
Telemetri ve görüntü çekirdekleri masaüstü / Linux köprüsüyle PAYLAŞILIR (kopru_core.py, goruntu_core.py; kopyalanmaz).

Komutlar:
  kopru_servis calistir [--veri <dizin>] [--port N]   ön planda çalıştır (Linux systemd / deneme)
  kopru_servis kur | kaldir                            Windows servisi (ya da Linux systemd birimi) kur / kaldır
  kopru_servis kamera-dene [--adres rtsp://…|test]     ffmpeg + görüntü çekirdeği denemesi (sunucuya göndermez)
Windows'ta exe çift tıklanınca: yönetici onayı → servis kurulur / güncellenir → tarayıcıda web arayüzü açılır.
"""
import argparse
import asyncio
import base64
import collections
import hashlib
import hmac
import json
import os
import re
import secrets
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

_BURASI = Path(getattr(sys, '_MEIPASS', None) or Path(__file__).resolve().parent)
for _p in (_BURASI, _BURASI.parent / 'dron_koprusu'):
    if (_p / 'kopru_core.py').is_file() and str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import goruntu_core  # noqa: E402
import kopru_core  # noqa: E402
from arayuz import SAYFA  # noqa: E402
from sabit import SERVIS_VERSION, VARSAYILAN_PORT  # noqa: E402

MAX_HAT = 8
YENIDEN_S = 5            # yerel bağlantı kopunca yeniden deneme aralığı (sn)
GUNLUK_MAX = 500
GOVDE_MAX = 64 * 1024
YEREL_ADLAR = ('localhost', '127.0.0.1', '::1', '[::1]')
_AD_RE = re.compile(r'^[\w .()\-/+#]{0,40}$', re.UNICODE)
_HOST_RE = re.compile(r'^[A-Za-z0-9._:\-]{1,120}$')
_SERI_RE = re.compile(r'^[A-Za-z0-9._:/\\\-]{1,120}$')


# ======================================================================
# Ayarlar (JSON; köprü kodu Windows'ta DPAPI makine kapsamıyla şifreli, Linux'ta dosya izni 600)
# ======================================================================
def veri_dizini(secim=None):
    if secim or os.environ.get('HEPGO_KOPRU_VERI'):
        return Path(secim or os.environ['HEPGO_KOPRU_VERI'])
    if sys.platform == 'win32':
        return Path(os.environ.get('PROGRAMDATA') or r'C:\ProgramData') / 'HepgoKopru'
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        return Path('/etc/hepgo-kopru-servis')
    return Path(os.environ.get('XDG_CONFIG_HOME') or (Path.home() / '.config')) / 'HepgoKopruServis'


def _dpapi(data, sifrele):
    """Windows DPAPI, MAKİNE kapsamı (servis LocalSystem ile çalışır; kullanıcı kapsamı işe yaramaz). Diğer sistemlerde düz."""
    if sys.platform != 'win32':
        return data
    import ctypes
    from ctypes import wintypes

    class BLOB(ctypes.Structure):
        _fields_ = [('cbData', wintypes.DWORD), ('pbData', ctypes.POINTER(ctypes.c_char))]
    src = BLOB(len(data), ctypes.cast(ctypes.create_string_buffer(data, len(data)), ctypes.POINTER(ctypes.c_char)))
    out = BLOB()
    fn = ctypes.windll.crypt32.CryptProtectData if sifrele else ctypes.windll.crypt32.CryptUnprotectData
    if not fn(ctypes.byref(src), None, None, None, None, 0x4 | 0x1, ctypes.byref(out)):   # LOCAL_MACHINE | UI_FORBIDDEN
        raise OSError('DPAPI hatası')
    res = ctypes.string_at(out.pbData, out.cbData)
    ctypes.windll.kernel32.LocalFree(out.pbData)
    return res


class Ayar:
    def __init__(self, dizin):
        self.dizin = Path(dizin)
        self.yol = self.dizin / 'ayarlar.json'
        self.kilit = threading.RLock()
        self.d = {'port': VARSAYILAN_PORT, 'ag': False, 'parola': None, 'kod': '',
                  'hatlar': [{'no': 1, 'ad': '', 'baglanti': None, 'oto': True, 'mp_udp': ''}],
                  'goruntu': {'etkin': True, 'ffmpeg': '', 'surekli': False}}
        self.oku()

    def oku(self):
        try:
            c = json.loads(self.yol.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return
        if c.get('kod_enc'):
            try:
                c['kod'] = _dpapi(base64.b64decode(c.pop('kod_enc')), False).decode()
            except Exception:   # noqa: BLE001 — başka makineden kopyalanmış ayar: kod yeniden girilir
                c['kod'] = ''
        for k in ('port', 'ag', 'parola', 'kod'):
            if k in c:
                self.d[k] = c[k]
        if isinstance(c.get('goruntu'), dict):
            self.d['goruntu'].update({k: c['goruntu'][k] for k in ('etkin', 'ffmpeg', 'surekli') if k in c['goruntu']})
        hatlar = [h for h in (c.get('hatlar') or []) if isinstance(h, dict) and isinstance(h.get('no'), int) and 1 <= h['no'] <= MAX_HAT]
        if hatlar:
            gorulen, temiz = set(), []
            for h in sorted(hatlar, key=lambda x: x['no']):
                if h['no'] not in gorulen:
                    gorulen.add(h['no'])
                    temiz.append({'no': h['no'], 'ad': str(h.get('ad') or '')[:40], 'baglanti': h.get('baglanti') if isinstance(h.get('baglanti'), dict) else None,
                                  'oto': bool(h.get('oto', True)), 'mp_udp': str(h.get('mp_udp') or '')[:60]})
            if 1 not in gorulen:
                temiz.insert(0, {'no': 1, 'ad': '', 'baglanti': None, 'oto': True, 'mp_udp': ''})
            self.d['hatlar'] = temiz

    def yaz(self):
        with self.kilit:
            c = json.loads(json.dumps(self.d))
            if c.get('kod') and sys.platform == 'win32':
                c['kod_enc'] = base64.b64encode(_dpapi(c.pop('kod').encode(), True)).decode()
            self.dizin.mkdir(parents=True, exist_ok=True)
            tmp = self.yol.with_suffix('.tmp')
            tmp.write_text(json.dumps(c, ensure_ascii=False, indent=1), encoding='utf-8')
            try:
                os.chmod(str(tmp), 0o600)
            except OSError:
                pass
            os.replace(str(tmp), str(self.yol))

    def hat(self, no):
        return next((h for h in self.d['hatlar'] if h['no'] == no), None)


def parola_ozeti(parola, tuz=None):
    tuz = tuz or secrets.token_hex(16)
    return {'tuz': tuz, 'ozet': hashlib.pbkdf2_hmac('sha256', parola.encode(), bytes.fromhex(tuz), 200_000).hex()}


def parola_dogru(kayit, parola):
    try:
        return hmac.compare_digest(parola_ozeti(parola, kayit['tuz'])['ozet'], kayit['ozet'])
    except Exception:   # noqa: BLE001
        return False


def baglanti_dogrula(b):
    """Web arayüzünden gelen bağlantı tanımı → kopru_core bağlantı sözlüğü (geçersizse ValueError). None / boş → None."""
    if not b:
        return None
    if not isinstance(b, dict):
        raise ValueError('Bağlantı tanımı geçersiz')
    t = str(b.get('type') or '').lower()
    if t == 'serial':
        port = str(b.get('serial') or '').strip()
        if not _SERI_RE.match(port):
            raise ValueError('Seri port adı gerekli (ör. COM3 ya da /dev/ttyUSB0)')
        baud = int(b.get('baud') or 57600)
        if not 1200 <= baud <= 3_000_000:
            raise ValueError('Baud hızı 1200 … 3000000 olmalı')
        out = {'type': 'serial', 'serial': port, 'baud': baud}
    elif t in ('udp', 'tcp'):
        host = str(b.get('host') or ('0.0.0.0' if t == 'udp' else '')).strip()
        if not _HOST_RE.match(host):
            raise ValueError('Adres gerekli (UDP dinleme için 0.0.0.0, TCP için dronun / telemetri modülünün adresi)')
        port = int(b.get('port') or (14550 if t == 'udp' else 5760))
        if not 1 <= port <= 65535:
            raise ValueError('Port 1 … 65535 olmalı')
        out = {'type': t, 'host': host, 'port': port}
    else:
        raise ValueError('Bağlantı türü seri, UDP ya da TCP olmalı')
    if b.get('sysid'):
        s = int(b['sysid'])
        if not 1 <= s <= 255:
            raise ValueError('Sistem kimliği (sysid) 1 … 255 olmalı')
        out['sysid'] = s
    return out


def _cakisma_anahtari(b):
    if not b:
        return None
    if b['type'] == 'serial':
        return 'serial:' + b['serial'].lower()
    return '{}:{}:{}'.format(b['type'], b['host'], b['port'])


def seri_portlar():
    try:
        from serial.tools import list_ports
        return [{'ad': p.device, 'aciklama': (p.description or '')[:80]} for p in sorted(list_ports.comports(), key=lambda x: x.device)]
    except Exception:   # noqa: BLE001
        return []


def ffmpeg_yolu(secim=''):
    """Ayardaki yol → kurulum klasöründeki ffmpeg(.exe) → PATH."""
    if secim:
        return secim
    ad = 'ffmpeg.exe' if sys.platform == 'win32' else 'ffmpeg'
    for d in (Path(sys.executable).resolve().parent, _BURASI):
        if (d / ad).is_file():
            return str(d / ad)
    return 'ffmpeg'


# ======================================================================
# Çalışma zamanı: hatlar (her biri bir kopru_core.Bridge) + görüntü köprüsü
# ======================================================================
class Hat:
    def __init__(self, srv, no):
        self.srv, self.no = srv, no
        self.bridge = None
        self.gorev = None
        self.sunucu = {'durum': 'bekliyor', 'ayrinti': ''}
        self.baglanti = {'durum': 'kapali', 'ayrinti': ''}
        self.sayac = {}
        self.elle_kapali = False
        self.aciliyor = False     # ac() sürüyor
        self.dene = False         # bağlantı hatasında kendiliğinden yeniden dene
        self.bitti = False        # Bridge.run döndü (kalıcı hata ya da durduruldu)

    @property
    def cfg(self):
        return self.srv.ayar.hat(self.no) or {}

    def ui(self, olay, *a):
        """kopru_core.Bridge olayları (olay döngüsünden ya da MAVLink iş parçacığından gelebilir)."""
        if olay == 'stats':
            self.sayac = a[0] if a else {}
            return
        metin = ' '.join(goruntu_core.redact(str(x)) for x in a if x not in (None, ''))
        if olay == 'server':
            self.sunucu = {'durum': a[0], 'ayrinti': goruntu_core.redact(str(a[1])) if len(a) > 1 else ''}
        elif olay == 'link':
            self.baglanti = {'durum': a[0], 'ayrinti': goruntu_core.redact(str(a[1])) if len(a) > 1 else ''}
            if a[0] == 'closed':
                if not self.aciliyor:   # open_link eski (ölü) bağlantıyı kapatırken de 'closed' gelir: o elle kapatma değildir
                    self.elle_kapali, self.dene = True, False
            elif a[0] == 'open':
                self.elle_kapali = False
            elif a[0] == 'lost' or (a[0] == 'error' and self.dene):
                # Çalışan bağlantı koptu (seri port çıkarıldı, dron kapandı) ya da yeniden deneme / açılıştaki otomatik bağlantı tutmadı:
                # YENIDEN_S sn sonra yeniden dene. HEPGO'dan gelen tek seferlik "Bağlan" komutu başarısızsa kendiliğinden yinelenmez.
                self.dene = True
                if not self.elle_kapali:
                    self.srv.loop.call_soon_threadsafe(lambda: self.srv.loop.call_later(YENIDEN_S, self._yeniden))
        self.srv.gunluk_yaz('Hat {} · {} {}'.format(self.no, {'server': 'sunucu', 'link': 'bağlantı', 'log': ''}.get(olay, olay), metin).replace('  ', ' '))

    def _yerel_tanim(self):
        c = self.cfg
        return dict(c['baglanti']) if c.get('baglanti') and c.get('oto', True) else None

    def _yeniden(self):
        """Seri port çıkarıldı / dron kapandı → son bağlantı YENIDEN_S sn'de bir yeniden denenir (elle kapatılmadıkça)."""
        b = self.bridge
        if b is None or b.stopped or self.elle_kapali or (b.mav is not None and getattr(b.mav, 'running', True)):
            return
        spec = dict(b.link_spec or self._yerel_tanim() or {})
        if spec:
            asyncio.ensure_future(self._sessiz_ac(spec))

    async def _sessiz_ac(self, spec):
        try:
            await self.ac(spec)
        except Exception:   # noqa: BLE001 — durum 'error' olarak görünür; yeniden denenir
            pass

    async def ac(self, spec):
        if self.bridge is None:
            raise RuntimeError('Hat çalışmıyor (köprü kodu girilmemiş olabilir)')
        self.elle_kapali, self.aciliyor = False, True
        try:
            return await self.bridge.open_link(dict(spec))
        except Exception as e:   # noqa: BLE001
            self.ui('link', 'error', str(e)[:200])
            raise
        finally:
            self.aciliyor = False

    async def kes(self):
        self.elle_kapali, self.dene = True, False
        if self.bridge is not None:
            await self.bridge.close_link()
        self.baglanti = {'durum': 'kapali', 'ayrinti': ''}

    def baslat(self):
        kod = self.srv.ayar.d['kod']
        c = self.cfg
        caps = list(kopru_core.CAPS) + (['video'] if self.no == 1 and self.srv.ayar.d['goruntu'].get('etkin') else [])
        try:
            mp = kopru_core.parse_mp_udp(c.get('mp_udp') or '')
        except ValueError as e:
            self.srv.gunluk_yaz('Hat {} · Mission Planner UDP ayarı yok sayıldı: {}'.format(self.no, e))
            mp = None
        self.bitti, self.elle_kapali = False, False
        self.dene = self._yerel_tanim() is not None
        self.sunucu = {'durum': 'connecting', 'ayrinti': ''}
        self.bridge = kopru_core.Bridge(kod, ui=self.ui, link_spec=self._yerel_tanim(), caps=caps, version=SERVIS_VERSION, mp_udp=mp, channel=self.no)
        self.gorev = asyncio.ensure_future(self._kos(self.bridge))

    async def _kos(self, bridge):
        try:
            await bridge.run()
        except asyncio.CancelledError:
            raise
        except Exception as e:   # noqa: BLE001
            self.sunucu = {'durum': 'fatal', 'ayrinti': '{}: {}'.format(type(e).__name__, str(e)[:160])}
        finally:
            if self.bridge is bridge:
                self.bitti = True

    async def durdur(self):
        b, g = self.bridge, self.gorev
        self.bridge, self.gorev = None, None
        if b is not None:
            b.stop()
        if g is not None:
            try:
                await asyncio.wait_for(asyncio.shield(g), 3)
            except Exception:   # noqa: BLE001
                g.cancel()
        self.sunucu = {'durum': 'stopped', 'ayrinti': ''}
        self.baglanti = {'durum': 'kapali', 'ayrinti': ''}
        self.sayac = {}

    def durum(self):
        b, c, s = self.bridge, self.cfg, self.sayac or {}
        mav = b.mav if b is not None else None
        if b is not None:   # sayaçlar doğrudan köprüden (kopru_core 'stats' olayı 20 sn'de bir gelir; arayüz canlı görsün)
            s = {**s, 'tx': b.tx, 'rx': mav.rx if mav else 0, 'drone': mav.target if mav else None, 'last_rx': mav.last_rx if mav else 0}
        son = s.get('last_rx') or 0
        return {'no': self.no, 'ad': c.get('ad') or '', 'site_adi': getattr(b, 'bridge_name', None) if b else None,
                'oturum': getattr(b, 'session_id', None) if b else None,
                'sunucu': self.sunucu, 'baglanti': {**self.baglanti, 'acik': bool(b and b.mav is not None),
                                                    'metin': kopru_core.link_text(b.link_spec) if b and b.link_spec and b.mav is not None else ''},
                'yerel': {'baglanti': c.get('baglanti'), 'oto': bool(c.get('oto', True)), 'mp_udp': c.get('mp_udp') or ''},
                'sayac': {'tx': s.get('tx', 0), 'rx': s.get('rx', 0), 'dron': s.get('drone'), 'son_veri_sn': round(time.time() - son, 1) if son else None,
                          'mp': bool((s.get('mp') or {}).get('local'))},
                'bitti': self.bitti}


class Servis:
    def __init__(self, dizin=None, port=None):
        self.ayar = Ayar(veri_dizini(dizin))
        if port:
            self.ayar.d['port'] = int(port)
        self.loop = None
        self.hatlar = {}          # no → Hat
        self.video = None
        self.video_gorev = None
        self.gunluk = collections.deque(maxlen=GUNLUK_MAX)
        self.gunluk_no = 0
        self.gunluk_kilit = threading.Lock()
        self.oturumlar = {}       # çerez belirteci → son kullanım
        self.giris_hata = collections.deque(maxlen=20)
        self.http = None
        self.dur_olayi = threading.Event()
        self.baslangic = time.time()
        self.hazir = threading.Event()

    # ---- günlük ----
    def gunluk_yaz(self, metin):
        metin = goruntu_core.redact(str(metin))[:400]
        kod = self.ayar.d.get('kod') or ''
        if '/' in kod:   # köprü anahtarı günlüğe asla düşmez
            metin = metin.replace(kod.split('/', 1)[1], '•••')
        with self.gunluk_kilit:
            son = self.gunluk[-1] if self.gunluk else None
            if son and son['m'] == metin and time.time() - son['an'] < 60:   # aynı satır (ör. 5 sn'de bir yeniden deneme) bir dakikada bir yazılır
                return
            self.gunluk_no += 1
            self.gunluk.append({'i': self.gunluk_no, 't': time.strftime('%H:%M:%S'), 'm': metin, 'an': time.time()})
        if not getattr(sys, 'frozen', False) and sys.stdout:
            try:
                print(time.strftime('%H:%M:%S'), metin, flush=True)
            except Exception:   # noqa: BLE001
                pass

    # ---- olay döngüsü ----
    def cagir(self, coro, sure=20):
        return asyncio.run_coroutine_threadsafe(coro, self.loop).result(sure)

    async def _hepsini_durdur(self):
        for h in list(self.hatlar.values()):
            await h.durdur()
        self.hatlar = {}
        v, g = self.video, self.video_gorev
        self.video, self.video_gorev = None, None
        if v is not None:
            v.stop()
            await asyncio.sleep(0.3)
        if g is not None:
            g.cancel()

    async def yeniden_kur(self):
        """Kod / hat listesi / görüntü ayarı değişince: her şeyi durdur, ayara göre baştan kur."""
        await self._hepsini_durdur()
        kod = self.ayar.d.get('kod') or ''
        self.hatlar = {h['no']: Hat(self, h['no']) for h in self.ayar.d['hatlar']}
        if not kod:
            for h in self.hatlar.values():
                h.sunucu = {'durum': 'kod_yok', 'ayrinti': 'Köprü kodu girilmedi'}
            return
        try:
            alan, anahtar = kopru_core.parse_code(kod)
        except ValueError as e:
            for h in self.hatlar.values():
                h.sunucu = {'durum': 'fatal', 'ayrinti': str(e)}
            return
        self.hatlar[1].baslat()   # ek hatlar ana hat bağlanıp sunucunun çok hat desteği görülünce açılır (_gozcu)
        for no, h in self.hatlar.items():
            if no != 1:
                h.sunucu = {'durum': 'bekliyor', 'ayrinti': 'Ana hat bekleniyor'}
        g = self.ayar.d['goruntu']
        if g.get('etkin'):
            araclar = goruntu_core.Tools(ffmpeg=ffmpeg_yolu(g.get('ffmpeg') or ''))
            self.video = goruntu_core.VideoBridge(alan, anahtar, araclar, ui=self._video_ui, always=bool(g.get('surekli')), version=SERVIS_VERSION)
            self.video_gorev = asyncio.ensure_future(self.video.run())

    def _video_ui(self, olay, *a):
        if olay == 'stats':
            return
        self.gunluk_yaz('Görüntü · ' + ' '.join(str(x) for x in a if x not in (None, '')))

    async def _gozcu(self):
        """Ek hatları ana hatta bağlar: ana hat bağlanınca (ve sunucu çok hattı destekliyorsa) açar; ana hat kalıcı hata verirse durdurur."""
        while True:
            await asyncio.sleep(1)
            ana = self.hatlar.get(1)
            if ana is None or ana.bridge is None:
                continue
            destek = ana.bridge.server_channels
            for no, h in list(self.hatlar.items()):
                if no == 1:
                    continue
                if ana.bitti and h.bridge is not None:
                    await h.durdur()
                    h.sunucu = {'durum': 'bekliyor', 'ayrinti': 'Ana hat bağlı değil'}
                elif h.bridge is None and not ana.bitti and ana.bridge.ws is not None and destek:
                    if destek < no:
                        h.sunucu = {'durum': 'fatal', 'ayrinti': 'Sunucu bu hat numarasını desteklemiyor (en çok {} hat)'.format(destek) if destek > 1
                                    else 'Sunucu çok hatlı köprüyü desteklemiyor (HEPGO sürümü eski)'}
                    elif not h.bitti:
                        h.baslat()

    async def _ana(self):
        self.loop = asyncio.get_running_loop()
        await self.yeniden_kur()
        gozcu = asyncio.ensure_future(self._gozcu())
        self.hazir.set()
        while not self.dur_olayi.is_set():
            await asyncio.sleep(0.3)
        gozcu.cancel()
        await self._hepsini_durdur()

    # ---- durum ----
    def durum(self, gunluk_sonra=0):
        a = self.ayar.d
        alan = ''
        try:
            alan = kopru_core.parse_code(a['kod'])[0] if a.get('kod') else ''
        except ValueError:
            pass
        v = None
        if self.video is not None:
            try:
                s = self.video.status()
                v = {'sunucu': s.get('server'), 'ayrinti': goruntu_core.redact(str(s.get('detail') or '')), 'gonderilen': s.get('sent'), 'araclar': s.get('tools'),
                     'kameralar': [{'id': k, 'ad': c.get('name'), 'istek': c.get('wanted'), 'durum': c.get('state'),
                                    'ayrinti': goruntu_core.redact(str(c.get('detail') or '')), 'olcum': c.get('stat')} for k, c in sorted((s.get('cameras') or {}).items())]}
            except Exception as e:   # noqa: BLE001
                v = {'sunucu': 'hata', 'ayrinti': str(e)[:120], 'kameralar': []}
        with self.gunluk_kilit:
            gunluk = [{'i': g['i'], 't': g['t'], 'm': g['m']} for g in self.gunluk if g['i'] > gunluk_sonra]
        return {'surum': SERVIS_VERSION, 'cekirdek': kopru_core.VERSION, 'cihaz': socket.gethostname(), 'platform': sys.platform,
                'calisma_sn': int(time.time() - self.baslangic), 'max_hat': MAX_HAT,
                'kod': {'tanimli': bool(a.get('kod')), 'alan': alan},
                'hatlar': [h.durum() for _, h in sorted(self.hatlar.items())],
                'goruntu': {'etkin': bool(a['goruntu'].get('etkin')), 'surekli': bool(a['goruntu'].get('surekli')), 'ffmpeg': a['goruntu'].get('ffmpeg') or '',
                            'ffmpeg_bulunan': ffmpeg_yolu(a['goruntu'].get('ffmpeg') or ''), 'canli': v},
                'ayar': {'port': a['port'], 'ag': bool(a.get('ag')), 'parola_var': bool(a.get('parola'))},
                'portlar': seri_portlar(), 'gunluk': gunluk}

    # ---- web arayüzü işlemleri (HTTP iş parçacığından) ----
    def is_kod(self, g):
        kod = str(g.get('kod') or '').strip()
        kopru_core.parse_code(kod)   # biçim denetimi (ValueError)
        self.ayar.d['kod'] = kod
        self.ayar.yaz()
        self.gunluk_yaz('Köprü kodu kaydedildi; bağlantılar yeniden kuruluyor')
        self.cagir(self.yeniden_kur())

    def is_kod_sil(self, g):
        self.ayar.d['kod'] = ''
        self.ayar.yaz()
        self.gunluk_yaz('Köprü kodu silindi')
        self.cagir(self.yeniden_kur())

    def is_hat(self, g):
        """Hat ekle (no yok) ya da güncelle: ad, yerel bağlantı tanımı, otomatik bağlan, yerel Mission Planner UDP."""
        with self.ayar.kilit:
            no = g.get('no')
            hatlar = self.ayar.d['hatlar']
            if no is None:
                bos = [n for n in range(2, MAX_HAT + 1) if not self.ayar.hat(n)]
                if not bos:
                    raise ValueError('En çok {} bağlantı tanımlanabilir'.format(MAX_HAT))
                h = {'no': bos[0], 'ad': '', 'baglanti': None, 'oto': True, 'mp_udp': ''}
                yeni = True
            else:
                h = self.ayar.hat(int(no))
                if not h:
                    raise ValueError('Bağlantı bulunamadı')
                yeni = False
            ad = str(g.get('ad') if g.get('ad') is not None else h['ad']).strip()
            if not _AD_RE.match(ad):
                raise ValueError('Ad en çok 40 karakter olabilir (harf, rakam, boşluk, . - _ ( ) / + #)')
            b = baglanti_dogrula(g.get('baglanti')) if 'baglanti' in g else h['baglanti']
            mp = str(g.get('mp_udp') if g.get('mp_udp') is not None else h['mp_udp']).strip()
            kopru_core.parse_mp_udp(mp)
            anahtar = _cakisma_anahtari(b)
            for o in hatlar:
                if o['no'] != h['no'] and anahtar and _cakisma_anahtari(o.get('baglanti')) == anahtar:
                    raise ValueError('Bu bağlantı {} numaralı hatta zaten tanımlı'.format(o['no']))
            eski = dict(h)
            h.update({'ad': ad, 'baglanti': b, 'oto': bool(g.get('oto', h['oto'])), 'mp_udp': mp})
            if yeni:
                hatlar.append(h)
                hatlar.sort(key=lambda x: x['no'])
            self.ayar.yaz()
        self.gunluk_yaz('Hat {} {}'.format(h['no'], 'eklendi' if yeni else 'güncellendi'))
        if yeni or eski.get('mp_udp') != mp:
            self.cagir(self.yeniden_kur())
        elif eski.get('baglanti') != b or eski.get('oto') != h['oto']:
            hat = self.hatlar.get(h['no'])
            if hat is not None and hat.bridge is not None:
                if b and h['oto']:
                    try:
                        self.cagir(hat.ac(b), 30)
                    except Exception:   # noqa: BLE001 — hata hattın durumunda görünür; yeniden denenir
                        pass
                elif not b:
                    self.cagir(hat.kes())
        return {'no': h['no']}

    def is_hat_sil(self, g):
        no = int(g.get('no') or 0)
        if no == 1:
            raise ValueError('Ana hat silinemez (bağlantısını boşaltabilirsiniz)')
        with self.ayar.kilit:
            if not self.ayar.hat(no):
                raise ValueError('Bağlantı bulunamadı')
            self.ayar.d['hatlar'] = [h for h in self.ayar.d['hatlar'] if h['no'] != no]
            self.ayar.yaz()
        self.gunluk_yaz('Hat {} silindi'.format(no))
        self.cagir(self.yeniden_kur())

    def _hat(self, g):
        h = self.hatlar.get(int(g.get('no') or 0))
        if h is None:
            raise ValueError('Bağlantı bulunamadı')
        return h

    def is_hat_baglan(self, g):
        h = self._hat(g)
        spec = h.cfg.get('baglanti')
        if not spec:
            raise ValueError('Bu hatta yerel bağlantı tanımlı değil (önce tür / port seçip kaydedin ya da HEPGO Canlı Uçuş\'tan "Bağlan" deyin)')
        r = self.cagir(h.ac(spec), 30)
        return {'baglanti': r.get('link')}

    def is_hat_kes(self, g):
        self.cagir(self._hat(g).kes())

    def is_hat_yeniden(self, g):
        """Sunucu bağlantısını yeniden kur (kalıcı hata sonrası: kod başka yerde açılmıştı, hat pasifti vb.)."""
        h = self._hat(g)

        async def yap():
            await h.durdur()
            if h.no == 1 or (self.hatlar.get(1) and self.hatlar[1].bridge is not None and self.hatlar[1].bridge.ws is not None):
                h.baslat()
            else:
                h.bitti = False
                h.sunucu = {'durum': 'bekliyor', 'ayrinti': 'Ana hat bekleniyor'}
        self.cagir(yap())

    def is_ayar(self, g):
        a = self.ayar.d
        port = int(g.get('port') or a['port'])
        if not 1024 <= port <= 65535:
            raise ValueError('Port 1024 … 65535 olmalı')
        ag = bool(g.get('ag', a.get('ag')))
        parola = a.get('parola')
        if g.get('parola_sil'):
            parola = None
        if g.get('parola'):
            if len(str(g['parola'])) < 8:
                raise ValueError('Parola en az 8 karakter olmalı')
            parola = parola_ozeti(str(g['parola']))
        if ag and not parola:
            raise ValueError('Ağdan erişimi açmak için önce parola belirleyin')
        gor = dict(a['goruntu'])
        for k in ('etkin', 'surekli'):
            if k in g:
                gor[k] = bool(g[k])
        if 'ffmpeg' in g:
            f = str(g.get('ffmpeg') or '').strip()
            if f and not Path(f).is_file():
                raise ValueError('ffmpeg dosyası bulunamadı: ' + f[:120])
            gor['ffmpeg'] = f
        http_degisti = port != a['port'] or ag != bool(a.get('ag'))
        gor_degisti = gor != a['goruntu']
        parola_degisti = parola != a.get('parola')
        a.update({'port': port, 'ag': ag, 'parola': parola, 'goruntu': gor})
        self.ayar.yaz()
        if parola_degisti:
            self.oturumlar.clear()
        if gor_degisti:
            self.cagir(self.yeniden_kur())
        if http_degisti:
            threading.Thread(target=self._http_yeniden, daemon=True).start()
        return {'http_degisti': http_degisti, 'port': port}

    # ---- HTTP ----
    def _http_ac(self):
        a = self.ayar.d
        adres = '0.0.0.0' if a.get('ag') and a.get('parola') else '127.0.0.1'
        srv = ThreadingHTTPServer((adres, int(a['port'])), _isleyici(self))
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.http = srv
        self.gunluk_yaz('Web arayüzü: http://{}:{}'.format('localhost' if adres == '127.0.0.1' else adres, a['port']))
        if getattr(sys, 'frozen', False):   # kurulum / kısayol doğru porta gitsin (kurulum klasörü herkesçe okunur; ayar dizini okunmaz)
            try:
                (Path(sys.executable).resolve().parent / 'port.txt').write_text(str(a['port']), encoding='ascii')
            except OSError:
                pass

    def _http_yeniden(self):
        time.sleep(0.6)   # yanıt gitsin
        eski = self.http
        try:
            if eski is not None:
                eski.shutdown()
                eski.server_close()
            self._http_ac()
        except OSError as e:
            self.gunluk_yaz('Web arayüzü yeni ayarla açılamadı ({}); varsayılana dönülüyor'.format(e))
            self.ayar.d.update({'port': VARSAYILAN_PORT, 'ag': False})
            self.ayar.yaz()
            self._http_ac()

    def calis(self):
        """Engelleyen ana işlev: olay döngüsü ayrı iş parçacığında, HTTP sunucusu kendi iş parçacıklarında."""
        self.gunluk_yaz('Hepgo Köprü Servisi {} (çekirdek {}) başladı · ayar: {}'.format(SERVIS_VERSION, kopru_core.VERSION, self.ayar.yol))
        t = threading.Thread(target=lambda: asyncio.run(self._ana()), daemon=True)
        t.start()
        self.hazir.wait(15)
        self._http_ac()
        try:
            while not self.dur_olayi.wait(0.5):
                pass
        except KeyboardInterrupt:
            self.dur_olayi.set()
        t.join(8)
        if self.http is not None:
            self.http.shutdown()

    def dur(self):
        self.dur_olayi.set()


def _isleyici(srv):
    class Isleyici(BaseHTTPRequestHandler):
        server_version = 'HepgoKopru'
        sys_version = ''
        protocol_version = 'HTTP/1.1'

        def log_message(self, *a):   # erişim günlüğü yazılmaz
            pass

        # -- yardımcılar --
        def _yanit(self, kod, govde, tur='application/json; charset=utf-8', ek=None):
            veri = govde if isinstance(govde, bytes) else json.dumps(govde, ensure_ascii=False).encode()
            self.send_response(kod)
            self.send_header('Content-Type', tur)
            self.send_header('Content-Length', str(len(veri)))
            self.send_header('Cache-Control', 'no-store')
            self.send_header('X-Content-Type-Options', 'nosniff')
            self.send_header('X-Frame-Options', 'DENY')
            self.send_header('Referrer-Policy', 'no-referrer')
            self.send_header('Content-Security-Policy', "default-src 'self'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:; frame-ancestors 'none'")
            for k, v in (ek or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(veri)

        def _host_uygun(self):
            """Parolasız (yalnız bu bilgisayar) kipte Host başlığı yerel ad olmalı: DNS yeniden bağlama saldırısına karşı."""
            if srv.ayar.d.get('parola'):
                return True
            host = (self.headers.get('Host') or '').strip().lower()
            ad = host.rsplit(':', 1)[0] if not host.endswith(']') else host
            return ad in YEREL_ADLAR

        def _oturum(self):
            if not srv.ayar.d.get('parola'):
                return True
            for parca in (self.headers.get('Cookie') or '').split(';'):
                k, _, v = parca.strip().partition('=')
                if k == 'hk' and v in srv.oturumlar:
                    if time.time() - srv.oturumlar[v] < 12 * 3600:
                        srv.oturumlar[v] = time.time()
                        return True
                    srv.oturumlar.pop(v, None)
            return False

        def _govde(self):
            n = int(self.headers.get('Content-Length') or 0)
            if n > GOVDE_MAX:
                raise ValueError('İstek çok büyük')
            g = json.loads(self.rfile.read(n).decode('utf-8') or '{}') if n else {}
            if not isinstance(g, dict):
                raise ValueError('Geçersiz istek')
            return g

        # -- GET --
        def do_GET(self):   # noqa: N802
            if not self._host_uygun():
                return self._yanit(403, {'hata': 'Bu adresle erişilemez'})
            u = urlsplit(self.path)
            if u.path in ('/', '/index.html'):
                return self._yanit(200, SAYFA.encode('utf-8'), 'text/html; charset=utf-8')
            if u.path == '/api/durum':
                if not self._oturum():
                    return self._yanit(401, {'hata': 'Giriş gerekli', 'giris': True})
                try:
                    sonra = int((parse_qs(u.query).get('g') or ['0'])[0])
                except ValueError:
                    sonra = 0
                return self._yanit(200, srv.durum(sonra))
            return self._yanit(404, {'hata': 'Bulunamadı'})

        # -- POST --
        def do_POST(self):   # noqa: N802
            if not self._host_uygun():
                return self._yanit(403, {'hata': 'Bu adresle erişilemez'})
            # Siteler arası istek sahteciliğine karşı: özel başlık + JSON içerik türü (tarayıcı bunları ön denetimsiz gönderemez)
            if self.headers.get('X-Hepgo-Kopru') != '1' or 'application/json' not in (self.headers.get('Content-Type') or ''):
                return self._yanit(403, {'hata': 'Geçersiz istek'})
            yol = urlsplit(self.path).path
            try:
                g = self._govde()
                if yol == '/api/giris':
                    simdi = time.time()
                    if len([t for t in srv.giris_hata if simdi - t < 60]) >= 5:
                        return self._yanit(429, {'hata': 'Çok fazla hatalı deneme; bir dakika sonra yeniden deneyin'})
                    if not srv.ayar.d.get('parola') or not parola_dogru(srv.ayar.d['parola'], str(g.get('parola') or '')):
                        srv.giris_hata.append(simdi)
                        return self._yanit(401, {'hata': 'Parola yanlış'})
                    b = secrets.token_urlsafe(32)
                    srv.oturumlar[b] = simdi
                    return self._yanit(200, {'ok': True}, ek={'Set-Cookie': 'hk={}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200'.format(b)})
                if not self._oturum():
                    return self._yanit(401, {'hata': 'Giriş gerekli', 'giris': True})
                if yol == '/api/cikis':
                    srv.oturumlar.clear()
                    return self._yanit(200, {'ok': True})
                isler = {'/api/kod': srv.is_kod, '/api/kod-sil': srv.is_kod_sil, '/api/hat': srv.is_hat, '/api/hat-sil': srv.is_hat_sil,
                         '/api/hat-baglan': srv.is_hat_baglan, '/api/hat-kes': srv.is_hat_kes, '/api/hat-yeniden': srv.is_hat_yeniden, '/api/ayar': srv.is_ayar}
                fn = isler.get(yol)
                if fn is None:
                    return self._yanit(404, {'hata': 'Bulunamadı'})
                return self._yanit(200, {'ok': True, **(fn(g) or {})})
            except (ValueError, TypeError, KeyError) as e:
                return self._yanit(400, {'hata': str(e)[:300] or 'Geçersiz istek'})
            except Exception as e:   # noqa: BLE001
                return self._yanit(500, {'hata': goruntu_core.redact(str(e))[:300] or type(e).__name__})
    return Isleyici


# ======================================================================
# Komutlar
# ======================================================================
def cmd_calistir(args):
    s = Servis(args.veri, args.port)
    s.calis()
    return 0


def cmd_kamera_dene(args):
    """ffmpeg + görüntü çekirdeği denemesi: kamera (ya da ffmpeg'in iç test görüntüsü) parçalı MP4 üretiyor mu? Sunucuya göndermez."""
    cam = {'id': 1, 'name': 'deneme', 'kind': 'test' if args.adres == 'test' else 'rtsp', 'url': args.adres, 'transport': args.tasima,
           'fps': args.fps, 'width': None, 'height': None, 'bitrate_kbps': None, 'codec': 'h264'}
    araclar = goruntu_core.Tools(ffmpeg=ffmpeg_yolu(args.ffmpeg or ''))
    print('Araçlar:', json.dumps(araclar.info(), ensure_ascii=False))
    say = {'init': 0, 'key': 0, 'delta': 0, 'bytes': 0}

    def emit(tur, yuk):
        say['bytes'] += len(yuk)
        say['init' if tur == goruntu_core.T_INIT else 'key' if tur == goruntu_core.T_KEY else 'delta'] += 1

    def durum(cid, s, d, ek):
        if s:
            print('  durum:', s, goruntu_core.redact(d or ''))

    async def kos():
        w = goruntu_core.CameraWorker(cam, araclar, emit, durum, lambda s: print(' ', goruntu_core.redact(s)))
        w.start()
        await asyncio.sleep(args.sure)
        await w.stop()
    asyncio.run(kos())
    print('Sonuç: init {init} · anahtar parça {key} · ara parça {delta} · {bytes} bayt'.format(**say))
    return 0 if say['init'] and say['key'] else 1


# ---------------- Linux: systemd ----------------
_BIRIM = '/etc/systemd/system/hepgo-kopru-servis.service'


def _linux_kur():
    if os.geteuid() != 0:
        sys.exit('Kurulum için yönetici gerekir: sudo {} {} kur'.format(sys.executable, Path(__file__).resolve()))
    komut = '{} calistir'.format(sys.executable) if getattr(sys, 'frozen', False) else '{} {} calistir'.format(sys.executable, Path(__file__).resolve())
    Path(_BIRIM).write_text('[Unit]\nDescription=Hepgo Kopru Servisi (cok baglanti + cok kamera; web arayuzu :{port})\nAfter=network-online.target\n'
                            'Wants=network-online.target\n\n[Service]\nExecStart={komut}\nRestart=always\nRestartSec=5\n\n[Install]\nWantedBy=multi-user.target\n'
                            .format(port=VARSAYILAN_PORT, komut=komut), encoding='utf-8')
    subprocess.run(['systemctl', 'daemon-reload'], check=False)
    subprocess.run(['systemctl', 'enable', '--now', 'hepgo-kopru-servis'], check=False)
    print('Kuruldu. Web arayüzü: http://localhost:{}'.format(VARSAYILAN_PORT))


def _linux_kaldir():
    subprocess.run(['systemctl', 'disable', '--now', 'hepgo-kopru-servis'], check=False)
    try:
        os.unlink(_BIRIM)
    except OSError:
        pass
    subprocess.run(['systemctl', 'daemon-reload'], check=False)
    print('Kaldırıldı (ayarlar {} altında duruyor).'.format(veri_dizini()))


def cmd_kur(args):
    if sys.platform == 'win32':
        import win_kurulum
        return win_kurulum.kur(sessiz=args.sessiz)
    _linux_kur()
    return 0


def cmd_kaldir(args):
    if sys.platform == 'win32':
        import win_kurulum
        return win_kurulum.kaldir(sessiz=args.sessiz)
    _linux_kaldir()
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if sys.platform == 'win32' and getattr(sys, 'frozen', False) and not argv:
        # Bağımsız değişkensiz: ya Windows servis yöneticisi başlattı (servis olarak çalış) ya da kullanıcı çift tıkladı (kur + arayüzü aç)
        import win_kurulum
        return win_kurulum.arguman_yok(Servis)
    ap = argparse.ArgumentParser(prog='kopru_servis', description='Hepgo Köprü Servisi — penceresiz, çok bağlantılı + çok kameralı dron köprüsü')
    ap.add_argument('--surum', action='version', version='kopru_servis {} (çekirdek {})'.format(SERVIS_VERSION, kopru_core.VERSION))
    sub = ap.add_subparsers(dest='komut')
    p = sub.add_parser('calistir', help='ön planda çalıştır')
    p.add_argument('--veri', help='ayar dizini (varsayılan: sistem dizini)')
    p.add_argument('--port', type=int, help='web arayüzü portu (ayarı ezer)')
    p.set_defaults(fn=cmd_calistir)
    for ad, fn, yardim in (('kur', cmd_kur, 'servis olarak kur ve başlat'), ('kaldir', cmd_kaldir, 'servisi kaldır')):
        p = sub.add_parser(ad, help=yardim)
        p.add_argument('--sessiz', action='store_true', help='tarayıcı / ileti kutusu açma')
        p.set_defaults(fn=fn)
    p = sub.add_parser('kamera-dene', help='ffmpeg + görüntü çekirdeği denemesi (sunucuya göndermez)')
    p.add_argument('--adres', default='test', help='rtsp://… ya da "test" (ffmpeg test görüntüsü)')
    p.add_argument('--tasima', default='tcp', choices=('tcp', 'udp'))
    p.add_argument('--fps', type=int, default=0)
    p.add_argument('--sure', type=float, default=8)
    p.add_argument('--ffmpeg', help='ffmpeg yolu')
    p.set_defaults(fn=cmd_kamera_dene)
    args = ap.parse_args(argv)
    if not getattr(args, 'fn', None):
        ap.print_help()
        return 2
    return args.fn(args) or 0


if __name__ == '__main__':
    sys.exit(main())
