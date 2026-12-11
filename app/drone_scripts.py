"""Canlı Uçuş › dron kartı › LUA SCRIPT yönetimi (ArduPilot scripting).

Kullanıcı isteği: dron kartında scriptlerin açık/kapalı olduğunu gösteren düğme; basınca yüzen panel — drondaki script dosyaları listelenir,
silinir, yenisi yüklenir (ilerleme göstergesi; zayıf bağlantıda kesilirse KALDIĞI YERDEN sürdürülür), scriptler açılır/kapatılır.

Nasıl çalışır:
  * AÇIK/KAPALI = SCR_ENABLE parametresi (drone_hub `param_get` / `param_set`; yankı DroneState.d['scr']'ye yazılır → kart düğmesi).
    Değişiklik uçuş kontrolcüsü yeniden başlatılınca geçerli olur (ArduPilot scripting açılışta başlar).
  * Dosyalar = MAVLink FTP (FILE_TRANSFER_PROTOCOL). İstemci BURADA, sunucudadır: istek çerçeveleri drona Mission Planner aktarımının ham
    kanalından gider (gerçek köprü: ikili 0x01 + MAVLink, köprü yeteneği 'mp_relay'; sanal dron: SITL bağlantısına write_raw), yanıtlar
    köprünün zaten ilettiği ham akıştan drone_hub._feed_msgs → on_ftp ile gelir. Köprü yazılımı değişmez.
  * Yükleme dur-bekle çalışır: her parça (WriteFile, ofsetli) ACK alınca ilerler; yanıt gelmezse aynı istek yinelenir, deneme hakkı bitince
    iş KESILDI durumuna geçer ve dosya sunucu belleğinde kalır. "Sürdür" → ResetSessions + OpenFileWO + kalınan ofsetten devam (aynı ofsete
    yeniden yazmak zararsızdır). Bitince oturum kapatılır ve drondaki dosya boyutu listeden doğrulanır.
  * Script dizini: gerçek uçuş kontrolcüsünde SD kart /APM/scripts, sanal dronda (SITL) çalışma dizinindeki scripts.
Dosya içerikleri yalnız bellekte tutulur (iş bitince / 1 saat sonra atılır); veritabanına yazılmaz.
"""
import asyncio
import re
import struct
import time

OP_TERMINATE, OP_RESET, OP_LIST, OP_OPEN_RO, OP_READ, OP_CREATE, OP_WRITE, OP_REMOVE, OP_MKDIR, OP_OPEN_WO = 1, 2, 3, 4, 5, 6, 7, 8, 9, 11
OP_ACK, OP_NAK = 128, 129
NAK_EOF, NAK_EXISTS, NAK_NOT_FOUND = 6, 8, 10
HDR = struct.Struct('<HBBBBBxI')   # seq, session, opcode, size, req_opcode, burst_complete, (pad), offset
DATA_MAX = 239
CHUNK = 200                 # WriteFile parça boyu (bayt)
TRY_S, TRIES = 2.5, 6       # yanıt bekleme (sn) × deneme → ~15 sn sessizlikte iş KESILDI
GCS_SYSID, GCS_COMP = 255, 191   # Mission Planner aktarımından (190) ayrı bileşen: yanıtlar karışmasın
MAX_BYTES = 512 * 1024
NAME_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_.\-]{0,59}\.lua$')
JOB_TTL_S = 3600
MAV_CMD_SCRIPTING, SCRIPTING_CMD_STOP_AND_RESTART = 42701, 3

_clients = {}   # (bridge_id, sysid) → Ftp
JOBS = {}       # (bridge_id, sysid) → Job


class FtpError(Exception):
    """Dron isteği reddetti (NAK) ya da işlem yapılamadı — yinelemek sonucu değiştirmez."""


class FtpTimeout(Exception):
    """Drondan yanıt gelmedi (bağlantı zayıf / koptu) — iş sürdürülebilir."""


def _hub():
    from . import drone_hub
    return drone_hub


def _mavlink():
    from pymavlink.dialects.v20 import ardupilotmega as dialect
    return dialect.MAVLink(None, srcSystem=GCS_SYSID, srcComponent=GCS_COMP)


def script_dir(bridge):
    return 'scripts' if int(bridge.id) < 0 else '/APM/scripts'


def supported(bridge):
    """Dosya işlemleri için ham MAVLink kanalı var mı (sanal: SITL bağlantısı; gerçek: köprü 'mp_relay' yeteneği)."""
    if bridge is None:
        return False
    if int(bridge.id) < 0:
        return getattr(bridge, 'link', None) is not None
    return 'mp_relay' in (bridge.caps or [])


