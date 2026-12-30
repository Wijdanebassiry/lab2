from django.test import TestCase
from rest_framework.test import APIClient

from .models import User

LOGIN_URL = "/api/auth/login"
REGISTER_URL = "/api/auth/register"
LOGOUT_URL = "/api/auth/logout"
ME_URL = "/api/auth/me"


class AuthApiTests(TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from django.conf import settings
        from django.test import override_settings

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        private_pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        public_pem = key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()
        simple_jwt = dict(settings.SIMPLE_JWT)
        simple_jwt["SIGNING_KEY"] = private_pem
        simple_jwt["VERIFYING_KEY"] = public_pem
        self.override = override_settings(SIMPLE_JWT=simple_jwt)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.client = APIClient()
        self.user = User.objects.create_user(
            email="demo@msoa.shop",
            password="demo123",
            name="Demo Customer",
            id="user-1",
        )

    def login(self, email="demo@msoa.shop", password="demo123"):
        return self.client.post(
            LOGIN_URL, {"email": email, "password": password}, format="json"
        )

    def authenticate(self):
        token = self.login().data["token"]
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
        return token

    # ---------- login ----------

    def test_login_success_returns_user_and_token(self):
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertIn("token", response.data)
        self.assertEqual(
            response.data["user"],
            {
                "id": "user-1",
                "name": "Demo Customer",
                "email": "demo@msoa.shop",
                "role": "CUSTOMER",
            },
        )
        self.assertNotIn("password", response.data["user"])

    def test_login_ignores_case_and_spaces_in_email(self):
        response = self.login(email="  DEMO@msoa.shop ")
        self.assertEqual(response.status_code, 200)

    def test_login_wrong_password_returns_401(self):
        response = self.login(password="faux")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.data["message"], "Invalid email or password.")

    def test_login_unknown_email_returns_401(self):
        response = self.login(email="nobody@msoa.shop")
        self.assertEqual(response.status_code, 401)

    def test_error_contains_message_and_error_keys(self):
        response = self.login(password="faux")
        self.assertIn("message", response.data)
        self.assertIn("error", response.data)

    # ---------- register ----------

    def test_register_success_returns_user_without_token(self):
        response = self.client.post(
            REGISTER_URL,
            {"name": "Test User", "email": "test@msoa.shop", "password": "test123"},
            format="json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertNotIn("token", response.data)
        self.assertNotIn("password", response.data)
        self.assertEqual(response.data["email"], "test@msoa.shop")
        self.assertEqual(response.data["role"], "CUSTOMER")
        self.assertIsInstance(response.data["id"], str)

    def test_register_stores_a_hashed_password(self):
        self.client.post(
            REGISTER_URL,
            {"name": "Test User", "email": "test@msoa.shop", "password": "test123"},
            format="json",
        )
        created = User.objects.get(email="test@msoa.shop")
        self.assertNotEqual(created.password, "test123")
        self.assertTrue(created.check_password("test123"))

    def test_register_missing_field_returns_400(self):
        response = self.client.post(
            REGISTER_URL, {"name": "", "email": "x@msoa.shop", "password": "x"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["message"], "All fields are required.")

    def test_register_duplicate_email_returns_409(self):
        response = self.client.post(
            REGISTER_URL,
            {"name": "Other", "email": "demo@msoa.shop", "password": "abc"},
            format="json",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["message"], "Email already registered.")

    def test_new_account_can_log_in(self):
        self.client.post(
            REGISTER_URL,
            {"name": "Test User", "email": "test@msoa.shop", "password": "test123"},
            format="json",
        )
        response = self.login(email="test@msoa.shop", password="test123")
        self.assertEqual(response.status_code, 200)

    # ---------- me ----------

    def test_me_with_token_returns_user(self):
        self.authenticate()
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["id"], "user-1")
        self.assertEqual(response.data["email"], "demo@msoa.shop")
        self.assertNotIn("user", response.data)

    def test_me_without_token_returns_401(self):
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, 401)
        self.assertIn("message", response.data)

    def test_me_with_invalid_token_returns_401(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer not-a-real-token")
        response = self.client.get(ME_URL)
        self.assertEqual(response.status_code, 401)

    # ---------- logout ----------

    def test_logout_with_token_returns_204(self):
        self.authenticate()
        response = self.client.post(LOGOUT_URL)
        self.assertEqual(response.status_code, 204)

    def test_logout_without_token_returns_401(self):
        response = self.client.post(LOGOUT_URL)
        self.assertEqual(response.status_code, 401)

class OAuthTokenTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        from django.conf import settings
        from django.test import override_settings
        import os

        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.private_pem = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode()
        self.public_pem = key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode()
        simple_jwt = dict(settings.SIMPLE_JWT)
        simple_jwt["SIGNING_KEY"] = self.private_pem
        simple_jwt["VERIFYING_KEY"] = self.public_pem
        self.override = override_settings(SIMPLE_JWT=simple_jwt)
        self.override.enable()
        self.old_secret = os.environ.get("OAUTH_INVENTORY_CLIENT_SECRET")
        os.environ["OAUTH_INVENTORY_CLIENT_SECRET"] = "test-secret"
        os.environ["OAUTH_PAYMENTS_CLIENT_SECRET"] = "test-payments-secret"

    def tearDown(self):
        import os

        self.override.disable()
        if self.old_secret is None:
            os.environ.pop("OAUTH_INVENTORY_CLIENT_SECRET", None)
            os.environ.pop("OAUTH_PAYMENTS_CLIENT_SECRET", None)
        else:
            os.environ["OAUTH_INVENTORY_CLIENT_SECRET"] = self.old_secret

    def test_oauth_inventory_token_claims(self):
        import jwt

        response = self.client.post(
            "/oauth/token",
            {
                "grant_type": "client_credentials",
                "client_id": "inventory-partner",
                "client_secret": "test-secret",
                "scope": "inventory:read",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        claims = jwt.decode(
            response.data["access_token"],
            self.public_pem,
            algorithms=["RS256"],
            issuer="msoa-auth",
            audience="msoa-api",
        )
        self.assertEqual(claims["sub"], "inventory-partner")
        self.assertEqual(claims["scope"], "inventory:read")
        self.assertEqual(claims["token_type"], "access")
        self.assertNotIn("role", claims)

    def test_oauth_wrong_secret_and_scope_are_rejected(self):
        wrong_secret = self.client.post(
            "/oauth/token",
            {
                "grant_type": "client_credentials",
                "client_id": "inventory-partner",
                "client_secret": "wrong",
                "scope": "inventory:read",
            },
            format="json",
        )
        self.assertEqual(wrong_secret.status_code, 401)
        wrong_scope = self.client.post(
            "/oauth/token",
            {
                "grant_type": "client_credentials",
                "client_id": "inventory-partner",
                "client_secret": "test-secret",
                "scope": "payments:read",
            },
            format="json",
        )
        self.assertEqual(wrong_scope.status_code, 400)


    def test_oauth_payments_service_orders_pay_scope(self):
        import jwt

        response = self.client.post(
            "/oauth/token",
            {
                "grant_type": "client_credentials",
                "client_id": "payments-service",
                "client_secret": "test-payments-secret",
                "scope": "orders:pay",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        claims = jwt.decode(
            response.data["access_token"],
            self.public_pem,
            algorithms=["RS256"],
            issuer="msoa-auth",
            audience="msoa-api",
        )
        self.assertEqual(claims["sub"], "payments-service")
        self.assertEqual(claims["client_id"], "payments-service")
        self.assertEqual(claims["scope"], "orders:pay")
        self.assertEqual(claims["token_type"], "access")
        self.assertNotIn("role", claims)
        self.assertNotIn("user_id", claims)
