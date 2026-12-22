# Skyrex üyelik merkezi (hesap.skyrex.com.tr)

Mastertool, Hürzeka, GÖKTUNGU ve HEPGO için tek hesap ve tek abonelik. Satıcı ve tahsilat: SKYREX HAVACILIK TEKNOLOJİ A.Ş. (iyzico).
Kod: `central/sshmaster_server/sshm/{uyelik.py, uyelik_api.py, iyzico.py}`, sayfalar `static/hs/`, `static/uyelik.{js,css}`.
Testler: `cd central/sshmaster_server && ../../.venv/bin/python -m tests.test_uyelik` (sahte iyzico; gerçek istek gitmez).

Hesap, Mastertool hesabının kendisidir (aynı `users` tablosu, aynı sıfır bilgili giriş). `hesap.skyrex.com.tr` aynı servise giden yeni bir
host adıdır (site kodu `hs`); mevcut siteler ve masaüstü uygulamalar değişmez.

## Paketler (varsayılan; `plans` tablosunda, yönetimden değişir)

| | Ücretsiz | Silver | Gold |
|---|---|---|---|
| Bedel (KDV dahil) | 0 | 249 ₺/ay · 2.490 ₺/yıl | 990 ₺/ay · 9.900 ₺/yıl |
| `mt` Mastertool | tam | tam | tam |
| `hz` Hürzeka | 30.000 token/gün | 300.000 token/gün | 1.500.000 token/gün |
| `gt` GÖKTUNGU | 1 pilot, tek dron | 1 pilot, 3 drona kadar sürü | 1 pilot, sınırsız dron |
| `hp` HEPGO | erişim yok | tek kullanıcılı şirket | 5 kullanıcıya kadar şirket |

Kurumsal kullanım (çok kullanıcı / çok pilot / çevrimdışı kurulum) bu paketlerin dışındadır; ürünlerin kendi kurumsal fiyatları geçerlidir.
Geçerli paket = ödenen abonelik ile ödemesiz verilen paketlerden (`grants`: geçiş dönemi, hediye) üstte olan.

## Kurulum (sunucu)

1. DNS: `hesap.skyrex.com.tr` → hesap servisinin tüneli / vekili (127.0.0.1:8095). TLS zorunlu.
2. `/opt/hepgo/sshmaster/.env` (değerler YALNIZ sunucuda):
   `IYZICO_API_KEY`, `IYZICO_SECRET_KEY`, `IYZICO_MODE=sinav|canli`, `IYZICO_MERCHANT_ID` (bildirim imzası; boşsa imza denetlenmez),
   `HURZEKA_UYELIK_SECRET`, `GOKTUNGU_UYELIK_SECRET`, `HEPGO_UYELIK_SECRET` (her ürünle paylaşılan ayrı gizli),
   isteğe bağlı `HESAP_SELLER_PHONE`, `*_SSO_RETURN` (virgülle ayrılmış izinli dönüş adresleri).
3. iyzico panelinde: Abonelik eklentisi açık; bildirim adresi `https://hesap.skyrex.com.tr/api/uyelik/bildirim`.
4. Ödeme logoları: iyzico'nun logo paketinden `static/hs/img/{iyzico-ile-ode,visa,mastercard}.{svg|png}` (yoksa alt bilgide yazıyla görünür).
5. Planları açmak ve anahtarları sınamak: `POST /api/sm/admin/uyelik/iyzico-kur` (X-Central-Secret).

## Ürün entegrasyonu

Her ürün kendi sunucusunda `X-Uyelik-Urun: <kod>` + `X-Uyelik-Secret: <gizli>` başlıklarıyla çağırır.

**Tek giriş**
1. Ürün, kullanıcıyı `https://hesap.skyrex.com.tr/sso/yetki?urun=<kod>&donus=<kayıtlı dönüş adresi>&durum=<rastgele>` adresine yollar
   (`durum` ürünün oturumuna bağlı tek kullanımlık değerdir; dönüşte aynısı beklenir — CSRF koruması).
2. Oturum yoksa kullanıcı giriş yapar / kayıt olur; ardından `donus?kod=<tek kullanımlık>&durum=<aynı>` adresine döner. Kod 60 sn geçerlidir.
3. Ürün sunucusu `POST /api/uyelik/ic/kod {"kod": "..."}` çağırır →
   `{"user": {"id", "email", "name"}, "paket": {"key", "name", "sort"}, "kaynak", "bitis", "haklar": {...}, "hak": {<ürünün hakları>}}`.
   E-posta doğrulanmıştır. Ürün, kullanıcıyı `user.id` (kalıcı) ile eşler; ilk girişte `email` ile mevcut kaydına bağlar.

**Yetki sorgusu**: `GET /api/uyelik/ic/uye?id=<user.id>` (ya da `?email=`) → aynı kayıt. Ürün sonucu en çok 15 dk önbellekler; ödeme / iptal
sonrası değişiklik en geç bu sürede yansır. Askıdaki hesapta `{"askida": true, "paket": null, "hak": {}}` döner.

**Hakların anlamı** — ürün YALNIZ kendi anahtarını uygular:
- `hz`: `token_gun` (günlük token), `ozellikler` (Hürzeka özellik anahtarları).
- `gt`: `pilot` (koltuk), `dron` (aynı anda bağlı dron üst sınırı; `null` = sınırsız), `suru` (sürü komutları açık mı).
- `hp`: `sirket` (şirket açabilir mi), `kullanici` (şirketteki kullanıcı üst sınırı).
- `mt`: `erisim: tam`.

## Ödeme akışı

`POST /api/uyelik/odeme/baslat` → iyzico abonelik ödeme formu (`/odeme/form/<token>`; kart iyzico'nun formuna girilir) → iyzico tarayıcıyı
`POST /odeme/sonuc` adresine döndürür → sonuç iyzico'dan DOĞRULANIR → paket açılır. Yenileme / başarısız ödeme bildirimleri
`/api/uyelik/bildirim`'e gelir; gövdeye güvenilmez, durum iyzico'dan yeniden sorulur. Ödeme alınamazsa paket 7 gün daha açık kalır.
İptal: yenileme durur, paket ödenmiş dönemin sonuna dek açık. Yükseltme hemen, düşürme dönem sonunda (aynı iyzico ürünü, aynı dönem).

## Sandbox'ta doğrulanacaklar

iyzico belgelerinde açık olmayan, canlıya geçmeden sınanması gereken noktalar: (1) form sonucu sorgusunun yöntemi (GET deneniyor, 404/405'te
POST), (2) abonelik yanıtında dönem bitiş alanı (`orders[].endPeriod` varsayıldı; yoksa dönem yerelde 31 / 366 gün hesaplanır),
(3) yükseltmede ücret farkının nasıl tahsil edildiği ve `NEXT_PERIOD` düşürmede yeni referansın ne zaman etkinleştiği,
(4) bildirim imzası özelliğinin hesapta açık olması.
