"""Canlı Uçuş › Lua script yönetimi (app/drone_scripts.py) — sunucu tarafı MAVLink FTP istemcisi, sahte dronla:
  - liste (dizin yok / dosyalar), yükleme (dizin oluşturma, parça parça yazma, boyut doğrulama), silme
  - zayıf bağlantı: kaybolan paketler yinelenir; bağlantı tümden kesilince iş KESILDI, sürdürünce kaldığı bayttan devam eder
  - iptal: yarım dosya drondan silinir
  - ad / boyut denetimi
Gerçek ArduPilot (SITL) ile uçtan uca deneme elle yapılır; burada protokol akışı sınanır.
Çalıştırma: .venv/bin/python -m tests.test_drone_scripts
"""
import asyncio
import os
import tempfile
import types

os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DRONE_PKG='1', CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0')

from pymavlink.dialects.v20 import ardupilotmega as mavd  # noqa: E402

from app import drone_hub, drone_scripts as scr  # noqa: E402

BID, SID = 7, 3


class SahteDron:
    """ArduPilot MAVFTP'nin bu modülün kullandığı alt kümesi (bellekte dosya sistemi). `kayip`: yutulacak istek sayısı; `sagir`: hiç yanıt yok."""

    def __init__(self):
        self.dosyalar, self.dizin_var = {}, False
        self.oturum = None            # açık dosya adı
        self.kayip, self.sagir, self.istek, self.gecikme = 0, False, 0, 0.0
        self.sagir_sonra = None       # bu kadar istekten sonra kendiliğinden yanıtsız kalır (bağlantı kopması)
        self.coz = mavd.MAVLink(None)
        self.coz.robust_parsing = True
        self.yaz = mavd.MAVLink(None, srcSystem=SID, srcComponent=1)

    async def send_bytes(self, veri):
        assert veri[:1] == b'\x01'
        for m in self.coz.parse_buffer(veri[1:]) or []:
            if m.get_type() != 'FILE_TRANSFER_PROTOCOL':
                continue
            self.istek += 1
            if self.sagir_sonra is not None:
                self.sagir_sonra -= 1
                if self.sagir_sonra < 0:
                    self.sagir, self.sagir_sonra = True, None
            if self.sagir:
                continue
            if self.kayip > 0:
                self.kayip -= 1
                continue
            asyncio.get_running_loop().call_later(self.gecikme, self._yanit, bytes(m.payload))

    def _yanit(self, p):
        seq, ses, op, size, _r, _b, ofs = scr.HDR.unpack_from(p)
        veri = bytes(p[scr.HDR.size:scr.HDR.size + size])
        ack, out, oturum = True, b'', ses
        yol = veri.decode() if op in (scr.OP_LIST, scr.OP_CREATE, scr.OP_OPEN_WO, scr.OP_OPEN_RO, scr.OP_REMOVE, scr.OP_MKDIR) else ''
        ad = yol.rsplit('/', 1)[-1]
        if op in (scr.OP_RESET, scr.OP_TERMINATE):
            self.oturum = None
        elif op == scr.OP_MKDIR:
            self.dizin_var = True
        elif op == scr.OP_LIST:
            if not self.dizin_var:
                ack, out = False, bytes([scr.NAK_NOT_FOUND])
            else:
                girdi = [b'D.'] + [f'F{a}\t{len(v)}'.encode() for a, v in sorted(self.dosyalar.items())]
                if ofs >= len(girdi):
                    ack, out = False, bytes([scr.NAK_EOF])
                else:
                    out = b'\x00'.join(girdi[ofs:ofs + 2]) + b'\x00'
        elif op == scr.OP_CREATE:
            if not self.dizin_var:
                ack, out = False, bytes([2])
            else:
                self.dosyalar[ad] = bytearray()
                self.oturum, oturum = ad, 1
        elif op == scr.OP_OPEN_WO:
            if ad not in self.dosyalar:
                ack, out = False, bytes([scr.NAK_NOT_FOUND])
            else:
                self.oturum, oturum = ad, 1
        elif op == scr.OP_OPEN_RO:
            if ad not in self.dosyalar:
                ack, out = False, bytes([scr.NAK_NOT_FOUND])
            else:
                self.oturum, oturum, out = ad, 1, len(self.dosyalar[ad]).to_bytes(4, 'little')
        elif op == scr.OP_READ:
            d = self.dosyalar.get(self.oturum)
            if d is None:
                ack, out = False, bytes([4])
            elif ofs >= len(d):
                ack, out = False, bytes([scr.NAK_EOF])
            else:
                out = bytes(d[ofs:ofs + min(size, scr.DATA_MAX)])
                veri = b''
        elif op == scr.OP_WRITE:
            if self.oturum is None:
                ack, out = False, bytes([4])
            else:
                d = self.dosyalar[self.oturum]
                if len(d) < ofs:
                    d.extend(bytes(ofs - len(d)))
                d[ofs:ofs + len(veri)] = veri
        elif op == scr.OP_REMOVE:
            if self.dosyalar.pop(ad, None) is None:
                ack, out = False, bytes([scr.NAK_NOT_FOUND])
        else:
            ack, out = False, bytes([7])
        y = scr.HDR.pack((seq + 1) & 0xFFFF, oturum, scr.OP_ACK if ack else scr.OP_NAK, len(out), op, 0, ofs) + out
        y += bytes(251 - len(y))
        scr.on_ftp(BID, SID, self.yaz.file_transfer_protocol_encode(0, scr.GCS_SYSID, scr.GCS_COMP, y))


