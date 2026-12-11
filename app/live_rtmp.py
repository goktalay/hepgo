"""Canlı Yayın (RTMP) — DJI kumanda gibi RTMP yayıncılarından görüntü alır, herkese açık bir izleme linkinden HLS olarak sunar.

  yayıncı (DJI RC › Canlı Yayın › RTMP)  ──rtmp://<LIVE_RTMP_HOST>:<LIVE_RTMP_PORT>/canli/<anahtar>──▶  bu modül (asyncio RTMP alımı)
        ──FLV──▶  ffmpeg (yeniden KODLAMADAN, -c copy)  ──▶  <DATA_DIR>/yayin/<id>/index.m3u8 + seg_*.ts
  izleyici  ──https://<alan>/yayin/<token>──▶  sayfa (static/yayin) + /api/pub/yayin/<token> (durum) + /yayin/<token>/hls/<dosya>

- Alım YALNIZ `LIVE_RTMP_PORT` ortam değişkeni tanımlı süreçte açılır (çok kiracılı kurulumda port tek süreçte). Tanımlı değilse kayıt
  yönetimi çalışır, arayüz "alım kapalı" der.
- Yayın anahtarı kayıt başına rastgele üretilir; veritabanında şifreli (yeniden gösterilebilsin) + özetle (arama) saklanır. Tanımsız /
  pasif anahtarla gelen yayın reddedilir. İzleme belirteci anahtardan bağımsızdır: izleyici yayın anahtarını öğrenemez.
- Yalnız yayın ALINIR (publish); RTMP üzerinden izleme (play) yoktur.
RTMP: düz el sıkışma (C0C1C2), parça akışı (fmt 0-3, genişletilmiş zaman damgası), AMF0 komutları connect / releaseStream / FCPublish /
createStream / publish / FCUnpublish / deleteStream; ses (8), görüntü (9), veri (18) iletileri FLV etiketi olarak ffmpeg'e yazılır.
"""
import asyncio
import hashlib
import os
import re
import secrets
import shutil
import struct
import time
from pathlib import Path

from . import cameras, config, db

PORT = int(os.environ.get('LIVE_RTMP_PORT') or 0)              # 0 = alım kapalı
HOST = (os.environ.get('LIVE_RTMP_HOST') or '').strip()        # yayıncıya gösterilecek ad / IP (Cloudflare vekili OLMAYAN)
BIND = os.environ.get('LIVE_RTMP_BIND') or '0.0.0.0'
APP_ADI = 'canli'
MAX_BAGLANTI = 24            # eşzamanlı RTMP bağlantısı (el sıkışmadakiler dahil)
MAX_IP_BAGLANTI = 4
MAX_ILETI = 6 * 1024 * 1024  # tek RTMP iletisi
MAX_PARCA = 1024 * 1024
YAYIN_SURE_S = 15            # bağlandıktan sonra publish'e kadar
BOSTA_S = 20                 # veri gelmezse
HLS_SURE = 1                 # parça hedef süresi (sn; anahtar karede kesilir)
HLS_LISTE = 6
IZLEYICI_S = 12
_DOSYA_RE = re.compile(r'^(index\.m3u8|seg_\d{1,9}\.ts)$')

YAYINLAR = {}        # stream_id → Yayin (şu an yayında olanlar)
_izleyiciler = {}    # stream_id → {izleyici özeti: son istek}
_ip_say = {}
_sunucu = None
_baglanti_say = 0


def etkin():
    return bool(PORT)


def kok():
    return Path(config.DATA_DIR) / 'yayin'


def anahtar_ozeti(anahtar):
    return hashlib.sha256(('hepgo-rtmp:' + anahtar).encode()).hexdigest()


_ANAHTAR_ABC = 'abcdefghjkmnpqrstuvwxyz23456789'   # kumanda klavyesinden elle yazılır: küçük harf + rakam, karışanlar (0/o, 1/l/i) yok


def yeni_anahtar():
    return ''.join(secrets.choice(_ANAHTAR_ABC) for _ in range(8))


def yeni_belirtec():
    return secrets.token_urlsafe(12)


