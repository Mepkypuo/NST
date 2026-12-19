from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.utils import timezone

from .models import Answer, Attempt, Participant, Question, Team, Tournament


def can_submit(participant):
    return participant.tournament.format != Tournament.Format.CAPTAIN or participant.is_captain


@transaction.atomic
def submit_answer(*, user, tournament_id, question_id, text):
    """Serialize replacements and keep the history in the same transaction."""
    if not user.is_authenticated:
        raise PermissionDenied
    participant = get_object_or_404(
        Participant.objects.select_for_update(), user=user, tournament_id=tournament_id
    )
    if participant.team_id:
        get_object_or_404(Team.objects.select_for_update(), pk=participant.team_id, tournament_id=tournament_id)
    question = get_object_or_404(
        Question.objects.select_for_update(), pk=question_id, tournament_id=tournament_id
    )
    event = participant.tournament
    now = timezone.now()
    if not can_submit(participant) or not event.start_time <= now <= event.end_time:
        raise PermissionDenied
    answer = participant.answers.filter(question=question).first() or Answer(question=question)
    answer.participant = participant
    answer.team_id = participant.team_id
    answer.answer_text = text
    answer.save()
    Attempt.objects.create(
        participant=participant, team_id=participant.team_id, question=question,
        answer_text=text, is_correct=answer.is_correct, submitted_at=now,
    )
    return answer