async def bitene_kadar(sn=10.0):
    j = scr.JOBS[(BID, SID)]
    for _ in range(int(sn / 0.01)):
        if j.state != 'YUKLENIYOR':
            return j
        await asyncio.sleep(0.01)
    raise AssertionError('yükleme bitmedi: ' + str(j.info()))


async def senaryo():
    dron = SahteDron()
    kopru = types.SimpleNamespace(id=BID, caps=['mp_relay'], ws=dron, drones={})
    drone_hub.BRIDGES[BID] = kopru
    drone_hub.console_line = lambda *a, **k: None
    scr.TRY_S = 0.05
    kullanici = {'full_name': 'Deneme Pilot'}
    assert scr.supported(kopru) and scr.script_dir(kopru) == '/APM/scripts'
    assert not scr.supported(types.SimpleNamespace(id=9, caps=['param']))

    # --- liste: dizin yok
    r = await scr.list_files(kopru, SID)
    assert r == {'dir': '/APM/scripts', 'exists': False, 'files': [], 'other': 0}, r

    # --- ad / boyut denetimi
    for ad in ('../x.lua', 'a.txt', 'a b.lua', '.gizli.lua', 'x' * 70 + '.lua', ''):
        try:
            scr.start_upload(kopru, SID, ad, b'x', kullanici)
            raise AssertionError('kabul edildi: ' + ad)
        except scr.FtpError:
            pass
    for veri in (b'', bytes(scr.MAX_BYTES + 1)):
        try:
            scr.start_upload(kopru, SID, 'a.lua', veri, kullanici)
            raise AssertionError('boyut kabul edildi')
        except scr.FtpError:
            pass

    # --- yükleme: dizin oluşturulur, parçalar yazılır, kaybolan paketler yinelenir
    veri = bytes(range(256)) * 9 + b'son'      # 2307 bayt → 12 parça
    dron.kayip = 3
    scr.start_upload(kopru, SID, 'gorev.lua', veri, kullanici)
    try:
        scr.start_upload(kopru, SID, 'baska.lua', b'x', kullanici)
        raise AssertionError('süren yükleme varken ikincisi başladı')
    except scr.FtpError:
        pass
    j = await bitene_kadar()
    assert j.state == 'TAMAM' and bytes(dron.dosyalar['gorev.lua']) == veri, j.info()
    i = j.info()
    assert i['pct'] == 100.0 and i['sent'] == i['total'] == len(veri) and i['user'] == 'Deneme Pilot', i
    dron.dosyalar['not.txt'] = bytearray(b'abc')
    r = await scr.list_files(kopru, SID)
    assert r['exists'] and r['files'] == [{'name': 'gorev.lua', 'size': len(veri)}] and r['other'] == 1, r

    # --- bağlantı kesilir → KESILDI; sürdürünce kaldığı bayttan
    buyuk = os.urandom(5000)
    dron.sagir_sonra = 10                      # sıfırlama + oluşturma + 8 parça, sonra kopar
    scr.start_upload(kopru, SID, 'buyuk.lua', buyuk, kullanici)
    j = await bitene_kadar()
    kesik = j.offset
    assert j.state == 'KESILDI' and 1400 <= kesik < len(buyuk) and j.error, j.info()
    assert scr.job_info(BID, SID)['state'] == 'KESILDI'
    scr.resume_upload(BID, SID)                # dron hâlâ yanıtsız → yine KESILDI, ofset korunur
    j = await bitene_kadar()
    assert j.state == 'KESILDI' and j.offset == kesik, j.info()
    dron.sagir = False
    once = dron.istek
    scr.resume_upload(BID, SID)
    j = await bitene_kadar()
    assert j.state == 'TAMAM' and j.resumes == 2 and bytes(dron.dosyalar['buyuk.lua']) == buyuk, j.info()
    kalan_parca = -(-(len(buyuk) - kesik) // scr.CHUNK)
    assert dron.istek - once < kalan_parca + 12, (dron.istek - once, kalan_parca)   # baştan değil, kalan parçalar (+ açma/kapama/liste)
    try:
        scr.resume_upload(BID, SID)
        raise AssertionError('biten yükleme sürdürüldü')
    except scr.FtpError:
        pass

    # --- sürdürmede dosya dronda yoksa baştan
    dron.sagir_sonra = 6
    scr.start_upload(kopru, SID, 'yeniden.lua', buyuk, kullanici)
    j = await bitene_kadar()
    dron.dosyalar.pop('yeniden.lua')
    dron.sagir = False
    scr.resume_upload(BID, SID)
    j = await bitene_kadar()
    assert j.state == 'TAMAM' and bytes(dron.dosyalar['yeniden.lua']) == buyuk, j.info()

    # --- iptal: yarım dosya silinir
    dron.gecikme = 0.01
    scr.start_upload(kopru, SID, 'iptal.lua', buyuk, kullanici)
    j = scr.JOBS[(BID, SID)]
    while j.offset < 600:
        await asyncio.sleep(0.005)
    scr.cancel_upload(BID, SID)
    j = await bitene_kadar()
    assert j.state == 'IPTAL' and 'iptal.lua' not in dron.dosyalar, j.info()
    assert scr.cancel_upload(BID, SID) is None and scr.job_info(BID, SID) is None
    dron.gecikme = 0.0

    # --- okuma (dışa aktarma): çok parçalı dosya bayt bayt aynı gelir; olmayan dosya hata verir
    okunan = await scr.read_file(kopru, SID, 'gorev.lua')
    assert okunan == bytes(dron.dosyalar['gorev.lua']) and len(okunan) > scr.DATA_MAX, len(okunan)
    try:
        await scr.read_file(kopru, SID, 'yok.lua')
        raise AssertionError('olmayan dosya okundu')
    except scr.FtpError:
        pass
    # --- silme
    await scr.remove_file(kopru, SID, 'gorev.lua')
    assert 'gorev.lua' not in dron.dosyalar
    for ad in ('gorev.lua', '../../etc/passwd'):
        try:
            await scr.remove_file(kopru, SID, ad)
            raise AssertionError('silindi: ' + ad)
        except scr.FtpError:
            pass

    # --- köprü koparsa
    drone_hub.BRIDGES.pop(BID)
    try:
        await scr.list_files(kopru, SID)
        raise AssertionError('köprü yokken liste alındı')
    except scr.FtpTimeout:
        pass


def main():
    asyncio.run(senaryo())
    print('test_drone_scripts: TAMAM')


if __name__ == '__main__':
    main()
