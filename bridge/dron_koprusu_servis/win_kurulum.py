"""Hepgo Köprü Servisi — Windows: servis çatısı (pywin32) + kurulum / kaldırma (sc.exe, kayıt defteri, kısayollar).

Pencere yok: kurulum exe'si çift tıklanınca yalnız Windows'un yönetici onayı görünür; kurulum bitince tarayıcıda web arayüzü açılır.
Kurulum paketi (HepgoKopruServis-<sürüm>-kur.exe) içinde 'yuk' klasörü taşır: servis exe'si + ffmpeg.exe. Kurulan servis exe'si
küçüktür (ffmpeg içinde değildir; yanında durur) — her açılışta yüzlerce MB'lık geçici açılım olmaz.
"""
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from sabit import EXE_ADI, SERVIS_VERSION, SVC_ACIKLAMA, SVC_ADI, SVC_GORUNEN, VARSAYILAN_PORT

KURULUM = Path(os.environ.get('ProgramFiles') or r'C:\Program Files') / 'HepgoKopru'
VERI = Path(os.environ.get('PROGRAMDATA') or r'C:\ProgramData') / 'HepgoKopru'
KALDIR_ANAHTARI = r'Software\Microsoft\Windows\CurrentVersion\Uninstall\HepgoKopru'
_GIZLI = 0x08000000   # CREATE_NO_WINDOW
_PAKET = Path(getattr(sys, '_MEIPASS', '') or '.') / 'yuk'


def _gunluk(metin):
    try:
        KURULUM.mkdir(parents=True, exist_ok=True)
        with open(KURULUM / 'kurulum.log', 'a', encoding='utf-8') as f:
            f.write('{} {}\n'.format(time.strftime('%Y-%m-%d %H:%M:%S'), metin))
    except OSError:
        pass


def _kos(*a, sure=60):
    try:
        r = subprocess.run(list(a), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=sure, creationflags=_GIZLI)
        cikti = r.stdout.decode('mbcs', 'replace').strip()
        _gunluk('{} → {} {}'.format(' '.join(a[:3]), r.returncode, cikti.replace('\r', '').replace('\n', ' | ')[:300]))
        return r.returncode, cikti
    except Exception as e:   # noqa: BLE001
        _gunluk('{} → HATA {}'.format(' '.join(a[:3]), e))
        return -1, str(e)


def _ileti(metin, hata=False):
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, metin, 'HEPGO Dron Köprüsü Servisi', 0x10 if hata else 0x40)


def yonetici_mi():
    import ctypes
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:   # noqa: BLE001
        return False


def _yukselt(komut):
    """Kendini yönetici olarak yeniden başlat (UAC onayı). False: kullanıcı onaylamadı / başlatılamadı."""
    import ctypes
    r = ctypes.windll.shell32.ShellExecuteW(None, 'runas', sys.executable, komut, None, 0)
    return int(r) > 32


def servis_durumu():
    """'RUNNING' | 'STOPPED' | 'START_PENDING' | … | None (servis yok)."""
    rc, out = _kos('sc.exe', 'query', SVC_ADI)
    if rc != 0:
        return None
    for satir in out.splitlines():
        if 'STATE' in satir or 'DURUM' in satir.upper():
            return satir.split()[-1].strip()
    return 'BILINMIYOR'


def _bekle(hedef, sure=30):
    son = time.time() + sure
    while time.time() < son:
        d = servis_durumu()
        if d == hedef or (hedef == 'STOPPED' and d is None):
            return True
        time.sleep(0.5)
    return False


def port_oku():
    try:
        return int((KURULUM / 'port.txt').read_text(encoding='ascii').strip())
    except (OSError, ValueError):
        return VARSAYILAN_PORT


def _arayuz_hazir(port, sure=60):
    import urllib.request
    son = time.time() + sure
    while time.time() < son:
        try:
            with urllib.request.urlopen('http://127.0.0.1:{}/'.format(port), timeout=2) as r:
                if r.status == 200:
                    return True
        except Exception:   # noqa: BLE001
            time.sleep(1)
    return False


