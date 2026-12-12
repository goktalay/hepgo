"""Canlı Uçuş — MISSION PLANNER AKTARIMI (köprü üzerinden gerçek drona MP ile de bağlanmak; protokol v1.4, cap 'mp_relay').

Kullanıcı isteği: "Canlı uçuşta köprü üstünden gelen bağlantıda dışarıya UDP (MP 'UDPCl') bağlantı versin, aynı zamanda Mission Planner
ile de bağlanayım." Simülatördeki mekanizmanın (app/flightsim.py _udp_ac/_UdpProto; docs/ucus-simulatoru.md §4) canlı uçuş karşılığı:

- Uçuş (field_flights satırı = görev + dron) başına İSTEĞE BAĞLI: yetkili kullanıcı "Mission Planner bağlantısı aç"a basınca
  LIVE_MP_UDP_BASE … +LIVE_MP_UDP_COUNT-1 (varsayılan 14700–14799; simülatörün SIM_UDP_BASE 14550–14649 aralığıyla ÇAKIŞMAZ) arasında boş bir
  UDP portu 0.0.0.0'a bağlanır. Mission Planner › bağlantı türü UDPCl › <LIVE_MP_PUBLIC_HOST | SIM_PUBLIC_HOST | istek Host'u>:<port>.
  Kiracılar ayrı süreçlerdir (drone_hub tek süreç/kiracı): port bağlama işletim sisteminde tekildir, iki kiracı aynı portu alamaz;
  REST yetkisi uçuşun kendi kiracı veritabanındaki görev üyeliğiyle denetlenir.
- İki yönlü HAM aktarım: köprüden gelen ikili MAVLink çerçeveleri (drone_hub.ws_bridge) → MP adresine (uçuşun sysid'i dışındaki dronlar
  ayıklanır); MP'den gelen datagramlar → köprüye ikili WS çerçevesi `0x01 + ham MAVLink` (raw_up). Köprü raw_up'ı drona olduğu gibi yazar.
- GÜVENLİK: (1) IP kilidi — kilit yalnız geçerli bir GCS HEARTBEAT'i (MAV_TYPE_GCS) içeren datagramla kurulur (rastgele tarayıcı
  paketleri kilitlemez); kilitten sonra yalnız o IP'den (kaynak portu değişebilir — MP yeniden bağlanınca) gelenler iletilir, diğerleri
  sayılıp atılır. "IP kilidini sıfırla" kilidi kaldırır. (2) İsteğe bağlı eşleştirme: pair_sysid verilirse kilit yalnız o MAVLink
  sistem kimliğinden (MP varsayılanı 255) gelen HEARTBEAT ile kurulur; tek kullanımlıktır (sıfırlamada yeniden gerekir).
  (3) Süre: 30 dk (LIVE_MP_IDLE_MIN) MP'den paket gelmezse, görev BASLANGIC/GOREVDE dışına çıkınca ya da köprü 120 sn'den uzun
  çevrimdışı kalınca kapanır. (4) Hız/boyut: datagram ≤ 2048 bayt, MAVLink sihirli baytı (0xFE/0xFD) zorunlu, ≤ 300 paket/sn ve
  ≤ 256 KB/sn (aşan atılır). (5) Denetim günlüğü: açan, MP IP'si (ilk bağlanış / değişim), sıfırlama, kapanış (neden + sayaçlar),
  kilit dışı IP denemesi (IP başına bir kez).
- HEPGO ile birlikte çalışma: köprü ve Mission Planner aynı GCS kimliğini (255/190) kullanabilir; ArduPilot ikisine de yanıt verir.
  MP'nin ARM/DISARM, mod değişikliği, kalkış/iniş/RTL, görev yükleme/temizleme, PARAM_SET komutları dron konsoluna ve genel konsola
  "Mission Planner: …" satırı olarak düşer; HEPGO'nun kalkış/görev akışı sürerken gelirse ÇAKIŞMA uyarısıdır. MP PARAM_SET'leri, yankı
  PARAM_VALUE gelince dronun kalıcı parametre kaydına (drone_params, kaynak 'mp') işlenir (simülatördeki MP yakalamasıyla aynı mantık).
- TCP (kullanıcı isteği: "dronlar için TCP bağlantı export et, her drona ayrı port"): aynı port numarası UDP'nin yanında TCP olarak da
  dinlenir (Mission Planner › bağlantı türü TCP › sunucu adresi + port). Port dron başına KARARLIDIR: tercih edilen port
  UDP_BASE + (dron kimliği % UDP_COUNT); doluysa sıradaki boş port. TCP akışı MAVLink çerçevelerine bölünür (v1 0xFE / v2 0xFD) ve
  her çerçeve UDP datagramıyla aynı denetimlerden (IP kilidi, eşleştirme, hız sınırı) geçer; dron verisi en son veri gönderen
  bağlantıya (TCP ya da UDP) yazılır. Kilitlenmemiş TCP bağlantısı TCP_AUTH_S içinde GCS kalp atışı göndermezse kapatılır.
- SANAL DRON (kullanıcı isteği: "sanal dronda neden yok"): görevin sanal dronu gerçek bir ArduPilot SITL sürecidir (drone_hub.SitlDrone;
  köprü kimliği -dron_kimliği, cap 'mp_relay'). Aktarım aynıdır; köprü WS'i yerine ham baytlar SITL bağlantısına doğrudan yazılır
  (kopru_core.MavLink.write_raw) ve SITL'den gelen ham baytlar MP'ye gider. MP PARAM_SET'leri sanal dronun kendi parametre izleyicisine
  (kaynak 'mp') işlenir. SITL kapalı kurulumdaki basit SimDrone MAVLink konuşmadığı için desteklenmez.
- EKRANDAN BAĞIMSIZ (kullanıcı kararı: "pencere kapanışına koyma, MP panelinden kapatayım"): Canlı Uçuş ekranı kapansa da aktarım açık
  kalır; MP panelindeki "Kapat" ile, hareketsizlikte ya da görev kapanınca kapanır. MP bağlıyken sanal dron izleyici kalmasa da
  durmaz (sim_keepalive).
- YER KONTROL (kullanıcı isteği: "Telemetri ekranında başlat düğmesi; başlatırsa Mission Planner ya da QGround TCP ile bağlanabilsin"):
  Yer Kontrol dronları (app/gcs.py; gizli köprü, görev / uçuş kaydı yok) için de aynı aktarım açılır — open_gcs / close_gcs. Kayıt anahtarı
  -(Yer Kontrol dron kimliği)'dir (uçuş kimlikleri pozitiftir, çakışmaz); görev durumu denetimi yapılmaz, satırlar genel konsola düşmez
  (gizli köprü Canlı Uçuş'ta görünmez), denetim kaydı 'gcs_drone' üzerine yazılır. Diğer kurallar (IP kilidi, hız sınırı, hareketsizlikte
  ve köprü 120 sn çevrimdışı kalınca kapanma) aynıdır.
  KİLİTSİZ (kullanıcı kararı: "benden izin istemesin, direkt bağlansın"): Yer Kontrol aktarımında IP kilidi YOKTUR (open_mode). GCS kalp atışı
  gönderen her adres doğrudan kabul edilir; aynı anda birden çok yer istasyonu (en çok TCP_MAX_CONNS TCP + UDP_MAX_PEERS UDP) bağlanabilir,
  dron verisi hepsine yazılır, hepsinin gönderdiği drona iletilir. Port yalnız BAŞLAT'tan DURDUR'a (ya da hareketsizlik süresine) kadar açıktır.
"""
import asyncio
import os
import time

