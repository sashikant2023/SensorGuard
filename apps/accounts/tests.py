from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse

class AuthenticationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="member", email="member@example.test", password="Strong-pass-123")

    def test_registration_logs_user_in(self):
        response = self.client.post(reverse("accounts:register"), {"username": "new", "email": "new@example.test", "password1": "Strong-pass-123", "password2": "Strong-pass-123"})
        self.assertRedirects(response, reverse("accounts:profile"))
        self.assertTrue(response.wsgi_request.user.is_authenticated)
        self.assertTrue(User.objects.get(username="new").check_password("Strong-pass-123"))

    def test_duplicate_email_is_rejected(self):
        response = self.client.post(reverse("accounts:register"), {"username": "other", "email": "MEMBER@example.test", "password1": "Strong-pass-123", "password2": "Strong-pass-123"})
        self.assertContains(response, "An account with this email already exists.")

    def test_duplicate_username_and_weak_password_are_rejected(self):
        duplicate = self.client.post(reverse("accounts:register"), {"username": "member", "email": "other@example.test", "password1": "Strong-pass-123", "password2": "Strong-pass-123"})
        self.assertContains(duplicate, "A user with that username already exists.")
        weak = self.client.post(reverse("accounts:register"), {"username": "weak", "email": "weak@example.test", "password1": "password", "password2": "password"})
        self.assertContains(weak, "This password is too common.")

    def test_login_valid_and_invalid(self):
        self.assertRedirects(self.client.post(reverse("accounts:login"), {"username": "member", "password": "Strong-pass-123"}), reverse("accounts:profile"))
        self.client.logout()
        response = self.client.post(reverse("accounts:login"), {"username": "member", "password": "wrong"})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Please enter a correct username and password.")

    def test_logout_and_protected_redirect(self):
        response = self.client.get(reverse("accounts:profile"))
        self.assertRedirects(response, f"{reverse('accounts:login')}?next={reverse('accounts:profile')}")
        self.client.force_login(self.user)
        self.assertRedirects(self.client.post(reverse("accounts:logout")), reverse("core:home"))

    def test_password_change(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:password_change"), {"old_password": "Strong-pass-123", "new_password1": "New-strong-456", "new_password2": "New-strong-456"})
        self.assertRedirects(response, reverse("accounts:profile"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("New-strong-456"))
