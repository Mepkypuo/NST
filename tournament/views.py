from django.contrib import messages
from django.db.models import Prefetch
from django.http import FileResponse, Http404, HttpResponseForbidden, HttpResponseRedirect
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.generic import TemplateView, View
from PIL import Image, UnidentifiedImageError

from .forms import AnswerForm
from .models import Participant, Question, Tournament
from .services import can_submit, submit_answer


class TournamentAccessMixin:
    def dispatch(self, request, tournament_id, *args, **kwargs):
        if not request.user.is_authenticated:
            return HttpResponseForbidden("Для доступа к турниру необходимо войти в систему.")
        self.tournament = get_object_or_404(Tournament, pk=tournament_id)
        self.participant = get_object_or_404(
            Participant.objects.select_related("team", "tournament"),
            user=request.user, tournament=self.tournament
        )
        if not self.tournament.start_time <= timezone.now() <= self.tournament.end_time:
            return HttpResponseForbidden("Доступ к турниру закрыт в данный момент.")
        return super().dispatch(request, tournament_id, *args, **kwargs)

    def question(self, value):
        if not value or len(value) > 19 or not value.isascii() or not value.isdigit():
            raise Http404
        if int(value) > 2**63 - 1:
            raise Http404
        return get_object_or_404(Question, pk=value, tournament=self.tournament)


class QuestionImageView(TournamentAccessMixin, View):
    def get(self, request, tournament_id, question_id):
        question = self.question(str(question_id))
        photo = question.image_one
        if not photo or not photo.name.startswith("question_photos/") or ".." in photo.name.split("/"):
            raise Http404
        try:
            with photo.storage.open(photo.name, "rb") as source, Image.open(source) as image:
                mime = {"JPEG": "image/jpeg", "PNG": "image/png", "GIF": "image/gif",
                        "WEBP": "image/webp"}.get(image.format)
                if not mime:
                    raise Http404
            response = FileResponse(photo.storage.open(photo.name, "rb"), content_type=mime)
        except (OSError, UnidentifiedImageError, Image.DecompressionBombError) as exc:
            raise Http404 from exc
        response["Cache-Control"] = "private, no-store"
        return response


class TournamentView(TournamentAccessMixin, TemplateView):
    template_name = "tournament/index.html"

    def render_question(self, selected=None, form=None):
        questions = Question.objects.filter(tournament=self.tournament).select_related("stage").order_by("stage__position", "pk")
        questions = questions.prefetch_related(
            Prefetch("answer_set", queryset=self.participant.answers.all(), to_attr="participant_answers")
        )
        if selected and form is None:
            current = self.participant.answers.filter(question=selected).first()
            form = AnswerForm(initial={"answer_text": current.answer_text if current else ""})
        return self.render_to_response({
            "can_submit": can_submit(self.participant),
            "title": "Турнир",
            "tournament": self.tournament,
            "participant": self.participant,
            "questions": questions,
            "selected_question": selected,
            "answer_form": form if form is not None else AnswerForm(),
        })

    def get(self, request, tournament_id):
        value = request.GET.get("selected_question")
        return self.render_question(self.question(value) if value else None)

    def post(self, request, tournament_id):
        action = request.POST.get("form_type")
        if action not in ("choose_question", "submit_answer"):
            messages.error(request, "Неверный запрос.")
            return redirect("tournament:tournament", tournament_id=tournament_id)
        question = self.question(request.POST.get("question_id"))
        if action == "submit_answer":
            form = AnswerForm(request.POST)
            if not form.is_valid():
                return self.render_question(question, form)
            submit_answer(
                user=request.user, tournament_id=tournament_id,
                question_id=question.pk, text=form.cleaned_data["answer_text"],
            )
            messages.success(request, "Ваш ответ сохранён.")
        return HttpResponseRedirect(reverse(
            "tournament:tournament", args=[tournament_id],
            query={"selected_question": question.pk},
        ))
