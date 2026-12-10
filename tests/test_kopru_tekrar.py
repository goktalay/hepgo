"""Köprü çekirdeği (bridge/dron_koprusu/kopru_core.py): yinelenen satırların katlanması ve TCP kopmasının algılanması.
  - _tekrar_yaz: aynı satır art arda gelirse ilki hemen, sonrakiler sayılıp en çok 5 sn'de bir toplamla yazılır
  - TCP hattı karşı uçtan kapanınca okuma döngüsü 'lost' bildirir (pymavlink yalnız "EOF on TCP socket" yazıp dönüyordu)
Çalıştırma: .venv/bin/python -m tests.test_kopru_tekrar
"""
import contextlib
import importlib.util
import io
import os
import socket
import threading
import time

KOK = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('kopru_core_t', os.path.join(KOK, 'bridge', 'dron_koprusu', 'kopru_core.py'))
kc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kc)


def main():
    # --- katlama: 10 sn içinde 1000 aynı satır → ilk satır + 5 sn'de bir toplam; başka satır sayacı sıfırlar
    out = []
    kc._TEKRAR.update(metin=None, say=0, an=0.0)
    for i in range(1000):
        kc._tekrar_yaz('EOF on TCP socket', simdi=100 + i * 0.01, yaz=out.append)
    kc._tekrar_yaz('başka', simdi=111, yaz=out.append)
    assert out[0].split() == ['1x', 'EOF', 'on', 'TCP', 'socket'], out
    assert 2 <= len(out) <= 5 and out[-1].split()[:2] == ['1x', 'başka'], out
    assert out[-2].split()[0] == '1000x', out                                     # son toplam kaybolmaz

    # --- TCP kopması: karşı uç kapanınca 'lost'
    srv = socket.socket()
    srv.bind(('127.0.0.1', 0))
    srv.listen(1)
    durum, uc = [], []
    with contextlib.redirect_stdout(io.StringIO()) as cikti:
        m = kc.MavLink({'type': 'tcp', 'host': '127.0.0.1', 'port': srv.getsockname()[1]}, lambda *a, **k: None,
                       lambda s, e=None: durum.append((s, e)))
        th = threading.Thread(target=lambda: uc.append(srv.accept()[0]))
        th.start()
        m.open()
        th.join()
        m.running = True
        threading.Thread(target=m._read, daemon=True).start()
        time.sleep(0.5)
        uc[0].close()
        t0 = time.time()
        while not durum and time.time() - t0 < 10:
            time.sleep(0.05)
    srv.close()
    assert durum and durum[0][0] == 'lost', durum
    assert len(cikti.getvalue().splitlines()) < 10, cikti.getvalue()               # satır seli yok
    print('test_kopru_tekrar: TAMAM')


if __name__ == '__main__':
    main()
