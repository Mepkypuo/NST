from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Answer, Attempt, Participant, Question, Stage, Team, Tournament


class TournamentFlowTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("demo", training_organization="Лицей")
        now = timezone.now()
        self.event = Tournament.objects.create(name="Кубок", start_time=now-timedelta(hours=1),
                                               end_time=now+timedelta(hours=1))
        self.stage = Stage.objects.create(tournament=self.event, name="Отбор")
        self.p = Participant.objects.create(user=self.user, tournament=self.event)
        self.q = Question.objects.create(question_text="3+4", tournament=self.event,
                                         stage=self.stage, correct_answer="7", points=4)
        self.url = reverse("tournament:tournament", args=[self.event.pk])
        self.data = {"form_type": "submit_answer", "question_id": self.q.pk, "answer_text": "7"}
        self.client.force_login(self.user)

    def test_selection_save_and_reopen_with_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertContains(client.get(self.url), "Отбор")
        data = {**self.data, "csrfmiddlewaretoken": client.cookies["csrftoken"].value}
        result = client.post(self.url, {**data, "form_type": "choose_question"}, follow=True)
        self.assertContains(result, "3+4")
        self.assertFalse(Attempt.objects.exists())
        result = client.post(self.url, data, follow=True)
        self.assertContains(result, "Ваш ответ сохранён")
        self.assertEqual(result.context["answer_form"]["answer_text"].value(), "7")
        self.assertEqual(self.p.score, 4)

    def test_invalid_answer_does_not_replace_previous(self):
        self.client.post(self.url, self.data)
        for value in ("   ", "x" * 101):
            result = self.client.post(self.url, {**self.data, "answer_text": value})
            self.assertIn("answer_text", result.context["answer_form"].errors)
        self.assertEqual((Attempt.objects.count(), self.p.score), (1, 4))

    def test_exact_start_and_end(self):
        for instant in [self.event.start_time, self.event.end_time]:
            with patch("django.utils.timezone.now", return_value=instant):
                self.assertEqual(self.client.post(self.url, self.data).status_code, 302)
        self.assertEqual(Attempt.objects.count(), 2)

    def test_admin_edit_question_and_remove_answer(self):
        self.client.post(self.url, self.data)
        self.user.is_staff = self.user.is_superuser = True
        self.user.save()
        url = reverse("admin:tournament_question_change", args=[self.q.pk])
        response = self.client.post(url, {
            "question_text": "3+4", "stage": self.stage.pk, "tournament": self.event.pk,
            "correct_answer": "7", "points": 5, "_save": "1",
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.p.score, 5)
        answer = Answer.objects.get()
        url = reverse("admin:tournament_answer_delete", args=[answer.pk])
        self.assertEqual(self.client.post(url, {"post": "yes"}).status_code, 302)
        self.assertEqual((self.p.score, Attempt.objects.count()), (0, 1))

    def test_admin_add_objects(self):
        self.user.is_staff = self.user.is_superuser = True
        self.user.save()
        def add(model, **data):
            result = self.client.post(reverse(f"admin:tournament_{model}_add"), {**data, "_save": "1"})
            self.assertEqual(result.status_code, 302, model)
        add("tournament", name="Команды", format="captain", start_time_0="2027-01-01",
            end_time_0="2027-01-02", start_time_1="10:00:00", end_time_1="10:00:00")
        t = Tournament.objects.get(name="Команды")
        add("team", name="Вектор", tournament=t.pk)
        add("stage", name="Финал", tournament=t.pk, position=1)
        add("participant", tournament=t.pk, user=self.user.pk, team=Team.objects.get().pk,
            is_captain="on")
        add("question", question_text="Вопрос", correct_answer="A", tournament=t.pk,
            points=2, stage=t.stage_set.get().pk)
        self.assertTrue(t.participant_set.get().is_captain)
        self.assertEqual(t.question_set.get().points, 2)

    def test_question_image(self):
        from io import BytesIO
        from tempfile import TemporaryDirectory
        from django.core.files.base import ContentFile
        from PIL import Image

        url = reverse("tournament:question_image", args=[self.event.pk, self.q.pk])
        self.assertEqual(self.client.get(url).status_code, 404)
        with TemporaryDirectory() as directory, self.settings(MEDIA_ROOT=directory):
            data = BytesIO()
            Image.new("RGB", (5, 5)).save(data, format="PNG")
            self.q.image_one.save("example.png", ContentFile(data.getvalue()))
            self.assertContains(self.client.get(self.url, {"selected_question": self.q.pk}), url)
            response = self.client.get(url)
            self.assertEqual(response["Content-Type"], "image/png")
            self.assertEqual(b"".join(response.streaming_content), data.getvalue())
            self.assertEqual(Client().get(url).status_code, 403)
            with patch("django.utils.timezone.now", return_value=self.event.end_time+timedelta(seconds=1)):
                self.assertEqual(self.client.get(url).status_code, 403)
