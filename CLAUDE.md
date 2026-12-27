# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

# Kararsızım — Proje Rehberi

Bu dosya projenin tek referans kaynağıdır. Her oturumda önce bunu oku.

## 0. Çalışma Kuralları (Claude Code için)

- **Fazları sırayla yap.** Sadece istenen fazı uygula, sonraki fazın özelliklerini ekleme.
- Faza başlamadan önce kısa bir plan göster ve onay bekle.
- Her fazın sonunda testleri çalıştır (`uv run python manage.py test`), kabul kriterlerini tek tek kontrol et, ne yaptığını ve benim elle yapmam gerekenleri Türkçe özetle.
- Bu bir **prototip**. Gereksiz soyutlama, yeni servis veya kütüphane ekleme. Bu dosyada olmayan bir bağımlılık gerekiyorsa önce sor.
- Kod (değişken, fonksiyon, model adları) İngilizce; arayüz metinleri ve hata mesajları Türkçe olacak.
- Gizli bilgileri (şifre, anahtar, bağlantı adresi) koda veya git'e yazma.
- Kurulum ve deployment adımlarında güncel resmi dokümantasyonu esas al.
- Faz tamamlanınca "Durum" bölümündeki (en altta) kutuyu işaretle.

### Komutlar

```powershell
uv sync                                        # bağımlılıkları kur
uv run python manage.py runserver              # http://127.0.0.1:8000/
uv run python manage.py makemigrations
uv run python manage.py migrate                # .env'deki DATABASE_URL'e uygulanır; doluysa Supabase'dir
uv run python manage.py test                   # tüm testler
uv run python manage.py test accounts.tests.UserModelTests.test_login_uses_email   # tek test
```

Lint aracı ve build adımı yoktur. İlk kurulum (`.env` oluşturma) README.md'dedir.

### Koddan hemen anlaşılmayan noktalar

- `config/settings.py` `.env`'i kendisi yükler. `SECRET_KEY` yoksa uygulama (testler dahil) açılmaz; `DEBUG` verilmezse `False` sayılır.
- Veritabanını `settings.py` seçer: `manage.py test` her zaman SQLite, aksi halde `DATABASE_URL` doluysa PostgreSQL, boşsa `db.sqlite3`. Testler PostgreSQL'e özgü davranışı yakalamaz.
- `User.save()` e-posta ve kullanıcı adını küçük harfe çevirir; `bulk_create` ve `QuerySet.update()` bunu atlar. Kullanıcı adı doğrulayıcısı ise yalnızca küçük harf kabul eder, bu yüzden formlar değeri `clean_<alan>` içinde, doğrulamadan **önce** küçültür (`accounts/forms.py`).
- Giriş e-postası büyük/küçük harfe duyarlı aranır; `LoginForm` onu küçültür. `/yonetim/` girişi Django'nun kendi formunu kullanır, orada e-posta küçük harfle yazılmalıdır.
- Yerel `.env` canlı Supabase'i gösterebilir. Elle deneme yaparken ortamda `DATABASE_URL` boş verilirse (`DATABASE_URL= ` / `$env:DATABASE_URL=' '`) SQLite kullanılır.
- `asgi.py` bilerek yoktur: Vercel giriş noktasını `WSGI_APPLICATION` ayarından bulur.
- Herkese açık her sorgu `Poll.objects.visible()` ile başlar, yoksa gizlenen anketler sızar (tek istisna, sahibinin gördüğü `/anketlerim/`); kart basan sayfalar `for_cards()` ile N+1 sorguyu önler.
- Seçenekler formda aynı `option` adıyla gönderilir; doğrulamaları Django alanı olarak değil `PollForm.clean()` içindedir.
- Yönetici kendi hesabını panelden silemez (`accounts/admin.py`); yayınlanmış anket panelden de düzenlenemez, yalnızca gizlenir veya silinir.
- Oylama kuralları `polls/voting.py` içindedir. Kart şablonu `prepare_cards()`'ın eklediği alanları (`can_vote`, `show_results`, `total_votes`) bekler; kart basan her yeni sayfa onu çağırmalı ve yanıtı `ensure_voter_cookie()` ile döndürmelidir.
- Hız sınırları `accounts/ratelimit.py` içindeki `LIMITS`'tedir ve veritabanında sayılır. Ziyaretçi adresi `CLIENT_IP_HEADER` ayarından okunur; canlıda Vercel'in yazdığı `X-Real-IP`'dir, site başka bir yere taşınırsa bu ayar gözden geçirilmelidir.
- `templates/privacy.html` sitenin tuttuğu verileri, çerezleri ve dış hizmetleri tek tek sayar; bunlardan biri değişirse metin de güncellenir.
- `check --deploy` iki uyarı verir (W004 HSTS, W008 HTTPS yönlendirmesi); ikisini de Vercel sağladığı için ayar eklenmedi.
- `500.html` bağlamsız basılır (`request`, `user` yok); şablonunda bunlara güvenme.
- `main`'e push canlıya yayınlar ama migration çalıştırmaz: yeni migration varsa **önce** Supabase'e uygulanır, sonra push edilir.
- Şablonlar uygulama klasörlerinde değil, kökteki `templates/<uygulama>/` altındadır.

