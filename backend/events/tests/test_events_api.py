from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from bookings.models import Booking
from events.models import Event

EVENTS_URL = "/api/events"


def event_detail_url(event_id):
    return f"{EVENTS_URL}/{event_id}"


def make_event_payload(**overrides):
    data = {
        "event_code": "EVT-100",
        "name": "Tech Summit",
        "venue": "Main Auditorium",
        "category": "Conference",
        "event_datetime": "2027-05-15T18:00:00Z",
        "ticket_price": "49.99",
        "seats_available": 100,
    }
    data.update(overrides)
    return data


def create_event(**overrides):
    defaults = {
        "event_code": "EVT-BASE-1",
        "name": "Base Event",
        "venue": "City Hall",
        "category": "Music",
        "event_datetime": datetime(2027, 5, 15, 18, 0, tzinfo=dt_timezone.utc),
        "ticket_price": Decimal("25.00"),
        "seats_available": 50,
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
        username="event_user",
        email="event_user@example.com",
        password="StrongPassword123!",
        is_staff=False,
    )


@pytest.fixture
def admin_user():
    User = get_user_model()
    return User.objects.create_user(
        username="event_admin",
        email="event_admin@example.com",
        password="StrongPassword123!",
        is_staff=True,
    )


@pytest.fixture
def user_client(normal_user):
    client = APIClient()
    token = str(AccessToken.for_user(normal_user))
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


@pytest.fixture
def admin_client(admin_user):
    client = APIClient()
    token = str(AccessToken.for_user(admin_user))
    client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")
    return client


