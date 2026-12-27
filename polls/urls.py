from django.urls import path

from . import views

app_name = "polls"

urlpatterns = [
    path("", views.home, name="home"),
    path("anket/yeni/", views.poll_create, name="create"),
    path("anket/<int:poll_id>/", views.poll_detail, name="detail"),
]
