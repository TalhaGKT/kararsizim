import json
import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from accounts.ratelimit import LIMIT_MESSAGE, LIMITS, is_limited, record_hit

from .forms import PollForm
from .models import MAX_OPTIONS, MIN_OPTIONS, Poll, Report, Vote
from .voting import (
    ensure_voter_cookie,
    prepare_cards,
    previous_entries,
    read_voter_token,
    set_voter_cookie,
    vote_results,
)

POLLS_PER_PAGE = 10


def render_card_list(request, template, polls, **context):
    page = Paginator(polls.for_cards(), POLLS_PER_PAGE).get_page(request.GET.get("sayfa"))
    page.object_list = prepare_cards(list(page.object_list), request)
    context |= {"page": page, "report_reasons": Report.Reason.choices}
    response = render(request, template, context)
    return ensure_voter_cookie(request, response)


@require_GET
def home(request):
    polls = Poll.objects.visible()
    is_popular = request.GET.get("sirala") == "populer"
    if is_popular:
        polls = polls.popular()
    return render_card_list(request, "polls/home.html", polls, is_popular=is_popular)


@login_required
@require_GET
def my_polls(request):
    """Tek istisna: sahibi gizlenen anketini de burada görür."""
    return render_card_list(request, "polls/my_polls.html", request.user.polls.all())


@require_GET
def poll_detail(request, poll_id):
    poll = get_object_or_404(Poll.objects.visible().for_cards(), pk=poll_id)
    prepare_cards([poll], request)
    context = {"poll": poll, "report_reasons": Report.Reason.choices}
    return ensure_voter_cookie(request, render(request, "polls/detail.html", context))


@login_required
@require_http_methods(["GET", "POST"])
def poll_create(request):
    form = PollForm(request.POST or None)
    if form.is_valid():
        if is_limited(request, "poll"):
            form.add_error(None, f"Bir günde en fazla {LIMITS['poll'][0]} anket açabilirsin. Yarın tekrar dene.")
        else:
            poll = form.save_for(request.user)
            record_hit(request, "poll")
            return redirect(poll)
    return render(
        request,
        "polls/create.html",
        {"form": form, "min_options": MIN_OPTIONS, "max_options": MAX_OPTIONS},
    )


def requested_option(request, poll):
    """İstek gövdesindeki seçenek; geçersizse veya başka bir ankete aitse None."""
    try:
        option_id = json.loads(request.body)["option_id"]
    except (ValueError, KeyError, TypeError):
        return None
    if type(option_id) is not int:
        return None
    return poll.options.filter(pk=option_id).first()


def results_payload(poll, voted_option_id):
    options = list(poll.options.with_votes())
    return {
        "voted_option_id": voted_option_id,
        "total_votes": vote_results(options),
        "options": [
            {"id": option.pk, "votes": option.vote_count, "percent": option.percent}
            for option in options
        ],
    }


@require_POST
def poll_vote(request, poll_id):
    poll = Poll.objects.visible().filter(pk=poll_id).first()
    if poll is None:
        return JsonResponse({"error": "Bu anket artık yok."}, status=404)
    option = requested_option(request, poll)
    if option is None:
        return JsonResponse({"error": "Geçersiz seçenek."}, status=400)

    token = read_voter_token(request) or uuid.uuid4()
    previous = previous_entries(Vote, request.user, token).filter(poll=poll)
    if not previous.exists():
        if is_limited(request, "vote"):
            return JsonResponse({"error": LIMIT_MESSAGE}, status=429)
        try:
            with transaction.atomic():
                Vote.objects.create(
                    poll=poll,
                    option=option,
                    user=request.user if request.user.is_authenticated else None,
                    voter_token=token,
                )
        except IntegrityError:
            pass  # Aynı anda gelen başka bir istek önce kaydedildi; aşağıda 409 döner.
        else:
            record_hit(request, "vote")
            response = JsonResponse(results_payload(poll, option.pk))
            set_voter_cookie(response, token)
            return response

    vote = previous.first()
    if vote is None:  # Anket tam bu sırada silindi.
        return JsonResponse({"error": "Bu anket artık yok."}, status=404)
    payload = results_payload(poll, vote.option_id)
    return JsonResponse({"error": "Zaten oy kullandın.", **payload}, status=409)


@require_POST
def poll_delete(request, poll_id):
    if not request.user.is_authenticated:
        # login_required kullanılmaz: girişten sonra bu adrese GET ile dönmek 405 verirdi.
        return redirect("accounts:login")
    get_object_or_404(request.user.polls, pk=poll_id).delete()
    messages.success(request, "Anketin silindi.")
    return redirect("polls:mine")


@require_POST
def poll_report(request, poll_id):
    poll = get_object_or_404(Poll.objects.visible(), pk=poll_id)
    response = redirect(poll)
    reason = request.POST.get("reason")
    token = read_voter_token(request) or uuid.uuid4()
    if poll.author_id == request.user.pk:
        messages.error(request, "Kendi anketini şikâyet edemezsin, istersen silebilirsin.")
    elif reason not in Report.Reason.values:
        messages.error(request, "Şikâyet nedenini seçmelisin.")
    elif previous_entries(Report, request.user, token).filter(poll=poll).exists():
        messages.info(request, "Bu anketi zaten şikâyet ettin.")
    elif is_limited(request, "report"):
        messages.error(request, LIMIT_MESSAGE)
    else:
        try:
            with transaction.atomic():
                Report.objects.create(
                    poll=poll,
                    reason=reason,
                    user=request.user if request.user.is_authenticated else None,
                    voter_token=token,
                )
        except IntegrityError:  # Çift tıklama: diğer istek önce kaydedildi.
            messages.info(request, "Bu anketi zaten şikâyet ettin.")
        else:
            record_hit(request, "report")
            messages.success(request, "Teşekkürler, şikâyetin yöneticiye iletildi.")
            set_voter_cookie(response, token)
    return response