@pytest.mark.django_db
class TestEventPermissions:
    """Authentication and role-based access control for /api/events."""

    def test_unauthenticated_user_cannot_list_events(self, api_client):
        response = api_client.get(EVENTS_URL)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_unauthenticated_user_cannot_create_event(self, api_client):
        response = api_client.post(EVENTS_URL, make_event_payload(), format="json")
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_unauthenticated_user_cannot_update_event(self, api_client):
        event = create_event()
        response = api_client.put(
            event_detail_url(event.id), make_event_payload(), format="json"
        )
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_unauthenticated_user_cannot_delete_event(self, api_client):
        event = create_event()
        response = api_client.delete(event_detail_url(event.id))
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_authenticated_non_admin_can_list_events(self, user_client):
        create_event()
        response = user_client.get(EVENTS_URL)
        assert response.status_code == status.HTTP_200_OK

    def test_authenticated_non_admin_cannot_create_event(self, user_client):
        response = user_client.post(EVENTS_URL, make_event_payload(), format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_authenticated_non_admin_cannot_update_event(self, user_client):
        event = create_event()
        response = user_client.put(
            event_detail_url(event.id),
            make_event_payload(event_code=event.event_code),
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_authenticated_non_admin_cannot_delete_event(self, user_client):
        event = create_event()
        response = user_client.delete(event_detail_url(event.id))
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_admin_can_perform_write_operations(self, admin_client):
        create_resp = admin_client.post(
            EVENTS_URL, make_event_payload(event_code="EVT-ADMIN-OP"), format="json"
        )
        assert create_resp.status_code == status.HTTP_201_CREATED
        event_id = create_resp.data["id"]

        update_resp = admin_client.put(
            event_detail_url(event_id),
            make_event_payload(event_code="EVT-ADMIN-OP", name="Updated Summit"),
            format="json",
        )
        assert update_resp.status_code == status.HTTP_200_OK

        delete_resp = admin_client.delete(event_detail_url(event_id))
        assert delete_resp.status_code == status.HTTP_204_NO_CONTENT


@pytest.mark.django_db
class TestEventCreation:
    """Tests for POST /api/events."""

    def test_admin_creates_valid_event(self, admin_client):
        payload = make_event_payload()
        response = admin_client.post(EVENTS_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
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
        assert response.data["event_code"] == "EVT-100"
        assert response.data["name"] == "Tech Summit"
        assert response.data["venue"] == "Main Auditorium"
        assert response.data["category"] == "Conference"
        assert Decimal(str(response.data["ticket_price"])) == Decimal("49.99")
        assert response.data["seats_available"] == 100

    @pytest.mark.parametrize(
        "missing_field",
        [
            "event_code",
            "name",
            "venue",
            "category",
            "event_datetime",
            "ticket_price",
            "seats_available",
        ],
    )
    def test_missing_required_fields_rejected(self, admin_client, missing_field):
        payload = make_event_payload()
        payload.pop(missing_field)
        response = admin_client.post(EVENTS_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_duplicate_event_code_case_insensitive_rejected(self, admin_client):
        create_event(event_code="EVT-CASE")
        payload = make_event_payload(event_code="evt-case")
        response = admin_client.post(EVENTS_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("invalid_price", ["-1.00", "-0.01", "not-a-price"])
    def test_invalid_ticket_price_rejected(self, admin_client, invalid_price):
        payload = make_event_payload(ticket_price=invalid_price)
        response = admin_client.post(EVENTS_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_negative_seats_rejected(self, admin_client):
        payload = make_event_payload(seats_available=-1)
        response = admin_client.post(EVENTS_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize("invalid_seats", ["abc", 10.5])
    def test_non_integer_seats_rejected(self, admin_client, invalid_seats):
        payload = make_event_payload(seats_available=invalid_seats)
        response = admin_client.post(EVENTS_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_naive_event_datetime_rejected(self, admin_client):
        payload = make_event_payload(event_datetime="2027-05-15T18:00:00")
        response = admin_client.post(EVENTS_URL, payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_zero_ticket_price_and_zero_seats_accepted(self, admin_client):
        payload = make_event_payload(
            event_code="EVT-FREE",
            ticket_price="0.00",
            seats_available=0,
        )
        response = admin_client.post(EVENTS_URL, payload, format="json")

        assert response.status_code == status.HTTP_201_CREATED
        assert Decimal(str(response.data["ticket_price"])) == Decimal("0.00")
        assert response.data["seats_available"] == 0

    def test_ordinary_user_cannot_create_event(self, user_client):
        response = user_client.post(EVENTS_URL, make_event_payload(), format="json")
        assert response.status_code == status.HTTP_403_FORBIDDEN


@pytest.mark.django_db
class TestEventListingAndPagination:
    """Tests for GET /api/events listing, ordering, and pagination."""

    def test_authenticated_user_receives_events(self, user_client):
        create_event(event_code="EVT-LIST-1", name="Event One")
        response = user_client.get(EVENTS_URL)

        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 1
        assert len(response.data["results"]) == 1
        assert response.data["results"][0]["event_code"] == "EVT-LIST-1"

    def test_empty_event_list_returns_valid_paginated_response(self, user_client):
        response = user_client.get(EVENTS_URL)

        assert response.status_code == status.HTTP_200_OK
        assert response.data == {
            "count": 0,
            "next": None,
            "previous": None,
            "results": [],
        }

    def test_events_ordered_by_datetime_then_id_deterministically(self, user_client):
        same_dt = datetime(2027, 7, 1, 12, 0, tzinfo=dt_timezone.utc)
        later_dt = datetime(2027, 8, 1, 12, 0, tzinfo=dt_timezone.utc)
        earlier_dt = datetime(2027, 6, 1, 12, 0, tzinfo=dt_timezone.utc)

        ev_later = create_event(event_code="EVT-LATER", event_datetime=later_dt)
        ev_same_1 = create_event(event_code="EVT-SAME-1", event_datetime=same_dt)
        ev_same_2 = create_event(event_code="EVT-SAME-2", event_datetime=same_dt)
        ev_earlier = create_event(event_code="EVT-EARLIER", event_datetime=earlier_dt)

        response = user_client.get(EVENTS_URL)
        assert response.status_code == status.HTTP_200_OK
        returned_ids = [item["id"] for item in response.data["results"]]
        assert returned_ids == [
            ev_earlier.id,
            ev_same_1.id,
            ev_same_2.id,
            ev_later.id,
        ]

    def test_default_page_size_is_10(self, user_client):
        base_dt = datetime(2027, 5, 1, 10, 0, tzinfo=dt_timezone.utc)
        for idx in range(15):
            create_event(
                event_code=f"EVT-PG-{idx}",
                event_datetime=base_dt + timedelta(days=idx),
            )

        response = user_client.get(EVENTS_URL)
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 15
        assert len(response.data["results"]) == 10
        assert response.data["next"] is not None
        assert response.data["previous"] is None

    def test_custom_page_size_and_multiple_pages(self, user_client):
        base_dt = datetime(2027, 5, 1, 10, 0, tzinfo=dt_timezone.utc)
        created = [
            create_event(
                event_code=f"EVT-CUSTOM-{idx}",
                event_datetime=base_dt + timedelta(days=idx),
            )
            for idx in range(12)
        ]

        page1 = user_client.get(f"{EVENTS_URL}?page=1&page_size=5")
        page2 = user_client.get(f"{EVENTS_URL}?page=2&page_size=5")
        page3 = user_client.get(f"{EVENTS_URL}?page=3&page_size=5")

        assert page1.status_code == status.HTTP_200_OK
        assert len(page1.data["results"]) == 5
        assert [item["id"] for item in page1.data["results"]] == [
            e.id for e in created[:5]
        ]

        assert page2.status_code == status.HTTP_200_OK
        assert len(page2.data["results"]) == 5
        assert [item["id"] for item in page2.data["results"]] == [
            e.id for e in created[5:10]
        ]

        assert page3.status_code == status.HTTP_200_OK
        assert len(page3.data["results"]) == 2
        assert [item["id"] for item in page3.data["results"]] == [
            e.id for e in created[10:12]
        ]

    def test_page_size_cannot_exceed_100(self, user_client):
        base_dt = datetime(2027, 5, 1, 10, 0, tzinfo=dt_timezone.utc)
        events = [
            Event(
                event_code=f"EVT-MAX-{idx}",
                name=f"Event {idx}",
                venue="Arena",
                category="Music",
                event_datetime=base_dt + timedelta(minutes=idx),
                ticket_price=Decimal("10.00"),
                seats_available=10,
            )
            for idx in range(105)
        ]
        Event.objects.bulk_create(events)

        response = user_client.get(f"{EVENTS_URL}?page_size=150")
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 105
        assert len(response.data["results"]) == 100


@pytest.mark.django_db
class TestEventUpdating:
    """Tests for PUT /api/events/{id}."""

    def test_admin_updates_event_successfully(self, admin_client):
        event = create_event(event_code="EVT-UPD-1")
        payload = make_event_payload(
            event_code="EVT-UPD-2",
            name="Updated Event",
            venue="Grand Hall",
            category="Workshop",
            event_datetime="2027-09-01T15:00:00Z",
            ticket_price="75.50",
            seats_available=200,
        )
        response = admin_client.put(event_detail_url(event.id), payload, format="json")

        assert response.status_code == status.HTTP_200_OK
        event.refresh_from_db()
        assert event.event_code == "EVT-UPD-2"
        assert event.name == "Updated Event"
        assert event.venue == "Grand Hall"
        assert event.category == "Workshop"
        assert event.ticket_price == Decimal("75.50")
        assert event.seats_available == 200

    def test_updating_event_with_own_code_succeeds(self, admin_client):
        event = create_event(event_code="EVT-OWN")
        payload = make_event_payload(event_code="EVT-OWN", name="Renamed Event")
        response = admin_client.put(event_detail_url(event.id), payload, format="json")

        assert response.status_code == status.HTTP_200_OK
        assert response.data["event_code"] == "EVT-OWN"
        assert response.data["name"] == "Renamed Event"

    def test_case_insensitive_duplicate_event_code_on_update_rejected(
        self, admin_client
    ):
        create_event(event_code="EVT-EXISTING")
        target = create_event(event_code="EVT-TARGET")
        payload = make_event_payload(event_code="evt-existing")
        response = admin_client.put(
            event_detail_url(target.id), payload, format="json"
        )

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_updating_missing_event_returns_404(self, admin_client):
        response = admin_client.put(
            event_detail_url(999999), make_event_payload(), format="json"
        )
        assert response.status_code == status.HTTP_404_NOT_FOUND

    @pytest.mark.parametrize(
        "bad_overrides",
        [{"ticket_price": "-10.00"}, {"seats_available": -5}],
    )
    def test_invalid_price_and_negative_seats_on_update_rejected(
        self, admin_client, bad_overrides
    ):
        event = create_event(event_code="EVT-BAD-UPD")
        payload = make_event_payload(event_code="EVT-BAD-UPD", **bad_overrides)
        response = admin_client.put(event_detail_url(event.id), payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_naive_event_datetime_on_update_rejected(self, admin_client):
        event = create_event(event_code="EVT-NAIVE-UPD")
        payload = make_event_payload(
            event_code="EVT-NAIVE-UPD",
            event_datetime="2027-05-15T18:00:00",
        )
        response = admin_client.put(event_detail_url(event.id), payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize(
        "missing_field",
        [
            "event_code",
            "name",
            "venue",
            "category",
            "event_datetime",
            "ticket_price",
            "seats_available",
        ],
    )
    def test_missing_required_fields_on_update_rejected(
        self, admin_client, missing_field
    ):
        event = create_event(event_code="EVT-MISS-UPD")
        payload = make_event_payload(event_code="EVT-MISS-UPD")
        payload.pop(missing_field)
        response = admin_client.put(event_detail_url(event.id), payload, format="json")

        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_admin_can_set_seats_to_zero_and_any_nonnegative_inventory(
        self, admin_client, normal_user
    ):
        event = create_event(event_code="EVT-INV", seats_available=20)
        Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=10,
            total_price=Decimal("250.00"),
            status=Booking.Status.CONFIRMED,
        )

        # Remaining inventory can be set below confirmed booking count (e.g. 2) and to 0
        resp_low = admin_client.put(
            event_detail_url(event.id),
            make_event_payload(event_code="EVT-INV", seats_available=2),
            format="json",
        )
        assert resp_low.status_code == status.HTTP_200_OK
        assert resp_low.data["seats_available"] == 2

        resp_zero = admin_client.put(
            event_detail_url(event.id),
            make_event_payload(event_code="EVT-INV", seats_available=0),
            format="json",
        )
        assert resp_zero.status_code == status.HTTP_200_OK
        assert resp_zero.data["seats_available"] == 0

    def test_non_admin_cannot_update_event(self, user_client):
        event = create_event(event_code="EVT-NO-UPD")
        response = user_client.put(
            event_detail_url(event.id),
            make_event_payload(event_code="EVT-NO-UPD"),
            format="json",
        )
        assert response.status_code == status.HTTP_403_FORBIDDEN

    def test_read_only_fields_cannot_be_modified(self, admin_client):
        event = create_event(event_code="EVT-RO")
        original_id = event.id
        original_created_at = event.created_at
        payload = make_event_payload(
            event_code="EVT-RO",
            id=999999,
            created_at="2000-01-01T00:00:00Z",
            updated_at="2000-01-01T00:00:00Z",
        )
        response = admin_client.put(event_detail_url(event.id), payload, format="json")

        assert response.status_code == status.HTTP_200_OK
        event.refresh_from_db()
        assert event.id == original_id
        assert event.created_at == original_created_at
        assert event.updated_at >= original_created_at

    def test_updating_ticket_price_preserves_historical_booking_total_price(
        self, admin_client, normal_user
    ):
        event = create_event(
            event_code="EVT-HIST", ticket_price=Decimal("30.00"), seats_available=10
        )
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=2,
            total_price=Decimal("60.00"),
            status=Booking.Status.CONFIRMED,
        )

        response = admin_client.put(
            event_detail_url(event.id),
            make_event_payload(event_code="EVT-HIST", ticket_price="99.00"),
            format="json",
        )
        assert response.status_code == status.HTTP_200_OK

        booking.refresh_from_db()
        assert booking.total_price == Decimal("60.00")


@pytest.mark.django_db
class TestEventDeletion:
    """Tests for DELETE /api/events/{id}."""

    def test_admin_deletes_event_without_booking_history(self, admin_client):
        event = create_event(event_code="EVT-DEL-OK")
        response = admin_client.delete(event_detail_url(event.id))

        assert response.status_code == status.HTTP_204_NO_CONTENT
        assert Event.objects.filter(id=event.id).exists() is False

    def test_deleting_missing_event_returns_404(self, admin_client):
        response = admin_client.delete(event_detail_url(999999))
        assert response.status_code == status.HTTP_404_NOT_FOUND

    def test_deleting_event_with_confirmed_booking_returns_409(
        self, admin_client, normal_user
    ):
        event = create_event(event_code="EVT-DEL-CONF")
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=1,
            total_price=Decimal("25.00"),
            status=Booking.Status.CONFIRMED,
        )

        response = admin_client.delete(event_detail_url(event.id))
        assert response.status_code == status.HTTP_409_CONFLICT
        assert Event.objects.filter(id=event.id).exists() is True
        assert Booking.objects.filter(id=booking.id).exists() is True

    def test_deleting_event_with_cancelled_booking_returns_409(
        self, admin_client, normal_user
    ):
        event = create_event(event_code="EVT-DEL-CANC")
        booking = Booking.objects.create(
            user=normal_user,
            event=event,
            tickets=1,
            total_price=Decimal("25.00"),
            status=Booking.Status.CANCELLED,
        )

        response = admin_client.delete(event_detail_url(event.id))
        assert response.status_code == status.HTTP_409_CONFLICT
        assert Event.objects.filter(id=event.id).exists() is True
        assert Booking.objects.filter(id=booking.id).exists() is True

    def test_non_admin_cannot_delete_event(self, user_client):
        event = create_event(event_code="EVT-DEL-FORB")
        response = user_client.delete(event_detail_url(event.id))

        assert response.status_code == status.HTTP_403_FORBIDDEN
        assert Event.objects.filter(id=event.id).exists() is True