from . import auth, db, drone_params

UDP_BASE = int(os.environ.get('LIVE_MP_UDP_BASE', '14700'))
UDP_COUNT = max(1, min(1000, int(os.environ.get('LIVE_MP_UDP_COUNT', '100'))))
PUBLIC_HOST = (os.environ.get('LIVE_MP_PUBLIC_HOST') or os.environ.get('SIM_PUBLIC_HOST') or '').strip()
IDLE_S = max(60, int(float(os.environ.get('LIVE_MP_IDLE_MIN', '30')) * 60))
BRIDGE_GRACE_S = 120          # köprü bu kadar çevrimdışı kalırsa aktarım kapanır (kısa kopmalarda MP bağlantısı korunur)
CONNECTED_S = 10              # son MP paketi bu kadar yeniyse "bağlı"
MAX_DGRAM = 2048
TCP_MAX_CONNS = 4             # aktarım başına eşzamanlı TCP bağlantısı (tarayıcılar portu tüketmesin)
UDP_MAX_PEERS = 4             # kilitsiz kipte eşzamanlı UDP yer istasyonu
UDP_PEER_S = 30               # kilitsiz kipte bu kadar süre paket göndermeyen UDP adresi listeden düşer
TCP_AUTH_S = 20               # kilit kurulmadan (GCS kalp atışı gelmeden) açık kalabilecek süre
TCP_GARBAGE = 16 * 1024       # çerçeve dışı bu kadar bayt gönderen bağlantı kapatılır
TCP_WBUF = 1024 * 1024        # MP yavaşsa yazma tamponu bu boyutu aşınca dron verisi atılır
RATE_PPS, RATE_BPS = 300, 256 * 1024
RAW_UP = 0x01                 # sunucu → köprü ikili çerçeve türü (protokol v1.4)
CAP = 'mp_relay'
MIN_VERSIONS = {'linux': '1.1.6', 'windows': '1.1.0'}
MAV_MAGIC = (0xFE, 0xFD)
MAINT_S = 5
TASK_CHECK_S = 30
OPEN_TASK = ('BASLANGIC', 'GOREVDE')

RELAYS = {}                   # flight_id → Relay
_maint_task = None

# MP'den gelen dikkat çekici komutlar (COMMAND_LONG/INT) → olay satırı metni (None: param1'e bakılır)
_CMD_TEXT = {400: None, 176: None, 22: 'KALKIŞ (TAKEOFF)', 21: 'İNİŞ (LAND)', 20: 'EVE DÖN (RTL)', 300: 'GÖREVİ BAŞLAT', 246: 'YENİDEN BAŞLATMA',
             179: 'HOME AYARLA', 241: 'KALİBRASYON', 209: 'MOTOR TESTİ', 178: 'HIZ DEĞİŞTİRME', 192: 'KONUMA GİT (REPOSITION)', 183: 'SERVO AYARLA',
             84: 'DURAKLAT/DEVAM', 193: 'DURAKLAT/DEVAM'}
