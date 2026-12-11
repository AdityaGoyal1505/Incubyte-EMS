from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from bookings.models import Booking
from events.models import Event

MY_BOOKINGS_URL = "/api/bookings/me"


def book_url(event_id):
    return f"/api/events/{event_id}/book"


def cancel_url(booking_id):
    return f"/api/bookings/{booking_id}/cancel"


def add_seats_url(event_id):
    return f"/api/events/{event_id}/add-seats"


def create_event(**overrides):
    defaults = {
        "event_code": "EVT-BAPI-1",
        "name": "API Booking Event",
        "venue": "Grand Arena",
        "category": "Music",
        "event_datetime": timezone.now() + timedelta(days=5),
        "ticket_price": Decimal("50.00"),
        "seats_available": 20,
    }
    defaults.update(overrides)
    return Event.objects.create(**defaults)


@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def normal_user():
    User = get_user_model()
    return User.objects.create_user(
        username="booking_api_user",
        email="booking_api_user@example.com",
        password="StrongPassword123!",
        is_staff=False,
    )


@pytest.fixture
def other_user():
    User = get_user_model()
    return User.objects.create_user(
        username="other_api_user",
        email="other_api_user@example.com",
        password="StrongPassword123!",
        is_staff=False,
    )


@pytest.fixture
def admin_user():
    User = get_user_model()
    return User.objects.create_user(
        username="booking_api_admin",
        email="booking_api_admin@example.com",
        password="StrongPassword123!",
        is_staff=True,
    )


@pytest.fixture
def user_client(normal_user):
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(normal_user)}"
    )
    return client


@pytest.fixture
def other_client(other_user):
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(other_user)}"
    )
    return client


@pytest.fixture
def admin_client(admin_user):
    client = APIClient()
    client.credentials(
        HTTP_AUTHORIZATION=f"Bearer {AccessToken.for_user(admin_user)}"
    )
    return client


@pytest.mark.django_db
class TestBookEventAPI:
    """Tests for POST /api/events/{id}/book."""

    def test_unauthenticated_booking_returns_401(self, api_client):
        event = create_event(event_code="EVT-BA-UNAUTH")
        response = api_client.post(book_url(event.id), {"tickets": 1}, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_valid_booking_returns_201_and_decrements_seats(self, user_client):
        event = create_event(
            event_code="EVT-BA-OK",
            ticket_price=Decimal("40.00"),
            seats_available=10,
        )
        response = user_client.post(book_url(event.id), {"tickets": 3}, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        assert response.data["event"] == event.id
        assert not isinstance(response.data["event"], dict)
        assert response.data["tickets"] == 3
        assert Decimal(str(response.data["total_price"])) == Decimal("120.00")
        assert response.data["status"] == Booking.Status.CONFIRMED
        assert "id" in response.data
        assert "booking_datetime" in response.data

        event.refresh_from_db()
        assert event.seats_available == 7

    def test_booking_preserves_historical_price_after_event_update(self, user_client):
        event = create_event(
            event_code="EVT-BA-HIST",
            ticket_price=Decimal("35.00"),
            seats_available=10,
        )
        response = user_client.post(book_url(event.id), {"tickets": 2}, format="json")
        assert response.status_code == status.HTTP_201_CREATED
        booking_id = response.data["id"]

        event.ticket_price = Decimal("100.00")
        event.save()

        booking = Booking.objects.get(pk=booking_id)
        assert booking.total_price == Decimal("70.00")

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"tickets": None},
            {"tickets": 0},
            {"tickets": -2},
            {"tickets": "abc"},
            {"tickets": 1.5},
            {"tickets": True},
            {"tickets": False},
        ],
    )
    def test_invalid_or_missing_ticket_quantity_returns_400(
        self, user_client, payload
    ):
        event = create_event(event_code="EVT-BA-BADQTY", seats_available=10)
        response = user_client.post(book_url(event.id), payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_insufficient_seats_returns_409(self, user_client):
        event = create_event(event_code="EVT-BA-INSUFF", seats_available=2)
        response = user_client.post(book_url(event.id), {"tickets": 5}, format="json")

        assert response.status_code == status.HTTP_409_CONFLICT
        event.refresh_from_db()
        assert event.seats_available == 2

    def test_started_event_returns_409(self, user_client):
        event = create_event(
            event_code="EVT-BA-PAST",
            event_datetime=timezone.now() - timedelta(minutes=1),
            seats_available=10,
        )
        response = user_client.post(book_url(event.id), {"tickets": 1}, format="json")
        assert response.status_code == status.HTTP_409_CONFLICT

    def test_event_at_exact_start_time_returns_409(self, user_client, monkeypatch):
        fixed_now = datetime(2027, 6, 1, 12, 0, tzinfo=dt_timezone.utc)
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)

        event = create_event(
            event_code="EVT-BA-EXACT",
            event_datetime=fixed_now,
            seats_available=10,
        )
        response = user_client.post(book_url(event.id), {"tickets": 1}, format="json")
        assert response.status_code == status.HTTP_409_CONFLICT

    def test_missing_event_returns_404(self, user_client):
        response = user_client.post(book_url(999999), {"tickets": 1}, format="json")
        assert response.status_code == status.HTTP_404_NOT_FOUND


