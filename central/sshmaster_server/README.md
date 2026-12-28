# SSH Master hesap ve senkronizasyon servisi (sshmasters.com)

Sözleşme: `docs/sshmaster-api.md` (v2). Tanıtım sitesi + hesap sayfaları (`static/`), hesap/oturum/kütüphane/indirme/sürüm uçları (`sshm/main.py`).
Düz şifre sunucuya hiç gelmez (istemci PBKDF2 → auth_hash); bağlantı kütüphanesi uçtan uca şifrelidir.

Canlı: `/opt/hepgo/sshmaster` (hepgo kullanıcısı), systemd `hepgo-sshmasters` (`deploy/hepgo-sshmasters.service`, 127.0.0.1:8095),
Cloudflare tüneli `sshmasters.com` + `www` → `http://127.0.0.1:8095`. Veri `data/sshm.db` + `data/releases/<sürüm>/`.
`.env` (sunucuda üretilir, repoda yok): `SSHM_SALT_KEY`, `SSHM_RELEASE_KEY`, `SSHM_DATA_DIR`. SMTP (register@hepgo.com) ve Merkez iç
anahtarı `/opt/hepgo/veilox/.env`'den okunur. Yönetim: HEPGO Merkez › SSH Master (`app/routers/sshmaster_admin.py`).

