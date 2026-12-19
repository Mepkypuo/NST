from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from .models import Answer, Participant, Question, Tournament


class TournamentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user("player")
        now = timezone.now()
        cls.event = Tournament.objects.create(
            name="NST", start_time=now - timedelta(hours=1), end_time=now + timedelta(hours=1)
        )
        cls.p = Participant.objects.create(tournament=cls.event, user=cls.user)
        cls.q = Question.objects.create(tournament=cls.event, question_text="2 + 2", correct_answer="4")
        cls.url = reverse("tournament:tournament", args=[cls.event.pk])
        cls.data = dict(form_type="submit_answer", question_id=cls.q.pk, answer_text="4")

    def setUp(self):
        self.client.force_login(self.user)

    def test_open_and_replace_answer(self):
        self.assertNotContains(self.client.get(self.url), "Отправить ответ")
        for value, expected in [("4", 1), ("4", 1), ("5", 0), ("4", 1)]:
            result = self.client.post(self.url, {**self.data, "answer_text": value}, follow=True)
            self.assertContains(result, "Ваш ответ сохранён")
            self.p.refresh_from_db()
            self.assertEqual(self.p.score, expected)
            self.assertEqual(Answer.objects.count(), 1)

    def test_closed_and_upcoming(self):
        for offset in (-3, 3):
            start = timezone.now() + timedelta(hours=offset)
            Tournament.objects.update(start_time=start, end_time=start + timedelta(hours=1))
            self.assertEqual(self.client.get(self.url).status_code, 403)
            self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        self.assertFalse(Answer.objects.exists())

    def test_access(self):
        self.client.logout()
        self.assertEqual(self.client.post(self.url, self.data).status_code, 403)
        self.client.force_login(get_user_model().objects.create_user("guest"))
        self.assertEqual(self.client.post(self.url, self.data).status_code, 404)
        self.assertFalse(Answer.objects.exists())

    def test_invalid_or_unrelated_question(self):
        other = Tournament.objects.create(name="Other", start_time=self.event.start_time,
                                          end_time=self.event.end_time)
        other_q = Question.objects.create(tournament=other, question_text="Other", correct_answer="4")
        for pk in ("", "abc", other_q.pk):
            result = self.client.post(self.url, {**self.data, "question_id": pk})
            self.assertEqual(result.status_code, 404)
        self.assertFalse(Answer.objects.exists())
