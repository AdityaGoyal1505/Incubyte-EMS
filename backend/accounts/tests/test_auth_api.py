import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.permissions import IsAdminUser
from rest_framework.response import Response
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

REGISTER_URL = "/api/auth/register"
LOGIN_URL = "/api/auth/login"


class _DefaultProtectedTestView(APIView):
    """Test-only view relying on DRF's default IsAuthenticated permission."""

    def get(self, request):
        return Response({"username": request.user.username}, status=status.HTTP_200_OK)


class _AdminProtectedTestView(APIView):
    """Test-only view enforcing admin-only access."""

    permission_classes = [IsAdminUser]

    def get(self, request):
        return Response({"ok": True}, status=status.HTTP_200_OK)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def registered_user():
    User = get_user_model()
    return User.objects.create_user(
        username="alice",
        email="alice@example.com",
        password="StrongPassword123!",
    )


@pytest.mark.django_db
class TestRegistrationAPI:
    """TDD RED tests for POST /api/auth/register."""

    def test_register_success(self, api_client):
        payload = {
            "username": "new_user",
            "email": "new_user@example.com",
            "password": "StrongPassword123!",
        }
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["username"] == "new_user"
        assert response.data["email"] == "new_user@example.com"
        assert "id" in response.data

        User = get_user_model()
        assert User.objects.filter(username="new_user").exists()

    def test_register_password_is_hashed(self, api_client):
        raw_password = "StrongPassword123!"
        payload = {
            "username": "hashed_user",
            "email": "hashed_user@example.com",
            "password": raw_password,
        }
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        User = get_user_model()
        user = User.objects.get(username="hashed_user")
        assert user.password != raw_password
        assert user.check_password(raw_password) is True

    def test_register_password_never_returned(self, api_client):
        payload = {
            "username": "safe_user",
            "email": "safe_user@example.com",
            "password": "StrongPassword123!",
        }
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        assert "password" not in response.data

    @pytest.mark.parametrize("missing_field", ["username", "email", "password"])
    def test_register_missing_required_fields(self, api_client, missing_field):
        payload = {
            "username": "req_user",
            "email": "req_user@example.com",
            "password": "StrongPassword123!",
        }
        payload.pop(missing_field)
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_register_invalid_email_rejected(self, api_client):
        payload = {
            "username": "bad_email_user",
            "email": "not-an-email",
            "password": "StrongPassword123!",
        }
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize(
        "weak_password",
        ["123", "123456789", "password123"],
    )
    def test_register_weak_password_rejected(self, api_client, weak_password):
        payload = {
            "username": "weak_pw_user",
            "email": "weak_pw@example.com",
            "password": weak_password,
        }
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_register_duplicate_username_rejected(self, api_client, registered_user):
        payload = {
            "username": registered_user.username,
            "email": "other@example.com",
            "password": "StrongPassword123!",
        }
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_register_duplicate_email_rejected(self, api_client, registered_user):
        payload = {
            "username": "other_user",
            "email": registered_user.email,
            "password": "StrongPassword123!",
        }
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_register_privilege_escalation_never_grants_admin(self, api_client):
        payload = {
            "username": "attacker",
            "email": "attacker@example.com",
            "password": "StrongPassword123!",
            "is_staff": True,
            "is_superuser": True,
        }
        response = api_client.post(REGISTER_URL, payload, format="json")

        assert response.status_code in (
            status.HTTP_201_CREATED,
            status.HTTP_400_BAD_REQUEST,
        )
        User = get_user_model()
        user = User.objects.filter(username="attacker").first()
        if user is not None:
            assert user.is_staff is False
            assert user.is_superuser is False


