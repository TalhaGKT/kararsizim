"""Oylama kuralları: tarayıcıyı tanıma, önceki oyu bulma, sonuçları hazırlama."""
import uuid

from django.conf import settings
from django.db.models import Q

from .models import Vote

COOKIE_NAME = "voter_token"
COOKIE_AGE = 60 * 60 * 24 * 365


def read_voter_token(request):
    """İmzalı çerezdeki tarayıcı numarası; çerez yoksa veya bozuksa None."""
    value = request.get_signed_cookie(COOKIE_NAME, default=None, max_age=COOKIE_AGE)
    try:
        return uuid.UUID(value) if value else None
    except ValueError:
        return None


def set_voter_cookie(response, token):
    response.set_signed_cookie(
        COOKIE_NAME,
        str(token),
        max_age=COOKIE_AGE,
        httponly=True,
        samesite="Lax",
        secure=settings.SESSION_COOKIE_SECURE,
    )


def ensure_voter_cookie(request, response):
    """Çerez oydan önce, sayfa açılırken verilir; yoksa çift tıklama iki ayrı tarayıcı sayılırdı."""
    if read_voter_token(request) is None:
        set_voter_cookie(response, uuid.uuid4())
    return response


def previous_votes(user, token):
    """Bu kişinin tekrar oy vermesini engelleyen oylar."""
    if user.is_authenticated:
        return Vote.objects.filter(Q(user=user) | Q(voter_token=token, user__isnull=True))
    if token is None:
        return Vote.objects.none()
    return Vote.objects.filter(voter_token=token)


def vote_results(options):
    """Oy sayıları eklenmiş (with_votes) seçeneklerden toplamı ve yüzdeleri hesaplar."""
    total = sum(option.vote_count for option in options)
    for option in options:
        option.percent = round(100 * option.vote_count / total) if total else 0
    return total


def prepare_cards(polls, request):
    """Kart şablonunun kullandığı oy bilgilerini anketlere ekler."""
    votes = previous_votes(request.user, read_voter_token(request)).filter(poll__in=polls)
    voted_options = dict(votes.values_list("poll_id", "option_id"))
    for poll in polls:
        poll.total_votes = vote_results(poll.options.all())
        poll.voted_option_id = voted_options.get(poll.pk)
        poll.can_vote = poll.voted_option_id is None and not poll.is_hidden
        poll.can_delete = poll.author_id == request.user.pk
        poll.show_results = not poll.can_vote or poll.can_delete
    return polls
