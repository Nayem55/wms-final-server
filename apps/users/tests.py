"""Self-check for auth service layer (no DB required for serializer shape)."""

from django.test import SimpleTestCase

from apps.users.serializers import LoginSerializer, RegisterSerializer


class AuthSerializerTests(SimpleTestCase):
    def test_register_requires_phone_and_password(self):
        s = RegisterSerializer(data={})
        self.assertFalse(s.is_valid())
        self.assertIn("phone_number", s.errors)
        self.assertIn("password", s.errors)

    def test_login_ok_shape(self):
        s = LoginSerializer(data={"phone_number": "01700000000", "password": "secret123"})
        self.assertTrue(s.is_valid(), s.errors)