async def _send_raw(bridge, frame):
    if int(bridge.id) < 0:
        link = getattr(bridge, 'link', None)
        if link is None or not link.write_raw(frame):
            raise FtpTimeout('Sanal dron bağlantısı yok')
        return
    try:
        await bridge.ws.send_bytes(b'\x01' + frame)   # protokol v1.4 raw_up
    except Exception as e:   # noqa: BLE001
        raise FtpTimeout(f'Köprüye gönderilemedi: {e}') from e


class Ftp:
    """Tek dron için dur-bekle MAVLink FTP istemcisi (aynı anda tek işlem: `lock`)."""

    def __init__(self, bridge_id, sysid):
        self.bridge_id, self.sysid = int(bridge_id), int(sysid)
        self.mav = _mavlink()
        self.seq = 0
        self.wait = None      # (seq_beklenen, req_opcode, future)
        self.lock = asyncio.Lock()

    def feed(self, payload):
        if self.wait is None or len(payload) < HDR.size:
            return
        seq, session, opcode, size, req_op, _burst, offset = HDR.unpack_from(payload)
        want_seq, want_op, fut = self.wait
        if opcode not in (OP_ACK, OP_NAK) or req_op != want_op or seq != want_seq or fut.done():
            return
        fut.set_result((opcode == OP_ACK, bytes(payload[HDR.size:HDR.size + size]), session, offset))

    async def req(self, opcode, data=b'', session=0, offset=0, tries=TRIES, size=None):
        """İstek gönderir, eşleşen ACK/NAK'ı bekler. Dönüş (ack, veri, oturum). Yanıt yoksa FtpTimeout."""
        bridge = _hub()._bridge_or_sim(self.bridge_id)
        if bridge is None:
            raise FtpTimeout('Köprü bağlı değil')
        self.seq = (self.seq + 1) & 0xFFFF
        seq = self.seq
        payload = HDR.pack(seq, session, opcode, len(data) if size is None else size, 0, 0, offset) + data   # ReadFile: size = istenen bayt sayısı
        payload += bytes(251 - len(payload))
        frame = self.mav.file_transfer_protocol_encode(0, self.sysid, 1, payload).pack(self.mav)
        fut = asyncio.get_running_loop().create_future()
        self.wait = ((seq + 1) & 0xFFFF, opcode, fut)
        try:
            for _ in range(tries):
                await _send_raw(bridge, frame)
                try:
                    ack, veri, oturum, _ofs = await asyncio.wait_for(asyncio.shield(fut), TRY_S)
                except asyncio.TimeoutError:
                    continue
                self.seq = (self.seq + 1) & 0xFFFF   # yanıt seq+1 kullandı
                return ack, veri, oturum
            raise FtpTimeout('Drondan yanıt gelmedi')
        finally:
            self.wait = None


def _client(bridge_id, sysid):
    key = (int(bridge_id), int(sysid))
    c = _clients.get(key)
    if c is None:
        c = _clients[key] = Ftp(*key)
    return c


def on_ftp(bridge_id, sysid, msg):
    """drone_hub._feed_msgs: drondan gelen FILE_TRANSFER_PROTOCOL (yalnız bize — GCS_SYSID — yönelik yanıtlar)."""
    c = _clients.get((int(bridge_id), int(sysid)))
    if c is None or c.wait is None:
        return
    try:
        if int(msg.target_system) not in (0, GCS_SYSID):
            return
        c.feed(bytes(msg.payload))
    except Exception:   # noqa: BLE001
        pass


def _nak(veri):
    kod = veri[0] if veri else 0
    return kod, {1: 'işlem başarısız', 2: 'dosya sistemi hatası', 3: 'geçersiz veri boyu', 4: 'geçersiz oturum', 5: 'boş oturum yok', 6: 'dosya sonu',
                 7: 'dron bu işlemi desteklemiyor', 8: 'dosya zaten var', 9: 'dosya korumalı', 10: 'dosya bulunamadı'}.get(kod, f'hata {kod}')


async def _list(c, yol):
    """Dizin içeriği [{name, size}] (yalnız dosyalar); dizin yoksa None."""
    await c.req(OP_RESET)
    out, ofs = [], 0
    for _ in range(200):
        ack, veri, _s = await c.req(OP_LIST, yol.encode(), offset=ofs)
        if not ack:
            kod, metin = _nak(veri)
            if kod == NAK_EOF:
                return out
            if kod in (NAK_NOT_FOUND, 1, 2) and ofs == 0:   # dizin yok (ArduPilot: Fail / FailErrno ENOENT)
                return None
            raise FtpError(f'Dosya listesi alınamadı: {metin}')
        girdiler = [g for g in veri.split(b'\x00') if g]
        if not girdiler:
            return out
        ofs += len(girdiler)
        for g in girdiler:
            if g[:1] != b'F':
                continue
            ad, _, boy = g[1:].decode('utf-8', 'replace').partition('\t')
            out.append({'name': ad, 'size': int(boy) if boy.strip().isdigit() else None})
    return out


