# Kararsızım 🤔

Kararsız kalanların diğer insanlara anketle danıştığı web uygulaması. Ürün kuralları ve fazlar: [CLAUDE.md](CLAUDE.md).

## Yerel kurulum

Gerekenler: [uv](https://docs.astral.sh/uv/) ve Python 3.12.

1. Bağımlılıkları kur:

   ```powershell
   uv sync
   ```

2. `.env.example` dosyasını `.env` adıyla kopyala:

   ```powershell
   Copy-Item .env.example .env
   ```

3. Rastgele bir anahtar üret ve `.env` içindeki `SECRET_KEY` değerine yaz:

   ```powershell
   uv run python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```

4. Veritabanını hazırla ve sunucuyu başlat:

   ```powershell
   uv run python manage.py migrate
   uv run python manage.py runserver
   ```

Site: <http://127.0.0.1:8000/>. `DATABASE_URL` boşsa yerel SQLite kullanılır.

## Komutlar

| İş | Komut |
|---|---|
| Testler (her zaman SQLite) | `uv run python manage.py test` |
| Yönetici oluştur (`/yonetim/`) | `uv run python manage.py createsuperuser` |

## Supabase

| Nerede | Bağlantı türü | Port |
|---|---|---|
| Kendi bilgisayarın (`.env`) | Session pooler | 5432 |
| Vercel | Transaction pooler | 6543 |

1. Supabase panelinde **Connect** düğmesinden Session pooler adresini kopyala.
2. `[YOUR-DATABASE-PASSWORD]` yerine parolanı yaz. Paroladaki özel karakterler URL-encode edilmiş olmalı.
3. Adresi `.env` içindeki `DATABASE_URL` değerine yapıştır ve `uv run python manage.py migrate` çalıştır.
4. Data API'nin kapalı olduğunu kontrol et. Uygulama onu kullanmaz.

Migration'lar Vercel'de çalışmaz; her model değişikliğinden sonra yerelden elle uygulanır.

## Vercel

Django otomatik tanınır, `collectstatic` build sırasında kendiliğinden çalışır. Gereken ortam değişkenleri:

| Değişken | Production değeri |
|---|---|
| `SECRET_KEY` | Yereldekinden farklı, rastgele bir değer |
| `DEBUG` | `False` |
| `DATABASE_URL` | Transaction pooler adresi (6543) |
| `ALLOWED_HOSTS` | `.vercel.app` |
| `CSRF_TRUSTED_ORIGINS` | Sitenin tam adresi (`https://...`) |
