# Robot makine API'si (`/api/robot/v1`)

Fabrikada gezen robotun (ROBODİ) 3B yazıcıların durumunu HEPGO'dan okuduğu uçlar. Bu belge iki taraf arasındaki
sözleşmedir: şema, hata kodları, anahtar yönetimi ve henüz AÇILMAMIŞ yazma uçlarının tasarımı. Uçları değiştiren
bu dosyayı da günceller.

Kod: `app/routers/robot.py` (uçlar), `app/robotkeys.py` (anahtar deposu), `tests/test_robot_api.py`.

## 1. İlkeler

- **Salt okunur.** Aşama 1'de yalnız `GET` vardır; robot HEPGO'da hiçbir şeyi değiştiremez.
- **Kimlik kullanıcı oturumu değil, makine anahtarıdır.** `Authorization: Bearer <anahtar>`. Oturum çerezi bu
  uçları açmaz; robot anahtarı da başka hiçbir uçta (`/api/printers`, `/api/orders`, `/ws/agent` …) geçmez.
- **Ağ bilgisi dönmez.** Yanıtlarda IP, MAC, donanım kimliği, erişim kodu yoktur; anahtar sızsa da ağ haritası vermez.
- **Sürümlü yol.** Geriye uyumsuz değişiklik `/api/robot/v2` olarak açılır; `v1`'e yalnız alan EKLENİR
  (istemci tanımadığı alanı yok saymalıdır).

## 2. Kimlik ve hata kodları

| Durum | Anlamı |
|---|---|
| `200` | Tamam. `Cache-Control: no-store`. |
| `401` | `Authorization` başlığı yok, biçimi `Bearer` değil ya da anahtar geçersiz / iptal edilmiş. `WWW-Authenticate: Bearer` döner. |
| `403` | Anahtar geçerli ama kapsamı yetmiyor (örn. `robot:write` isteyen bir uç). |
| `404` / `405` | Böyle bir uç / yöntem yok (yazma uçları kapalıdır). |

Hata gövdesi: `{"detail": "<açıklama>"}`. Anahtar yalnız başlıktan okunur; sorgu dizgisinde (`?token=`) kabul edilmez.

Kapsamlar: `robot:read` (Aşama 1). `robot:write` tanımlı DEĞİLDİR (bkz. §6).

## 3. Uçlar

Yoklama: yazıcılar sunucuda ~10 sn'de bir yoklanır; robot **en sık `poll_seconds` (15) saniyede bir** sormalıdır.
Zamanlar açık ofsetli ISO-8601'dir (`2026-11-29T11:39:02+03:00`).

### `GET /api/robot/v1/printers`

Tüm yazıcılar, ada göre sıralı (1, 2, … 10, 11).

```json
{
  "generated_at": "2026-11-29T11:39:02+03:00",
  "poll_seconds": 15,
  "printers": [
    {
      "id": 12,
      "name": "12",
      "model": "K2 Plus",
      "state": "TAMAMLANDI",
      "state_since": "2026-11-29T11:21:40+03:00",
      "last_seen": "2026-11-29T11:38:55+03:00",
      "progress": 100.0,
      "file_name": "govde_ust_v4.gcode",
      "print_seconds": 15840,
      "mode": "URETIM",
      "rack": {"side": "L", "level": 2, "row": 5},
      "job": {
        "order_id": 318,
        "order_code": "SP-0121",
        "part_code": "govde_ust",
        "part_name": "GÖVDE ÜST",
        "part_state": "URETIMDE",
        "started_at": "2026-11-29T06:57:12+03:00",
        "printer_done_at": "2026-11-29T11:21:40+03:00"
      }
    }
  ]
}
```

| Alan | Tür | Açıklama |
|---|---|---|
| `id` | int | Yazıcının kalıcı kimliği. |
| `name` | string | Görünen ad (çoğunlukla raf numarası). |
| `model` | string \| null | |
| `state` | string | `HAZIR`, `YAZDIRIYOR`, `DURAKLADI`, `TAMAMLANDI`, `HATA`, `CEVRIMDISI`. Hiç yoklanmamış yazıcı `CEVRIMDISI`'dır. |
| `state_since` | zaman \| null | Bu duruma geçiş anı. `CEVRIMDISI`'da **null** (düşüş anı kaydedilmez; son temas `last_seen`). |
| `last_seen` | zaman \| null | Yazıcıdan son yanıt. |
| `progress` | sayı | 0–100. |
| `file_name` | string \| null | Yazıcının bildirdiği dosya. |
| `print_seconds` | int \| null | Baskının geçen süresi. |
| `mode` | string | `URETIM`, `BAKIM`, `ARGE`. `BAKIM` / `ARGE` yazıcısı üretim sırasında değildir; robot dokunmamalıdır. |
| `rack` | nesne \| null | `side`: `L` sol / `R` sağ raf; `level`: 1 alt / 2 üst; `row`: 1 = oda girişine en yakın. Yeri atanmamışsa null. |
| `job` | nesne \| null | HEPGO'da bu yazıcıya bağlı iş. Yazıcı HEPGO dışından başlatılmış bir dosya basıyorsa null. |
| `job.part_state` | string | `URETIMDE` (baskıda ya da tabladan alınmayı bekliyor), nadiren `HATA`. |
| `job.printer_done_at` | zaman \| null | Baskının bittiği an; doluysa parça tabladan alınmayı bekliyor. |

