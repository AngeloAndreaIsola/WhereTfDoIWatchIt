from django.contrib import admin
from django.contrib.postgres.fields import ArrayField
from django import forms
from django.urls import path
from django.utils.html import format_html
from django.shortcuts import render

from .services.membership import locked_watchlist_memberships

from .models import (
    ApiCallCounter,
    CanonicalBootstrapEvidence,
    Availability,
    LanguageEntry,
    LanguageInfo,
    Movie,
    MovieIdentityAudit,
    Preference,
    Provider,
    RefreshRequest,
    RefreshRun,
    Region,
    ScrapedContentMapping,
    Subscription,
    WatchlistItem,
)


@admin.register(CanonicalBootstrapEvidence)
class CanonicalBootstrapEvidenceAdmin(admin.ModelAdmin):
    list_display = ("discovered_record", "movie", "source_kind", "verification_method", "verified_at")
    list_filter = ("source_kind", "verification_method")
    search_fields = ("discovered_record__title", "discovered_record__provider__slug", "movie__title", "movie__tmdb_id")
    readonly_fields = ("verified_at",)


class LanguageEntryInline(admin.TabularInline):
    model = LanguageEntry
    extra = 1
    help_text = "Language code must be a canonical 2-letter uppercase ISO code (e.g. 'EN', 'JA', 'ES')."


@admin.register(LanguageInfo)
class LanguageInfoAdmin(admin.ModelAdmin):
    list_display = ("movie", "region", "season", "get_audio_count", "get_subtitle_count")
    list_filter = ("region__provider", "region__country")
    search_fields = ("movie__title", "region__provider", "region__country")
    inlines = [LanguageEntryInline]

    @admin.display(description="Audio Languages")
    def get_audio_count(self, obj):
        count = obj.entries.filter(kind="audio").count()
        return f"{count} language(s)"

    @admin.display(description="Subtitle Languages")
    def get_subtitle_count(self, obj):
        count = obj.entries.filter(kind="subtitle").count()
        return f"{count} language(s)"


@admin.register(MovieIdentityAudit)
class MovieIdentityAuditAdmin(admin.ModelAdmin):
    list_display = ("movie_pk", "operation", "provenance", "created_at")
    list_filter = ("operation", "provenance")
    search_fields = ("=movie_pk",)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(Movie)
class MovieAdmin(admin.ModelAdmin):
    """View-only (#112): the admin has no safe way to write a Movie.

    Its forms carry no ownership revision and take no publication lock, so a
    stale or edited POST could rewrite or delete another identity's row, and a
    typed-in TMDb ID cannot be verified on add. Titles, posters and ratings are
    edited through PATCH /api/movie/<tmdb_id>/.
    """

    actions = None
    list_display = ("id", "tmdb_id", "title", "year", "content_type", "tmdb_rating", "has_poster", "is_quarantined")
    list_filter = ("content_type", "is_quarantined")
    search_fields = ("title", "tmdb_id")
    readonly_fields = ("id", "is_quarantined")
    fieldsets = (
        ("Basic", {"fields": ("tmdb_id", "title", "year", "content_type", "is_quarantined")}),
        ("Media", {"fields": ("poster_path", "overview")}),
        ("Metadata", {"fields": ("genres", "genre_ids", "cast", "seasons_data", "runtime_minutes", "tmdb_rating")}),
    )

    def has_poster(self, obj):
        return bool(obj.poster_path)
    has_poster.boolean = True
    has_poster.short_description = "poster"

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        urls = super().get_urls()
        custom_urls = [
            path(
                "<path:lookup>/link-tmdb/",
                self.admin_site.admin_view(self.link_tmdb_view),
                name="movie-link-tmdb",
            ),
        ]
        return custom_urls + urls

    def link_tmdb_view(self, request, lookup):
        """Refuse the retired admin link tool for every method.

        It never relinked the selected record: it created or refreshed whichever
        movie held the submitted TMDb ID, then reported the link as successful.
        """
        context = {
            **self.admin_site.each_context(request),
            "title": "TMDb linking is disabled",
            "opts": self.model._meta,
        }
        return render(request, "admin/tracker/movie/link_tmdb.html", context, status=403)