@pytest.mark.django_db
class TestLoginAPI:
    """TDD RED tests for POST /api/auth/login."""

    def test_login_with_username_success(self, api_client, registered_user):
        payload = {
            "username_or_email": registered_user.username,
            "password": "StrongPassword123!",
        }
        response = api_client.post(LOGIN_URL, payload, format="json")

        assert response.status_code == status.HTTP_200_OK
        assert "access" in response.data
        assert "refresh" in response.data
        assert "user" in response.data
        assert response.data["user"]["id"] == registered_user.id
        assert response.data["user"]["username"] == registered_user.username
        assert response.data["user"]["email"] == registered_user.email
        assert "password" not in response.data["user"]

        AccessToken(response.data["access"])
        RefreshToken(response.data["refresh"])

    def test_login_with_email_success(self, api_client, registered_user):
        payload = {
            "username_or_email": registered_user.email,
            "password": "StrongPassword123!",
        }
        response = api_client.post(LOGIN_URL, payload, format="json")

        assert response.status_code == status.HTTP_200_OK
        assert "access" in response.data
        assert "refresh" in response.data

    def test_login_wrong_password_returns_401(self, api_client, registered_user):
        payload = {
            "username_or_email": registered_user.username,
            "password": "WrongPassword123!",
        }
        response = api_client.post(LOGIN_URL, payload, format="json")

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert "detail" in response.data

    def test_login_nonexistent_account_returns_generic_401(
        self, api_client, registered_user
    ):
        wrong_pw_resp = api_client.post(
            LOGIN_URL,
            {
                "username_or_email": registered_user.username,
                "password": "WrongPassword123!",
            },
            format="json",
        )
        missing_user_resp = api_client.post(
            LOGIN_URL,
            {
                "username_or_email": "does_not_exist",
                "password": "WrongPassword123!",
            },
            format="json",
        )

        assert missing_user_resp.status_code == status.HTTP_401_UNAUTHORIZED
        assert missing_user_resp.data == wrong_pw_resp.data

    def test_login_inactive_user_returns_generic_401(self, api_client):
        User = get_user_model()
        inactive_user = User.objects.create_user(
            username="inactive",
            email="inactive@example.com",
            password="StrongPassword123!",
            is_active=False,
        )
        response = api_client.post(
            LOGIN_URL,
            {
                "username_or_email": inactive_user.username,
                "password": "StrongPassword123!",
            },
            format="json",
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED
        assert "detail" in response.data

    @pytest.mark.parametrize("missing_field", ["username_or_email", "password"])
    def test_login_missing_credentials_returns_400(self, api_client, missing_field):
        payload = {
            "username_or_email": "alice",
            "password": "StrongPassword123!",
        }
        payload.pop(missing_field)
        response = api_client.post(LOGIN_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST


@pytest.mark.django_db
class TestJWTAuthenticationAndPermissions:
    """Tests for JWT authentication, default IsAuthenticated, and admin permissions."""

    def test_default_permission_rejects_unauthenticated_request(self):
        factory = APIRequestFactory()
        request = factory.get("/api/test-protected")
        response = _DefaultProtectedTestView.as_view()(request)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_invalid_or_malformed_token_is_rejected(self):
        factory = APIRequestFactory()
        request = factory.get(
            "/api/test-protected",
            HTTP_AUTHORIZATION="Bearer invalid.malformed.token",
        )
        response = _DefaultProtectedTestView.as_view()(request)

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_valid_access_token_authenticates_user(self, api_client, registered_user):
        login_response = api_client.post(
            LOGIN_URL,
            {
                "username_or_email": registered_user.username,
                "password": "StrongPassword123!",
            },
            format="json",
        )
        assert login_response.status_code == status.HTTP_200_OK
        access_token = login_response.data["access"]

        factory = APIRequestFactory()
        request = factory.get(
            "/api/test-protected",
            HTTP_AUTHORIZATION=f"Bearer {access_token}",
        )
        response = _DefaultProtectedTestView.as_view()(request)

        assert response.status_code == status.HTTP_200_OK
        assert response.data["username"] == registered_user.username

    def test_admin_permission_rejects_ordinary_user_and_allows_admin(
        self, registered_user
    ):
        User = get_user_model()
        admin_user = User.objects.create_user(
            username="admin_user",
            email="admin@example.com",
            password="StrongPassword123!",
            is_staff=True,
        )

        factory = APIRequestFactory()

        user_token = str(AccessToken.for_user(registered_user))
        user_req = factory.get(
            "/api/test-admin",
            HTTP_AUTHORIZATION=f"Bearer {user_token}",
        )
        user_resp = _AdminProtectedTestView.as_view()(user_req)
        assert user_resp.status_code == status.HTTP_403_FORBIDDEN

        admin_token = str(AccessToken.for_user(admin_user))
        admin_req = factory.get(
            "/api/test-admin",
            HTTP_AUTHORIZATION=f"Bearer {admin_token}",
        )
        admin_resp = _AdminProtectedTestView.as_view()(admin_req)
        assert admin_resp.status_code == status.HTTP_200_OK