`CEVRIMDISI` iken `progress`, `file_name`, `print_seconds` **son bilinen** değerlerdir; güncel sayılmamalıdır.

### `GET /api/robot/v1/summary`

```json
{
  "generated_at": "2026-11-29T11:39:02+03:00",
  "poll_seconds": 15,
  "printers": {
    "total": 55,
    "by_state": {"HAZIR": 6, "YAZDIRIYOR": 38, "DURAKLADI": 0, "TAMAMLANDI": 7, "HATA": 1, "CEVRIMDISI": 3},
    "by_mode": {"URETIM": 51, "BAKIM": 3, "ARGE": 1},
    "done_waiting_pickup": 5
  },
  "parts": {"waiting": 257, "in_production": 36}
}
```

- `by_state` altı durumun tümünü içerir (0 dahil); toplamı `total`'dır. `by_mode` de öyle.
- `done_waiting_pickup`: durumu `TAMAMLANDI` olup HEPGO'da hâlâ bir işe bağlı yazıcı sayısı (tablası toplanacak).
- `parts.waiting`: yazıcı bekleyen parça; `parts.in_production`: yazıcıya gönderilmiş, depoya teslim edilmemiş parça.

## 4. Anahtar yönetimi

Program Ayarları › Entegrasyonlar › Yazıcılar › **Robot erişimi** (yalnız MASTER).

| Uç | İşlev |
|---|---|
| `GET /api/system/robot-access` | Durum: `key_set`, `scopes`, `created_at`, `last_used_at`, `base_path`, `poll_seconds`. Anahtar dönmez. |
| `POST /api/system/robot-access/genkey` | Yeni anahtar üretir, düz metni **bir kez** döndürür (`key`). Eski anahtar o an geçersiz olur. |
| `DELETE /api/system/robot-access` | Anahtarı iptal eder. |

- Anahtar `hgr_` önekli, 256 bit rastgeledir. Sunucuda yalnız SHA-256 özeti saklanır (`app_kv['robot_keys']`);
  veritabanı ya da yedeği ele geçse anahtar çıkarılamaz. Karşılaştırma sabit zamanlıdır.
- Üretim ve iptal denetim kaydına yazılır (anahtar yazılmaz). `last_used_at` en sık 60 sn'de bir güncellenir.
- Ajan anahtarlarından (`app/agentkeys.py`) ayrı depodadır: robot anahtarı fabrika ajanı kimliği vermez.
- Anahtar robotta `HEPGO_ROBOT_TOKEN` ortam değişkeninde durur; sohbet / mesaj kanalından gönderilmez.
  Sızdığından şüphelenilirse yeniden üretmek yeterlidir.

## 5. Robot tarafı için notlar

- `state == "TAMAMLANDI"` ve `mode == "URETIM"` → tablası toplanmayı bekleyen yazıcı; `job` doluysa hangi sipariş /
  parça olduğu bellidir.
- `HATA` / `DURAKLADI` yazıcıya insan bakmalıdır; `CEVRIMDISI` yazıcının gerçek durumu bilinmez.
- 401 alınırsa anahtar yenilenmiştir: yeniden denemeyi seyrelt, sahibine bildir. 5xx / ağ hatasında son veriyi
  "eski" say (`generated_at` ile yaşını ölç).

## 6. Aşama 2 — yazma uçları (TASARIM; AÇIK DEĞİL)

Robota kol takılıp tabla değiştirebildiğinde ele alınacak. Kodda uçları da `robot:write` kapsamı da yoktur;
açılması ayrı bir karar ve ayrı bir anahtar üretimi gerektirir.

**`POST /api/robot/v1/printers/{id}/bed-swapped`** — robot tablayı aldı, boş tabla taktı.
- Parça `URETIMDE` kalır; `order_parts`'a "robot topladı" zaman damgası ve `ROBOT_TOPLADI` olayı yazılır, yazıcı
  serbest kalır (`current_part_id` boşalır). Depoya teslim (`finish`) insanın işidir: parça sayımı ve kalite
  kontrolü robotun beyanına bağlanmaz.
- Koşul: yazıcı `TAMAMLANDI`, kip `URETIM`. Aynı istek yinelenirse aynı yanıt (idempotent).

**`POST /api/robot/v1/printers/{id}/start-next`** — sıradaki işi başlat.
- Reddedilir: kip `BAKIM` / `ARGE`; durum `TAMAMLANDI` / `HAZIR` dışında; yazıcı `CEVRIMDISI` ya da `last_seen` eski;
  bu yazıcı için yakın zamanda (örn. 10 dk) `bed-swapped` gelmemiş; aynı yazıcıda süren başka bir istek var.
- Gönderimden önce yazıcının kimliği (MAC) doğrulanır — yanlış yazıcıya iş gitmesin (insan akışındaki koruma).
- Hangi işin başlayacağına sunucu karar verir (üretim sırası); robot dosya / parça seçemez.
- Her çağrı ayrı bir "robot" kimliğiyle denetim kaydına yazılır.

Ortak: `robot:write` ayrı kapsamdır, `robot:read` anahtarı bu uçlarda 403 alır; uçlar bir ayar bayrağıyla
kapatılabilir olmalıdır (acil durdurma).