async def list_files(bridge, sysid):
    c = _client(bridge.id, sysid)
    async with c.lock:
        rows = await _list(c, script_dir(bridge))
    return {'dir': script_dir(bridge), 'exists': rows is not None,
            'files': sorted((r for r in (rows or []) if r['name'].lower().endswith('.lua')), key=lambda r: r['name'].lower()),
            'other': sum(1 for r in (rows or []) if not r['name'].lower().endswith('.lua'))}


async def remove_file(bridge, sysid, name):
    if not NAME_RE.match(name or ''):
        raise FtpError('Geçersiz dosya adı')
    c = _client(bridge.id, sysid)
    async with c.lock:
        await c.req(OP_RESET)
        ack, veri, _s = await c.req(OP_REMOVE, f'{script_dir(bridge)}/{name}'.encode())
    if not ack:
        raise FtpError(f'Silinemedi: {_nak(veri)[1]}')


READ_NAME_RE = re.compile(r'^[^/\\\x00]{1,100}\.lua$', re.I)


async def read_file(bridge, sysid, name):
    """Drondaki script dosyasını okur (dışa aktarma): OpenFileRO → ReadFile (ofsetli, dur-bekle) → TerminateSession. Dönüş: bytes."""
    if not READ_NAME_RE.match(name or '') or '..' in name:
        raise FtpError('Geçersiz dosya adı')
    c = _client(bridge.id, sysid)
    async with c.lock:
        await c.req(OP_RESET)
        ack, veri, oturum = await c.req(OP_OPEN_RO, f'{script_dir(bridge)}/{name}'.encode())
        if not ack:
            raise FtpError(f'Dosya açılamadı: {_nak(veri)[1]}')
        boy = struct.unpack_from('<I', veri)[0] if len(veri) >= 4 else None
        if boy is not None and boy > MAX_BYTES:
            await c.req(OP_TERMINATE, session=oturum, tries=2)
            raise FtpError(f'Dosya çok büyük (en çok {MAX_BYTES // 1024} KB)')
        out = bytearray()
        try:
            while boy is None or len(out) < boy:
                ack, veri, _s = await c.req(OP_READ, session=oturum, offset=len(out), size=DATA_MAX)
                if not ack:
                    if _nak(veri)[0] == NAK_EOF:
                        break
                    raise FtpError(f'Okunamadı ({len(out)}. bayt): {_nak(veri)[1]}')
                if not veri:
                    break
                out += veri
                if len(out) > MAX_BYTES:
                    raise FtpError(f'Dosya çok büyük (en çok {MAX_BYTES // 1024} KB)')
        finally:
            try:
                await c.req(OP_TERMINATE, session=oturum, tries=2)
            except FtpTimeout:
                pass
    if boy is not None and len(out) != boy:
        raise FtpError(f'Eksik okundu: {len(out)} / {boy} bayt')
    return bytes(out)


