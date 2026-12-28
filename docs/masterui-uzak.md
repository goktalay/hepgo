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

## Web sayfası: `https://masterui.app/uzak`

Telefondan ya da başka bir tarayıcıdan bilgisayar listesi, konsol, uzak masaüstü, Master UI güncellemesi, yeniden başlatma ve kapatma.
Dosyalar `central/sshmaster_server/static/mu/uzak/` altındadır ve **masterui deposundaki `web/` klasörünün kopyasıdır**: burada
düzenlenmez, orada değiştirilip `node scripts/web-kopya.js <hepgo klasörü>` ile kopyalanır (gerçek programa karşı sınaması oradadır).
Yeni dosya eklenirse `main.py` içindeki `UZAK_FILES` listesine de yazılır.

- Oturum: sayfa kendi sitesinde `/api/mu/auth/prelogin` + `/auth/login` (`client: web`) ile `sm_session` çerezi alır; istekleri `X-SSHM: 1` ile gider.
- Şifre sunucuya gitmez. Şifreden türeyen anahtar tarayıcıda dışarı verilemez biçimde durur; "oturum açık kalsın" seçilmezse yalnız bellektedir.
- Sayfa da listede bir cihazdır (`web: true`); öbür web sayfalarını ve programlar da onu bağlanılacak bilgisayar olarak göstermez.
- İletiler: `ask` (uzak masaüstü), `sh` `{c, r}` (konsol) → `wait` / `no {why}` / `offer` → `answer`, `ice`, `bye`; `upd` → `upds`; `pwr` / `pwrx` → `pwrs`.
- Konsol verisi `sh` adlı WebRTC kanalında akar: çıktı ikili, yazılanlar `{k:'in', s}`, boyut `{k:'size', c, r}`. İzin bilgisayarda verilir (kapalı / sor / izin ver).
- Doğrudan bağlantı STUN ile kurulur, aktarma (TURN) sunucusu yoktur: bazı mobil ağlarda konsol ve uzak masaüstü bağlanamayabilir; güncelleme ve güç her ağda çalışır.