@pytest.mark.django_db
class TestMyBookingsAPI:
    """Tests for GET /api/bookings/me."""

    def test_unauthenticated_returns_401(self, api_client):
        response = api_client.get(MY_BOOKINGS_URL)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_only_current_users_bookings_returned_including_confirmed_and_cancelled(
        self, user_client, normal_user, other_user
    ):
        event = create_event(event_code="EVT-ME-1")
        b_conf = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=1,
            total_price=Decimal("50.00"),
            status=Booking.Status.CONFIRMED,
        )
        b_canc = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=2,
            total_price=Decimal("100.00"),
            status=Booking.Status.CANCELLED,
        )
        Booking.objects.create(
            user=other_user,
            event=event,
            tickets=3,
            total_price=Decimal("150.00"),
            status=Booking.Status.CONFIRMED,
        )

        response = user_client.get(MY_BOOKINGS_URL)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 2
        returned_ids = [item["id"] for item in response.data["results"]]
        assert set(returned_ids) == {b_conf.id, b_canc.id}
        assert returned_ids == [b_canc.id, b_conf.id]

    def test_my_bookings_pagination_and_max_page_size(self, user_client, normal_user):
        event = create_event(event_code="EVT-ME-PG")
        created = [
            Booking.objects.create(
                user=normal_user,
                event=event,
                tickets=1,
                total_price=Decimal("50.00"),
                status=Booking.Status.CONFIRMED,
            )
            for _ in range(15)
        ]

        default_resp = user_client.get(MY_BOOKINGS_URL)
        assert default_resp.status_code == status.HTTP_200_OK
        assert default_resp.data["count"] == 15
        assert len(default_resp.data["results"]) == 10
        assert [item["id"] for item in default_resp.data["results"]] == [
            b.id for b in reversed(created[5:15])
        ]

        custom_resp = user_client.get(MY_BOOKINGS_URL, {"page": 2, "page_size": 5})
        assert custom_resp.status_code == status.HTTP_200_OK
        assert len(custom_resp.data["results"]) == 5

        max_resp = user_client.get(MY_BOOKINGS_URL, {"page_size": 150})
        assert max_resp.status_code == status.HTTP_200_OK
        assert len(max_resp.data["results"]) == 15


