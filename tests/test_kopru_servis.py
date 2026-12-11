"""Hepgo Köprü Servisi (bridge/dron_koprusu_servis): ayar dosyası, bağlantı doğrulama, yerel web arayüzünün korumaları.
Sunucuya bağlanmaz (köprü kodu girilmez); uçtan uca deneme gerçek sunucu + SITL ile elle yapılır.
  - ayar: varsayılanlar, kaydet / yeniden oku, hat ekle-sil, çakışan bağlantı, dosya izni
  - web: sahte Host başlığı / özel başlıksız POST → 403; parola → oturum çerezi; ağ erişimi parolasız açılmaz; kod yanıtlarda dönmez
Çalıştırma: .venv/bin/python -m tests.test_kopru_servis
"""
import http.client
import json
import os
import stat
import sys
import tempfile
import threading
import time
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent / 'bridge'
sys.path[:0] = [str(KOK / 'dron_koprusu_servis'), str(KOK / 'dron_koprusu')]

import kopru_servis as ks  # noqa: E402

PORT = 18765
SIR = 'ornek.test/' + 'A' * 43


def ist(yol, govde=None, basliklar=None, yontem=None):
    c = http.client.HTTPConnection('127.0.0.1', PORT, timeout=20)
    h = {'Host': 'localhost:%d' % PORT}
    if govde is not None:
        h.update({'Content-Type': 'application/json', 'X-Hepgo-Kopru': '1'})
    h.update(basliklar or {})
    c.request(yontem or ('POST' if govde is not None else 'GET'), yol, json.dumps(govde) if govde is not None else None, {k: v for k, v in h.items() if v is not None})
    r = c.getresponse()
    veri = r.read()
    try:
        j = json.loads(veri)
    except ValueError:
        j = veri.decode('utf-8', 'replace')
    return r.status, j, r.getheader('Set-Cookie')


