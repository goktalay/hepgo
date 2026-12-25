# Master UI — hesaptaki bilgisayarlar ve uzak masaüstü bağlantısı (`/api/mu/devices/*`)

Kaynak: `central/sshmaster_server/sshm/cihaz.py` (servis `hepgo-sshmasters`), sınama `python -m tests.test_cihaz`. Oturum: Master UI
uygulama jetonu (`Authorization: Bearer`, uygulama kodu `mu`); başka uygulamanın jetonu `403 wrong_app`.

**Sunucu neyi görür?** Yalnız rastgele cihaz kimliklerini, çevrimiçi/çevrimdışı bilgisini ve şifreli blokları. Bilgisayar adı ve bağlantı
kurma iletileri (SDP/ICE) istemcide hesabın ana anahtarından türetilen anahtarla (HKDF-SHA256, info `mui-remote-v1`) AES-256-GCM ile
şifrelenir. Ekran görüntüsü, fare ve klavye sunucudan **geçmez**; iki bilgisayar doğrudan bağlanır (WebRTC, DTLS-SRTP).

| Uç | Gövde | Yanıt |
|---|---|---|
| `POST poll` | `{id, info, sig, wait}` | `{devices:[{id, info, online, seen}], sig, messages:[{from, blob}]}` |
| `POST send` | `{id, to, blob}` | `{ok}` · hedef çevrimdışıysa `404 device_offline` |
| `POST bye` | `{id, forget?}` | `{ok}` · `forget` cihazı listeden siler |

- `id` 32 onaltılık karakter; `info` en çok 2 KB, `blob` en çok 64 KB base64.
- `wait: true` ve `sig` son yanıttakiyle aynıysa istek, liste değişene ya da ileti gelene kadar (en çok 25 sn) bekler.
- 40 sn yoklamayan cihaz çevrimdışıdır. İletiler bellekte 60 sn durur, servis yeniden başlarsa kaybolur; son liste `mu_devices` tablosundadır.
- Hesap başına en çok 50 cihaz (en uzun süredir görünmeyen düşer), cihaz başına en çok 60 bekleyen ileti.
- Durum bellektedir: servis tek uvicorn süreci olarak çalışmalıdır (şimdiki kurulum böyle).
