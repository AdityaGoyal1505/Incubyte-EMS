from datetime import datetime, timezone as dt_timezone
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.utils import timezone


@pytest.fixture
def sample_user():
    User = get_user_model()
    return User.objects.create_user(
        username="booking_user",
        email="booking_user@example.com",
        password="StrongPassword123!",
    )


@pytest.fixture
def sample_event():
    from events.models import Event

    return Event.objects.create(
        event_code="EVT-BOOK-001",
        name="Music Night",
        venue="City Hall",
        category="Music",
        event_datetime=datetime(2027, 6, 20, 19, 30, tzinfo=dt_timezone.utc),
        ticket_price=Decimal("25.00"),
        seats_available=50,
    )


@pytest.mark.django_db
class TestBookingModel:
    """Tests for the Booking model relationships, validation, and constraints."""

    def test_valid_booking_creation(self, sample_user, sample_event):
        from bookings.models import Booking

        booking = Booking(
            user=sample_user,
            event=sample_event,
            tickets=2,
            total_price=Decimal("50.00"),
        )
        booking.full_clean()
        booking.save()

        assert booking.pk is not None
        assert booking.tickets == 2
        assert booking.total_price == Decimal("50.00")

    def test_correct_user_and_event_relationships(self, sample_user, sample_event):
        from bookings.models import Booking

        booking = Booking.objects.create(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("25.00"),
        )

        assert booking.user == sample_user
        assert booking.event == sample_event
        user_bookings = getattr(sample_user, "bookings", None) or sample_user.booking_set
        event_bookings = getattr(sample_event, "bookings", None) or sample_event.booking_set
        assert booking in user_bookings.all()
        assert booking in event_bookings.all()

    def test_one_ticket_is_accepted(self, sample_user, sample_event):
        from bookings.models import Booking

        booking = Booking(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("25.00"),
        )
        booking.full_clean()
        booking.save()

        assert booking.tickets == 1

    @pytest.mark.parametrize("invalid_tickets", [0, -1])
    def test_zero_and_negative_ticket_quantities_fail_validation(
        self, sample_user, sample_event, invalid_tickets
    ):
        from bookings.models import Booking

        booking = Booking(
            user=sample_user,
            event=sample_event,
            tickets=invalid_tickets,
            total_price=Decimal("0.00"),
        )

        with pytest.raises(ValidationError):
            booking.full_clean()

    @pytest.mark.parametrize("invalid_tickets", [0, -1])
    def test_zero_and_negative_ticket_quantities_rejected_by_db_constraint(
        self, sample_user, sample_event, invalid_tickets
    ):
        from bookings.models import Booking

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Booking.objects.create(
                    user=sample_user,
                    event=sample_event,
                    tickets=invalid_tickets,
                    total_price=Decimal("0.00"),
                )

    def test_total_price_is_persisted_as_historical_snapshot(
        self, sample_user, sample_event
    ):
        from bookings.models import Booking

        booking = Booking.objects.create(
            user=sample_user,
            event=sample_event,
            tickets=2,
            total_price=Decimal("50.00"),
        )

        sample_event.ticket_price = Decimal("99.00")
        sample_event.save()
        booking.refresh_from_db()

        assert booking.total_price == Decimal("50.00")

    def test_negative_total_price_fails_validation(self, sample_user, sample_event):
        from bookings.models import Booking

        booking = Booking(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("-10.00"),
        )

        with pytest.raises(ValidationError):
            booking.full_clean()

    def test_negative_total_price_rejected_by_db_constraint(
        self, sample_user, sample_event
    ):
        from bookings.models import Booking

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Booking.objects.create(
                    user=sample_user,
                    event=sample_event,
                    tickets=1,
                    total_price=Decimal("-10.00"),
                )

    def test_default_status_is_confirmed(self, sample_user, sample_event):
        from bookings.models import Booking

        booking = Booking.objects.create(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("25.00"),
        )

        assert booking.status == "CONFIRMED"

    def test_cancelled_status_is_accepted(self, sample_user, sample_event):
        from bookings.models import Booking

        booking = Booking(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("25.00"),
            status="CANCELLED",
        )
        booking.full_clean()
        booking.save()

        assert booking.status == "CANCELLED"

    def test_invalid_status_fails_validation(self, sample_user, sample_event):
        from bookings.models import Booking

        booking = Booking(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("25.00"),
            status="PENDING",
        )

        with pytest.raises(ValidationError):
            booking.full_clean()

    def test_invalid_status_rejected_by_db_constraint(
        self, sample_user, sample_event
    ):
        from bookings.models import Booking

        with pytest.raises(IntegrityError):
            with transaction.atomic():
                Booking.objects.create(
                    user=sample_user,
                    event=sample_event,
                    tickets=1,
                    total_price=Decimal("25.00"),
                    status="PENDING",
                )

    def test_booking_timestamp_is_populated(self, sample_user, sample_event):
        from bookings.models import Booking

        booking = Booking.objects.create(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("25.00"),
        )

        assert booking.booking_datetime is not None
        assert timezone.is_aware(booking.booking_datetime)

    def test_user_and_event_deletion_protected_when_booking_exists(
        self, sample_user, sample_event
    ):
        from bookings.models import Booking

        Booking.objects.create(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("25.00"),
        )

        with pytest.raises(ProtectedError):
            sample_user.delete()

        with pytest.raises(ProtectedError):
            sample_event.delete()

    def test_repeated_bookings_for_same_user_and_event_are_allowed(
        self, sample_user, sample_event
    ):
        from bookings.models import Booking

        first_booking = Booking.objects.create(
            user=sample_user,
            event=sample_event,
            tickets=1,
            total_price=Decimal("25.00"),
        )
        second_booking = Booking.objects.create(
            user=sample_user,
            event=sample_event,
            tickets=2,
            total_price=Decimal("50.00"),
        )

        assert first_booking.pk != second_booking.pk
        assert Booking.objects.filter(user=sample_user, event=sample_event).count() == 2