def _kisayollar(port, sil=False):
    icerik = '[InternetShortcut]\r\nURL=http://localhost:{}/\r\n'.format(port)
    genel = Path(os.environ.get('PROGRAMDATA') or r'C:\ProgramData') / 'Microsoft' / 'Windows' / 'Start Menu' / 'Programs'
    masa = Path(os.environ.get('PUBLIC') or r'C:\Users\Public') / 'Desktop'
    for d in (genel, masa):
        f = d / 'HEPGO Dron Köprüsü.url'
        try:
            if sil:
                f.unlink()
            elif d.is_dir():
                f.write_text(icerik, encoding='ascii')
        except OSError:
            pass


def _kayit(sil=False):
    import winreg
    try:
        if sil:
            winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, KALDIR_ANAHTARI)
            return
        with winreg.CreateKeyEx(winreg.HKEY_LOCAL_MACHINE, KALDIR_ANAHTARI, 0, winreg.KEY_WRITE | winreg.KEY_WOW64_64KEY) as k:
            for ad, deger in (('DisplayName', 'HEPGO Dron Köprüsü Servisi'), ('DisplayVersion', SERVIS_VERSION), ('Publisher', 'Veilox'),
                              ('InstallLocation', str(KURULUM)), ('UninstallString', '"{}" kaldir'.format(KURULUM / EXE_ADI)),
                              ('DisplayIcon', str(KURULUM / EXE_ADI))):
                winreg.SetValueEx(k, ad, 0, winreg.REG_SZ, deger)
            winreg.SetValueEx(k, 'NoModify', 0, winreg.REG_DWORD, 1)
            winreg.SetValueEx(k, 'NoRepair', 0, winreg.REG_DWORD, 1)
    except OSError as e:
        _gunluk('kayıt defteri: {}'.format(e))


def _kur_yonetici():
    """Yönetici haklarıyla: durdur → dosyaları yerleştir → servisi oluştur / güncelle → başlat. Hata iletisi (metin) ya da None döner."""
    _gunluk('--- kurulum {} (kaynak: {})'.format(SERVIS_VERSION, sys.executable))
    hedef = KURULUM / EXE_ADI
    kendisi = Path(sys.executable).resolve()
    vardi = servis_durumu() is not None
    if vardi:
        _kos('sc.exe', 'stop', SVC_ADI)
        if not _bekle('STOPPED', 40):
            return 'Çalışan servis durdurulamadı; bilgisayarı yeniden başlatıp kurulumu yineleyin.'
        time.sleep(1)
    try:
        KURULUM.mkdir(parents=True, exist_ok=True)
        if _PAKET.is_dir():
            for f in _PAKET.iterdir():
                if f.is_file():
                    shutil.copy2(str(f), str(KURULUM / f.name))
        elif kendisi != hedef.resolve() if hedef.exists() else True:
            shutil.copy2(str(kendisi), str(hedef))
        VERI.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        return 'Dosyalar kopyalanamadı: {}'.format(e)
    if not hedef.is_file():
        return 'Kurulum paketi eksik (servis dosyası yok).'
    # ayar dizini: yalnız SYSTEM ve Yöneticiler (köprü kodu burada durur)
    _kos('icacls.exe', str(VERI), '/inheritance:r', '/grant:r', '*S-1-5-18:(OI)(CI)F', '*S-1-5-32-544:(OI)(CI)F')
    yol = '"{}"'.format(hedef)
    if vardi:
        rc, out = _kos('sc.exe', 'config', SVC_ADI, 'binPath=', yol, 'start=', 'auto', 'DisplayName=', SVC_GORUNEN)
    else:
        rc, out = _kos('sc.exe', 'create', SVC_ADI, 'binPath=', yol, 'start=', 'auto', 'DisplayName=', SVC_GORUNEN)
    if rc != 0:
        return 'Servis oluşturulamadı: {}'.format(out[:200])
    _kos('sc.exe', 'description', SVC_ADI, SVC_ACIKLAMA)
    _kos('sc.exe', 'failure', SVC_ADI, 'reset=', '86400', 'actions=', 'restart/5000/restart/5000/restart/60000')
    _kayit()
    rc, out = _kos('sc.exe', 'start', SVC_ADI)
    if rc != 0 or not _bekle('RUNNING', 40):
        return 'Servis başlatılamadı: {} (ayrıntı: {})'.format(out[:200], KURULUM / 'kurulum.log')
    _arayuz_hazir(port_oku(), 30)
    _kisayollar(port_oku())
    _gunluk('kurulum tamam')
    return None