@pytest.mark.django_db
class TestCancelBookingAPI:
    """Tests for POST /api/bookings/{id}/cancel."""

    def test_unauthenticated_cancel_returns_401(self, api_client, normal_user):
        event = create_event(event_code="EVT-CA-UNAUTH")
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=1,
            total_price=Decimal("50.00"),
        )
        response = api_client.post(cancel_url(booking.id), {}, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_successful_cancellation_restores_seats_and_returns_updated_booking(
        self, user_client, normal_user
    ):
        event = create_event(event_code="EVT-CA-OK", seats_available=7)
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=3,
            total_price=Decimal("150.00"),
            status=Booking.Status.CONFIRMED,
        )

        response = user_client.post(cancel_url(booking.id), {}, format="json")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["id"] == booking.id
        assert response.data["status"] == Booking.Status.CANCELLED

        event.refresh_from_db()
        booking.refresh_from_db()
        assert event.seats_available == 10
        assert booking.status == Booking.Status.CANCELLED

    def test_missing_booking_returns_404(self, user_client):
        response = user_client.post(cancel_url(999999), {}, format="json")
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_cancelling_another_users_booking_returns_403(
        self, other_client, normal_user
    ):
        event = create_event(event_code="EVT-CA-FORB", seats_available=10)
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=2,
            total_price=Decimal("100.00"),
        )

        response = other_client.post(cancel_url(booking.id), {}, format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN

        event.refresh_from_db()
        assert event.seats_available == 10

    def test_already_cancelled_booking_returns_409_and_does_not_restore_twice(
        self, user_client, normal_user
    ):
        event = create_event(event_code="EVT-CA-DUP", seats_available=10)
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=2,
            total_price=Decimal("100.00"),
            status=Booking.Status.CANCELLED,
        )

        response = user_client.post(cancel_url(booking.id), {}, format="json")
        assert response.status_code == status.HTTP_409_CONFLICT

        event.refresh_from_db()
        assert event.seats_available == 10

    def test_cancel_after_event_start_returns_409(self, user_client, normal_user):
        event = create_event(
            event_code="EVT-CA-LATE",
            event_datetime=timezone.now() - timedelta(minutes=1),
            seats_available=5,
        )
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=2,
            total_price=Decimal("100.00"),
            status=Booking.Status.CONFIRMED,
        )

        response = user_client.post(cancel_url(booking.id), {}, format="json")
        assert response.status_code == status.HTTP_409_CONFLICT

        event.refresh_from_db()
        booking.refresh_from_db()
        assert event.seats_available == 5
        assert booking.status == Booking.Status.CONFIRMED

    def test_cancel_at_exact_event_start_time_returns_409(
        self, user_client, normal_user, monkeypatch
    ):
        fixed_now = datetime(2027, 6, 1, 12, 0, tzinfo=dt_timezone.utc)
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)

        event = create_event(
            event_code="EVT-CA-EXACT",
            event_datetime=fixed_now,
            seats_available=5,
        )
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=2,
            total_price=Decimal("100.00"),
            status=Booking.Status.CONFIRMED,
        )

        response = user_client.post(cancel_url(booking.id), {}, format="json")
        assert response.status_code == status.HTTP_409_CONFLICT

        event.refresh_from_db()
        booking.refresh_from_db()
        assert event.seats_available == 5
        assert booking.status == Booking.Status.CONFIRMED


@pytest.mark.django_db
class TestAddSeatsAPI:
    """Tests for POST /api/events/{id}/add-seats."""

    def test_unauthenticated_add_seats_returns_401(self, api_client):
        event = create_event(event_code="EVT-AS-UNAUTH")
        response = api_client.post(add_seats_url(event.id), {"seats": 10}, format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_non_admin_add_seats_returns_403(self, user_client):
        event = create_event(event_code="EVT-AS-FORB", seats_available=10)
        response = user_client.post(
            add_seats_url(event.id), {"seats": 10}, format="json"
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

        event.refresh_from_db()
        assert event.seats_available == 10

    def test_admin_adds_seats_returns_full_event_serializer(self, admin_client):
        event = create_event(event_code="EVT-AS-OK", seats_available=10)
        response = admin_client.post(
            add_seats_url(event.id), {"seats": 15}, format="json"
        )

        assert response.status_code == status.HTTP_200_OK
        expected_fields = {
            "id",
            "event_code",
            "name",
            "venue",
            "category",
            "event_datetime",
            "ticket_price",
            "seats_available",
            "created_at",
            "updated_at",
        }
        assert expected_fields.issubset(response.data.keys())
        assert response.data["seats_available"] == 25

        event.refresh_from_db()
        assert event.seats_available == 25

    @pytest.mark.parametrize(
        "payload",
        [
            {},
            {"seats": None},
            {"seats": 0},
            {"seats": -5},
            {"seats": "abc"},
            {"seats": 2.5},
            {"seats": True},
            {"seats": False},
        ],
    )
    def test_invalid_or_missing_seats_returns_400(self, admin_client, payload):
        event = create_event(event_code="EVT-AS-BAD", seats_available=10)
        response = admin_client.post(add_seats_url(event.id), payload, format="json")
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_missing_event_returns_404(self, admin_client):
        response = admin_client.post(add_seats_url(999999), {"seats": 10}, format="json")
        assert response.status_code == status.HTTP_404_NOT_FOUND
