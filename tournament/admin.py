from django.contrib import admin
from django.db.models import Q, Sum

from .models import Answer, Attempt, Participant, Question, School, Stage, Team, Tournament


@admin.register(School)
class SchoolAdmin(admin.ModelAdmin):
    search_fields = ["name"]


@admin.register(Tournament)
class TournamentAdmin(admin.ModelAdmin):
    list_display = ("name", "format", "start_time", "end_time")
    ordering = ["start_time", "name"]
    list_filter = ["format"]
    search_fields = ["name"]


@admin.register(Stage)
class StageAdmin(admin.ModelAdmin):
    list_display = ("name", "tournament", "position")
    list_filter = ["tournament"]


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "tournament", "total")
    list_filter = ["tournament"]

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(
            points=Sum("answer__question__points", filter=Q(answer__is_correct=True), default=0)
        )

    @admin.display(description="Баллы", ordering="points")
    def total(self, obj):
        return obj.points


@admin.register(Participant)
class ParticipantAdmin(admin.ModelAdmin):
    list_display = ("user", "tournament", "school", "team", "is_captain", "total")
    list_filter = ["tournament", "school", "is_captain"]
    search_fields = ["user__username", "team__name"]
    list_select_related = ["user", "school", "team__tournament", "tournament"]

    def get_queryset(self, request):
        # Do not join both sets of answers (that would multiply team points).
        from django.db.models import Case, IntegerField, OuterRef, Subquery, When
        from django.db.models.functions import Coalesce

        def points(field, outer):
            return Subquery(
                Answer.objects.filter(**{field: OuterRef(outer)}, is_correct=True)
                .values(field).annotate(total=Sum("question__points")).values("total")
            )
        return super().get_queryset(request).annotate(
            total_score=Coalesce(Case(
                When(team__isnull=True, then=points("participant_id", "pk")),
                default=points("team_id", "team_id"), output_field=IntegerField(),
            ), 0)
        )

    @admin.display(description="Баллы", ordering="total_score")
    def total(self, obj):
        return obj.total_score


@admin.register(Question)
class QuestionAdmin(admin.ModelAdmin):
    list_display = ("id", "question_text", "correct_answer", "tournament", "stage", "points")
    list_display_links = ("id", "question_text")
    list_filter = ["tournament", "stage"]
    ordering = ["tournament", "stage__position", "id"]


class ReadOnlySubmission(admin.ModelAdmin):
    list_filter = ["participant__tournament"]
    list_select_related = ["participant__user", "participant__tournament", "team__tournament", "question"]
    list_display = ("participant", "team", "question", "answer_text", "is_correct")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(Answer)
class AnswerAdmin(ReadOnlySubmission):
    pass


@admin.register(Attempt)
class AttemptAdmin(ReadOnlySubmission):
    list_display = (*ReadOnlySubmission.list_display, "submitted_at")

    def has_delete_permission(self, request, obj=None):
        return False
