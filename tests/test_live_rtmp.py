"""Canlı Yayın (RTMP alımı → HLS → herkese açık izleme linki; app/live_rtmp.py + /api/drone/streams).
  - AMF0 kodlama / çözme, yayın adından anahtar ayıklama
  - kayıt: ekle / güncelle / anahtar yenile / link yenile / sil; RTMP adresi yalnız yazma yetkisine döner
  - herkese açık uçlar: geçersiz link ile yayında olmayan kayıt ayırt edilemez; HLS yalnız index.m3u8 / seg_<n>.ts verir
  - uçtan uca (ffmpeg varsa): gerçek RTMP yayıncısı (ffmpeg -f flv rtmp://…) → HLS listesi + parçalar → izleyici sayımı;
    geçersiz anahtarla yayın reddedilir; anahtar yenilenince / kayıt pasifleşince süren yayın düşer
Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_live_rtmp   (ffmpeg: PATH ya da LIVE_RTMP_FFMPEG)
"""
import faulthandler
import os
import shutil
import socket
import subprocess
import tempfile
import time

faulthandler.dump_traceback_later(180, exit=True)


def _bos_port():
    s = socket.socket()
    s.bind(('127.0.0.1', 0))
    p = s.getsockname()[1]
    s.close()
    return p


PORT = _bos_port()
os.environ.setdefault('HEPGO_SITL', '0')
os.environ.update(CAYMAZ_DRONE_PKG='1', CAYMAZ_DATA_DIR=tempfile.mkdtemp(), CAYMAZ_PRINTER_POLL='0', CAYMAZ_ADMIN_USERNAME='admin@test',
                  CAYMAZ_ADMIN_PASSWORD='admin-sifre-1', CAYMAZ_FORCE_PASSWORD_CHANGE='0',
                  LIVE_RTMP_PORT=str(PORT), LIVE_RTMP_BIND='127.0.0.1', LIVE_RTMP_HOST='yayin.ornek.test')

from fastapi.testclient import TestClient  # noqa: E402

from app import live_rtmp  # noqa: E402
from app.main import app  # noqa: E402

FF = os.environ.get('LIVE_RTMP_FFMPEG') or shutil.which('ffmpeg')


def ok(r, code=200):
    assert r.status_code == code, (r.request.url, r.status_code, r.text)
    return r.json() if r.text else None


def bekle(kosul, sure=25, ne=''):
    son = time.time() + sure
    while time.time() < son:
        v = kosul()
        if v:
            return v
        time.sleep(0.25)
    raise AssertionError('zaman aşımı: ' + ne)


def yayinla(adres, sure=60):
    """Gerçek RTMP yayıncısı: 640×360 deneme deseni + ses, H.264/AAC, 1 sn'de bir anahtar kare."""
    return subprocess.Popen([FF, '-hide_banner', '-loglevel', 'error', '-re', '-f', 'lavfi', '-i', 'testsrc2=size=640x360:rate=25',
                             '-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=44100', '-t', str(sure),
                             '-c:v', 'libx264', '-preset', 'ultrafast', '-tune', 'zerolatency', '-pix_fmt', 'yuv420p', '-g', '25', '-b:v', '800k',
                             '-c:a', 'aac', '-b:a', '64k', '-f', 'flv', adres], stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)