_ONEMLI = {400, 176, 22, 21, 20, 300, 246, 209}   # genel konsola da düşer (uyarı)


def _hub():
    from . import drone_hub
    return drone_hub


def can_manage(user):
    """Aktarımı açma/kapama/sıfırlama: Canlı Uçuş komut yetkisi (field.live yazma + Pilot/Yönetici) ya da Dron Yönetimi yazma izni olan
    Pilot/Sistem Yöneticisi (MP drona tam komut verir — komut yetkisiyle eşdeğer tutulur)."""
    if _hub().can_command(user):
        return True
    roles = set(user.get('roles') or [])
    return 'drone.drones' in (user.get('write_modules') or []) and (bool(user.get('master')) or bool({auth.PILOT, auth.ADMIN} & roles))


def bridge_supported(bridge):
    return bridge is not None and CAP in (bridge.caps or [])


def update_hint():
    return f"Köprüyü güncelleyin (Linux ≥{MIN_VERSIONS['linux']} / Windows ≥{MIN_VERSIONS['windows']})"


class _Proto(asyncio.DatagramProtocol):
    def __init__(self, relay):
        self.relay = relay

    def datagram_received(self, data, addr):
        try:
            self.relay.from_mp(data, addr)
        except Exception:   # noqa: BLE001 — tek bozuk paket aktarımı düşürmesin
            pass

    def error_received(self, exc):
        pass


def preferred_port(flight):
    """Dron (yoksa uçuş) başına kararlı tercih portu: aynı dron her açılışta aynı portu alır (port doluysa sıradaki boş)."""
    key = flight.get('drone_id') or flight.get('id') or 0
    return UDP_BASE + int(key) % UDP_COUNT


def split_frames(buf):
    """TCP akışından tam MAVLink çerçevelerini ayırır → (çerçeveler, kalan, atılan bayt). v1: 0xFE, uzunluk+8; v2: 0xFD, uzunluk+12 (+13 imza)."""
    frames, skipped, i, n = [], 0, 0, len(buf)
    while i < n:
        m = buf[i]
        if m not in MAV_MAGIC:
            i += 1
            skipped += 1
            continue
        if n - i < 3:
            break
        size = buf[i + 1] + (8 if m == 0xFE else 12 + (13 if buf[i + 2] & 1 else 0))
        if n - i < size:
            break
        frames.append(bytes(buf[i:i + size]))
        i += size
    return frames, buf[i:], skipped


