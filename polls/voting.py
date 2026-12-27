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


def previous_entries(model, user, token):
    """Bu kişinin tekrar oy vermesini (Vote) veya şikâyet etmesini (Report) engelleyen kayıtlar."""
    if user.is_authenticated:
        return model.objects.filter(Q(user=user) | Q(voter_token=token, user__isnull=True))
    if token is None:
        return model.objects.none()
    return model.objects.filter(voter_token=token)


def vote_results(options):
    """Oy sayıları eklenmiş (with_votes) seçeneklerden toplamı ve yüzdeleri hesaplar."""
    total = sum(option.vote_count for option in options)
    for option in options:
        option.percent = round(100 * option.vote_count / total) if total else 0
    return total


def vote_note(user, vote):
    """Kişi bu oyu şu anki oturumuyla vermediyse neden oy veremediğini açıklar."""
    if vote is None or vote.user_id == user.pk:
        return ""
    if user.is_authenticated:
        return "Bu tarayıcıdan üye girişi yapılmadan oy verilmiş, bu yüzden tekrar oy veremezsin."
    return "Bu tarayıcıdan üye hesabıyla oy verilmiş, bu yüzden tekrar oy veremezsin."


def prepare_cards(polls, request):
    """Kart şablonunun kullandığı oy bilgilerini anketlere ekler."""
    votes = previous_entries(Vote, request.user, read_voter_token(request)).filter(poll__in=polls)
    votes_by_poll = {}
    for vote in votes:
        # Üyenin hem kendi oyu hem bu tarayıcının üyeliksiz oyu olabilir; kendi oyu önceliklidir.
        if vote.poll_id not in votes_by_poll or vote.user_id == request.user.pk:
            votes_by_poll[vote.poll_id] = vote
    for poll in polls:
        poll.total_votes = vote_results(poll.options.all())
        vote = votes_by_poll.get(poll.pk)
        poll.voted_option_id = vote.option_id if vote else None
        poll.vote_note = vote_note(request.user, vote)
        poll.can_vote = poll.voted_option_id is None and not poll.is_hidden
        poll.can_delete = poll.author_id == request.user.pk
        poll.show_results = not poll.can_vote or poll.can_delete
    return polls
