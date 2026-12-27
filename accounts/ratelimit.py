"""Hız sınırları. Sayım veritabanındadır; Vercel'de istekler ortak bellek paylaşmaz."""
import ipaddress
from datetime import timedelta

from django.conf import settings
from django.utils import timezone
from django.utils.crypto import salted_hmac

from .models import RateLimitHit

LIMIT_MESSAGE = "Çok hızlı gidiyorsun, biraz sonra tekrar dene."
KEEP_FOR = timedelta(days=1)  # En uzun pencere kadar.

# İşlem: (en fazla kaç kez, hangi sürede)
LIMITS = {
    "poll": (10, timedelta(days=1)),
    "vote": (60, timedelta(minutes=10)),
    "signup": (10, timedelta(hours=1)),
    "login": (20, timedelta(minutes=10)),  # yalnızca hatalı girişler
    "report": (20, timedelta(hours=1)),
}
PER_USER = {"poll"}  # Diğerleri internet bağlantısı (IP) başına sayılır.


def client_network(request):
    """İsteğin geldiği adres. IPv6'da tek ev bir /64 bloğu alır, bu yüzden blok sayılır."""
    address = request.META.get(settings.CLIENT_IP_HEADER, "")
    try:
        ip = ipaddress.ip_address(address.strip())
    except ValueError:
        return "bilinmiyor"
    if ip.version == 6:
        return str(ipaddress.ip_network((ip, 64), strict=False))
    return str(ip)


def hit_key(request, action):
    """Adres açık saklanmaz; SECRET_KEY olmadan geri çözülemeyen özeti tutulur."""
    source = f"user:{request.user.pk}" if action in PER_USER else client_network(request)
    return salted_hmac("accounts.ratelimit", source, algorithm="sha256").hexdigest()


def is_limited(request, action):
    limit, window = LIMITS[action]
    hits = RateLimitHit.objects.filter(
        action=action, key=hit_key(request, action), created_at__gt=timezone.now() - window
    )
    return hits.count() >= limit


def record_hit(request, action):
    RateLimitHit.objects.filter(created_at__lt=timezone.now() - KEEP_FOR).delete()
    RateLimitHit.objects.create(action=action, key=hit_key(request, action))