@admin.register(Region)
class RegionAdmin(admin.ModelAdmin):
    list_display = ("provider", "country")
    list_filter = ("provider",)
    search_fields = ("provider",)


@admin.register(Provider)
class ProviderAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "category", "is_enabled", "is_major", "source_indicator", "last_scraped_at")
    list_filter = ("category", "is_enabled", "is_major")
    search_fields = ("name", "slug", "domain")


@admin.register(Availability)
class AvailabilityAdmin(admin.ModelAdmin):
    list_display = ("movie", "region", "is_available", "offer_type", "last_checked_at")
    list_filter = ("offer_type", "is_available")
    search_fields = ("movie__title",)


@admin.register(Subscription)
class SubscriptionAdmin(admin.ModelAdmin):
    list_display = ("name", "user_id")
    search_fields = ("name",)


@admin.register(Preference)
class PreferenceAdmin(admin.ModelAdmin):
    list_display = ("user_id", "audio_languages", "subtitle_languages", "candidate_countries")

    def formfield_for_dbfield(self, db_field, **kwargs):
        field = super().formfield_for_dbfield(db_field, **kwargs)
        if isinstance(db_field, ArrayField):
            field.help_text = "Comma-separated canonical 2-letter uppercase codes (e.g. EN, DE, FR), first = highest priority."
        return field


class WatchlistMembershipForm(forms.ModelForm):
    def clean(self):
        data = super().clean()
        movie = data.get("movie")
        user_id = data.get("user_id")
        if movie is None or user_id is None:
            return data
        if (movie.pk, user_id) == (self.instance.movie_id, self.instance.user_id):
            return data

        # Django wraps the admin POST, including form validation and save,
        # in one transaction. Hold the same movie lock used by API writers.
        memberships = locked_watchlist_memberships(movie, user_id=user_id)
        if memberships.exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("This user already has this title on their watchlist.")
        return data


@admin.register(WatchlistItem)
class WatchlistItemAdmin(admin.ModelAdmin):
    form = WatchlistMembershipForm
    list_display = ("movie", "source", "added_at")
    search_fields = ("movie__title",)


@admin.register(ApiCallCounter)
class ApiCallCounterAdmin(admin.ModelAdmin):
    list_display = ("service", "call_date", "count")
    list_filter = ("service", "call_date")


@admin.register(RefreshRun)
class RefreshRunAdmin(admin.ModelAdmin):
    list_display = (
        "service",
        "started_at",
        "finished_at",
        "rows_refreshed",
        "rows_skipped",
        "rate_limited",
    )
    list_filter = ("service", "rate_limited")
    readonly_fields = (
        "started_at",
        "finished_at",
        "rows_refreshed",
        "rows_skipped",
        "rate_limited",
    )


@admin.register(RefreshRequest)
class RefreshRequestAdmin(admin.ModelAdmin):
    list_display = (
        "movie",
        "source",
        "priority",
        "status",
        "attempts",
        "requested_at",
        "completed_at",
    )
    list_filter = ("status", "priority", "source")
    readonly_fields = ("requested_at", "completed_at", "attempts", "last_error")

    def has_add_permission(self, request):
        # Refresh requests are created by application events only; the admin
        # exists for observability (pending backlog, failure inspection).
        return False


@admin.register(ScrapedContentMapping)
class ScrapedContentMappingAdmin(admin.ModelAdmin):
    list_display = ("scraped_title", "scraped_year", "provider", "movie", "is_confirmed", "confidence_score", "is_available")
    list_filter = ("provider__category", "provider__slug", "is_confirmed", "is_available")
    search_fields = ("scraped_title", "movie__title")