def kur(sessiz=False):
    if yonetici_mi():
        hata = _kur_yonetici()
        if hata:
            _gunluk('HATA: ' + hata)
            if not sessiz:
                _ileti(hata, hata=True)
            return 1
        return 0
    # yönetici değil: yükselt, servis ayağa kalkınca arayüzü (yükseltilmemiş) tarayıcıda aç
    if not _yukselt('kur --sessiz'):
        if not sessiz:
            _ileti('Kurulum için yönetici onayı gerekir.', hata=True)
        return 1
    time.sleep(3)
    son = time.time() + 150
    while time.time() < son:
        if servis_durumu() == 'RUNNING' and _arayuz_hazir(port_oku(), 3):
            if not sessiz:
                os.startfile('http://localhost:{}/'.format(port_oku()))   # noqa: S606
            return 0
        time.sleep(1)
    if not sessiz:
        _ileti('Kurulum tamamlanamadı. Ayrıntı: {}'.format(KURULUM / 'kurulum.log'), hata=True)
    return 1


def kaldir(sessiz=False):
    if not yonetici_mi():
        if not _yukselt('kaldir' + (' --sessiz' if sessiz else '')):
            if not sessiz:
                _ileti('Kaldırmak için yönetici onayı gerekir.', hata=True)
            return 1
        return 0
    _gunluk('--- kaldırma')
    if servis_durumu() is not None:
        _kos('sc.exe', 'stop', SVC_ADI)
        _bekle('STOPPED', 40)
        _kos('sc.exe', 'delete', SVC_ADI)
    _kisayollar(0, sil=True)
    _kayit(sil=True)
    shutil.rmtree(str(VERI), ignore_errors=True)   # köprü kodu dahil ayarlar silinir
    # çalışan exe kendini silemez: kısa gecikmeyle klasörü sil
    subprocess.Popen('cmd.exe /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{}"'.format(KURULUM), creationflags=_GIZLI | 0x00000008, close_fds=True)
    if not sessiz:
        _ileti('HEPGO Dron Köprüsü Servisi kaldırıldı.')
    return 0


def servis_olarak_calis(servis_sinifi):
    """Windows servis yöneticisi başlattıysa servisi çalıştırır ve True döner; elle (çift tık) başlatıldıysa False."""
    import pywintypes
    import servicemanager
    import win32service
    import win32serviceutil

    class HepgoSvc(win32serviceutil.ServiceFramework):
        _svc_name_ = SVC_ADI
        _svc_display_name_ = SVC_GORUNEN
        _svc_description_ = SVC_ACIKLAMA

        def __init__(self, args):
            win32serviceutil.ServiceFramework.__init__(self, args)
            self.s = None

        def SvcStop(self):   # noqa: N802
            self.ReportServiceStatus(win32service.SERVICE_STOP_PENDING)
            if self.s is not None:
                self.s.dur()

        def SvcDoRun(self):   # noqa: N802
            try:
                self.s = servis_sinifi()
                self.s.calis()
            except Exception as e:   # noqa: BLE001
                _gunluk('servis hatası: {}: {}'.format(type(e).__name__, e))
                servicemanager.LogErrorMsg('HepgoKopru: {}: {}'.format(type(e).__name__, e))
                raise

    try:
        servicemanager.Initialize()
        servicemanager.PrepareToHostSingle(HepgoSvc)
        servicemanager.StartServiceCtrlDispatcher()
        return True
    except pywintypes.error as e:
        if e.winerror == 1063:   # ERROR_FAILED_SERVICE_CONTROLLER_CONNECT: servis yöneticisi başlatmadı
            return False
        raise


def arguman_yok(servis_sinifi):
    if _PAKET.is_dir():          # kurulum paketi çift tıklandı
        return kur()
    if servis_olarak_calis(servis_sinifi):
        return 0
    # kurulu servis exe'si elle çalıştırıldı: kurulu değilse kur, kuruluysa arayüzü aç
    if servis_durumu() == 'RUNNING':
        os.startfile('http://localhost:{}/'.format(port_oku()))   # noqa: S606
        return 0
    return kur()
