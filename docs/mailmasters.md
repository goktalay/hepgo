# Mail Masters — tüm e-posta hesapları tek yerde (mailmasters.app)

Bu belge hesap servisi ile Mail Masters sunucusu arasındaki sözleşmedir; değişiklik yapan bu dosyayı da günceller.

## 1. Bileşenler

- **Mail Masters sunucusu:** ayrı depo `goktalay/mailmasters` (bağımsız FastAPI uygulaması `app.main:app` + `static/`). PROD:
  `/opt/hepgo/mailmasters` (root:root), veri `/opt/hepgo/mailmasters-data` (kullanıcı başına SQLite; posta verisi YALNIZ burada),
  systemd `hepgo-mailmasters` (User=hepgo, UDS `/run/hepgo/mailmasters.sock`), cloudflared ingress `mailmasters.app` + `www.mailmasters.app`.
- **Kimlik:** hesap servisi uygulama kodu **`mm`** (`GAMES['mm']`, `group: 'apps'`, `site` = https://mailmasters.app). Giriş zorunludur.
  Tarayıcı mastertool.download'a doğrudan gider (`/api/mm/auth/prelogin|login|register|forgot|resend-verify`, Bearer; `credentials: 'omit'`;
  CORS yalnız mailmasters.app kökeni ve yalnız `/api/mm/*`). Mail Masters sunucusu belirteci iç adresten doğrular:
  `GET http://127.0.0.1:8095/api/mm/me` (Authorization: Bearer) → `{user: {id, email, name, verified}}`; sonra kendi HttpOnly çerezini kurar.
  Hesap servisi posta verisi, posta parolası ya da ileti içeriği TUTMAZ.
- **Ayar kaydı:** `GET/PUT /api/mm/profile` (Bearer) → `mm_profiles` (şimdilik kullanılmıyor; Merkez'de "kullanan" sayımı için ayrıldı).

## 2. Yayın

Depo `goktalay/mailmasters`: `v*` etiketi → `.github/workflows/release.yml` (testler, `mailmasters-<v>.tar.gz` + sha256, GitHub Release,
`scripts/upload-mastertool.sh` → `POST https://mastertool.download/api/mm/web-releases` `X-Release-Key: $MAILMASTERS_RELEASE_KEY`) →
hesap servisi `data/releases/mm/<v>/` + `latest` (paket kökünde `VERSION`, `requirements.txt`, **`run-mailmasters.sh`** zorunlu) →
PROD `hepgo-mailmasters-deploy.path` → `deploy/mailmasters/deploy.sh` (sha256, güvenli açma, rsync -ac, sağlık `/api/meta`, geri dönüş).
Hesap servisi: `RELEASE_KEYS['mm']` = `MAILMASTERS_RELEASE_KEY`, `WEB_RELEASE_APPS['mm'] = 'mailmasters'`.
İlk kurulum (tek sefer, root): paketteki `deploy/mailmasters/install.sh`.

## 3. Portal

`/oyunlar/mailmasters*` → 307 mailmasters.app. Simge `static/mt/img/mailmasters.svg|.png|-512.png`, `/brand/mm.svg|.png|-512.png`.
Ana sayfa kartı `static/mt/index.html`; giriş/kayıt `?app=mm` ile gelince dönüş adresi https://mailmasters.app/ (hesap.js `GAME_URLS`).
Merkez › Mastertool › Kullanıcılar: "Oyunlar" süzgecinde Mail Masters kullananlar; destek talebi etiketi `Mail Masters`.

## 4. DNS

Cloudflare › mailmasters.app › DNS: `CNAME @ → <tünel-id>.cfargotunnel.com` (Proxied) ve `CNAME www → aynı` (Proxied).
