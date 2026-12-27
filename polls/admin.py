from django.contrib import admin

from .models import Option, Poll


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
