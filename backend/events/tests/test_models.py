from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import IntegrityError, models, transaction
from django.utils import timezone


def _make_event_data(**overrides):
    data = {
        "event_code": "EVT-100",
        "name": "Tech Conference",
        "venue": "Main Auditorium",
        "category": "Technology",
        "event_datetime": datetime(2027, 5, 15, 18, 0, tzinfo=dt_timezone.utc),
        "ticket_price": Decimal("49.99"),
        "seats_available": 100,
    }
    data.update(overrides)
    return data


@pytest.mark.django_db
class TestEventModel:
    """Tests for the Event model validation, timestamps, and DB constraints."""

    def test_valid_event_creation(self):
        from events.models import Event

        event = Event(**_make_event_data())
        event.full_clean()
        event.save()

        assert event.pk is not None
        assert event.event_code == "EVT-100"
        assert event.name == "Tech Conference"
        assert event.venue == "Main Auditorium"
        assert event.category == "Technology"
        assert timezone.is_aware(event.event_datetime)
        assert event.ticket_price == Decimal("49.99")
        assert event.seats_available == 100

    def test_primary_key_uses_big_auto_field(self):
        from events.models import Event

        assert isinstance(Event._meta.pk, models.BigAutoField)

    def test_duplicate_event_code_is_rejected(self):
        from events.models import Event

        Event.objects.create(**_make_event_data(event_code="EVT-DUP"))

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Event.objects.create(**_make_event_data(event_code="EVT-DUP"))

    def test_case_insensitive_duplicate_event_code_fails_validation(self):
        from events.models import Event

        Event.objects.create(**_make_event_data(event_code="EVT-CASE-VAL"))
        duplicate = Event(**_make_event_data(event_code="evt-case-val"))

        with pytest.raises(ValidationError):
            duplicate.full_clean()

    def test_case_insensitive_duplicate_event_code_is_rejected(self):
        from events.models import Event

        Event.objects.create(**_make_event_data(event_code="EVT-CASE"))

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Event.objects.create(**_make_event_data(event_code="evt-case"))

    def test_updating_event_code_to_existing_code_fails_validation(self):
        from events.models import Event

        Event.objects.create(**_make_event_data(event_code="EVT-FIRST"))
        second = Event.objects.create(**_make_event_data(event_code="EVT-SECOND"))
        second.event_code = "evt-first"

        with pytest.raises(ValidationError):
            second.full_clean()

    def test_updating_event_code_to_existing_code_rejected_by_db_constraint(self):
        from events.models import Event

        Event.objects.create(**_make_event_data(event_code="EVT-ONE"))
        second = Event.objects.create(**_make_event_data(event_code="EVT-TWO"))
        second.event_code = "evt-one"

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                second.save()

    def test_updating_event_without_changing_code_succeeds(self):
        from events.models import Event

        event = Event.objects.create(**_make_event_data(event_code="EVT-SAME"))
        event.name = "Updated Conference Name"
        event.full_clean()
        event.save()

        event.refresh_from_db()
        assert event.event_code == "EVT-SAME"
        assert event.name == "Updated Conference Name"

    def test_updating_event_with_unique_code_succeeds(self):
        from events.models import Event

        event = Event.objects.create(**_make_event_data(event_code="EVT-OLD"))
        event.event_code = "EVT-NEW"
        event.full_clean()
        event.save()

        event.refresh_from_db()
        assert event.event_code == "EVT-NEW"

    def test_negative_ticket_price_fails_validation(self):
        from events.models import Event

        event = Event(**_make_event_data(ticket_price=Decimal("-1.00")))

        with pytest.raises(ValidationError):
            event.full_clean()

    def test_negative_ticket_price_rejected_by_db_constraint(self):
        from events.models import Event

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Event.objects.create(**_make_event_data(ticket_price=Decimal("-1.00")))

    def test_zero_ticket_price_is_accepted(self):
        from events.models import Event

        event = Event(**_make_event_data(ticket_price=Decimal("0.00")))
        event.full_clean()
        event.save()

        assert event.ticket_price == Decimal("0.00")

    def test_negative_available_seats_fails_validation(self):
        from events.models import Event

        event = Event(**_make_event_data(seats_available=-1))

        with pytest.raises(ValidationError):
            event.full_clean()

    def test_negative_available_seats_rejected_by_db_constraint(self):
        from events.models import Event

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Event.objects.create(**_make_event_data(seats_available=-1))

    def test_zero_available_seats_is_accepted(self):
        from events.models import Event

        event = Event(**_make_event_data(seats_available=0))
        event.full_clean()
        event.save()

        assert event.seats_available == 0

    def test_required_fields_are_validated(self):
        from events.models import Event

        event = Event()

        with pytest.raises(ValidationError) as exc_info:
            event.full_clean()

        errors = exc_info.value.message_dict
        for field in (
            "event_code",
            "name",
            "venue",
            "category",
            "event_datetime",
            "ticket_price",
            "seats_available",
        ):
            assert field in errors

    def test_creation_and_update_timestamps_behave_correctly(self):
        from events.models import Event

        event = Event.objects.create(**_make_event_data(event_code="EVT-TIME"))
        initial_created_at = event.created_at
        initial_updated_at = event.updated_at

        assert initial_created_at is not None
        assert initial_updated_at is not None
        assert timezone.is_aware(initial_created_at)
        assert timezone.is_aware(initial_updated_at)

        event.name = "Updated Tech Conference"
        event.save()
        event.refresh_from_db()

        assert event.created_at == initial_created_at
        assert event.updated_at >= initial_updated_at