def rtmp_adresi(anahtar, istek_host=''):
    host = HOST or (istek_host or '').split(':')[0]
    port = '' if PORT in (0, 1935) else ':{}'.format(PORT)
    return 'rtmp://{}{}/{}/{}'.format(host, port, APP_ADI, anahtar)


def ffmpeg_yolu():
    return os.environ.get('LIVE_RTMP_FFMPEG') or shutil.which('ffmpeg')


# ---------------- AMF0 ----------------
def amf_coz(veri, sinir=32):
    """AMF0 bayt dizisi → değer listesi (bozuk / bilinmeyen türde durur)."""
    out, i, n = [], 0, len(veri)

    def metin(j, uzun=False):
        b = 4 if uzun else 2
        if j + b > n:
            raise ValueError
        u = int.from_bytes(veri[j:j + b], 'big')
        if j + b + u > n:
            raise ValueError
        return veri[j + b:j + b + u].decode('utf-8', 'replace'), j + b + u

    def deger(j, derinlik=0):
        if j >= n or derinlik > 8:
            raise ValueError
        t = veri[j]
        j += 1
        if t == 0:
            if j + 8 > n:
                raise ValueError
            return struct.unpack('>d', veri[j:j + 8])[0], j + 8
        if t == 1:
            if j >= n:
                raise ValueError
            return bool(veri[j]), j + 1
        if t == 2:
            return metin(j)
        if t == 12:
            return metin(j, True)
        if t in (5, 6):
            return None, j
        if t in (3, 8):
            if t == 8:
                j += 4
            d = {}
            while True:
                k, j = metin(j)
                if j >= n:
                    raise ValueError
                if veri[j] == 9 and not k:
                    return d, j + 1
                d[k], j = deger(j, derinlik + 1)
                if len(d) > 256:
                    raise ValueError
        if t == 10:
            if j + 4 > n:
                raise ValueError
            adet = int.from_bytes(veri[j:j + 4], 'big')
            j += 4
            if adet > 256:
                raise ValueError
            lst = []
            for _ in range(adet):
                v, j = deger(j, derinlik + 1)
                lst.append(v)
            return lst, j
        if t == 11:
            return None, j + 10
        raise ValueError
    try:
        while i < n and len(out) < sinir:
            v, i = deger(i)
            out.append(v)
    except ValueError:
        pass
    return out


def amf_yaz(*degerler):
    b = bytearray()

    def yaz(v):
        if v is None:
            b.append(5)
        elif isinstance(v, bool):
            b.extend((1, 1 if v else 0))
        elif isinstance(v, (int, float)):
            b.append(0)
            b.extend(struct.pack('>d', float(v)))
        elif isinstance(v, str):
            e = v.encode()
            b.append(2)
            b.extend(len(e).to_bytes(2, 'big'))
            b.extend(e)
        elif isinstance(v, dict):
            b.append(3)
            for k, x in v.items():
                e = k.encode()
                b.extend(len(e).to_bytes(2, 'big'))
                b.extend(e)
                yaz(x)
            b.extend((0, 0, 9))
    for v in degerler:
        yaz(v)
    return bytes(b)


def yayin_adini_ayikla(app, ad):
    """connect.app + publish adı → yayın anahtarı. Kabul edilen biçimler: rtmp://h/canli/<anahtar> (app='canli', ad='<anahtar>'),
    rtmp://h/canli + ayrı 'yayın anahtarı' alanı, ad sonunda '?…' sorgusu, app içinde 'canli/<anahtar>' ve boş ad."""
    ad = (ad or '').split('?', 1)[0].strip().strip('/')
    app = (app or '').split('?', 1)[0].strip().strip('/')
    aday = ad.rsplit('/', 1)[-1] if ad else (app.rsplit('/', 1)[-1] if '/' in app else '')
    return aday if re.fullmatch(r'[A-Za-z0-9_-]{6,80}', aday or '') else None


# ---------------- veritabanı ----------------
def _kayit_bul(anahtar):
    with db.connect() as conn:
        for aday in dict.fromkeys((anahtar, anahtar.lower())):   # klavye büyük harfe çevirdiyse de tanınır
            r = db.row(conn.execute('SELECT id, name, active FROM drone_streams WHERE key_hash = ?', (anahtar_ozeti(aday),)))
            if r:
                return r
        return None