Dağıtım: `rsync -rlc --delete --exclude=__pycache__ --filter='P /static/mt/oyunlar/volfai/**' central/sshmaster_server/{sshm,static} hepgo-new:/opt/hepgo/sshmaster/` →
`chown -R hepgo:hepgo /opt/hepgo/sshmaster` → `systemctl restart hepgo-sshmasters`.
`--filter='P …'` ŞART: VOLFAI oyun dosyaları depoda olmadığı için kuralsız `--delete` onları canlıdan siler (2026-12-20'de oldu; oyun 404 verdi).
Her dağıtımdan önce `--dry-run --itemize-changes` ile bakın; beklenmeyen `*deleting` satırı varsa durun.
Testler: `cd central/sshmaster_server && ../../.venv/bin/python -m tests.test_sshm`; Merkez vekilleri: `.venv/bin/python -m tests.test_sshmaster_admin`.

## Mastertool (v2: SSH Master + FTP Masters tek hesap)
- Uygulamalar: `sm` (SSH Master, `/api/sm` — v2 sözleşmesi aynen), `fm` (FTP Masters, `/api/fm` — docs/ftpmasters-api.md),
  portal web hesabı `/api/mt`. Siteler Host'a göre: `mastertool.download` (portal), `sshmasters.com`, `ftpmasters.com` (static/<site>/).
- Veritabanı aynı (`data/sshm.db`); v1 şeması ilk açılışta yerinde taşınır (kütüphane / sürüm / indirme / oturum → `sm`, `user_apps`).
- Ortam: `FTPM_RELEASE_KEY` (FTP Masters CI), `MT_PORTAL_LIVE=1` (DNS + tünel hazır olunca: ürün sitelerinin hesap sayfaları ve
  e-posta bağlantıları portala), `MT_PUBLIC_URL`, `FTPM_PUBLIC_URL`, `MT_SMTP_HOST/PORT/USER/PASS` + `MT_MAIL_FROM`
  (yoksa VEILOX_SMTP_* ile register@hepgo.com), `MT_MERKEZ_UDS` (vars. /run/hepgo/merkez.sock — destek talepleri Merkez'e).
- Testler: `../../.venv/bin/python -m tests.test_sshm` (v1 uyumu) ve `-m tests.test_mastertool`.
- Video Master (`vm`, goktalay/videomaster): ağ video akışı görüntüleyici. `main.TOOLS['vm']` (`group:'apps'`, tanıtım kökte `/video-master`,
  dosya `static/mt/araclar/video-master.html`, simgeler `araclar/vm.{svg,png}` + `vm-512.png`, görüntüler `static/mt/shots/vm-*`). Uçlar diğer
  uygulamalarla aynı (`/api/vm/auth/*`, `/api/vm/me`, `/api/vm/library`, `/api/vm/releases/*`); kütüphane öğe türleri `connection`, `folder`, `settings`
  (uçtan uca şifreli, sunucu içeriği görmez). Ortam: `VIDEOMASTER_RELEASE_KEY` (GitHub'da goktalay/videomaster secret'ı `VIDEOM_RELEASE_KEY` ile aynı değer).
  Görüntüleri yenileme: `../../.venv/bin/python -I tools/shots.py mt:vm <videomaster>/docs/screenshots vm-04-akis-penceresi-gece,vm-04-akis-penceresi-gunduz <videomaster>/docs/screenshots/en video-master`.
- Master UI (`mu`, goktalay/masterui): Windows, Mac, Ubuntu ve Android tablet için masaüstü. `main.TOOLS['mu']` (`group:'apps'`, tanıtım kökte `/master-ui`,
  dosya `static/mt/araclar/master-ui.html`, simgeler `araclar/mu.{svg,png}` + `mu-512.png`, görüntüler `static/mt/shots/mu-*`). Uçlar diğer
  uygulamalarla aynı (`/api/mu/...`); ayarlar `/api/mu/library` ile uçtan uca şifreli yedeklenir. Ortam: `MASTERUI_RELEASE_KEY`
  (GitHub'da goktalay/masterui secret'ı ile aynı değer).
  Windows dışı paketler (`main.EXTRA_FILES`, tablo `release_files`): `POST /api/mu/releases/<sürüm>/{mac-arm64,mac-x64,ubuntu,android}` (parçalı,
  aynı anahtar; sürümün Windows kurulumu önce yüklenmiş olmalı, yüklü dosya 409). Sayfa düğmeleri `/indir/al/mu/<tür>` (girişsizse `/giris?sonra=`,
  girişliyse kişisel indirme adresi); dosyası yüklenmemiş sistem "Yakında" görünür. Yükleyen: masterui deposunda `site.yml` iş akışı. Görüntüleri yenileme:
  `../../.venv/bin/python -I tools/shots.py mt:mu <masterui>/docs/screenshots mu-01-masaustu-gece,mu-01-masaustu-gunduz <masterui>/docs/screenshots/en master-ui`.
- Master Planner (`mpl`, goktalay/masterplanner): ArduPilot / PX4 yer istasyonu. `main.TOOLS['mpl']` (`group:'apps'`, tanıtım kökte
  `/master-planner`, dosya `static/mt/araclar/master-planner.html`, simgeler `araclar/mpl.{svg,png}` + `mpl-512.png`, görüntüler
  `static/mt/shots/mpl-*`). Uçlar diğer uygulamalarla aynı (`/api/mpl/...`); bağlantı kütüphanesi `/api/mpl/library` ile uçtan uca şifreli
  yedeklenir. Ortam: `MASTERPLANNER_RELEASE_KEY` (GitHub'da goktalay/masterplanner secret'ı ile aynı değer). Görüntüleri yenileme:
  `../../.venv/bin/python -I tools/shots.py mt:mpl <masterplanner>/docs/screenshots mpl-03-ucus-verisi-gece,mpl-06-parametreler-gunduz <masterplanner>/docs/screenshots/en master-planner`.
- masterui.app (site kodu `mu`, `settings.SITE_URLS['mu']`, ortam `MASTERUI_PUBLIC_URL`): Master UI'nin kendi tanıtım sitesi. Ayrı sayfa dosyası YOK —
  `seo.render_masterui` portalın `static/mt/araclar/master-ui.html` dosyasını bu siteye çevirir (marka Master UI, giriş / kayıt / Hesabım / Master Tool
  bağlantıları portala mutlak, indirme bölümü ve alt bilgi `seo.MU_DOWNLOAD` / `MU_FOOTER`); sözlük `mt`, görüntüler portalın `mu-*` dosyaları,
  simgeler `static/mu/{favicon.svg,logo.png,og.png}`. Hesap sayfası yok (`/giris`, `/kayit`, `/hesabim` → portal), `/master-ui` → `/` (301).
  `/uzak`: hesaptaki bilgisayarları tarayıcıdan yönetme sayfası (`static/mu/uzak/`, kaynağı masterui deposunun `web/` klasörü; `docs/masterui-uzak.md`).
  Cloudflare tüneli: `masterui.app` + `www` → `http://127.0.0.1:8095`. Portal sayfası `/master-ui` değişmeden çalışır.
- Mail Masters (`mm`, docs/mailmasters.md): kendi sitesinde çalışan web uygulaması (`GAMES['mm']`, `group:'apps'`, `mm_profiles`); tarayıcı
  mailmasters.app'ten `/api/mm/auth/*` ile giriş yapar (CORS yalnız o köken), Mail Masters sunucusu belirteci `/api/mm/me` ile doğrular.
  Web paketi `/api/mm/web-releases` (`MAILMASTERS_RELEASE_KEY`, `run-mailmasters.sh`). Ortam: `MAILMASTERS_PUBLIC_URL` (vars. https://mailmasters.app).
- MASTERWORLD (`mw`, docs/masterworld.md): web uygulaması (`GAMES['mw']`, `group:'apps'`, ayarlar `mw_profiles`), canlı veri kaynak kaydı
  `mw_sources` + `mw_points` (`sshm/mw_catalog.py`; Excel içe aktarma `python -m sshm.mw_catalog <xlsx>`, önce DB yedeği), yönetici uçları
  `/api/sm/admin/mw/*`, iç uç `/api/mw/internal/sources` (`X-Masterworld-Secret`). Ortam: `MASTERWORLD_MT_SHARED_SECRET`, `MASTERWORLD_RELEASE_KEY`,
  `MASTERWORLD_PUBLIC_URL` (vars. https://masterworld.app). Test: `../../.venv/bin/python -m tests.test_masterworld`.
- Oyunlar (`main.GAMES`, kod `vf` = VOLFAI, HTML5): kimlik uçları `/api/vf/auth/*` (web oturumu `client:'web'` → çerez; lisans / kütüphane /
  sürüm yok), profil `GET|PUT /api/vf/profile` (kullanıcı başına tek JSON, ≤ 64 KB, tablo `vf_profiles`). Oyun `mastertool.download/oyunlar/volfai/`
  altından sunulur: dosyalar DEPODA DEĞİL (goktalay/Volfia `release/*`: `index.html, manifest.webmanifest, sw.js, css/, js/, icons/`) —
  dağıtımda `static/mt/oyunlar/volfai/` içine kopyalanır (`.gitignore`); tanıtım sayfası `static/mt/oyunlar/volfai/tanitim/` depodan gelir.
  Katalogda (`/api/mt/apps?v=<Master Tool sürümü>`) `kind:'web'` kaydı yalnız v ≥ 1.2.0 isteyene verilir (eski istemciler kind'i tanımaz).
- Site kiti `static/kit.js` + `kit.css` (hepgo.com'daki `central/veilox_server/static/exp2/kit.js` ile BİREBİR aynı dosya — değişince ikisini birlikte güncelleyin):
  dönen vektör dünya (Natural Earth 110m kara noktaları, kamu malı), gece/gündüz, 8 dil (tr kaynak; `static/i18n/<site>.<dil>.json`, Arapça sağdan sola).
  Sayfa metni değişirse çeviri anahtarları da değişir: yeni/eskimiş metinleri sözlüklere ekleyin (anahtar = Türkçe metin).

## Web sürümleri, site içi giriş ve Master Tool web başlatıcısı
- **Web sürümleri** ayrı servis (mtweb): her Mastertool hostunda `/web/sshmaster/`, `/web/ftpmaster/`, `/web/sqlmaster/`, `/web/notepadmaster/`,
  `/web/convertmaster/` (`main.WEB_APPS`). Cloudflare tüneli `^/(web|static/mt|api/tools|ws/tools)(/|$)` yollarını mtweb'e verir; mtweb aynı hosttaki
  `sm_session` çerezini `GET /api/mt/me` ile doğrular, oturum yoksa `302 /giris?next=/web/<app>/`. Bu serviste `/web/*` yalnız YEDEK
  (yerel çalıştırma: oturumsuz → giriş akışı, portalda `/web/` → `/uygulamalar`, oturumlu → 503 "şu an kullanılamıyor"). Araçların (IP Tools …) web sürümü yok.
- **Site içi giriş / kayıt**: `/giris`, `/kayit`, `/sifremi-unuttum` her ürün sitesinde YERİNDE çalışır (MT_PORTAL_LIVE=1 iken de; "Mastertool hesabı ile"
  rozeti). Hesabım, doğrulama ve şifre sıfırlama portalda kalır. Dönüş `?next=` → `safe_next` (yalnız `/` ile başlayan, `//` ile başlamayan, ters bölü /
  boşluk / denetim karakteri içermeyen göreli yol; yoksa ürün sitesinde `/web/<app>/`) → `hesap.html` `data-next`. Ürün sitesinden kayıtta doğrulama
  bağlantısı `?app=<site>` taşır; doğrulama sonrası Hesabım "<uygulama> web'de aç" (yalnız `SITE_URLS` adresi) gösterir. Çerez host'a özeldir: portalda
  açılan oturum ürün sitesinde geçmez (orada yeniden giriş).
- **Başlıkta oturum**: `static/mtsite.js` + `mtsite.css` (ürün siteleri + portal ana sayfası) `GET /api/<site>/session` (oturumsuz da 200, `{user:null}`)
  ile Giriş / Kayıt ol ↔ ad + "Web'de aç" + Çıkış. Ürün ana sayfalarında birincil "Web'de aç", ikincil "İndir (.exe)" ve "Tarayıcıda ya da masaüstünde" bölümü.
- **`mastertool.download/uygulamalar`** (`static/uygulamalar.{html,js,css}`): masaüstü Master Tool ana ekranının (mastertool/src/renderer) web karşılığı —
  aynı kutucuklar, bölümler (Uygulamalar / Araçlar / Oyunlar / Master Tool), hesap rozeti, bağlam menüsü; web sürümleri aynı sayfada sekmede (iframe, YALNIZ
  aynı köken `/web/<slug>/` ve `/oyunlar/<slug>/`), ayrıca yeni sekmede; `#sshmaster` ile doğrudan açılır. Katalog `GET /api/mt/apps?web=1`
  (her kayda `web` yolu, çerez oturumunda kişiye özel `download_url`, oyunlar her zaman; `web` parametresiz yanıt masaüstü için değişmedi). Oturum yoksa
  sayfa içinde giriş / kayıt. Sözlük `mt` + `hesap` (`data-dicts`).
- Güvenlik: hesap sayfaları ve başlatıcı `ACCOUNT_CSP` / `LAUNCHER_CSP` (satır içi betik yok, `frame-src 'self'`, `frame-ancestors 'self'`);
  robots.txt `Disallow: /web/` (portalda ayrıca `/uygulamalar`), site haritasına girmez.

## Hesabım ve Yönetim paneli (hesap.skyrex.com.tr; yalnız `hs` sitesi)
- **Kod**: `sshm/panel_api.py` (uçlar + sayfa rotaları), `sshm/urunler.py` (ürün bağlayıcıları, önbellek), `sshm/olay.py` (olay günlüğü), ön yüz
  `static/panel/` (`panel.html`, `yonetim.html`, `*.js`, `*.css`; `GET /panel/<ad>` yalnız düz ad + css/js/svg/png/webp/woff2/json sunar). Test:
  `../../.venv/bin/python -m tests.test_panel`.
- **Sayfalar**: `/hesabim` ve altı (`/hesabim/<bölüm>`) → panel kabuğu; oturum yoksa `/giris?next=<yol>`. `/yonetim` ve altı → yönetim kabuğu, YALNIZ
  yöneticiye (başkasına — oturumsuz dahil — 404; yönetici girişi: `/giris?next=/yonetim`). `/uyelik` → 303 `/hesabim/uyelik` (sorgu korunur).
  `/sso/git/<ürün>` → ürünün ayardaki tek giriş başlangıcı. Diğer sitelerde `/hesabim` eski sayfadır, `/yonetim` yoktur. `static/panel/panel.html`
  yoksa hs'te de eski Hesabım / Üyeliğim sayfaları gösterilir (ön yüzsüz dağıtım bozulmaz).
- **Kullanıcı uçları** (çerezli oturum, yalnız kendi verisi): `GET /api/panel/ozet | urun/<k> | kullanim?gun= | kayitlar | indirmeler`, `PUT /api/panel/profil`.
- **Yönetim uçları** (`users.role = 'yonetici'`; değilse 404): `/api/yonetim/ozet | hesaplar[/<id>] | firmalar | onaylar | kayitlar | paketler | abonelikler |
  odemeler` + hesap işlemleri (askı, rol, oturum kapatma, sıfırlama / doğrulama postası, hediye paket, silme). GET dışı her istekte `X-SSHM: 1`. Her yazma
  işlemi `events` tablosuna `kind='yonetim'` (yapan yönetici `actor_id`) kaydı bırakır. Koruyucular: yönetici kendi rolünü düşüremez / kendini askıya
  alamaz, son etkin yönetici düşürülemez, yönetici hesabı silinemez, silme e-posta yazılarak onaylanır, etkin abonelik önce iyzico'da iptal edilir.
  HEPGO panelinin `X-Central-Secret` uçları (`/api/sm/admin/*`) aynen durur.
- **Yönetici atama**: ortam `SSHM_ADMIN_EMAILS=a@x.com,b@y.com` (açılışta bu e-postalı AKTIF hesaplar yönetici olur; listeden çıkarmak rolü DÜŞÜRMEZ) ya da
  `python -m tools.yonetici <e-posta> [--kaldir]` / `--liste` (servisin ortamıyla; yeniden başlatma gerekmez).
- **Veritabanı** (ilk açılışta kendiliğinden, veri kaybı yok): `users.role` (`uye|yonetici`), `users.kind` (`bireysel|kurumsal`), yeni tablolar `events`
  (olay günlüğü; 400 gün saklanır), `product_cache` (ürün özeti önbelleği, 5 dk; ürün yanıt vermezse bayat sunulur), `usage_daily` (günlük kullanım serisi).
  Olay günlüğüne parola / özet / belirteç YAZILMAZ; olay yazımı hata verse de istek bozulmaz.
- **Ürün bağlayıcıları**: ürün kendi sunucusunda `GET <ozet_url>/ozet?skyrex_id=&email=`, `GET <ozet_url>/yonetim/{ozet,bekleyen,firmalar,kayitlar}`,
  `POST <ozet_url>/yonetim/onay` uçlarını sunar; istek başlıkları `X-Uyelik-Urun` + `X-Uyelik-Secret` (tek giriş iç uçlarıyla aynı gizli:
  `HURZEKA_UYELIK_SECRET` …), zaman aşımı 6 sn, yönlendirme izlenmez. Gövde biçimleri `sshm/urunler.py` başındaki açıklamada ve `temizle()` içinde.
  Ortam: `HURZEKA_OZET_URL` (vars. `https://hurzeka.com/api/skyrex`), `GOKTUNGU_OZET_URL`, `HEPGO_OZET_URL` (vars. boş = "hazır değil");
  "ürüne git" hedefi `HURZEKA_GIRIS_URL` (vars. `https://hurzeka.com/api/skyrex/giris`), `GOKTUNGU_GIRIS_URL`, `HEPGO_GIRIS_URL` (boşsa ürünün site adresi).
  Mastertool aynı veritabanında olduğundan bağlayıcısı yoktur (`urunler.yerel_ozet`).