class Relay:
    def __init__(self, flight, user, pair_sysid, host):
        self.flight_id = int(flight['id'])
        self.task_id = int(flight['task_id']) if flight.get('task_id') else None   # None: Yer Kontrol dronu (görev yok)
        self.gcs_id = int(flight['gcs_id']) if flight.get('gcs_id') else None
        self.drone_id = flight.get('drone_id')
        self.drone_code = flight.get('drone_code')
        self.bridge_id = int(flight['bridge_id'])   # gerçek köprü (pozitif) ya da sanal dron (negatif, -dron kimliği)
        self.sim = self.bridge_id < 0
        self.sysid = int(flight['sysid']) if flight.get('sysid') else None
        self.opened_by = user['id']
        self.opened_by_name = user.get('full_name') or user.get('username') or ''
        self.opened_at = time.time()
        self.opened_iso = db.now()
        self.pair_sysid = int(pair_sysid) if pair_sysid else None
        self.host = host
        self.port = None
        self.transport = None
        self.tcp_server = None
        self.tcp_conns = set()       # açık TCP bağlantıları (yazıcılar)
        self.tcp_writer = None       # dron verisinin yazıldığı etkin TCP bağlantısı (None: UDP)
        self.prefer = preferred_port(flight)
        self.loop = None
        self.locked_ip = None
        self.open_mode = bool(self.gcs_id)   # Yer Kontrol: IP kilidi yok, birden çok yer istasyonu
        self.clients = {}            # kilitsiz kip: anahtar (TCP yazıcısı | UDP adresi) → {'addr', 'writer', 'last'}
        self.peer = None             # (ip, port) son MP adresi
        self.connected_at = None
        self.last_rx = None          # MP → sunucu
        self.last_tx = None          # sunucu → MP
        self.last_activity = self.opened_at
        self.rx_pk = self.rx_bytes = self.tx_pk = self.tx_bytes = 0
        self.dropped_ip = self.dropped_rate = self.dropped_invalid = self.dropped_offline = 0
        self.rejected_ips = set()
        self.offline_since = None
        self.closed = False
        self.close_reason = None
        self._tokens, self._btokens, self._tb = float(RATE_PPS), float(RATE_BPS), time.time()
        self._parser = None
        self._seen = {}              # olay satırı tekrar bastırma: anahtar → zaman
        self.queue = asyncio.Queue(maxsize=1000)
        self.sender = None
        self.izleyici = None
        if self.drone_id and not self.sim:   # sanal dronun kendi izleyicisi var (SitlDrone.param_izleyici)
            try:
                self.izleyici = drone_params.Izleyici(self.drone_id, self._param_note, gercek=True)
            except Exception:   # noqa: BLE001
                self.izleyici = None

    # ---- durum ----
    def info(self):
        hub = _hub()
        b = hub._bridge_or_sim(self.bridge_id)
        now = time.time()
        return {'active': not self.closed, 'flight_id': self.flight_id, 'task_id': self.task_id, 'drone_id': self.drone_id, 'bridge_id': self.bridge_id,
                'sysid': self.sysid, 'host': self.host, 'port': self.port, 'address': f'{self.host}:{self.port}' if self.host and self.port else None,
                'opened_at': self.opened_iso, 'opened_by': self.opened_by_name, 'pair_sysid': self.pair_sysid,
                'locked_ip': self.locked_ip, 'peer': f'{self.peer[0]}:{self.peer[1]}' if self.peer else None,
                'transport': None if self.peer is None else 'tcp' if self.tcp_writer is not None else 'udp', 'tcp_clients': len(self.tcp_conns),
                'open_mode': self.open_mode, 'clients': [f"{c['addr'][0]}:{c['addr'][1]}" for c in self.clients.values()],
                'connected': bool(self.last_rx and now - self.last_rx < CONNECTED_S),
                'last_rx': self.last_rx, 'last_tx': self.last_tx, 'last_rx_ago': round(now - self.last_rx, 1) if self.last_rx else None,
                'rx_packets': self.rx_pk, 'rx_bytes': self.rx_bytes, 'tx_packets': self.tx_pk, 'tx_bytes': self.tx_bytes,
                'dropped': {'ip': self.dropped_ip, 'rate': self.dropped_rate, 'invalid': self.dropped_invalid, 'offline': self.dropped_offline},
                'idle_timeout_s': IDLE_S, 'closes_in_s': max(0, int(IDLE_S - (now - self.last_activity))),
                'bridge_online': b is not None, 'bridge_supported': bridge_supported(b) if b is not None else None,
                'params_saved': self.izleyici.kayit_sayisi if self.izleyici else 0}

    # ---- açılış / kapanış ----
    async def open(self):
        self.loop = asyncio.get_running_loop()
        used = {r.port for r in RELAYS.values() if r is not self}
        last = None
        start = self.prefer - UDP_BASE
        for k in range(UDP_COUNT):   # tercih edilen porttan başlayıp sarar: aynı dron hep aynı portu alır
            p = UDP_BASE + (start + k) % UDP_COUNT
            if p in used:
                continue
            try:
                tr, _ = await self.loop.create_datagram_endpoint(lambda: _Proto(self), local_addr=('0.0.0.0', p))
            except OSError as e:
                last = e
                continue
            try:
                srv = await asyncio.start_server(self._tcp_client, '0.0.0.0', p)
            except OSError as e:   # UDP boş ama TCP dolu: ikisi aynı numarada olmalı
                tr.close()
                last = e
                continue
            self.transport, self.tcp_server, self.port = tr, srv, p
            break
        else:
            raise RuntimeError(f'Boş port yok ({UDP_BASE}–{UDP_BASE + UDP_COUNT - 1}): {last}')
        self.sender = self.loop.create_task(self._send_loop())

    def close(self, reason):
        if self.closed:
            return
        self.closed, self.close_reason = True, reason
        try:
            if self.transport is not None:
                self.transport.close()
        except Exception:   # noqa: BLE001
            pass
        try:
            if self.tcp_server is not None:
                self.tcp_server.close()
        except Exception:   # noqa: BLE001
            pass
        self._tcp_drop_all()
        if self.sender is not None:
            self.sender.cancel()

    # ---- TCP (Mission Planner › TCP) ----
    def _tcp_drop_all(self):
        for w in list(self.tcp_conns):
            try:
                w.close()
            except Exception:   # noqa: BLE001
                pass
        self.tcp_conns.clear()
        self.clients.clear()
        if self.tcp_writer is not None:
            self.tcp_writer, self.peer = None, None

    async def _tcp_client(self, reader, writer):
        addr = (writer.get_extra_info('peername') or ('', 0))[:2]
        if self.closed or len(self.tcp_conns) >= TCP_MAX_CONNS or (not self.open_mode and self.locked_ip is not None and addr[0] != self.locked_ip):
            if self.locked_ip is not None and addr[0] != self.locked_ip:
                self._reject(addr)
            writer.close()
            return
        self.tcp_conns.add(writer)
        buf, garbage, t0 = b'', 0, time.time()
        try:
            while not self.closed:
                mine = writer is self.tcp_writer or writer in self.clients
                try:
                    data = await asyncio.wait_for(reader.read(4096), None if mine else TCP_AUTH_S)
                except asyncio.TimeoutError:
                    if writer is not self.tcp_writer and writer not in self.clients and time.time() - t0 >= TCP_AUTH_S:
                        break   # kalp atışı göndermeyen bağlantı (tarayıcı / yanlış istemci)
                    continue
                if not data:
                    break
                frames, buf, skipped = split_frames(buf + data)
                garbage += skipped
                if skipped:
                    self.dropped_invalid += 1
                if garbage > TCP_GARBAGE or len(buf) > MAX_DGRAM:
                    break
                for fr in frames:
                    try:
                        self.from_mp(fr, addr, writer)
                    except Exception:   # noqa: BLE001
                        pass
        except Exception:   # noqa: BLE001 — bağlantı koptu
            pass
        finally:
            self.tcp_conns.discard(writer)
            vardi = self.clients.pop(writer, None) is not None
            etkin = writer is self.tcp_writer
            if etkin:
                self.tcp_writer, self.peer = None, None
            if etkin or vardi:
                self._event(f'Mission Planner TCP bağlantısı kapandı: {addr[0]}:{addr[1]}', 'bilgi')
            try:
                writer.close()
            except Exception:   # noqa: BLE001
                pass

    def _reject(self, addr):
        ip = addr[0]
        self.dropped_ip += 1
        if ip not in self.rejected_ips and len(self.rejected_ips) < 50:
            self.rejected_ips.add(ip)
            self._event(f'Mission Planner: kilit dışı adres reddedildi ({ip})', 'uyari')
            self._audit('Mission Planner aktarımı: kilit dışı IP reddedildi', f'{ip}:{addr[1]} · kilit {self.locked_ip}')

    # ---- MP → köprü ----
    def _rate_ok(self, n):
        now = time.time()
        dt, self._tb = now - self._tb, now
        self._tokens = min(RATE_PPS * 2, self._tokens + dt * RATE_PPS)
        self._btokens = min(RATE_BPS * 2, self._btokens + dt * RATE_BPS)
        if self._tokens < 1 or self._btokens < n:
            return False
        self._tokens -= 1
        self._btokens -= n
        return True

    def _parse(self, data):
        if self._parser is None:
            self._parser = _hub()._mav()
        try:
            return [m for m in (self._parser.parse_buffer(data) or []) if m.get_type() != 'BAD_DATA']
        except Exception:   # noqa: BLE001
            return []

    def from_mp(self, data, addr, writer=None):
        """MP'den gelen tek datagram (UDP) ya da tek MAVLink çerçevesi (TCP; writer = o bağlantı)."""
        yol = 'TCP' if writer is not None else 'UDP'
        if self.closed:
            return
        if not data or len(data) > MAX_DGRAM or data[0] not in MAV_MAGIC:
            self.dropped_invalid += 1
            return
        ip = addr[0]
        if self.open_mode:      # Yer Kontrol: kilit yok — GCS kalp atışı gönderen her adres doğrudan yer istasyonu olur
            msgs, now = None, time.time()
            anahtar = writer if writer is not None else addr
            c = self.clients.get(anahtar)
            if c is None:
                msgs = self._parse(data)
                if not any(m.get_type() == 'HEARTBEAT' and getattr(m, 'type', None) == 6 for m in msgs):
                    self.dropped_invalid += 1   # tarayıcı / rastgele paket: yer istasyonu sayılmaz
                    return
                if writer is None:
                    for k in [k for k, v in self.clients.items() if v['writer'] is None and now - v['last'] > UDP_PEER_S]:
                        del self.clients[k]
                    if sum(1 for v in self.clients.values() if v['writer'] is None) >= UDP_MAX_PEERS:
                        self.dropped_ip += 1
                        return
                c = self.clients[anahtar] = {'addr': addr, 'writer': writer, 'last': now}
                self.connected_at = self.connected_at or now
                self._event(f'Mission Planner bağlandı ({yol}): {ip}:{addr[1]}', 'basari')
                self._audit('Mission Planner aktarımı: MP bağlandı', f'{yol} {ip}:{addr[1]} · kilitsiz · {len(self.clients)} bağlantı')
            c['last'] = now
            self.peer, self.tcp_writer = addr, writer
        elif self.locked_ip is None:
            msgs = self._parse(data)
            hb = [m for m in msgs if m.get_type() == 'HEARTBEAT' and getattr(m, 'type', None) == 6]
            if not hb or (self.pair_sysid and not any(m.get_srcSystem() == self.pair_sysid for m in hb)):
                self.dropped_invalid += 1   # kilit yalnız (eşleşen) GCS kalp atışıyla kurulur
                return
            self.locked_ip, self.peer, self.connected_at = ip, addr, time.time()
            self.tcp_writer = writer
            self._event(f'Mission Planner bağlandı ({yol}): {ip}:{addr[1]}', 'basari', genel=True)
            self._audit('Mission Planner aktarımı: MP bağlandı', f'{yol} {ip}:{addr[1]}' + (f' · eşleştirme sysid {self.pair_sysid}' if self.pair_sysid else ''))
        elif ip != self.locked_ip:
            self._reject(addr)
            return
        else:
            msgs = None
            if addr != self.peer or writer is not self.tcp_writer:   # aynı IP: yeni kaynak portu / TCP↔UDP geçişi (MP yeniden bağlandı)
                if self.peer is None or writer is not self.tcp_writer:
                    self._event(f'Mission Planner bağlandı ({yol}): {ip}:{addr[1]}', 'basari')
                self.peer, self.tcp_writer = addr, writer
        if not self._rate_ok(len(data)):
            self.dropped_rate += 1
            return
        now = time.time()
        self.last_rx = self.last_activity = now
        self.rx_pk += 1
        self.rx_bytes += len(data)
        b = _hub()._bridge_or_sim(self.bridge_id)
        if b is None or not bridge_supported(b):
            self.dropped_offline += 1
        elif self.sim:   # sanal dron: ham bayt SITL bağlantısına (iş parçacığı kilitli yazma)
            try:
                if b.link is None or not b.link.write_raw(data):
                    self.dropped_offline += 1
                elif getattr(b, 'param_izleyici', None) is not None:
                    b.param_izleyici.gcs_bayt(data)   # MP PARAM_SET → kalıcı kayıt (simülatördeki yakalamayla aynı)
            except Exception:   # noqa: BLE001
                self.dropped_offline += 1
        else:
            try:
                self.queue.put_nowait(bytes([RAW_UP]) + data)
            except asyncio.QueueFull:
                self.dropped_rate += 1
        self._inspect(msgs if msgs is not None else self._parse(data))

    async def _send_loop(self):
        while True:
            frame = await self.queue.get()
            b = _hub()._bridge_or_sim(self.bridge_id)
            if b is None:
                self.dropped_offline += 1
                continue
            try:
                await b.ws.send_bytes(frame)
                from . import data_packages
                data_packages.count(self.bridge_id, 'kopru_sunucu', len(frame))   # Veri Paketleri: MP trafiği de uydu hattından geçer
            except Exception:   # noqa: BLE001
                self.dropped_offline += 1

    # ---- köprü → MP ----
    def to_mp(self, data):
        if self.closed or self.transport is None:
            return
        if self.open_mode:      # kilitsiz: dron verisi bağlı her yer istasyonuna
            now, gitti = time.time(), False
            for k, c in list(self.clients.items()):
                try:
                    w = c['writer']
                    if w is None:
                        if now - c['last'] > UDP_PEER_S:
                            del self.clients[k]
                            continue
                        self.transport.sendto(data, c['addr'])
                    elif w.transport.get_write_buffer_size() > TCP_WBUF:
                        self.dropped_rate += 1
                        continue
                    else:
                        w.write(data)
                    gitti = True
                except Exception:   # noqa: BLE001
                    continue
            if gitti:
                self.tx_pk += 1
                self.tx_bytes += len(data)
                self.last_tx = now
            return
        if self.peer is None:
            return
        try:
            w = self.tcp_writer
            if w is not None:
                if w.transport.get_write_buffer_size() > TCP_WBUF:   # MP okumuyor: biriktirme, at
                    self.dropped_rate += 1
                    return
                w.write(data)
            else:
                self.transport.sendto(data, self.peer)
        except Exception:   # noqa: BLE001
            return
        self.tx_pk += 1
        self.tx_bytes += len(data)
        self.last_tx = time.time()

    # ---- MP komutlarını HEPGO'ya yansıtma ----
    def _target_sysid(self, b=None):
        if self.sysid:
            return self.sysid
        b = b or _hub()._bridge_or_sim(self.bridge_id)
        if b is not None and b.drones:
            return sorted(b.drones)[0]
        return 1

    def _mode_text(self, custom_mode):
        b = _hub()._bridge_or_sim(self.bridge_id)
        st = b.drones.get(self._target_sysid(b)) if b is not None else None
        vtype = (st.d.get('type') if st else None) or 2
        return _hub()._mode_name(vtype, int(custom_mode))

    def _inspect(self, msgs):
        for m in msgs:
            try:
                self._inspect_one(m)
            except Exception:   # noqa: BLE001
                continue

    def _once(self, key, window=3.0):
        now = time.time()
        t = self._seen.get(key)
        self._seen[key] = now
        if len(self._seen) > 200:
            self._seen = {k: v for k, v in self._seen.items() if now - v < 30}
        return t is None or now - t > window

    def _inspect_one(self, m):
        t = m.get_type()
        if t == 'HEARTBEAT':
            return
        if t == 'PARAM_SET':
            name = str(m.param_id).rstrip('\x00')
            if self.izleyici is not None:
                self.izleyici.mp_set(name, m.param_value)
            if self._once(('ps', name, round(float(m.param_value), 6))):
                self._event(f'Mission Planner: PARAM_SET {name} = {float(m.param_value):g}', 'bilgi')
            return
        if t in ('COMMAND_LONG', 'COMMAND_INT'):
            cmd = int(m.command)
            if cmd not in _CMD_TEXT:
                return
            p1, p2 = float(m.param1), float(m.param2)
            if not self._once(('cmd', cmd, round(p1, 3), round(p2, 3))):
                return   # MP komutu ACK gelene dek yineler
            if cmd == 400:
                text = ('ARM' + (' (ZORLA)' if int(p2) == 21196 else '')) if p1 >= 0.5 else ('DISARM' + (' (ZORLA)' if int(p2) == 21196 else ''))
            elif cmd == 176:
                text = f'MOD → {self._mode_text(p2)}'
            else:
                text = _CMD_TEXT[cmd]
            self._command_event(text, cmd in _ONEMLI)
            return
        if t == 'SET_MODE':
            if self._once(('mode', int(m.custom_mode))):
                self._command_event(f'MOD → {self._mode_text(m.custom_mode)}', True)
            return
        if t == 'MISSION_COUNT' and int(getattr(m, 'mission_type', 0) or 0) == 0:
            if self._once(('mc', int(m.count)), 10):
                self._command_event(f'görev yükleniyor ({max(0, int(m.count) - 1)} öğe + ev) — HEPGO rotasından farklı olabilir', True)
            return
        if t == 'MISSION_CLEAR_ALL':
            if self._once(('mclr',), 5):
                self._command_event('görev listesi temizlendi', True)
            return
        if t == 'MISSION_SET_CURRENT':
            if self._once(('msc', int(m.seq))):
                self._command_event(f'görev öğesi {int(m.seq)} etkin yapıldı', False)
            return
        if t in ('SET_POSITION_TARGET_GLOBAL_INT',) or (t in ('MISSION_ITEM', 'MISSION_ITEM_INT') and int(getattr(m, 'current', 0)) == 2):
            if self._once(('goto',), 5):
                self._command_event('GUIDED hedefi (Fly To Here)', False)

    def _command_event(self, text, important):
        hub = _hub()
        sysid = self._target_sysid()
        akis = (self.bridge_id, int(sysid)) in hub._FLOWS
        if akis:
            text += ' — DİKKAT: HEPGO kalkış/görev akışı sürüyor, komutlar çakışabilir'
        self._event(f'Mission Planner: {text}', 'uyari' if (important or akis) else 'bilgi', genel=important or akis)

    def _event(self, text, sev='bilgi', genel=False):
        hub = _hub()
        b = hub._bridge_or_sim(self.bridge_id)
        if b is None:
            return
        sysid = self._target_sysid(b)
        try:
            hub.console_line(b, sysid, 'MP', text, sev)
            if genel and not self.gcs_id:
                hub.global_line(b, sysid, 'MP', f'D{sysid} {text}', sev)
        except Exception:   # noqa: BLE001
            pass

    def _param_note(self, text, severity):
        self._event(text, 'uyari' if severity <= 4 else 'bilgi')

    def _audit(self, action, detail, user_id=None):
        rid, fid = self.gcs_id or self.flight_id, self.drone_code
        tur = 'gcs_drone' if self.gcs_id else 'field_flight'

        def work():
            try:
                with db.connect() as conn:
                    kim = 'sanal dron' if self.sim else f'köprü {self.bridge_id}'
                    db.audit(conn, user_id, action, tur, rid, f"{fid or ''} · {kim} · {detail}"[:500])
                    conn.commit()
            except Exception:   # noqa: BLE001
                pass
        try:
            asyncio.get_running_loop().run_in_executor(None, work)
        except RuntimeError:
            work()