## 1. Ürün Özeti

**Kararsızım**, kararsız kalan kullanıcıların diğer insanlara anketle danıştığı bir web uygulamasıdır.
Örnek: "Bugün sinemaya mı gitsem, restorana mı?"

- Her ankette en az **2**, en fazla **5** seçenek vardır.
- Takip / arkadaşlık sistemi **yoktur**. Tüm anketler herkese açıktır.
- Üye olmadan anketler görüntülenebilir ve oylanabilir.
- Anket oluşturmak için üyelik zorunludur.
- Anketlerde **kullanıcı adı** görünür. **E-posta hiçbir sayfada, API yanıtında veya HTML kaynağında görünmez.** (Yalnızca yöneticinin gördüğü `/yonetim/` hariç.)

### Yetkiler

| İşlem | Ziyaretçi | Üye |
|---|---|---|
| Anketleri görme | ✅ | ✅ |
| Oy kullanma | ✅ | ✅ |
| Anket oluşturma | ❌ (giriş sayfasına yönlendir) | ✅ |
| Kendi anketini silme | ❌ | ✅ |

### Prototip kapsamı dışında
(Şikâyet ve hız sınırı Faz 5A'da eklendi.)
Takip, yorum, beğeni, bildirim, mesajlaşma, resim yükleme, sosyal medya ile giriş, e-posta doğrulama, parola sıfırlama, mobil uygulama.

## 2. Teknoloji

| Katman | Seçim |
|---|---|
| Dil | Python 3.12 |
| Framework | Django 5.2 LTS (son yama sürümü) |
| Veritabanı | Supabase (yalnızca PostgreSQL olarak) |
| Kimlik doğrulama | Django'nun kendi auth sistemi (**Supabase Auth kullanılmayacak**) |
| Frontend | Django Templates + sade HTML, CSS, JavaScript (framework ve build adımı yok) |
| Deployment | Vercel |
| Paketler | `Django`, `psycopg[binary]`, `python-dotenv` |
| Paket yönetimi | uv (`pyproject.toml` + `uv.lock`; `requirements.txt` yok) |

## 3. Klasör Yapısı

```
kararsizim/
├── CLAUDE.md
├── manage.py
├── pyproject.toml
├── uv.lock
├── .python-version        # 3.12
├── .env.example
├── .gitignore             # .env*, !.env.example, db.sqlite3, __pycache__, .venv, staticfiles
├── vercel.json
├── config/                # settings.py, urls.py, wsgi.py
├── accounts/              # kullanıcı modeli, kayıt, giriş, çıkış
├── polls/                 # anket, seçenek, oy
├── templates/             # base.html, accounts/, polls/, 404.html, 500.html
└── static/                # css/style.css, js/vote.js, js/poll_form.js, js/copy_link.js, img/*.svg (özgün çizimler)
```

## 4. Veri Modeli

> **Önemli:** Özel kullanıcı modeli **ilk migration'dan önce** tanımlanmalı ve `AUTH_USER_MODEL = "accounts.User"` ayarlanmalı.

### accounts.User (`AbstractUser`'dan türer)
| Alan | Kural |
|---|---|
| `email` | zorunlu, benzersiz, küçük harfe çevrilerek saklanır |
| `username` | zorunlu, benzersiz, 3–20 karakter, yalnızca `a-z 0-9 _` (girilen değer küçük harfe çevrilir) |
| `password` | Django hash'ler, en az 8 karakter, Django parola doğrulayıcıları açık |

- `USERNAME_FIELD = "email"`, `REQUIRED_FIELDS = ["username"]` (giriş e-posta + parola ile).
- Ayrılmış adlar alınamaz: `admin`, `root`, `kararsizim`, `destek`, `moderator`, `moderasyon`, `yonetici`, `yonetim`, `sistem`, `support`, `info` (`accounts/forms.py`).
- Kayıtlı e-postayla kayıt denenirse bu açıkça söylenir; girişte ise e-postanın mı parolanın mı yanlış olduğu söylenmez.
- Oturum 2 hafta açık kalır (Django varsayılanı), "Beni hatırla" kutusu yoktur.

### polls.Poll
| Alan | Tip |
|---|---|
| `author` | FK → User, `CASCADE` |
| `question` | CharField, 5–200 karakter |
| `created_at` | otomatik, indeksli |
| `is_hidden` | bool, varsayılan `False` (yönetici uygunsuz anketi gizler) |

### polls.Option
| Alan | Tip |
|---|---|
| `poll` | FK → Poll, `CASCADE`, `related_name="options"` |
| `text` | CharField, 1–80 karakter |
| `position` | 1–5 |

### polls.Vote
| Alan | Tip |
|---|---|
| `poll` | FK → Poll, `CASCADE` |
| `option` | FK → Option, `CASCADE` |
| `user` | FK → User, boş olabilir, `CASCADE` |
| `voter_token` | UUID, zorunlu |
| `created_at` | otomatik |

Koşullu benzersizlik kısıtları:
- `(poll, user)` — `user` boş değilken
- `(poll, voter_token)` — `user` boşken

## 5. İş Kuralları

### Anket
- 2–5 seçenek. Bu kural **hem sunucuda hem arayüzde** kontrol edilir; asıl güvence sunucudur.
- Boş seçenekler sayılmaz; baştaki ve sondaki boşluklar temizlenir; aynı seçenek iki kez girilemez (büyük/küçük harf farkı sayılmaz).
- Anket ve seçenekleri tek bir `transaction.atomic()` içinde kaydedilir.
- Yayınlanan anket **düzenlenemez** (oyların anlamı değişmesin), yalnızca sahibi silebilir.
- Silme POST ile ve onay sorularak yapılır.
- Gizlenen anketi sahibi yalnızca "Anketlerim" sayfasında "Gizlendi" etiketiyle görür ve silebilir.

### Oylama
- Her anket için bir kişi **bir oy** kullanır; oy değiştirilemez.
- Oy iki adımda verilir: önce seçenek işaretlenir, sonra "Oy ver" butonuyla onaylanır (akışta ve detayda aynı).
- Her tarayıcıya imzalı bir çerezde rastgele `voter_token` verilir (HttpOnly, SameSite=Lax, production'da Secure, 1 yıl).
- Ziyaretçi: bu token ile ankette herhangi bir oy varsa tekrar oy veremez.
- Üye: kendi hesabıyla veya bu token ile *üyeliksiz* verilmiş bir oy varsa tekrar oy veremez.
- Seçilen seçeneğin o ankete ait olduğu doğrulanır.
- Eşzamanlı çift tıklamada `IntegrityError` yakalanır ve "Zaten oy kullandın" döner.
- Toplam oy sayısı herkese açıktır. Seçeneklerin oy sayısı ve yüzdesi **oy verdikten sonra** görünür; anket sahibi oy vermeden de görebilir.
- Kullanıcı kendi anketine oy verebilir.
- Bilinen sınır: çerezi silen ziyaretçi tekrar oy verebilir. Prototip için kabul edildi.

### Hız sınırı
| İşlem | Sınır | Kime göre |
|---|---|---|
| Anket açma | günde 10 (silinenler de sayılır) | üye |
| Oy | 10 dakikada 60 | internet bağlantısı |
| Kayıt | saatte 10 | internet bağlantısı |
| Hatalı giriş (`/giris/` ve `/yonetim/`) | 10 dakikada 20 | internet bağlantısı |
| Şikâyet | saatte 20 | internet bağlantısı |

IP adresi açık saklanmaz; `SECRET_KEY` ile özeti tutulur ve bir günden eski kayıtlar sonraki işlemde silinir.

### Şikâyet
- Üye ve ziyaretçi şikâyet edebilir; bir kişi aynı anketi bir kez şikâyet eder, kendi anketini edemez.
- Şikâyet anketi kendiliğinden gizlemez; yönetici panelden gizler veya "incelendi" olarak kapatır.

## 6. Sayfalar ve URL'ler

| URL | Yöntem | Açıklama | Erişim |
|---|---|---|---|
| `/` | GET | Anket akışı, en yeni üstte, sayfa başı 10 | Herkes |
| `/?sirala=populer` | GET | En çok oy alanlar (tüm zamanlar; eşitlikte yeni olan üstte) | Herkes |
| `/anket/<id>/` | GET | Anket detayı | Herkes |
| `/anket/<id>/oy/` | POST | Oy ver (JSON) | Herkes |
| `/anket/yeni/` | GET, POST | Anket oluştur | Üye |
| `/anket/<id>/sil/` | POST | Anketi sil | Sahibi |
| `/anket/<id>/sikayet/` | POST | Anketi şikâyet et | Herkes (sahibi hariç) |
| `/anketlerim/` | GET | Kendi anketlerim | Üye |
| `/kayit/` | GET, POST | Kayıt (kullanıcı adı, e-posta, parola, parola tekrar) | Ziyaretçi |
| `/giris/` | GET, POST | Giriş | Ziyaretçi |
| `/cikis/` | POST | Çıkış | Üye |
| `/gizlilik/` | GET | Gizlilik ve aydınlatma metni | Herkes |
| `/yonetim/` | — | Django admin | Yönetici |

Gizlenmiş anketler herkese açık sayfalarda listelenmez; detay ve oy adresleri 404 döner.

### Oy API'si
İstek: `POST /anket/12/oy/`, gövde `{"option_id": 34}`, başlıkta `X-CSRFToken`.

Başarılı yanıt (200):
```json
{
  "voted_option_id": 34,
  "total_votes": 25,
  "options": [
    {"id": 34, "votes": 15, "percent": 60},
    {"id": 35, "votes": 10, "percent": 40}
  ]
}
```
Hatalar: `400` geçersiz seçenek, `404` anket yok, `409` zaten oy verilmiş (güncel sonuçlarla birlikte), `429` hız sınırı.

## 7. Arayüz Tasarımı

Hedef kitle gençler: açık arka plan, canlı renkler, temiz ve ferah görünüm. **Mobil öncelikli.**

```css
:root {
  --bg: #FAFAFF;
  --surface: #FFFFFF;
  --text: #1E1B2E;
  --muted: #625D78;
  --primary: #6D28D9;   /* mor: ana butonlar, beyaz yazı */
  --coral: #FF5C7A;
  --sun: #FFC93C;
  --mint: #2DD4A7;
  --sky: #38BDF8;
  --radius: 18px;
  --shadow: 0 6px 24px rgba(61, 36, 120, .08);
}
```

- 5 seçeneğin her biri sırayla ayrı renk alır: mor, mercan, sarı, nane, gök mavisi. Zeminde rengin açık tonu kullanılır, yazı her zaman koyu ve okunaklı kalır.
- Font: **Plus Jakarta Sans** (Google Fonts, Türkçe karakter destekli), yedek `system-ui`.
- Yuvarlak köşeli kartlar, hafif gölge, hap şeklinde butonlar.
- Hafif hareket: butonda basılma efekti, sonuç çubuklarının dolma animasyonu. `prefers-reduced-motion` açıksa animasyon yok.
- Üst menü: logo "Kararsızım 🤔", "Anket Oluştur" butonu, giriş/kayıt veya kullanıcı adı.
- Anket kartı: `@kullaniciadi` · ne kadar önce · soru · seçenek butonları · toplam oy · "Bağlantıyı kopyala".
- Anket formu: 2 seçenek alanıyla açılır; "+ Seçenek ekle" 5'te devre dışı kalır; 2'nin altına silinemez.
- Boş durum: "Henüz anket yok. İlk kararsız sen ol!"
- Erişilebilirlik: klavyeyle kullanılabilir, görünür odak halkası, yeterli kontrast, form etiketleri.
- Seçilen oy yalnızca renkle değil ✓ işaretiyle de belirtilir.

## 8. Güvenlik

- CSRF koruması hiçbir yerde kapatılmayacak (`@csrf_exempt` yok).
- Kullanıcı girdisi şablonlarda `|safe` ile basılmayacak; JavaScript'te `innerHTML` yerine `textContent` kullanılacak.
- Production'da: `DEBUG=False`, güvenli çerezler, `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`.
- `SECRET_KEY`, `DATABASE_URL` yalnızca ortam değişkeninden okunur.
- **Supabase Data API:** Django tabloları `public` şemasında oluşur ve Data API açıksa dışarıdan erişilebilir hale gelebilir. Data API kapatılmalı **veya** tüm tablolarda RLS açılmalı. Karar: Data API kapatılacak. (Faz 0'da bana hatırlat ve adımları anlat.)

## 9. Ortam Değişkenleri ve Altyapı

`.env.example`:
```
SECRET_KEY=buraya-uzun-rastgele-bir-deger
DEBUG=True
DATABASE_URL=
ALLOWED_HOSTS=localhost,127.0.0.1
CSRF_TRUSTED_ORIGINS=
```

### Supabase bağlantısı
| Nerede | Bağlantı türü | Port |
|---|---|---|
| Kendi bilgisayarım (migration dahil) | Session pooler | 5432 |
| Vercel | Transaction pooler | 6543 |

Transaction modu prepared statement desteklemediği için:
```python
DATABASES["default"]["CONN_MAX_AGE"] = 0
DATABASES["default"]["DISABLE_SERVER_SIDE_CURSORS"] = True
DATABASES["default"]["OPTIONS"] = {"prepare_threshold": None, "sslmode": "require"}
```
`DATABASE_URL` boşsa yerelde SQLite kullanılır. Testler her zaman SQLite ile çalışır. Adresteki parola URL-encode edilmiş olabilir; ayrıştırırken `unquote` uygula.

### Vercel
- Vercel, `manage.py` üzerinden Django'yu otomatik tanır; eski tip `builds` / `routes` yapılandırması veya `build_files.sh` **ekleme**.
- `STATIC_URL = "/static/"`, `STATICFILES_DIRS = [BASE_DIR / "static"]`, `STATIC_ROOT = BASE_DIR / "staticfiles"`. `collectstatic` Vercel tarafından otomatik çalışır.
- `vercel.json` yalnızca bölge için: `{"regions": ["fra1"]}` (Supabase projesi de Frankfurt'ta açılmalı).
- Production `ALLOWED_HOSTS` içinde `.vercel.app`, `CSRF_TRUSTED_ORIGINS` içinde tam site adresi (`https://...`) olmalı.
- Migration'lar build sırasında değil, yerelden elle çalıştırılır.

### Yerelleştirme
`LANGUAGE_CODE = "tr"`, `TIME_ZONE = "Europe/Istanbul"`, `USE_TZ = True`.

---

## 10. Fazlar

### Faz 0 — İskelet ve ilk yayın
**Yapılacaklar:** Django projesi, `accounts` ve `polls` uygulamaları, özel User modeli, ayarlar, `.env.example`, `.gitignore`, `base.html`, renk değişkenleri, basit ana sayfa, Supabase bağlantısı, Vercel'e ilk deploy, README (kurulum adımları).

**Kabul kriterleri:**
- [x] `runserver` ile ana sayfa açılıyor
- [x] Migration'lar Supabase'e uygulandı
- [x] Vercel adresinde sayfa CSS ile birlikte açılıyor
- [x] Supabase Data API kapalı veya RLS açık

**Prompt:**
> CLAUDE.md dosyasını oku ve yalnızca Faz 0'ı uygula. Önce planını göster. Supabase ve Vercel panellerinde benim yapmam gerekenleri adım adım anlat.

### Faz 1 — Üyelik
**Yapılacaklar:** kayıt, giriş, çıkış, form doğrulamaları, Türkçe hata mesajları, menünün oturuma göre değişmesi, testler.

**Kabul kriterleri:**
- [x] Kullanıcı adı + e-posta + parola ile kayıt olunuyor ve otomatik giriş yapılıyor
- [x] Aynı e-posta veya kullanıcı adı (büyük/küçük harf farkıyla bile) ikinci kez alınamıyor
- [x] E-posta hiçbir sayfada görünmüyor

**Prompt:**
> CLAUDE.md'ye göre Faz 1'i (üyelik) uygula. Testleri yaz ve çalıştır.

### Faz 2 — Anket oluşturma ve listeleme
**Yapılacaklar:** Poll ve Option modelleri, oluşturma formu (`poll_form.js`), ana akış, detay sayfası, sayfalama, admin'de anket gizleme.

**Kabul kriterleri:**
- [x] 1 veya 6 seçenekli anket sunucu tarafından reddediliyor
- [x] Ziyaretçi `/anket/yeni/` adresinde girişe yönlendiriliyor, girişten sonra forma dönüyor
- [x] Akışta soru, seçenekler, kullanıcı adı ve tarih görünüyor

**Prompt:**
> CLAUDE.md'ye göre Faz 2'yi uygula. Seçenek sayısı kuralı için test yaz.

### Faz 3 — Oylama
**Yapılacaklar:** Vote modeli, `voter_token` çerezi, oy API'si, `vote.js` ile sayfa yenilenmeden oy verme ve sonuç çubukları.

**Kabul kriterleri:**
- [x] Üye olmadan oy verilebiliyor
- [x] Aynı kişi ikinci kez oy veremiyor (çıkış yaparak da)
- [x] Başka ankete ait seçenek reddediliyor
- [x] Sayfa yenilendiğinde oy ve sonuçlar korunuyor

**Prompt:**
> CLAUDE.md'ye göre Faz 3'ü uygula. Bölüm 5'teki oylama kurallarının her biri için test yaz.

### Faz 4 — Cilalama ve yayın
**Yapılacaklar:** "Anketlerim", anket silme, popüler sıralama, bağlantı kopyalama, boş durumlar, 404/500 sayfaları, mobil kontrol, N+1 sorgu kontrolü (`select_related`, `prefetch_related`, `annotate`), production ayarları.

**Kabul kriterleri:**
- [x] 360 px genişlikte yatay kaydırma yok
- [x] Başkasının anketi silinemiyor
- [x] `python manage.py check --deploy` çıktısı gözden geçirildi
- [x] Production'da uçtan uca deneme başarılı: kayıt → anket → gizli sekmede oy

**Prompt:**
> CLAUDE.md'ye göre Faz 4'ü uygula ve yayına hazırlık kontrolü yap.

### Faz 5 — Duyuru öncesi eksikler
- **5A:** hız sınırlama ve şikâyet
- **5B:** parola sıfırlama (ertelendi; e-posta servisi seçilecek)
- **5C:** gizlilik metni (KVKK)

> Not: Site geniş kitleye duyurulmadan önce üçü de tamamlanmalı.

### Sonraki fikirler (şimdilik yapma)
Anket süresi, kategoriler, arama, e-posta doğrulama, yorumlar, paylaşım görselleri.

## Durum
- [x] Faz 0
- [x] Faz 1
- [x] Faz 2
- [x] Faz 3
- [x] Faz 4
- [x] Faz 5A
- [ ] Faz 5B
- [x] Faz 5C
