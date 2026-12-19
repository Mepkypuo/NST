from secrets import token_urlsafe

from django.contrib.auth import authenticate, get_user_model
from django.core import mail
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone


class AccountTests(TestCase):
    def setUp(self):
        self.password = token_urlsafe(24)
        self.user = get_user_model().objects.create_user(
            "player", "player@example.org", self.password
        )

    def test_register_login_profile(self):
        password = token_urlsafe(24)
        result = self.client.post(reverse("users:register"), {
            "username": "student", "email": "student@example.org",
            "training_organization": "NST", "password1": password, "password2": password,
        })
        self.assertRedirects(result, reverse("users:login"))
        result = self.client.post(reverse("users:login"), {
            "username": "student", "password": password,
        })
        self.assertRedirects(result, "/")
        self.assertContains(self.client.get(reverse("users:profile")), "student")

    def test_email_and_inactive_account(self):
        credentials = dict(username=self.user.email, password=self.password)
        self.assertEqual(authenticate(**credentials), self.user)
        self.user.is_active = False
        self.user.save()
        self.assertIsNone(authenticate(**credentials))

    def test_logout_requires_post_and_csrf(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.user)
        self.assertContains(client.get("/"), str(timezone.localdate().year))
        url = reverse("users:logout")
        self.assertEqual(client.get(url).status_code, 405)
        self.assertEqual(client.post(url).status_code, 403)
        result = client.post(url, {"csrfmiddlewaretoken": client.cookies["csrftoken"].value})
        self.assertRedirects(result, "/")
        self.assertNotIn("_auth_user_id", client.session)

    def test_password_reset(self):
        result = self.client.post(reverse("users:password_reset"), {"email": self.user.email})
        self.assertRedirects(result, reverse("users:password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        link = next(line for line in mail.outbox[0].body.splitlines() if line.startswith("http"))
        form = self.client.get(link, follow=True)
        self.assertTrue(form.context["validlink"])
        password = token_urlsafe(24)
        result = self.client.post(form.request["PATH_INFO"], {
            "new_password1": password, "new_password2": password,
        })
        self.assertRedirects(result, reverse("users:password_reset_complete"))
        self.assertTrue(self.client.login(username=self.user.username, password=password))


class ProfileFlowTests(TestCase):
    def setUp(self):
        self.password = token_urlsafe(24)
        self.user = get_user_model().objects.create_user(
            "student", "student@example.org", self.password
        )

    def test_profile_restricted_then_update(self):
        url = reverse("users:profile")
        self.assertRedirects(self.client.get(url), reverse("users:login") + "?next=" + url)
        self.client.force_login(self.user)
        response = self.client.post(url, {
            "first_name": "Тест", "last_name": "Ученик", "training_organization": "Лицей",
            "email": "other@example.org", "username": "other",
        })
        self.assertRedirects(response, url)
        self.user.refresh_from_db()
        self.assertEqual((self.user.first_name, self.user.last_name, self.user.training_organization),
                         ("Тест", "Ученик", "Лицей"))
        self.assertEqual((self.user.email, self.user.username), ("student@example.org", "student"))

    def test_password_change_preserves_login(self):
        self.client.force_login(self.user)
        new = token_urlsafe(24)
        result = self.client.post(reverse("users:password_change"), {
            "old_password": self.password, "new_password1": new, "new_password2": new,
        })
        self.assertRedirects(result, reverse("users:password_change_done"))
        self.assertEqual(self.client.get(reverse("users:profile")).status_code, 200)
        self.client.logout()
        self.assertFalse(self.client.login(username=self.user.username, password=self.password))
        self.assertTrue(self.client.login(username=self.user.email, password=new))

    def test_duplicate_registration(self):
        result = self.client.post(reverse("users:register"), {
            "username": "another", "email": self.user.email, "training_organization": "Лицей",
            "password1": self.password, "password2": self.password,
        })
        self.assertIn("email", result.context["form"].errors)
        self.assertEqual(get_user_model().objects.count(), 1)