# ---------------- dış yüz ----------------
def get(flight_id):
    r = RELAYS.get(int(flight_id))
    return r if r is not None and not r.closed else None


def for_bridge(bridge_id):
    return [r for r in RELAYS.values() if r.bridge_id == bridge_id and not r.closed]


async def open_relay(flight, user, pair_sysid=None, host=None):
    """flight: field_flights satırı (+ drone_code). Var olan açık aktarım aynen döner (idempotent)."""
    cur = get(flight['id'])
    if cur is not None:
        return cur, False
    hub = _hub()
    b = hub._bridge_or_sim(int(flight['bridge_id']))
    sim = int(flight['bridge_id']) < 0
    if b is None:
        raise RuntimeError('Sanal dron çalışmıyor: Canlı Uçuş ekranı açıkken yeniden deneyin' if sim
                           else 'Köprü bağlı değil: Mission Planner aktarımı köprü çevrimiçiyken açılır')
    if sim and not bridge_supported(b):
        raise RuntimeError('Bu kurulumda sanal dron SITL ile çalışmıyor; Mission Planner bağlanamaz')
    if not bridge_supported(b):
        raise RuntimeError(f"{update_hint()} — bu köprü {b.ver or 'eski sürüm'}, Mission Planner aktarımını desteklemiyor")
    if pair_sysid is not None and not (1 <= int(pair_sysid) <= 255):
        raise ValueError('Eşleştirme sysid 1–255 olmalı')
    r = Relay(flight, user, pair_sysid, host or PUBLIC_HOST or None)
    await r.open()
    RELAYS[r.flight_id] = r
    _ensure_maintenance()
    r._event(f"Mission Planner aktarımı açıldı: TCP / UDPCl {r.host or '<sunucu>'}:{r.port} ({r.opened_by_name})", 'bilgi', genel=True)
    r._audit('Mission Planner aktarımı açıldı', f"TCP+UDP {r.port}" + (f' · eşleştirme sysid {r.pair_sysid}' if r.pair_sysid else ''), user['id'])
    return r, True