def main():
    # --- AMF0 ---
    veri = live_rtmp.amf_yaz('connect', 1.0, {'app': 'canli', 'tcUrl': 'rtmp://h/canli', 'fpad': False}, None)
    assert live_rtmp.amf_coz(veri) == ['connect', 1.0, {'app': 'canli', 'tcUrl': 'rtmp://h/canli', 'fpad': False}, None]
    live_rtmp.amf_coz(b'\x02\x00\x05abc')   # kısa / bozuk veri hata fırlatmaz
    K = 'Abcdefgh-ijklmnop_0123456789'
    assert live_rtmp.yayin_adini_ayikla('canli', K + '?x=1') == K
    assert live_rtmp.yayin_adini_ayikla('canli/' + K, '') == K
    assert live_rtmp.yayin_adini_ayikla('canli', 'kisa') is None and live_rtmp.yayin_adini_ayikla('canli', '') is None

    with TestClient(app) as a:
        assert live_rtmp.dinliyor()
        ok(a.get('/api/drone/streams'), 401)
        ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
        d = ok(a.get('/api/drone/streams'))
        assert d['streams'] == [] and d['ingest']['enabled'] and d['ingest']['listening'], d

        ok(a.post('/api/drone/streams', json={'name': '  '}), 400)
        s = ok(a.post('/api/drone/streams', json={'name': 'Mavic 4 Pro · saha'}))
        on = 'rtmp://yayin.ornek.test:{}/canli/'.format(PORT)
        assert s['rtmp_url'].startswith(on) and len(s['rtmp_url']) == len(on) + 8, 'rtmp adresi kısa olmalı'
        anahtar = s['rtmp_url'][len(on):]
        token = s['watch_url'].rsplit('/', 1)[1]
        assert '/yayin/' in s['watch_url'] and token not in s['rtmp_url'] and anahtar not in s['watch_url']
        assert s['status'] == {'live': False, 'publishing': False, 'viewers': 0}, s['status']

        # izleme sayfası + herkese açık durum (oturumsuz istemci)
        b = TestClient(app)
        r = b.get('/yayin/' + token)
        assert r.status_code == 200 and 'yayin.js' in r.text and "script-src 'self'" in r.headers['content-security-policy'] and r.headers['cache-control'] == 'no-store'
        assert ok(b.get('/api/pub/yayin/' + token)) == {'ok': True, 'name': 'Mavic 4 Pro · saha', 'live': False, 'viewers': 0, 'since': None, 'width': None, 'height': None}
        assert ok(b.get('/api/pub/yayin/olmayan-link-1')) == {'ok': False, 'live': False}
        assert ok(b.get('/api/pub/yayin/' + anahtar)) == {'ok': False, 'live': False}      # yayın anahtarı izleme linki değildir
        for ad in ('index.m3u8', 'seg_00001.ts', '..%2Findex.m3u8', 'x.ts', 'index.m3u8.bak'):
            assert b.get('/yayin/{}/hls/{}'.format(token, ad)).status_code == 404, ad

        if FF:
            ucdan_uca(a, b, s, anahtar, token)
        else:
            print('ATLANDI: ffmpeg yok — uçtan uca yayın denemesi yapılmadı', flush=True)

        # link yenile: eski link ölür, RTMP adresi aynı kalır
        s2 = ok(a.post('/api/drone/streams/{}/rekey?what=link'.format(s['id'])))
        assert s2['watch_url'] != s['watch_url']
        assert ok(b.get('/api/pub/yayin/' + token)) == {'ok': False, 'live': False}
        token = s2['watch_url'].rsplit('/', 1)[1]
        assert ok(b.get('/api/pub/yayin/' + token))['ok']
        # pasif kayıt: link "bulunamadı" görünür
        ok(a.put('/api/drone/streams/{}'.format(s['id']), json={'name': 'Mavic 4 Pro · saha', 'active': False}))
        assert ok(b.get('/api/pub/yayin/' + token)) == {'ok': False, 'live': False}
        ok(a.delete('/api/drone/streams/{}'.format(s['id'])))
        ok(a.delete('/api/drone/streams/{}'.format(s['id'])), 404)
        assert ok(a.get('/api/drone/streams'))['streams'] == []
    assert not live_rtmp.dinliyor()
    print('test_live_rtmp: TAMAM' + ('' if FF else ' (uçtan uca bölüm atlandı)'), flush=True)