class Job:
    """Bir drona tek script yükleme işi. state: YUKLENIYOR | KESILDI (sürdürülebilir) | TAMAM | HATA | IPTAL."""

    def __init__(self, bridge_id, sysid, name, data, user):
        self.bridge_id, self.sysid, self.name, self.data = int(bridge_id), int(sysid), name, bytes(data)
        self.user = (user or {}).get('full_name') or (user or {}).get('username') or ''
        self.offset, self.state, self.error = 0, 'YUKLENIYOR', None
        self.started, self.updated, self.resumes = time.time(), time.time(), 0
        self.cancel, self.task = False, None

    def info(self):
        n = len(self.data)
        return {'name': self.name, 'total': n, 'sent': self.offset, 'pct': round(100.0 * self.offset / n, 1) if n else 100.0, 'state': self.state,
                'error': self.error, 'user': self.user, 'resumes': self.resumes, 'age_s': round(time.time() - self.started, 1),
                'idle_s': round(time.time() - self.updated, 1)}

    async def run(self):
        hub = _hub()
        bridge = hub._bridge_or_sim(self.bridge_id)
        c = _client(self.bridge_id, self.sysid)
        try:
            if bridge is None or not supported(bridge):
                raise FtpTimeout('Köprü bağlı değil')
            dizin = script_dir(bridge)
            yol = f'{dizin}/{self.name}'.encode()
            async with c.lock:
                await c.req(OP_RESET)
                oturum = None
                if self.offset > 0:   # sürdürme: dosya yerindeyse kalınan ofsetten
                    ack, veri, oturum = await c.req(OP_OPEN_WO, yol)
                    if not ack:
                        oturum, self.offset = None, 0
                if oturum is None:
                    ack, veri, oturum = await c.req(OP_CREATE, yol)
                    if not ack:   # dizin yok olabilir: oluştur, yeniden dene
                        await c.req(OP_MKDIR, dizin.encode())
                        ack, veri, oturum = await c.req(OP_CREATE, yol)
                    if not ack:
                        raise FtpError(f'Dosya oluşturulamadı: {_nak(veri)[1]}')
                while self.offset < len(self.data):
                    if self.cancel:
                        await c.req(OP_TERMINATE, session=oturum, tries=2)
                        try:   # yarım dosya dronda kalmasın (scriptler yeniden başlayınca bozuk dosya yüklenmesin)
                            await c.req(OP_REMOVE, yol, tries=2)
                        except FtpTimeout:
                            pass
                        self.state = 'IPTAL'
                        return
                    parca = self.data[self.offset:self.offset + CHUNK]
                    ack, veri, _s = await c.req(OP_WRITE, parca, session=oturum, offset=self.offset)
                    if not ack:
                        raise FtpError(f'Yazılamadı ({self.offset}. bayt): {_nak(veri)[1]}')
                    self.offset += len(parca)
                    self.updated = time.time()
                await c.req(OP_TERMINATE, session=oturum)
                rows = await _list(c, dizin) or []
            boy = next((r['size'] for r in rows if r['name'] == self.name), None)
            if boy is not None and boy != len(self.data):
                self.offset = 0
                raise FtpError(f'Doğrulama başarısız: dronda {boy} bayt, beklenen {len(self.data)}')
            self.state = 'TAMAM'
            hub.console_line(bridge, self.sysid, 'SCRIPT', f'{self.name} yüklendi ({len(self.data)} bayt) · {self.user}', 'basari')
        except FtpTimeout as e:
            self.state, self.error = 'KESILDI', str(e)
        except FtpError as e:
            self.state, self.error = 'HATA', str(e)
        except asyncio.CancelledError:
            self.state, self.error = 'KESILDI', 'Sunucu işi durdurdu'
            raise
        except Exception as e:   # noqa: BLE001
            self.state, self.error = 'HATA', str(e)[:200]
        finally:
            self.updated = time.time()

    def start(self):
        self.state, self.error, self.cancel = 'YUKLENIYOR', None, False
        self.updated = time.time()
        self.task = asyncio.create_task(self.run())


def _sweep():
    now = time.time()
    for k, j in list(JOBS.items()):
        if j.state != 'YUKLENIYOR' and now - j.updated > JOB_TTL_S:
            JOBS.pop(k, None)


def job_info(bridge_id, sysid):
    _sweep()
    j = JOBS.get((int(bridge_id), int(sysid)))
    return j.info() if j else None


def start_upload(bridge, sysid, name, data, user):
    if not NAME_RE.match(name or ''):
        raise FtpError('Dosya adı harf, rakam, alt çizgi, tire ve noktadan oluşmalı ve .lua ile bitmeli (en çok 64 karakter)')
    if not data:
        raise FtpError('Dosya boş')
    if len(data) > MAX_BYTES:
        raise FtpError(f'Dosya çok büyük (en çok {MAX_BYTES // 1024} KB)')
    key = (int(bridge.id), int(sysid))
    eski = JOBS.get(key)
    if eski is not None and eski.state == 'YUKLENIYOR':
        raise FtpError(f'Bu drona yükleme sürüyor: {eski.name}')
    j = JOBS[key] = Job(bridge.id, sysid, name, data, user)
    j.start()
    return j.info()


def resume_upload(bridge_id, sysid):
    j = JOBS.get((int(bridge_id), int(sysid)))
    if j is None:
        raise FtpError('Sürdürülecek yükleme yok (dosyayı yeniden seçin)')
    if j.state == 'YUKLENIYOR':
        return j.info()
    if j.state not in ('KESILDI', 'HATA'):
        raise FtpError('Bu yükleme sürdürülemez')
    j.resumes += 1
    j.start()
    return j.info()


def cancel_upload(bridge_id, sysid):
    key = (int(bridge_id), int(sysid))
    j = JOBS.get(key)
    if j is None:
        return None
    if j.state == 'YUKLENIYOR':
        j.cancel = True
        return j.info()
    JOBS.pop(key, None)
    return None


async def restart_scripts(bridge, sysid):
    """MAV_CMD_SCRIPTING (STOP_AND_RESTART): scriptler yeniden yüklenir (yeni / silinen dosyalar için; SCR_ENABLE açıkken)."""
    c = _client(bridge.id, sysid)
    frame = c.mav.command_long_encode(int(sysid), 1, MAV_CMD_SCRIPTING, 0, SCRIPTING_CMD_STOP_AND_RESTART, 0, 0, 0, 0, 0, 0).pack(c.mav)
    await _send_raw(bridge, frame)