def close_relay(flight_id, reason, user=None):
    r = RELAYS.pop(int(flight_id), None)
    if r is None:
        return False
    r.close(reason)
    r._event(f'Mission Planner aktarımı kapandı ({reason})', 'bilgi', genel=True)
    r._audit('Mission Planner aktarımı kapandı', f'{reason} · MP→ {r.rx_pk} paket · →MP {r.tx_pk} paket · kilit {r.locked_ip or "—"}'
             f' · reddedilen IP {r.dropped_ip}', user['id'] if user else None)
    return True


# ---- Yer Kontrol dronları (app/gcs.py) ----
def get_gcs(gid):
    return get(-int(gid))


async def open_gcs(gid, name, bridge_id, user, host=None):
    """Yer Kontrol dronu için aktarımı açar (idempotent) → (Relay, yeni mi)."""
    return await open_relay({'id': -int(gid), 'task_id': None, 'drone_id': None, 'drone_code': name, 'bridge_id': int(bridge_id), 'sysid': None,
                             'gcs_id': int(gid)}, user, None, host)


def close_gcs(gid, reason, user=None):
    return close_relay(-int(gid), reason, user)


def reset_ip(flight_id, user):
    r = get(flight_id)
    if r is None:
        return None
    old = r.locked_ip
    r.locked_ip, r.peer, r.connected_at = None, None, None
    r._tcp_drop_all()
    r.rejected_ips = set()
    r._event(f"Mission Planner IP kilidi sıfırlandı ({old or '—'}); sonraki GCS kalp atışı yeni adresi kilitler", 'uyari', genel=True)
    r._audit('Mission Planner aktarımı: IP kilidi sıfırlandı', f"eski {old or '—'}", user['id'])
    return r


