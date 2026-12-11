from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import AccessToken

from events.models import Event

SEARCH_URL = "/api/events/search"


def create_event(**overrides):
    defaults = {
        "event_code": "EVT-SRCH-1",
        "name": "Default Event",
        "venue": "Default Venue",
        "category": "Music",
        "event_datetime": datetime(2027, 5, 15, 18, 0, tzinfo=dt_timezone.utc),
        "ticket_price": Decimal("50.00"),
        "seats_available": 100,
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
        username="search_user",
        email="search_user@example.com",
        password="StrongPassword123!",
        is_staff=False,
    )


@pytest.fixture
def admin_user():
    User = get_user_model()
    return User.objects.create_user(
        username="search_admin",
        email="search_admin@example.com",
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
class TestEventSearchAuthAndMethods:
    """Authentication and HTTP method restrictions for GET /api/events/search."""

    def test_unauthenticated_get_returns_401(self, api_client):
        response = api_client.get(SEARCH_URL)
        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_authenticated_normal_user_get_returns_200(self, user_client):
        create_event(event_code="EVT-AUTH-1")
        response = user_client.get(SEARCH_URL)
        assert response.status_code == status.HTTP_200_OK

    def test_authenticated_admin_get_returns_200(self, admin_client):
        create_event(event_code="EVT-AUTH-2")
        response = admin_client.get(SEARCH_URL)
        assert response.status_code == status.HTTP_200_OK

    @pytest.mark.parametrize("method", ["post", "put", "delete"])
    def test_write_methods_not_allowed_on_search_endpoint(self, admin_client, method):
        response = getattr(admin_client, method)(SEARCH_URL, {}, format="json")
        assert response.status_code == status.HTTP_405_METHOD_NOT_ALLOWED


@pytest.mark.django_db
class TestEventSearchFiltersAndMatching:
    """Individual filters, matching semantics, AND logic, and boundaries."""

    def test_filter_by_name_case_insensitive_partial_match(self, user_client):
        match = create_event(event_code="EVT-N1", name="Annual Jazz Festival")
        create_event(event_code="EVT-N2", name="Tech Conference")

        response = user_client.get(SEARCH_URL, {"name": "jAzZ fEsT"})
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [match.id]

    def test_filter_by_venue_case_insensitive_partial_match(self, user_client):
        match = create_event(event_code="EVT-V1", venue="Grand Symphony Hall")
        create_event(event_code="EVT-V2", venue="Open Air Stadium")

        response = user_client.get(SEARCH_URL, {"venue": "symphony"})
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [match.id]

    def test_filter_by_category_case_insensitive_exact_match(self, user_client):
        exact = create_event(event_code="EVT-C1", category="Music")
        create_event(event_code="EVT-C2", category="Music Festival")
        create_event(event_code="EVT-C3", category="Sports")

        response = user_client.get(SEARCH_URL, {"category": "music"})
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [exact.id]

    def test_filter_by_start_date(self, user_client):
        create_event(
            event_code="EVT-SD1",
            event_datetime=datetime(2027, 5, 1, 10, 0, tzinfo=dt_timezone.utc),
        )
        included = create_event(
            event_code="EVT-SD2",
            event_datetime=datetime(2027, 6, 1, 10, 0, tzinfo=dt_timezone.utc),
        )

        response = user_client.get(
            SEARCH_URL, {"start_date": "2027-05-15T00:00:00Z"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [included.id]

    def test_filter_by_end_date(self, user_client):
        included = create_event(
            event_code="EVT-ED1",
            event_datetime=datetime(2027, 5, 1, 10, 0, tzinfo=dt_timezone.utc),
        )
        create_event(
            event_code="EVT-ED2",
            event_datetime=datetime(2027, 6, 1, 10, 0, tzinfo=dt_timezone.utc),
        )

        response = user_client.get(
            SEARCH_URL, {"end_date": "2027-05-15T00:00:00Z"}
        )
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [included.id]

    def test_includes_past_and_upcoming_events_by_default(self, user_client):
        past = create_event(
            event_code="EVT-PAST",
            event_datetime=datetime(2020, 1, 1, 12, 0, tzinfo=dt_timezone.utc),
        )
        future = create_event(
            event_code="EVT-FUT",
            event_datetime=datetime(2028, 1, 1, 12, 0, tzinfo=dt_timezone.utc),
        )

        response = user_client.get(SEARCH_URL)
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [past.id, future.id]

    def test_filter_by_min_price(self, user_client):
        create_event(event_code="EVT-MINP1", ticket_price=Decimal("20.00"))
        included = create_event(event_code="EVT-MINP2", ticket_price=Decimal("60.00"))

        response = user_client.get(SEARCH_URL, {"min_price": "30.00"})
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [included.id]

    def test_filter_by_max_price(self, user_client):
        included = create_event(event_code="EVT-MAXP1", ticket_price=Decimal("20.00"))
        create_event(event_code="EVT-MAXP2", ticket_price=Decimal("60.00"))

        response = user_client.get(SEARCH_URL, {"max_price": "30.00"})
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [included.id]

    def test_multiple_filters_combine_with_and_logic(self, user_client):
        target = create_event(
            event_code="EVT-AND-1",
            name="Rock Live",
            venue="City Arena",
            category="Music",
            event_datetime=datetime(2027, 7, 10, 18, 0, tzinfo=dt_timezone.utc),
            ticket_price=Decimal("40.00"),
        )
        # Fails venue
        create_event(
            event_code="EVT-AND-2",
            name="Rock Live",
            venue="Town Hall",
            category="Music",
            event_datetime=datetime(2027, 7, 10, 18, 0, tzinfo=dt_timezone.utc),
            ticket_price=Decimal("40.00"),
        )
        # Fails price
        create_event(
            event_code="EVT-AND-3",
            name="Rock Live",
            venue="City Arena",
            category="Music",
            event_datetime=datetime(2027, 7, 10, 18, 0, tzinfo=dt_timezone.utc),
            ticket_price=Decimal("100.00"),
        )

        response = user_client.get(
            SEARCH_URL,
            {
                "name": "rock",
                "venue": "arena",
                "category": "music",
                "start_date": "2027-07-01T00:00:00Z",
                "end_date": "2027-07-31T23:59:59Z",
                "min_price": "20.00",
                "max_price": "50.00",
            },
        )
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [target.id]

    def test_boundary_values_are_inclusive(self, user_client):
        boundary_dt = datetime(2027, 8, 15, 12, 0, tzinfo=dt_timezone.utc)
        exact_start = create_event(
            event_code="EVT-B1",
            event_datetime=boundary_dt,
            ticket_price=Decimal("25.00"),
        )
        exact_end = create_event(
            event_code="EVT-B2",
            event_datetime=datetime(2027, 8, 20, 12, 0, tzinfo=dt_timezone.utc),
            ticket_price=Decimal("75.00"),
        )

        resp_start = user_client.get(
            SEARCH_URL, {"start_date": "2027-08-15T12:00:00Z"}
        )
        assert resp_start.status_code == status.HTTP_200_OK
        assert [e["id"] for e in resp_start.data["results"]] == [
            exact_start.id,
            exact_end.id,
        ]

        resp_end = user_client.get(
            SEARCH_URL, {"end_date": "2027-08-20T12:00:00Z"}
        )
        assert resp_end.status_code == status.HTTP_200_OK
        assert [e["id"] for e in resp_end.data["results"]] == [
            exact_start.id,
            exact_end.id,
        ]

        resp_min = user_client.get(SEARCH_URL, {"min_price": "25.00"})
        assert resp_min.status_code == status.HTTP_200_OK
        assert [e["id"] for e in resp_min.data["results"]] == [
            exact_start.id,
            exact_end.id,
        ]

        resp_max = user_client.get(SEARCH_URL, {"max_price": "75.00"})
        assert resp_max.status_code == status.HTTP_200_OK
        assert [e["id"] for e in resp_max.data["results"]] == [
            exact_start.id,
            exact_end.id,
        ]


@pytest.mark.django_db
class TestEventSearchValidation:
    """Query parameter validation returning HTTP 400."""

    @pytest.mark.parametrize(
        "params",
        [
            {"start_date": "not-a-date"},
            {"end_date": "2027-99-99"},
            {"start_date": "2027-05-15T18:00:00"},
            {"end_date": "2027-05-15T18:00:00"},
            {"start_date": "2027-05-15T18:00:00+99:99"},
            {"end_date": "2027-05-15T18:00:00-25:00"},
            {
                "start_date": "2027-06-01T00:00:00Z",
                "end_date": "2027-05-01T00:00:00Z",
            },
            {"min_price": "-1.00"},
            {"max_price": "-0.01"},
            {"min_price": "abc"},
            {"max_price": "xyz"},
            {"min_price": "100.00", "max_price": "50.00"},
        ],
    )
    def test_invalid_query_parameters_return_400(self, user_client, params):
        response = user_client.get(SEARCH_URL, params)
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    @pytest.mark.parametrize(
        "datetime_str",
        [
            "2027-05-15T18:00:00Z",
            "2027-05-15T23:30:00+05:30",
            "2027-05-15T13:00:00-05:00",
        ],
    )
    def test_valid_timezone_aware_offsets_are_accepted(
        self, user_client, datetime_str
    ):
        event = create_event(
            event_code="EVT-TZ-OK",
            event_datetime=datetime(2027, 5, 15, 18, 0, tzinfo=dt_timezone.utc),
        )
        response = user_client.get(
            SEARCH_URL,
            {"start_date": datetime_str, "end_date": datetime_str},
        )
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [event.id]


@pytest.mark.django_db
class TestEventSearchEmptyAndPagination:
    """Empty/whitespace filters, empty results, pagination, and ordering."""

    def test_empty_and_whitespace_string_filters_are_ignored(self, user_client):
        event = create_event(event_code="EVT-WS-1", name="Jazz Night")

        response = user_client.get(
            SEARCH_URL,
            {"name": "   ", "venue": "", "category": "  \t  "},
        )
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 1
        assert [item["id"] for item in response.data["results"]] == [event.id]

    def test_non_matching_query_returns_empty_paginated_response(self, user_client):
        create_event(event_code="EVT-NONE-1", name="Jazz Night")

        response = user_client.get(SEARCH_URL, {"name": "NonexistentConcert"})
        assert response.status_code == status.HTTP_200_OK
        assert response.data == {
            "count": 0,
            "next": None,
            "previous": None,
            "results": [],
        }

    def test_search_default_page_size_is_10(self, user_client):
        base_dt = datetime(2027, 5, 1, 10, 0, tzinfo=dt_timezone.utc)
        for idx in range(15):
            create_event(
                event_code=f"EVT-SPG-{idx}",
                name="Summit Event",
                event_datetime=base_dt + timedelta(days=idx),
            )

        response = user_client.get(SEARCH_URL, {"name": "summit"})
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 15
        assert len(response.data["results"]) == 10
        assert response.data["next"] is not None
        assert response.data["previous"] is None

    def test_custom_page_size_and_filtering_before_pagination(self, user_client):
        base_dt = datetime(2027, 5, 1, 10, 0, tzinfo=dt_timezone.utc)
        matching = []
        for idx in range(12):
            matching.append(
                create_event(
                    event_code=f"EVT-MATCH-{idx}",
                    name=f"Tech Expo {idx}",
                    event_datetime=base_dt + timedelta(days=idx),
                )
            )
        for idx in range(5):
            create_event(
                event_code=f"EVT-OTHER-{idx}",
                name=f"Cooking Class {idx}",
                event_datetime=base_dt + timedelta(days=idx),
            )

        page2 = user_client.get(
            SEARCH_URL, {"name": "tech", "page": 2, "page_size": 5}
        )
        assert page2.status_code == status.HTTP_200_OK
        assert page2.data["count"] == 12
        assert len(page2.data["results"]) == 5
        assert [item["id"] for item in page2.data["results"]] == [
            e.id for e in matching[5:10]
        ]

    def test_search_page_size_capped_at_100(self, user_client):
        base_dt = datetime(2027, 5, 1, 10, 0, tzinfo=dt_timezone.utc)
        Event.objects.bulk_create(
            [
                Event(
                    event_code=f"EVT-SMAX-{idx}",
                    name="Bulk Event",
                    venue="Arena",
                    category="Music",
                    event_datetime=base_dt + timedelta(minutes=idx),
                    ticket_price=Decimal("10.00"),
                    seats_available=10,
                )
                for idx in range(105)
            ]
        )

        response = user_client.get(SEARCH_URL, {"name": "bulk", "page_size": 150})
        assert response.status_code == status.HTTP_200_OK
        assert response.data["count"] == 105
        assert len(response.data["results"]) == 100

    def test_search_results_ordered_by_event_datetime_then_id(self, user_client):
        same_dt = datetime(2027, 7, 1, 12, 0, tzinfo=dt_timezone.utc)
        later_dt = datetime(2027, 8, 1, 12, 0, tzinfo=dt_timezone.utc)
        earlier_dt = datetime(2027, 6, 1, 12, 0, tzinfo=dt_timezone.utc)

        ev_later = create_event(
            event_code="EVT-SO-L", name="Concert A", event_datetime=later_dt
        )
        ev_same_1 = create_event(
            event_code="EVT-SO-S1", name="Concert B", event_datetime=same_dt
        )
        ev_same_2 = create_event(
            event_code="EVT-SO-S2", name="Concert C", event_datetime=same_dt
        )
        ev_earlier = create_event(
            event_code="EVT-SO-E", name="Concert D", event_datetime=earlier_dt
        )

        response = user_client.get(SEARCH_URL, {"name": "concert"})
        assert response.status_code == status.HTTP_200_OK
        assert [item["id"] for item in response.data["results"]] == [
            ev_earlier.id,
            ev_same_1.id,
            ev_same_2.id,
            ev_later.id,
        ]