def _kayit_isaretle(sid, basladi, ip=None, sure=0, bayt=0):
    try:
        with db.connect() as conn:
            if basladi:
                conn.execute('UPDATE drone_streams SET last_live_at = ?, last_ip = ? WHERE id = ?', (db.now(), ip, sid))
            else:
                conn.execute('UPDATE drone_streams SET last_end_at = ?, total_seconds = COALESCE(total_seconds, 0) + ?, total_bytes = COALESCE(total_bytes, 0) + ? WHERE id = ?',
                             (db.now(), int(sure), int(bayt), sid))
            conn.commit()
    except Exception:   # noqa: BLE001
        pass


def anahtar_coz(satir):
    try:
        return cameras.decrypt(satir['key_enc']) if satir.get('key_enc') else None
    except Exception:   # noqa: BLE001
        return None


# ---------------- yayın (ffmpeg → HLS) ----------------
class Yayin:
    def __init__(self, sid, ad, ip):
        self.id, self.ad, self.ip = sid, ad, ip
        self.basladi = time.time()
        self.bayt = 0
        self.kare = 0
        self.son_veri = time.time()
        self.proc = None
        self.dizin = kok() / str(sid)
        self.hata = ''
        self.kapandi = False
        self.meta = {}
        self._err = None

    async def baslat(self):
        ff = ffmpeg_yolu()
        if not ff:
            raise RuntimeError('ffmpeg bulunamadı')
        shutil.rmtree(str(self.dizin), ignore_errors=True)
        self.dizin.mkdir(parents=True, exist_ok=True)
        komut = [ff, '-hide_banner', '-loglevel', 'warning', '-fflags', '+genpts+nobuffer', '-analyzeduration', '2000000', '-probesize', '2000000',
                 '-f', 'flv', '-i', 'pipe:0', '-map', '0:v:0', '-map', '0:a:0?', '-c', 'copy',
                 '-f', 'hls', '-hls_time', str(HLS_SURE), '-hls_list_size', str(HLS_LISTE),
                 '-hls_flags', 'delete_segments+independent_segments+omit_endlist+temp_file', '-hls_segment_type', 'mpegts',
                 '-hls_segment_filename', str(self.dizin / 'seg_%05d.ts'), str(self.dizin / 'index.m3u8')]
        self.proc = await asyncio.create_subprocess_exec(*komut, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
        self._err = asyncio.ensure_future(self._hata_oku())
        self.proc.stdin.write(b'FLV\x01\x05\x00\x00\x00\x09\x00\x00\x00\x00')

    async def _hata_oku(self):
        try:
            while True:
                s = await self.proc.stderr.readline()
                if not s:
                    return
                self.hata = s.decode('utf-8', 'replace').strip()[-200:]
        except Exception:   # noqa: BLE001
            pass

    async def etiket(self, tur, zaman, veri):
        """Bir FLV etiketi yaz (8 ses · 9 görüntü · 18 betik verisi). ffmpeg kapandıysa / tıkandıysa hata verir."""
        p = self.proc
        if p is None or p.returncode is not None:
            raise ConnectionError('ffmpeg kapandı: ' + (self.hata or ''))
        n = len(veri)
        zaman &= 0xFFFFFFFF
        bas = bytes([tur]) + n.to_bytes(3, 'big') + (zaman & 0xFFFFFF).to_bytes(3, 'big') + bytes([(zaman >> 24) & 0xFF]) + b'\x00\x00\x00'
        p.stdin.write(bas + veri + (11 + n).to_bytes(4, 'big'))
        self.bayt += n
        self.son_veri = time.time()
        if tur == 9:
            self.kare += 1
        if p.stdin.transport.get_write_buffer_size() > 4 * 1024 * 1024:
            await asyncio.wait_for(p.stdin.drain(), 10)

    async def kapat(self):
        if self.kapandi:
            return
        self.kapandi = True
        p = self.proc
        if p is not None:
            try:
                p.stdin.close()
            except Exception:   # noqa: BLE001
                pass
            try:
                await asyncio.wait_for(p.wait(), 4)
            except Exception:   # noqa: BLE001
                try:
                    p.kill()
                except ProcessLookupError:
                    pass
        if self._err is not None:
            self._err.cancel()
        shutil.rmtree(str(self.dizin), ignore_errors=True)   # yayın bitti: parçalar kalmaz (izleyici "yayın yok" görür)

    def canli(self):
        return not self.kapandi and (self.dizin / 'index.m3u8').is_file()

    def bilgi(self):
        sure = max(0.001, time.time() - self.basladi)
        return {'since': int(self.basladi), 'seconds': int(sure), 'bytes': self.bayt, 'kbps': int(self.bayt * 8 / sure / 1000), 'ip': self.ip,
                'ready': self.canli(), 'width': self.meta.get('width'), 'height': self.meta.get('height'), 'fps': self.meta.get('framerate')}


# ---------------- RTMP bağlantısı ----------------
class _Baglanti:
    def __init__(self, r, w, ip):
        self.r, self.w, self.ip = r, w, ip
        self.parca_giris = 128
        self.parca_cikis = 4096
        self.akis = {}            # csid → durum
        self.okunan = 0
        self.onay_sonra = 0
        self.pencere = 2500000
        self.app = ''
        self.yayin = None
        self.bitti = False

    async def oku(self, n, sure=BOSTA_S):
        veri = await asyncio.wait_for(self.r.readexactly(n), sure)
        self.okunan += n
        return veri

    def gonder(self, csid, tur, veri, akis_id=0):
        """Tek ileti (fmt 0 + gerekirse fmt 3 devam parçaları)."""
        out = bytearray()
        out += bytes([csid & 0x3F]) + b'\x00\x00\x00' + len(veri).to_bytes(3, 'big') + bytes([tur]) + akis_id.to_bytes(4, 'little')
        for i in range(0, len(veri), self.parca_cikis):
            if i:
                out.append(0xC0 | (csid & 0x3F))
            out += veri[i:i + self.parca_cikis]
        self.w.write(bytes(out))

    def komut(self, *degerler, akis_id=0):
        self.gonder(3, 20, amf_yaz(*degerler), akis_id)

    async def el_sikis(self):
        c0c1 = await self.oku(1537, 10)
        if c0c1[0] != 3:
            raise ConnectionError('RTMP sürümü desteklenmiyor')
        s1 = b'\x00' * 8 + secrets.token_bytes(1528)
        self.w.write(b'\x03' + s1 + c0c1[1:])
        await self.w.drain()
        await self.oku(1536, 10)

    async def ileti_oku(self, sure):
        """Bir tam RTMP iletisi → (tür, zaman, akış kimliği, veri). Parçalar arasına başka akışın parçaları girebilir."""
        while True:
            b = (await self.oku(1, sure))[0]
            fmt, csid = b >> 6, b & 0x3F
            if csid == 0:
                csid = 64 + (await self.oku(1))[0]
            elif csid == 1:
                x = await self.oku(2)
                csid = 64 + x[0] + x[1] * 256
            st = self.akis.get(csid)
            if st is None:
                if fmt != 0 and len(self.akis) > 64:
                    raise ConnectionError('çok fazla parça akışı')
                st = self.akis[csid] = {'zaman': 0, 'fark': 0, 'uzunluk': 0, 'tur': 0, 'akis': 0, 'tampon': bytearray(), 'genis': False}
            if fmt <= 2:
                h = await self.oku(3)
                ts = int.from_bytes(h, 'big')
                if fmt <= 1:
                    h = await self.oku(4)
                    st['uzunluk'] = int.from_bytes(h[:3], 'big')
                    st['tur'] = h[3]
                    if fmt == 0:
                        st['akis'] = int.from_bytes(await self.oku(4), 'little')
                st['genis'] = ts == 0xFFFFFF
                if st['genis']:
                    ts = int.from_bytes(await self.oku(4), 'big')
                if fmt == 0:
                    st['zaman'], st['fark'] = ts, 0
                else:
                    st['fark'] = ts
                if st['tampon']:
                    st['tampon'] = bytearray()   # yarım ileti bırakıldı
                if fmt != 0:
                    st['zaman'] = (st['zaman'] + st['fark']) & 0xFFFFFFFF
            else:
                if st['genis']:
                    await self.oku(4)
                if not st['tampon']:             # fmt 3 ile YENİ ileti: önceki fark yinelenir
                    st['zaman'] = (st['zaman'] + st['fark']) & 0xFFFFFFFF
            if st['uzunluk'] > MAX_ILETI:
                raise ConnectionError('ileti çok büyük')
            kalan = st['uzunluk'] - len(st['tampon'])
            st['tampon'] += await self.oku(min(kalan, self.parca_giris))
            if self.okunan - self.onay_sonra >= self.pencere:   # yayıncı onay bekler (pencere dolunca durur)
                self.onay_sonra = self.okunan
                self.gonder(2, 3, (self.okunan & 0xFFFFFFFF).to_bytes(4, 'big'))
            if len(st['tampon']) >= st['uzunluk']:
                veri, st['tampon'] = bytes(st['tampon']), bytearray()
                return st['tur'], st['zaman'], st['akis'], veri

    async def calis(self):
        await self.el_sikis()
        son = time.time() + YAYIN_SURE_S
        while not self.bitti:
            sure = BOSTA_S if self.yayin else max(0.5, son - time.time())
            if not self.yayin and time.time() > son:
                raise ConnectionError('yayın başlatılmadı')
            tur, zaman, akis_id, veri = await self.ileti_oku(sure)
            if tur == 1 and len(veri) >= 4:
                yeni = int.from_bytes(veri[:4], 'big') & 0x7FFFFFFF
                if not 1 <= yeni <= MAX_PARCA:
                    raise ConnectionError('parça boyutu geçersiz')
                self.parca_giris = yeni
            elif tur == 5 and len(veri) >= 4:
                self.pencere = max(65536, int.from_bytes(veri[:4], 'big'))
            elif tur in (20, 17):
                await self.komut_isle(amf_coz(veri[1:] if tur == 17 else veri), akis_id)
            elif tur in (8, 9) and self.yayin is not None:
                if veri:
                    await self.yayin.etiket(tur, zaman, veri)
            elif tur in (18, 15) and self.yayin is not None:
                d = amf_coz(veri[1:] if tur == 15 else veri)
                if d and d[0] == '@setDataFrame':
                    d = d[1:]
                if len(d) >= 2 and d[0] == 'onMetaData' and isinstance(d[1], dict):
                    self.yayin.meta = {k: d[1].get(k) for k in ('width', 'height', 'framerate', 'videocodecid', 'audiocodecid') if isinstance(d[1].get(k), (int, float))}
            await self.w.drain()

    async def komut_isle(self, d, akis_id):
        if not d or not isinstance(d[0], str):
            return
        ad, txn = d[0], d[1] if len(d) > 1 and isinstance(d[1], (int, float)) else 0
        if ad == 'connect':
            ozellik = d[2] if len(d) > 2 and isinstance(d[2], dict) else {}
            self.app = str(ozellik.get('app') or '')[:200]
            self.gonder(2, 5, (5000000).to_bytes(4, 'big'))
            self.gonder(2, 6, (5000000).to_bytes(4, 'big') + b'\x02')
            self.gonder(2, 1, self.parca_cikis.to_bytes(4, 'big'))
            self.komut('_result', txn, {'fmsVer': 'FMS/3,0,1,123', 'capabilities': 31},
                       {'level': 'status', 'code': 'NetConnection.Connect.Success', 'description': 'Connection succeeded.', 'objectEncoding': 0})
        elif ad == 'createStream':
            self.komut('_result', txn, None, 1)
        elif ad in ('releaseStream', 'FCPublish', '_checkbw', 'getStreamLength'):
            self.komut('_result', txn, None, None)
        elif ad == 'publish':
            await self.yayin_baslat(d[3] if len(d) > 3 and isinstance(d[3], str) else '', akis_id or 1)
        elif ad == 'play':
            self.komut('onStatus', 0, None, {'level': 'error', 'code': 'NetStream.Play.Failed', 'description': 'Play is not supported.'}, akis_id=akis_id or 1)
            self.bitti = True
        elif ad in ('FCUnpublish', 'deleteStream', 'closeStream'):
            if self.yayin is not None:
                self.bitti = True

    async def yayin_baslat(self, yayin_adi, akis_id):
        if self.yayin is not None:
            return
        anahtar = yayin_adini_ayikla(self.app, yayin_adi)
        kayit = await asyncio.to_thread(_kayit_bul, anahtar) if anahtar else None
        if not kayit or not kayit['active']:
            self.komut('onStatus', 0, None, {'level': 'error', 'code': 'NetStream.Publish.BadName', 'description': 'Unknown or disabled stream key.'}, akis_id=akis_id)
            await self.w.drain()
            _ip_hata(self.ip)
            self.bitti = True
            return
        eski = YAYINLAR.get(kayit['id'])
        if eski is not None:          # aynı anahtarla yeni bağlantı (kumanda yeniden bağlandı): eskisi bırakılır
            await eski.kapat()
        y = Yayin(kayit['id'], kayit['name'], self.ip)
        await y.baslat()
        self.yayin = YAYINLAR[kayit['id']] = y
        self.gonder(2, 4, b'\x00\x00' + akis_id.to_bytes(4, 'big'))   # StreamBegin
        self.komut('onStatus', 0, None, {'level': 'status', 'code': 'NetStream.Publish.Start', 'description': 'Publishing.'}, akis_id=akis_id)
        await asyncio.to_thread(_kayit_isaretle, y.id, True, self.ip)


_hatalar = {}


def _ip_hata(ip):
    _hatalar.setdefault(ip, []).append(time.time())


def _ip_yasak(ip):
    simdi = time.time()
    lst = [t for t in _hatalar.get(ip, []) if simdi - t < 300]
    _hatalar[ip] = lst
    if len(_hatalar) > 5000:
        _hatalar.clear()
    return len(lst) >= 10   # 5 dakikada 10 geçersiz anahtar


async def _baglanti(r, w):
    global _baglanti_say
    es = w.get_extra_info('peername') or ('', 0)
    ip = str(es[0])
    if _baglanti_say >= MAX_BAGLANTI or _ip_say.get(ip, 0) >= MAX_IP_BAGLANTI or _ip_yasak(ip):
        w.close()
        return
    _baglanti_say += 1
    _ip_say[ip] = _ip_say.get(ip, 0) + 1
    b = _Baglanti(r, w, ip)
    try:
        await b.calis()
    except (asyncio.IncompleteReadError, asyncio.TimeoutError, ConnectionError, OSError):
        pass
    except Exception:   # noqa: BLE001 — bozuk akış süreci düşürmez
        pass
    finally:
        _baglanti_say -= 1
        _ip_say[ip] = max(0, _ip_say.get(ip, 1) - 1)
        if not _ip_say[ip]:
            _ip_say.pop(ip, None)
        y = b.yayin
        if y is not None:
            if YAYINLAR.get(y.id) is y:
                YAYINLAR.pop(y.id, None)
            await y.kapat()
            await asyncio.to_thread(_kayit_isaretle, y.id, False, None, time.time() - y.basladi, y.bayt)
        try:
            w.close()
        except Exception:   # noqa: BLE001
            pass


async def baslat():
    """Uygulama açılışında: LIVE_RTMP_PORT tanımlıysa RTMP alımını dinlemeye başla."""
    global _sunucu
    if not PORT or _sunucu is not None:
        return False
    shutil.rmtree(str(kok()), ignore_errors=True)   # önceki süreçten kalan parçalar
    try:
        _sunucu = await asyncio.start_server(_baglanti, BIND, PORT, limit=256 * 1024)
    except OSError as e:
        print('[live_rtmp] port {} açılamadı: {}'.format(PORT, e), flush=True)
        return False
    print('[live_rtmp] RTMP alımı {}:{}'.format(BIND, PORT), flush=True)
    return True


async def durdur():
    global _sunucu
    s, _sunucu = _sunucu, None
    if s is not None:
        s.close()
    for y in list(YAYINLAR.values()):
        await y.kapat()
    YAYINLAR.clear()


def dinliyor():
    return _sunucu is not None


async def yayini_kes(sid):
    """Kayıt silinince / pasifleşince / anahtar yenilenince süren yayın düşürülür."""
    y = YAYINLAR.pop(sid, None)
    if y is not None:
        await y.kapat()
        return True
    return False


# ---------------- izleyici tarafı ----------------
def izleyici_isaretle(sid, kimlik):
    d = _izleyiciler.setdefault(sid, {})
    simdi = time.time()
    d[kimlik] = simdi
    if len(d) > 2000:
        for k in [k for k, t in d.items() if simdi - t > IZLEYICI_S]:
            d.pop(k, None)


def izleyici_sayisi(sid):
    simdi = time.time()
    return sum(1 for t in (_izleyiciler.get(sid) or {}).values() if simdi - t <= IZLEYICI_S)


def hls_dosyasi(sid, ad):
    """Yayındaki akışın HLS dosyası (yol) ya da None. Ad yalnız index.m3u8 / seg_<n>.ts olabilir."""
    y = YAYINLAR.get(sid)
    if y is None or y.kapandi or not _DOSYA_RE.match(ad or ''):
        return None
    f = y.dizin / ad
    return f if f.is_file() else None


def durum(sid):
    y = YAYINLAR.get(sid)
    return {'live': bool(y and y.canli()), 'publishing': bool(y and not y.kapandi), 'viewers': izleyici_sayisi(sid), **({'info': y.bilgi()} if y else {})}


# ---------------- herkese açık izleme uçları (oturum gerektirmez; izleme linkindeki belirteçle) ----------------
from fastapi import APIRouter, HTTPException, Request   # noqa: E402
from fastapi.responses import FileResponse   # noqa: E402

router = APIRouter()
_belirtec_onbellek = {}   # token → (zaman, satır | None) — her HLS parçasında veritabanına gidilmesin
_BELIRTEC_RE = re.compile(r'^[A-Za-z0-9_-]{8,64}$')
_PUB_BASLIK = {'Cache-Control': 'no-store', 'X-Robots-Tag': 'noindex, nofollow'}


def belirtec_unut(token=None):
    """Kayıt değişince (ad / etkinlik / link yenileme / silme) önbellek boşalır."""
    if token is None:
        _belirtec_onbellek.clear()
    else:
        _belirtec_onbellek.pop(token, None)


def _belirtecle(token):
    if not _BELIRTEC_RE.match(token or ''):
        return None
    simdi = time.time()
    k = _belirtec_onbellek.get(token)
    if k and simdi - k[0] < 5:
        return k[1]
    with db.connect() as conn:
        r = db.row(conn.execute('SELECT id, name, active FROM drone_streams WHERE token = ?', (token,)))
    if len(_belirtec_onbellek) > 2000:
        _belirtec_onbellek.clear()
    _belirtec_onbellek[token] = (simdi, r)
    return r


def _izleyici_kimligi(request):
    h = request.headers
    ip = h.get('cf-connecting-ip') or (h.get('x-forwarded-for') or '').split(',')[0].strip() or (request.client.host if request.client else '')
    return hashlib.sha256((ip + '|' + (h.get('user-agent') or '')[:200]).encode()).hexdigest()[:16]


@router.get('/api/pub/yayin/{token}')
def pub_durum(token: str):
    """İzleme sayfası 3 sn'de bir sorar. Geçersiz / pasif link ile yayında olmayan kayıt AYNI yanıtı verir (link sızdırmaz)."""
    from fastapi.responses import JSONResponse
    r = _belirtecle(token)
    if not r or not r['active']:
        return JSONResponse({'ok': False, 'live': False}, headers=_PUB_BASLIK)
    d = durum(r['id'])
    b = d.get('info') or {}
    return JSONResponse({'ok': True, 'name': r['name'], 'live': d['live'], 'viewers': d['viewers'],
                         'since': b.get('since'), 'width': b.get('width'), 'height': b.get('height')}, headers=_PUB_BASLIK)


@router.get('/yayin/{token}/hls/{dosya}')
def pub_hls(token: str, dosya: str, request: Request):
    r = _belirtecle(token)
    f = hls_dosyasi(r['id'], dosya) if r and r['active'] else None
    if f is None:
        raise HTTPException(404, 'Yayın yok')
    if dosya.endswith('.m3u8'):
        izleyici_isaretle(r['id'], _izleyici_kimligi(request))
        return FileResponse(str(f), media_type='application/vnd.apple.mpegurl', headers=_PUB_BASLIK)
    return FileResponse(str(f), media_type='video/mp2t', headers=_PUB_BASLIK)