def main():
    # --- bağlantı doğrulama ---
    assert ks.baglanti_dogrula(None) is None and ks.baglanti_dogrula({}) is None
    assert ks.baglanti_dogrula({'type': 'serial', 'serial': 'COM7', 'baud': '115200'}) == {'type': 'serial', 'serial': 'COM7', 'baud': 115200}
    assert ks.baglanti_dogrula({'type': 'udp'}) == {'type': 'udp', 'host': '0.0.0.0', 'port': 14550}
    assert ks.baglanti_dogrula({'type': 'TCP', 'host': '10.0.0.5', 'port': 5762, 'sysid': 3}) == {'type': 'tcp', 'host': '10.0.0.5', 'port': 5762, 'sysid': 3}
    for kotu in ({'type': 'serial'}, {'type': 'serial', 'serial': 'COM1; rm', 'baud': 57600}, {'type': 'serial', 'serial': 'COM1', 'baud': 5},
                 {'type': 'tcp'}, {'type': 'udp', 'port': 70000}, {'type': 'bluetooth'}, {'type': 'udp', 'sysid': 999}, 'udp:1'):
        try:
            ks.baglanti_dogrula(kotu)
            raise AssertionError('kabul edildi: %r' % (kotu,))
        except ValueError:
            pass

    # --- parola özeti ---
    p = ks.parola_ozeti('gizli-parola-1')
    assert ks.parola_dogru(p, 'gizli-parola-1') and not ks.parola_dogru(p, 'gizli-parola-2') and 'gizli' not in json.dumps(p)

    # --- servis (kod yok: sunucuya bağlanmaz) ---
    dizin = tempfile.mkdtemp()
    s = ks.Servis(dizin, PORT)
    threading.Thread(target=s.calis, daemon=True).start()
    for _ in range(100):
        if s.http is not None:
            break
        time.sleep(0.05)
    assert s.http is not None

    kod, d, _ = ist('/api/durum')
    assert kod == 200 and d['kod'] == {'tanimli': False, 'alan': ''} and [h['no'] for h in d['hatlar']] == [1] and d['max_hat'] == 8, d
    assert d['hatlar'][0]['sunucu']['durum'] == 'kod_yok'
    kod, sayfa, _ = ist('/')
    assert kod == 200 and 'HEPGO Dron Köprüsü' in sayfa

    # korumalar: sahte Host (DNS yeniden bağlama), özel başlıksız / form POST (siteler arası istek)
    assert ist('/api/durum', basliklar={'Host': 'saldirgan.example'})[0] == 403
    assert ist('/', basliklar={'Host': '192.168.1.5:%d' % PORT})[0] == 403
    assert ist('/api/kod-sil', {}, basliklar={'X-Hepgo-Kopru': None})[0] == 403
    assert ist('/api/kod-sil', {}, basliklar={'Content-Type': 'text/plain'})[0] == 403
    assert ist('/api/yok', {})[0] == 404

    # hatlar
    assert ist('/api/hat', {'no': 1, 'ad': 'RFD900', 'baglanti': {'type': 'serial', 'serial': 'COM3', 'baud': 57600}})[0] == 200
    kod, r, _ = ist('/api/hat', {})
    assert kod == 200 and r['no'] == 2, r
    kod, r, _ = ist('/api/hat', {'no': 2, 'baglanti': {'type': 'serial', 'serial': 'com3', 'baud': 115200}})
    assert kod == 400 and '1 numaralı' in r['hata'], r          # aynı seri port iki hatta olmaz
    assert ist('/api/hat', {'no': 2, 'ad': 'GSM', 'baglanti': {'type': 'udp', 'port': 14551}, 'oto': False, 'mp_udp': '0.0.0.0:14560'})[0] == 200
    assert ist('/api/hat', {'no': 2, 'mp_udp': 'bozuk'})[0] == 400
    assert ist('/api/hat', {'no': 2, 'ad': 'x' * 60})[0] == 400
    assert ist('/api/hat', {'no': 7})[0] == 400
    for _ in range(6):
        assert ist('/api/hat', {})[0] == 200
    assert ist('/api/hat', {})[0] == 400                          # en çok 8
    assert ist('/api/hat-sil', {'no': 1})[0] == 400               # ana hat silinmez
    for no in range(3, 9):
        assert ist('/api/hat-sil', {'no': no})[0] == 200
    assert ist('/api/hat-baglan', {'no': 2})[0] in (400, 500)     # kod yok: hat çalışmıyor

    # köprü kodu: biçim denetimi; kaydedilen kod hiçbir yanıtta dönmez
    assert ist('/api/kod', {'kod': 'bicimsiz'})[0] == 400
    s.yeniden_kur_asil, kurulan = s.yeniden_kur, []

    async def sahte_kur():   # sunucuya bağlanma denemesi yapılmasın
        kurulan.append(1)
    s.yeniden_kur = sahte_kur
    assert ist('/api/kod', {'kod': SIR})[0] == 200 and kurulan
    kod, d, _ = ist('/api/durum')
    assert d['kod'] == {'tanimli': True, 'alan': 'ornek.test'} and 'A' * 20 not in json.dumps(d), d['kod']
    s.gunluk_yaz('bağlanılıyor ' + SIR)
    assert 'A' * 20 not in json.dumps(ist('/api/durum')[1]['gunluk'])   # anahtar günlüğe düşmez

    # ayar dosyası: kalıcı, yalnız sahibi okur; yeniden okununca aynı
    yol = Path(dizin) / 'ayarlar.json'
    if os.name == 'posix':
        assert stat.S_IMODE(yol.stat().st_mode) == 0o600
    a2 = ks.Ayar(dizin)
    assert a2.d['kod'] == SIR and [h['no'] for h in a2.d['hatlar']] == [1, 2] and a2.hat(2)['oto'] is False and a2.hat(2)['mp_udp'] == '0.0.0.0:14560'
    assert a2.hat(1)['baglanti'] == {'type': 'serial', 'serial': 'COM3', 'baud': 57600}

    # ağ erişimi parolasız açılmaz; parola → oturum
    assert ist('/api/ayar', {'ag': True})[0] == 400
    assert ist('/api/ayar', {'parola': 'kisa'})[0] == 400
    assert ist('/api/ayar', {'port': 80})[0] == 400
    assert ist('/api/ayar', {'parola': 'uzun-parola-12'})[0] == 200
    assert ist('/api/durum')[0] == 401 and ist('/api/hat', {})[0] == 401
    assert ist('/api/giris', {'parola': 'yanlis'})[0] == 401
    kod, _, cerez = ist('/api/giris', {'parola': 'uzun-parola-12'})
    assert kod == 200 and 'HttpOnly' in cerez and 'SameSite=Strict' in cerez
    c = {'Cookie': cerez.split(';')[0]}
    assert ist('/api/durum', basliklar=c)[0] == 200
    assert ist('/api/durum', basliklar={**c, 'Host': 'baska-ad.example'})[0] == 200   # parolalı kipte Host serbest (ağdan erişim)
    for _ in range(5):
        ist('/api/giris', {'parola': 'yanlis'})
    assert ist('/api/giris', {'parola': 'uzun-parola-12'})[0] == 429                    # kaba kuvvet freni
    assert ist('/api/ayar', {'parola_sil': True}, basliklar=c)[0] == 200
    assert ist('/api/durum')[0] == 200
    s.dur()
    print('test_kopru_servis: TAMAM', flush=True)
    os._exit(0)


if __name__ == '__main__':
    try:
        main()
    except BaseException:
        import traceback
        traceback.print_exc()
        os._exit(1)
