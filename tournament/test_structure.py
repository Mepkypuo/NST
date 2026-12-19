from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connections
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone

from .models import Answer, Attempt, Participant, Question, Stage, Team, Tournament
from .services import submit_answer


def event(name, mode="solo"):
    now = timezone.now()
    return Tournament.objects.create(name=name, start_time=now-timedelta(hours=1),
                                     end_time=now+timedelta(hours=1), format=mode)


def question(tournament):
    return Question.objects.create(tournament=tournament, question_text="2+2",
                                   correct_answer="4", points=3)


def send(user, q, text="4"):
    return submit_answer(user=user, tournament_id=q.tournament_id, question_id=q.pk, text=text)


class StructureTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("one", training_organization="Лицей")
        self.other = get_user_model().objects.create_user("two")
        self.solo = event("Личный")
        self.p = Participant.objects.create(user=self.user, tournament=self.solo)
        self.q = question(self.solo)

    def make_team(self, mode):
        t = event("Кубок", mode)
        team = Team.objects.create(tournament=t, name="Вектор")
        captain = Participant.objects.create(user=self.user, tournament=t, team=team, is_captain=True)
        member = Participant.objects.create(user=self.other, tournament=t, team=team)
        return captain, member, question(t)

    def test_separate_registrations_and_school(self):
        second = event("Другой")
        self.user.training_organization = "Гимназия"
        self.user.save()
        p2 = Participant.objects.create(user=self.user, tournament=second)
        self.assertEqual(self.p.school.name, "Лицей")
        self.assertEqual(p2.school.name, "Гимназия")
        send(self.user, self.q)
        self.assertEqual((self.p.score, p2.score), (3, 0))
        with self.assertRaises(ValidationError):
            Participant.objects.create(user=self.user, tournament=second)

    def test_delete_regrade_and_history(self):
        send(self.user, self.q, "5")
        answer = send(self.user, self.q)
        self.assertEqual(self.p.score, 3)
        self.q.correct_answer = "5"
        self.q.save()
        self.assertEqual(self.p.score, 0)
        self.q.points = 7
        self.q.save()
        send(self.user, self.q, "5")
        self.assertEqual(self.p.score, 7)
        answer.delete()
        self.assertEqual(self.p.score, 0)
        self.assertEqual(list(Attempt.objects.values_list("is_correct", flat=True)), [True, True, False])

    def test_team_overwrite(self):
        captain, member, q = self.make_team("team")
        send(self.user, q)
        send(self.other, q)
        self.assertEqual((captain.score, member.score, captain.team.score), (3, 3, 3))
        self.assertEqual(Answer.objects.count(), 1)
        self.assertEqual(Attempt.objects.count(), 2)
        send(self.other, q, "3")
        self.assertEqual(captain.score, 0)
        with self.assertRaises(ValidationError):
            member.is_captain = True
            member.save()

    def test_captain_only(self):
        captain, member, q = self.make_team("captain")
        with self.assertRaises(PermissionDenied):
            send(self.other, q)
        self.assertEqual(Attempt.objects.count(), 0)
        self.client.force_login(self.other)
        url = reverse("tournament:tournament", args=[q.tournament_id])
        self.assertContains(self.client.get(url, {"selected_question": q.id}), "отправляет капитан")
        send(self.user, q)
        self.assertEqual(member.score, 3)

    def test_stage_and_team_boundaries(self):
        captain, member, q = self.make_team("team")
        self.q.stage = Stage.objects.create(tournament=q.tournament, name="Финал")
        with self.assertRaises(ValidationError):
            self.q.save()
        self.p.team = captain.team
        with self.assertRaises(ValidationError):
            self.p.save()
        with self.assertRaises(ValidationError):
            Answer.objects.create(question=q, participant=Participant.objects.get(pk=self.p.pk),
                                  answer_text="4")

    def test_admin_totals(self):
        captain, member, q = self.make_team("team")
        send(self.user, q)
        send(self.user, self.q)
        self.user.is_staff = self.user.is_superuser = True
        self.user.save()
        self.client.force_login(self.user)
        for model in ("participant", "team", "attempt", "school", "stage", "question", "answer"):
            r = self.client.get(reverse(f"admin:tournament_{model}_changelist"))
            self.assertEqual(r.status_code, 200)
            if model == "participant":
                self.assertEqual([p.total_score for p in r.context["cl"].result_list], [3, 3, 3])


class ParallelSubmissionTests(TransactionTestCase):
    def test_two_requests_one_result(self):
        t = event("Параллельная сдача")
        q = question(t)
        user = get_user_model().objects.create_user("student")
        p = Participant.objects.create(user=user, tournament=t)
        self.parallel_send(q, [user, user])
        self.assertEqual((Answer.objects.count(), Attempt.objects.count(), p.score), (1, 2, 3))

    def test_parallel_team_members(self):
        t = event("Команда", "team")
        q = question(t)
        team = Team.objects.create(tournament=t, name="A")
        users = [get_user_model().objects.create_user(name) for name in ("one", "two")]
        for user in users:
            Participant.objects.create(user=user, tournament=t, team=team)
        self.parallel_send(q, users)
        self.assertEqual((Answer.objects.count(), Attempt.objects.count(), team.score), (1, 2, 3))
        self.assertEqual(Attempt.objects.values("participant_id").order_by().distinct().count(), 2)

    def parallel_send(self, q, users):
        barrier = Barrier(2)

        def write(user):
            try:
                barrier.wait(timeout=10)
                send(user, q)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(write, users))
