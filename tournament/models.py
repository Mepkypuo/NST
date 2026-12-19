from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction
from django.db.models import F, Q, Sum
from django.utils import timezone


class School(models.Model):
    name = models.CharField("Название школы", max_length=150, unique=True)

    class Meta:
        verbose_name = "школа"
        verbose_name_plural = "Школы"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Tournament(models.Model):
    class Format(models.TextChoices):
        SOLO = "solo", "Личный"
        TEAM = "team", "Командный, отвечает любой участник"
        CAPTAIN = "captain", "Командный, отвечает капитан"

    name = models.CharField(max_length=100, verbose_name="Имя турнира")
    start_time = models.DateTimeField(verbose_name="Время начала турнира")
    end_time = models.DateTimeField(verbose_name="Время окончания турнира")
    format = models.CharField("Формат", max_length=10, choices=Format, default=Format.SOLO)

    def __str__(self):
        return self.name

    def clean(self):
        if self.pk and Tournament.objects.filter(pk=self.pk).exclude(format=self.format).exists():
            if self.participant_set.exists() or self.team_set.exists():
                raise ValidationError("Формат нельзя менять после создания команд или регистрации.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "Турнир"
        verbose_name_plural = "Турниры"
        constraints = [
            models.CheckConstraint(condition=Q(end_time__gt=F("start_time")), name="nst_valid_interval")
        ]


class EventItem(models.Model):
    tournament = models.ForeignKey(Tournament, on_delete=models.CASCADE, verbose_name="Турнир")

    class Meta:
        abstract = True

    def clean(self):
        if self.pk and type(self).objects.filter(pk=self.pk).exclude(tournament_id=self.tournament_id).exists():
            raise ValidationError("Перенос между турнирами запрещён.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Stage(EventItem):
    name = models.CharField("Название этапа", max_length=100)
    position = models.PositiveIntegerField("Порядок", default=1)

    class Meta:
        verbose_name = "этап"
        verbose_name_plural = "Этапы"
        ordering = ["tournament_id", "position"]
        constraints = [
            models.UniqueConstraint(fields=["tournament", "position"], name="nst_stage_position")
        ]

    def __str__(self):
        return f"{self.tournament} · {self.name}"


class Team(EventItem):
    name = models.CharField("Команда", max_length=100)

    def clean(self):
        super().clean()
        if self.tournament_id and self.tournament.format == Tournament.Format.SOLO:
            raise ValidationError("Выберите командный турнир.")

    @property
    def score(self):
        return self.answer_set.filter(is_correct=True).aggregate(
            total=Sum("question__points", default=0)
        )["total"]

    class Meta:
        verbose_name = "команда"
        verbose_name_plural = "Команды"
        constraints = [
            models.UniqueConstraint(fields=["tournament", "name"], name="nst_team_name")
        ]

    def __str__(self):
        return f"{self.tournament} · {self.name}"


class Participant(EventItem):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, verbose_name="Пользователь")
    school = models.ForeignKey(School, on_delete=models.PROTECT, blank=True, null=True, verbose_name="Школа")
    team = models.ForeignKey(Team, on_delete=models.RESTRICT, blank=True, null=True, verbose_name="Команда")
    is_captain = models.BooleanField("Капитан", default=False)

    class Meta:
        verbose_name = "Участник"
        verbose_name_plural = "Участники"
        constraints = [
            models.UniqueConstraint(fields=["user", "tournament"], name="nst_registration"),
            models.UniqueConstraint(fields=["team"], condition=Q(is_captain=True), name="nst_captain"),
            models.CheckConstraint(condition=Q(is_captain=False) | Q(team__isnull=False),
                                   name="nst_captain_has_team"),
        ]

    def clean(self):
        super().clean()
        if not self.tournament_id:
            return
        if self.team_id and self.team.tournament_id != self.tournament_id:
            raise ValidationError("Команда из другого турнира.")
        team_required = self.tournament.format != Tournament.Format.SOLO
        if team_required != bool(self.team_id):
            raise ValidationError("Команда обязательна только в командном турнире.")
        if self.pk and Participant.objects.filter(pk=self.pk).exclude(
            user_id=self.user_id, team_id=self.team_id
        ).exists() and (self.answer_set.exists() or self.attempt_set.exists()):
            raise ValidationError("Нельзя перенести историю ответов другому участнику или команде.")

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self._state.adding and not self.school_id and self.user_id:
            name = (self.user.training_organization or "").strip()
            if name:
                self.school, _ = School.objects.get_or_create(name=name)
        super().save(*args, **kwargs)

    @property
    def answers(self):
        return self.team.answer_set if self.team_id else self.answer_set

    @property
    def score(self):
        return self.answers.filter(is_correct=True).aggregate(
            total=Sum("question__points", default=0)
        )["total"]

    def __str__(self):
        return f"{self.user} · {self.tournament}"


class Question(EventItem):
    stage = models.ForeignKey(Stage, on_delete=models.RESTRICT, blank=True, null=True, verbose_name="Этап")
    question_text = models.TextField(verbose_name="текст вопроса")
    image_one = models.ImageField(upload_to="question_photos/", null=True, blank=True)
    correct_answer = models.CharField(max_length=100, verbose_name="Правильный ответ")
    points = models.PositiveIntegerField("Баллы", default=1)

    def clean(self):
        super().clean()
        if self.stage_id and self.stage.tournament_id != self.tournament_id:
            raise ValidationError("Этап из другого турнира.")

    @transaction.atomic
    def save(self, *args, **kwargs):
        old = None
        if self.pk:
            old = Question.objects.select_for_update().get(pk=self.pk).correct_answer
        super().save(*args, **kwargs)
        if old is not None and old != self.correct_answer and (
            kwargs.get("update_fields") is None or "correct_answer" in kwargs["update_fields"]
        ):
            key = self.correct_answer.strip().lower()
            self.answer_set.update(is_correct=models.Case(
                models.When(answer_text=key, then=True), default=False
            ))

    def __str__(self):
        return self.question_text

    class Meta:
        verbose_name = "Вопрос"
        verbose_name_plural = "Вопросы"


class Submission(models.Model):
    participant = models.ForeignKey(Participant, on_delete=models.RESTRICT, verbose_name="Автор")
    team = models.ForeignKey(Team, on_delete=models.RESTRICT, null=True, blank=True, verbose_name="Команда")
    question = models.ForeignKey(Question, on_delete=models.CASCADE, verbose_name="Задание")
    answer_text = models.CharField(max_length=100, verbose_name="Ответ")
    is_correct = models.BooleanField(default=False, editable=False, verbose_name="Верно")

    class Meta:
        abstract = True


class Answer(Submission):
    """One effective answer per individual or team and question."""

    def clean(self):
        if self.question_id and self.participant_id:
            if self.participant.tournament_id != self.question.tournament_id:
                raise ValidationError("Задание из другого турнира.")
            if self.team_id != self.participant.team_id:
                raise ValidationError("Команда не соответствует участнику.")

    def save(self, *args, **kwargs):
        self.answer_text = self.answer_text.strip().lower()
        self.is_correct = self.answer_text == self.question.correct_answer.strip().lower()
        self.full_clean()
        super().save(*args, **kwargs)

    class Meta:
        verbose_name = "Ответ"
        verbose_name_plural = "Ответы"
        constraints = [
            models.UniqueConstraint(fields=["participant", "question"], name="nst_person_answer"),
            models.UniqueConstraint(fields=["team", "question"], name="nst_team_answer"),
        ]


class Attempt(Submission):
    submitted_at = models.DateTimeField("Время отправки", default=timezone.now, null=True)

    class Meta:
        verbose_name = "попытка"
        verbose_name_plural = "История попыток"
        ordering = ["-pk"]