def switch_ip(flight_id, ip, user):
    """Kilidi, reddedilmiş bir adrese devreder (kullanıcı "bu adrese izin ver" dedi): eski adresin bağlantıları kapanır, yeni adres
    yeniden bağlanınca kabul edilir. Yalnız bu aktarımda reddedilmiş (yani gerçekten bağlanmayı denemiş) adres seçilebilir."""
    r = get(flight_id)
    if r is None:
        return None
    if ip not in r.rejected_ips:
        raise ValueError('Bu adres reddedilenler arasında değil')
    old = r.locked_ip
    r.locked_ip, r.peer, r.connected_at = ip, None, None
    r._tcp_drop_all()
    r.rejected_ips = set()
    r._event(f"Mission Planner IP kilidi {old or '—'} adresinden {ip} adresine devredildi", 'uyari', genel=True)
    r._audit('Mission Planner aktarımı: IP kilidi devredildi', f"eski {old or '—'} · yeni {ip}", user['id'])
    return r


def from_drone(bridge, data, msgs):
    """drone_hub.ws_bridge: köprüden gelen ham çerçeve(ler). Uçuşun sysid'i belirliyse ve köprüde başka dron da varsa yalnız o dronun
    (ve bileşenlerinin) çerçeveleri gider; tek dronlu köprüde ham bayt olduğu gibi (ayrıştırıcının tanımadığı mesajlar da) iletilir."""
    for r in for_bridge(bridge.id):
        if r.peer is None:
            continue
        others = r.sysid is not None and any(s != r.sysid and st.d.get('msgs') for s, st in bridge.drones.items())
        if not others:
            r.to_mp(data)
            continue
        buf = b''.join(bytes(m.get_msgbuf()) for m in (msgs or []) if m.get_type() != 'BAD_DATA' and m.get_srcSystem() == r.sysid)
        if buf:
            r.to_mp(buf)


