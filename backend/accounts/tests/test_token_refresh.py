from datetime import datetime, timedelta, timezone as dt_timezone

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.response import Response
from rest_framework.test import APIClient, APIRequestFactory
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

REFRESH_URL = "/api/auth/refresh"


class _ProtectedTestView(APIView):
    """Test-only view relying on DRF's default IsAuthenticated permission."""

    def get(self, request):
        return Response({"username": request.user.username}, status=status.HTTP_200_OK)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def active_user():
    User = get_user_model()
    return User.objects.create_user(
        username="refresh_user",
        email="refresh_user@example.com",
        password="StrongPassword123!",
    )


@pytest.mark.django_db
class TestTokenRefreshAPI:
    """TDD tests for POST /api/auth/refresh."""

    def test_valid_refresh_token_returns_new_access_token(
        self, api_client, active_user
    ):
        refresh = RefreshToken.for_user(active_user)
        response = api_client.post(
            REFRESH_URL,
            {"refresh": str(refresh)},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        assert "access" in response.data
        assert "refresh" not in response.data
        AccessToken(response.data["access"])

    def test_missing_refresh_token_returns_400(self, api_client):
        response = api_client.post(REFRESH_URL, {}, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_invalid_refresh_token_returns_401(self, api_client, active_user):
        refresh_str = str(RefreshToken.for_user(active_user))
        header, payload, signature = refresh_str.split(".")
        tampered_signature = ("a" if signature[0] != "a" else "b") + signature[1:]
        invalid_token = f"{header}.{payload}.{tampered_signature}"

        response = api_client.post(
            REFRESH_URL,
            {"refresh": invalid_token},
            format="json",
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_malformed_refresh_token_returns_401(self, api_client):
        response = api_client.post(
            REFRESH_URL,
            {"refresh": "not-a-valid-jwt-token"},
            format="json",
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_expired_refresh_token_returns_401(self, api_client, active_user):
        refresh = RefreshToken.for_user(active_user)
        expired_at = datetime.now(dt_timezone.utc) - timedelta(minutes=5)
        refresh["exp"] = int(expired_at.timestamp())

        response = api_client.post(
            REFRESH_URL,
            {"refresh": str(refresh)},
            format="json",
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_access_token_rejected_as_refresh_token(self, api_client, active_user):
        access = AccessToken.for_user(active_user)

        response = api_client.post(
            REFRESH_URL,
            {"refresh": str(access)},
            format="json",
        )

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_newly_generated_access_token_authenticates_protected_endpoint(
        self, api_client, active_user
    ):
        refresh = RefreshToken.for_user(active_user)
        response = api_client.post(
            REFRESH_URL,
            {"refresh": str(refresh)},
            format="json",
        )

        assert response.status_code == status.HTTP_200_OK
        new_access = response.data["access"]

        factory = APIRequestFactory()
        request = factory.get(
            "/api/test-protected",
            HTTP_AUTHORIZATION=f"Bearer {new_access}",
        )
        protected_response = _ProtectedTestView.as_view()(request)

        assert protected_response.status_code == status.HTTP_200_OK
        assert protected_response.data["username"] == active_user.username
