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
| `gt` GÖKTUNGU | Başlangıç (1 pilot) | Başlangıç (1 pilot) | Başlangıç (1 pilot) |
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
- `gt`: `paket` (GÖKTUNGU'daki paket anahtarı, şimdilik hep `baslangic`), `pilot` (koltuk). GÖKTUNGU koltuk başına satılır ve kendi yetki motoru (`mk_yetki`) vardır: ek pilot koltuğu (Profesyonel) ve kurumsal lisanslar goktungu.com'daki firma aboneliğiyle alınır; tahsilat aynı Skyrex iyzico hesabından yapılır. iyzico tek bildirim adresi tanıdığı için merkez, kendisine ait olmayan abonelik bildirimlerini `IYZICO_RELAY_URLS` adreslerine (ör. `https://goktungu.com/api/genel/iyzico_bildirim`) imzasıyla aktarır.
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

## HEPGO (ürün kodu `hp`)
Kod: `central/veilox_server/veilox/skyrex.py` (hepgo.com), `app/routers/skyrex.py` (firma uygulaması). Sınamalar: `central/veilox_server/tests/test_skyrex.py`,
`tests/test_skyrex_login.py`, uçtan uca `tests/skyrex_e2e.py` (iki gerçek süreç + sahte merkez).

### Skyrex hesabıyla giriş
1. Düğme: hepgo.com `/giris` ("Skyrex hesabıyla giriş") ya da firma giriş ekranı (`https://www.hepgo.com/api/skyrex/giris?firma=<slug>`).
2. `GET /api/skyrex/giris[?firma=]` (hepgo.com): rastgele `durum` değeri `__Host-hp_sso` çerezine (HttpOnly, Secure, SameSite=Lax, 10 dk) yazılır,
   tarayıcı `hesap.skyrex.com.tr/sso/yetki?urun=hp&donus=…&durum=…` adresine gider. Çerez dönüş adresinin host'unda yazılmak zorunda olduğundan
   başka host'tan (hepgo.com ↔ www.hepgo.com) gelen istek önce dönüş adresinin host'una alınır.
3. `GET /api/skyrex/donus?kod=&durum=`: `durum` çerezle karşılaştırılır, kod sunucudan `POST {merkez}/api/uyelik/ic/kod` ile kimliğe çevrilir.
4. Hedef firma: (a) `firma` verildiyse o firma; (b) e-posta tek bir etkin firmanın yöneticisiyse (`companies.master_username`) o firma;
   (c) birden çok firmanın yöneticisiyse `/giris?skyrex=sec` (seçim); (d) hiçbirinin yöneticisi değilse `/giris?skyrex=adres` (çalışan firma adresini yazar).
   (c) ve (d) adımlarında kimlik sunucu belleğinde 5 dk tutulur (`__Host-hp_sso_k` çerezi yalnız rastgele bir jetondur).
5. Bilet: 60 sn geçerli, tek kullanımlık, RASTGELE bir değer (imzalı değil, kimlik taşımaz); Veilox belleğinde firma ile birlikte tutulur.
   Tarayıcı `https://<firma>/api/auth/skyrex?bilet=…` adresine gider.
6. Firma bileti kendi veritabanına işaretler (ikinci kullanım kapalı), sonra YEREL soketten `POST /api/skyrex/ic/bilet {bilet, firma, adres}` ile
   Veilox'a sorar. Veilox bileti ilk soruşta yakar; firma (slug ya da adres) eşleşirse kimliği döner. Firmalarda anahtar / ayar gerekmez.
7. Kullanıcı eşleme (hesap OTOMATİK AÇILMAZ): önce `users.skyrex_id` bağı, sonra kullanıcı adı = e-posta, sonra `users.email` (tek eşleşme);
   büyük/küçük harf duyarsız, yalnız etkin ve silinmemiş kullanıcı. İlk girişte `users.skyrex_id` bağlanır; başka bir Skyrex hesabına bağlı
   kullanıcıya giriş verilmez. Şifreli girişle aynı kapılar geçerlidir (izin/rapor, merkez askısı, şifre süresi, ilk girişte şifre değiştirme).
   Oturum şifreli girişle aynı çerezdir; `login_logs.via='skyrex'` ve iz kaydı düşülür. Sonuç `/app` ya da `/api/auth/skyrex/sonuc?d=<neden>`.
- Merkez kipinde (`CAYMAZ_FEDERATION_CENTRAL=1`), beyaz etikette ve firma kimliği (`CAYMAZ_TENANT_SLUG` / `CAYMAZ_PUBLIC_URL`) olmayan kurulumda kapalıdır.
- app.hepgo.com geçidinde düğme gösterilmez (dönüş firmanın kendi adresine yapılır); geçit mevcut haliyle etkilenmez.
- Bilet Veilox belleğindedir: Veilox yeniden başlarsa o anda yarım kalan girişler "yeniden deneyin" iletisi alır.

### Özet uçları (merkez → hepgo.com; `X-Uyelik-Urun: hp` + `X-Uyelik-Secret`)
`/api/skyrex/ozet?skyrex_id=&email=`, `/api/skyrex/yonetim/ozet|bekleyen|firmalar|kayitlar`, `POST /api/skyrex/yonetim/onay`.
Gizli tanımsız / yanlış → 404; aynı IP'den 15 dk'da 20 yanlış deneme → 429. Sayılar her firmanın yerel soketindeki
`GET /api/skyrex/firma-ozet` ucundan toplanır (Veilox tek kullanımlık iç jeton yollar, firma onu `POST /api/skyrex/ic/jeton` ile geri doğrulatır);
yanıt vermeyen firma atlanır ve `eksik: [slug…]` alanında bildirilir. Firma başına 2,5 sn, toplam 4,5 sn; sonuçlar 60 sn bellekte tutulur.
Dönen veri: kullanıcı sayıları, günlük giriş / başarısız giriş sayıları (90 gün), giriş kayıtları (kullanıcı adı, IP, cihaz), modül kayıt SAYILARI,
veri dizini boyutu. İş verisi içeriği (cari, fatura, belge…) hiçbir uçta dönmez. `onay` yalnız başvuruyu `approved` yapar; kurulum Merkez
panelinden başlatılır. `ret` desteklenmez (501).

### Ayarlar (yalnız adlar)
- hepgo.com (Veilox ortam dosyası; `VEILOX_ENV_FILE`, varsayılan `central/veilox_server/.env`): `HEPGO_UYELIK_SECRET` (merkezdekiyle aynı değer; boşsa her şey kapalı), `VEILOX_SKYREX_URL`
  (varsayılan `https://hesap.skyrex.com.tr`), `VEILOX_SKYREX_DONUS` (varsayılan `https://www.hepgo.com/api/skyrex/donus`),
  `VEILOX_SKYREX_SOCKETS` (isteğe bağlı; soketi kayıtta olmayan eski firmalar için `slug=/yol.sock,…`).
- Merkez (hesap servisi): `HEPGO_SSO_RETURN` içinde `VEILOX_SKYREX_DONUS` ile BİREBİR aynı adres bulunmalı (www'li);
  `HEPGO_OZET_URL=https://www.hepgo.com/api/skyrex`, `HEPGO_GIRIS_URL=https://www.hepgo.com/api/skyrex/giris`, `HEPGO_UYELIK_SECRET`.
- Firma (gerekirse; varsayılanlar yeterli): `CAYMAZ_SKYREX_LOGIN` (0 = kapalı), `CAYMAZ_SKYREX_GIRIS_URL`, `CAYMAZ_VEILOX_SOCKET`.

### Yayın sırası
1. Kod eşitlenir (uygulama + hepgo.com). Veritabanı göçü kendiliğinden: firmada `users.skyrex_id`, `login_logs.via`, `skyrex_bilet` tablosu ve
   iki dizin; hepgo.com'da `skyrex_links` tablosu. Hepsi ekleme; eski kod yeni sütunlarla sorunsuz çalışır (geri dönüş için göç geri alınmaz).
2. TÜM firma servisleri yeniden başlatılır (`hepgo-<slug>.service` ve eski adlı kurulumlar). Bu aşamada gizli tanımlı olmadığından hiçbir şey açılmaz;
   firma düğmesi görünür olur ama hepgo.com "şu an kullanılamıyor" iletisine düşer — bu yüzden 2 ve 3 art arda yapılmalı ya da önce 3 yapılmalı.
3. hepgo.com'a `HEPGO_UYELIK_SECRET` yazılır, Veilox yeniden başlatılır.
4. Merkezde `HEPGO_SSO_RETURN`, `HEPGO_OZET_URL`, `HEPGO_GIRIS_URL` ayarlanır, hesap servisi yeniden başlatılır.
5. Denetim: `/giris` sayfasında düğme; bir firmada uçtan uca giriş; merkez panelinde HEPGO kartı.
Geri alma: hepgo.com'da `HEPGO_UYELIK_SECRET` boşaltılıp Veilox yeniden başlatılır (giriş ve özet uçları anında kapanır, `/giris` düğmesi kaybolur);
firma düğmesini de kaldırmak için firmalarda `CAYMAZ_SKYREX_LOGIN=0` + yeniden başlatma ya da eski kod.