def ucdan_uca(a, b, s, anahtar, token):
    sid = s['id']
    yerel = 'rtmp://127.0.0.1:{}/canli/'.format(PORT)
    # geçersiz anahtar: yayıncı reddedilir, yayın oluşmaz
    p = yayinla(yerel + 'yanlis-anahtar-0000000000000000', 5)
    assert p.wait(20) != 0, 'geçersiz anahtarla yayın kabul edildi'
    assert not live_rtmp.YAYINLAR

    p = yayinla(yerel + anahtar)
    try:
        bekle(lambda: ok(b.get('/api/pub/yayin/' + token))['live'], 30, 'yayın canlı olmadı: ' + str(live_rtmp.durum(sid)))
        m3 = b.get('/yayin/{}/hls/index.m3u8'.format(token))
        assert m3.status_code == 200 and m3.text.startswith('#EXTM3U') and '#EXT-X-ENDLIST' not in m3.text, m3.text[:200]
        assert m3.headers['content-type'].startswith('application/vnd.apple.mpegurl') and m3.headers['cache-control'] == 'no-store'
        seg = [x for x in m3.text.splitlines() if x.endswith('.ts')]
        assert seg, m3.text
        t = b.get('/yayin/{}/hls/{}'.format(token, seg[-1]))
        assert t.status_code == 200 and t.content[:1] == b'G' and len(t.content) > 2000 and t.headers['content-type'] == 'video/mp2t', (t.status_code, len(t.content))
        d = ok(b.get('/api/pub/yayin/' + token))
        assert d['live'] and d['viewers'] == 1 and d['width'] == 640 and d['height'] == 360 and d['since'], d
        assert 'ip' not in d
        kayit = ok(a.get('/api/drone/streams'))['streams'][0]
        assert kayit['status']['live'] and kayit['status']['info']['bytes'] > 20000 and kayit['last_live_at'], kayit
        # liste ilerliyor (yeni parçalar geliyor, eskiler siliniyor)
        ilk = seg[-1]
        bekle(lambda: ilk not in b.get('/yayin/{}/hls/index.m3u8'.format(token)).text, 25, 'HLS listesi ilerlemedi')
        # aynı anahtarla yeniden bağlanma (kumanda koptu, eski bağlantı asılı kaldı): yenisi devralır, eskisi düşer
        p2 = yayinla(yerel + anahtar)
        assert p.wait(25) != 0, 'devralınan eski yayıncı düşmedi'
        p = p2
        bekle(lambda: ok(b.get('/api/pub/yayin/' + token))['live'], 30, 'devralan yayın canlı olmadı')
        assert len(live_rtmp.YAYINLAR) == 1
        # anahtar yenile: süren yayın düşer, eski adres artık çalışmaz
        s2 = ok(a.post('/api/drone/streams/{}/rekey?what=key'.format(sid)))
        assert s2['rtmp_url'] != s['rtmp_url'] and s2['watch_url'] == s['watch_url']
        bekle(lambda: not ok(b.get('/api/pub/yayin/' + token))['live'], 10, 'anahtar yenilenince yayın düşmedi')
        assert b.get('/yayin/{}/hls/index.m3u8'.format(token)).status_code == 404
        assert p.wait(20) != 0
    finally:
        if p.poll() is None:
            p.kill()
    p = yayinla(yerel + anahtar, 5)
    assert p.wait(20) != 0, 'eski anahtarla yayın kabul edildi'
    # yeni anahtarla kısa yayın → kendiliğinden biter, toplamlar yazılır
    p = yayinla(s2['rtmp_url'].replace('yayin.ornek.test', '127.0.0.1'), 4)
    bekle(lambda: ok(b.get('/api/pub/yayin/' + token))['live'], 30, 'yeni anahtarla yayın canlı olmadı')
    assert p.wait(30) == 0, p.stderr.read()[-400:]
    bekle(lambda: not live_rtmp.YAYINLAR, 10, 'yayın kapanmadı')
    kayit = ok(a.get('/api/drone/streams'))['streams'][0]
    assert not kayit['status']['publishing'] and kayit['total_seconds'] >= 3 and kayit['total_bytes'] > 20000 and kayit['last_end_at'], kayit
    assert not (live_rtmp.kok() / str(sid)).exists(), 'yayın bitince parçalar silinmedi'
    print('uçtan uca: TAMAM', flush=True)


if __name__ == '__main__':
    main()
