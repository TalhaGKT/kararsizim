from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from .forms import PollForm
from .models import MAX_OPTIONS, MIN_OPTIONS, Poll

POLLS_PER_PAGE = 10


@require_GET
def home(request):
    paginator = Paginator(Poll.objects.visible().for_cards(), POLLS_PER_PAGE)
    page = paginator.get_page(request.GET.get("sayfa"))
    return render(request, "polls/home.html", {"page": page})


@require_GET
def poll_detail(request, poll_id):
    poll = get_object_or_404(Poll.objects.visible().for_cards(), pk=poll_id)
    return render(request, "polls/detail.html", {"poll": poll})


@login_required
@require_http_methods(["GET", "POST"])
def poll_create(request):
    form = PollForm(request.POST or None)
    if form.is_valid():
        return redirect(form.save_for(request.user))
    return render(
        request,
        "polls/create.html",
        {"form": form, "min_options": MIN_OPTIONS, "max_options": MAX_OPTIONS},
    )
