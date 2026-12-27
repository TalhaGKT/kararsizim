from django.contrib import admin

from .models import Option, Poll, Report


class OptionInline(admin.TabularInline):
    model = Option
    fields = readonly_fields = ("position", "text")
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Poll)
class PollAdmin(admin.ModelAdmin):
    """Yayınlanan anket düzenlenmez; yönetici yalnızca gizler veya siler."""

    list_display = ("question", "author", "created_at", "is_hidden")
    list_filter = ("is_hidden", "created_at")
    list_select_related = ("author",)
    search_fields = ("question", "author__username")
    fields = ("question", "author", "created_at", "is_hidden")
    readonly_fields = ("question", "author", "created_at")
    inlines = [OptionInline]
    actions = ["hide_polls", "show_polls"]

    def has_add_permission(self, request):
        return False

    @admin.action(description="Seçili anketleri gizle", permissions=["change"])
    def hide_polls(self, request, queryset):
        self.message_user(request, f"{queryset.update(is_hidden=True)} anket gizlendi.")

    @admin.action(description="Seçili anketleri yeniden göster", permissions=["change"])
    def show_polls(self, request, queryset):
        self.message_user(request, f"{queryset.update(is_hidden=False)} anket yeniden gösterildi.")


@admin.register(Report)
class ReportAdmin(admin.ModelAdmin):
    """Şikâyet anketi kendiliğinden gizlemez; karar yöneticinindir."""

    list_display = ("poll", "reason", "created_at", "is_reviewed", "poll_is_hidden")
    list_filter = ("is_reviewed", "reason", "created_at")
    list_select_related = ("poll",)
    search_fields = ("poll__question",)
    fields = ("poll", "reason", "user", "created_at", "is_reviewed")
    readonly_fields = ("poll", "reason", "user", "created_at")
    actions = ["hide_reported_polls", "mark_reviewed"]

    def has_add_permission(self, request):
        return False

    @admin.display(description="anket gizli", boolean=True)
    def poll_is_hidden(self, report):
        return report.poll.is_hidden

    @admin.action(description="Şikâyet edilen anketleri gizle", permissions=["change"])
    def hide_reported_polls(self, request, queryset):
        poll_ids = set(queryset.values_list("poll_id", flat=True))
        Poll.objects.filter(pk__in=poll_ids).update(is_hidden=True)
        Report.objects.filter(poll__in=poll_ids).update(is_reviewed=True)
        self.message_user(request, f"{len(poll_ids)} anket gizlendi.")

    @admin.action(description="Sorun yok, incelendi olarak işaretle", permissions=["change"])
    def mark_reviewed(self, request, queryset):
        self.message_user(request, f"{queryset.update(is_reviewed=True)} şikâyet kapatıldı.")