def sim_keepalive(bridge_id):
    """Sanal dron (drone_hub.SitlDrone.run): Mission Planner bağlıyken izleyici kalmasa da SITL durdurulmaz."""
    now = time.time()
    return any(r.last_rx and now - r.last_rx < CONNECTED_S for r in for_bridge(bridge_id))


def izleyici(bridge_id, sysid):
    """PARAM_VALUE yankısı (drone_hub._feed_msgs) için: bu köprü + sysid'e ait açık aktarımın parametre izleyicisi."""
    for r in for_bridge(bridge_id):
        if r.izleyici is not None and (r.sysid is None or r.sysid == sysid):
            return r.izleyici
    return None


def bridge_info_extra(bridge):
    """Köprü info'suna eklenen alan: açık aktarımların uçuş kimlikleri."""
    return [r.flight_id for r in for_bridge(bridge.id) if not r.gcs_id]


def _ensure_maintenance():
    global _maint_task
    if _maint_task is not None and not _maint_task.done():
        return
    try:
        _maint_task = asyncio.get_running_loop().create_task(_maintenance())
    except RuntimeError:
        _maint_task = None


def _task_statuses(ids):
    with db.connect() as conn:
        q = ','.join('?' * len(ids))
        return {r[0]: r[1] for r in conn.execute(f'SELECT id, status FROM field_tasks WHERE id IN ({q})', list(ids))}


async def _maintenance():
    last_task_check = 0.0
    while RELAYS:
        await asyncio.sleep(MAINT_S)
        now = time.time()
        hub = _hub()
        for fid, r in list(RELAYS.items()):
            if now - r.last_activity > IDLE_S:
                close_relay(fid, f'{IDLE_S // 60} dk hareketsizlik')
                continue
            if hub._bridge_or_sim(r.bridge_id) is not None:
                r.offline_since = None
            elif r.offline_since is None:
                r.offline_since = now
            elif now - r.offline_since > BRIDGE_GRACE_S:
                close_relay(fid, 'sanal dron durdu' if r.sim else 'köprü çevrimdışı')
        if RELAYS and now - last_task_check >= TASK_CHECK_S:
            last_task_check = now
            try:
                st = await asyncio.to_thread(_task_statuses, {r.task_id for r in RELAYS.values() if r.task_id is not None} or {0})
            except Exception:   # noqa: BLE001
                st = None
            if st is not None:
                for fid, r in list(RELAYS.items()):
                    if r.task_id is not None and st.get(r.task_id) not in OPEN_TASK:
                        close_relay(fid, 'görev kapandı')


def close_threadsafe(flight_id, reason, user=None):
    """İstek iş parçacığından (routers/field.py: uçuş bağlantısı değişti / uçuş silindi) aktarımı olay döngüsünde kapatır."""
    r = RELAYS.get(int(flight_id))
    if r is None or r.loop is None or r.loop.is_closed():
        return False
    try:
        r.loop.call_soon_threadsafe(close_relay, int(flight_id), reason, user)
    except RuntimeError:
        return False
    return True
