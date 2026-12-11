from datetime import datetime, timedelta, timezone as dt_timezone
from decimal import Decimal
import threading

import pytest
from django.contrib.auth import get_user_model
from django.db import connections
from django.utils import timezone

from bookings.models import Booking
from events.models import Event


def create_user(username="svc_user", email=None, is_staff=False):
    User = get_user_model()
    return User.objects.create_user(
        username=username,
        email=email or f"{username}@example.com",
        password="StrongPassword123!",
        is_staff=is_staff,
    )


def create_event(**overrides):
    defaults = {
        "event_code": "EVT-SVC-1",
        "name": "Service Test Event",
        "venue": "Main Hall",
        "category": "Music",
        "event_datetime": timezone.now() + timedelta(days=7),
        "ticket_price": Decimal("40.00"),
        "seats_available": 10,
    }
    defaults.update(overrides)
    return Event.objects.create(**defaults)


@pytest.mark.django_db
class TestBookingCreationService:
    """Service-layer tests for atomic ticket booking."""

    def test_successful_booking_decrements_seats_and_calculates_total(self):
        from bookings.services import create_booking

        user = create_user("booker1")
        event = create_event(
            event_code="EVT-B-OK", ticket_price=Decimal("25.50"), seats_available=10
        )

        booking = create_booking(user=user, event_id=event.id, tickets=3)

        event.refresh_from_db()
        assert booking.pk is not None
        assert booking.user == user
        assert booking.event == event
        assert booking.tickets == 3
        assert booking.total_price == Decimal("76.50")
        assert booking.status == Booking.Status.CONFIRMED
        assert event.seats_available == 7

    def test_historical_total_price_unchanged_after_event_price_update(self):
        from bookings.services import create_booking

        user = create_user("booker_hist")
        event = create_event(
            event_code="EVT-B-HIST", ticket_price=Decimal("30.00"), seats_available=10
        )
        booking = create_booking(user=user, event_id=event.id, tickets=2)

        event.ticket_price = Decimal("99.00")
        event.save()
        booking.refresh_from_db()

        assert booking.total_price == Decimal("60.00")

    @pytest.mark.parametrize("bad_tickets", [0, -1, "2", 1.5, None, True, False])
    def test_invalid_ticket_quantity_raises_error(self, bad_tickets):
        from bookings.services import InvalidQuantityError, create_booking

        user = create_user("booker_bad_qty")
        event = create_event(event_code="EVT-B-QTY", seats_available=10)

        with pytest.raises(InvalidQuantityError):
            create_booking(user=user, event_id=event.id, tickets=bad_tickets)

        event.refresh_from_db()
        assert event.seats_available == 10

    def test_insufficient_seats_raises_error(self):
        from bookings.services import InsufficientSeatsError, create_booking

        user = create_user("booker_insuff")
        event = create_event(event_code="EVT-B-INSUFF", seats_available=2)

        with pytest.raises(InsufficientSeatsError):
            create_booking(user=user, event_id=event.id, tickets=3)

        event.refresh_from_db()
        assert event.seats_available == 2
        assert Booking.objects.filter(event=event).count() == 0

    def test_booking_after_event_start_raises_error(self):
        from bookings.services import EventAlreadyStartedError, create_booking

        user = create_user("booker_late")
        event = create_event(
            event_code="EVT-B-PAST",
            event_datetime=timezone.now() - timedelta(minutes=1),
            seats_available=10,
        )

        with pytest.raises(EventAlreadyStartedError):
            create_booking(user=user, event_id=event.id, tickets=1)

        event.refresh_from_db()
        assert event.seats_available == 10

    def test_booking_at_exact_event_start_time_raises_error(self, monkeypatch):
        from bookings.services import EventAlreadyStartedError, create_booking

        fixed_now = datetime(2027, 6, 1, 12, 0, tzinfo=dt_timezone.utc)
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)

        user = create_user("booker_exact_start")
        event = create_event(
            event_code="EVT-B-EXACT",
            event_datetime=fixed_now,
            seats_available=10,
        )

        with pytest.raises(EventAlreadyStartedError):
            create_booking(user=user, event_id=event.id, tickets=1)

        event.refresh_from_db()
        assert event.seats_available == 10

    def test_missing_event_raises_not_found(self):
        from bookings.services import EventNotFoundError, create_booking

        user = create_user("booker_missing")

        with pytest.raises(EventNotFoundError):
            create_booking(user=user, event_id=999999, tickets=1)

    def test_transaction_rollback_when_booking_creation_fails(self, monkeypatch):
        from bookings.services import create_booking

        user = create_user("booker_rb")
        event = create_event(event_code="EVT-B-RB", seats_available=10)

        def fail_create(*args, **kwargs):
            raise RuntimeError("Simulated DB failure")

        monkeypatch.setattr(Booking.objects, "create", fail_create)

        with pytest.raises(RuntimeError):
            create_booking(user=user, event_id=event.id, tickets=4)

        event.refresh_from_db()
        assert event.seats_available == 10
        assert Booking.objects.filter(event=event).count() == 0


@pytest.mark.django_db(transaction=True)
class TestBookingConcurrencyService:
    """PostgreSQL concurrency tests using separate connections and row locking."""

    def test_concurrent_bookings_cannot_oversell_inventory(self):
        from bookings.services import InsufficientSeatsError, create_booking

        event = create_event(event_code="EVT-CONC-BOOK", seats_available=3)
        users = [create_user(f"conc_user_{i}") for i in range(5)]
        barrier = threading.Barrier(len(users))
        results = []
        errors = []
        unexpected_errors = []
        lock = threading.Lock()

        def worker(u):
            try:
                barrier.wait(timeout=5)
                booking = create_booking(user=u, event_id=event.id, tickets=2)
                with lock:
                    results.append(booking.id)
            except InsufficientSeatsError as exc:
                with lock:
                    errors.append(exc)
            except Exception as exc:
                with lock:
                    unexpected_errors.append(exc)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=worker, args=(u,)) for u in users]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        event.refresh_from_db()
        assert unexpected_errors == []
        assert len(results) == 1
        assert len(errors) == 4
        assert event.seats_available == 1
        assert Booking.objects.filter(event=event, status=Booking.Status.CONFIRMED).count() == 1

    def test_concurrent_double_cancellation_restores_seats_once(self):
        from bookings.services import (
            BookingAlreadyCancelledError,
            cancel_booking,
            create_booking,
        )

        user = create_user("conc_cancel_user")
        event = create_event(event_code="EVT-CONC-CANC", seats_available=10)
        booking = create_booking(user=user, event_id=event.id, tickets=4)

        barrier = threading.Barrier(2)
        successes = []
        errors = []
        unexpected_errors = []
        lock = threading.Lock()

        def worker():
            try:
                barrier.wait(timeout=5)
                cancelled = cancel_booking(user=user, booking_id=booking.id)
                with lock:
                    successes.append(cancelled.id)
            except BookingAlreadyCancelledError as exc:
                with lock:
                    errors.append(exc)
            except Exception as exc:
                with lock:
                    unexpected_errors.append(exc)
            finally:
                connections.close_all()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        event.refresh_from_db()
        booking.refresh_from_db()
        assert unexpected_errors == []
        assert len(successes) == 1
        assert len(errors) == 1
        assert booking.status == Booking.Status.CANCELLED
        assert event.seats_available == 10


@pytest.mark.django_db
class TestBookingCancellationService:
    """Service-layer tests for atomic booking cancellation."""

    def test_successful_cancellation_restores_seats_and_preserves_record(self):
        from bookings.services import cancel_booking, create_booking

        user = create_user("canceler1")
        event = create_event(event_code="EVT-C-OK", seats_available=10)
        booking = create_booking(user=user, event_id=event.id, tickets=3)

        cancelled = cancel_booking(user=user, booking_id=booking.id)

        event.refresh_from_db()
        booking.refresh_from_db()
        assert cancelled.status == Booking.Status.CANCELLED
        assert booking.status == Booking.Status.CANCELLED
        assert event.seats_available == 10
        assert Booking.objects.filter(pk=booking.id).exists() is True

    def test_double_cancellation_rejected_without_restoring_seats_twice(self):
        from bookings.services import (
            BookingAlreadyCancelledError,
            cancel_booking,
            create_booking,
        )

        user = create_user("canceler_dup")
        event = create_event(event_code="EVT-C-DUP", seats_available=10)
        booking = create_booking(user=user, event_id=event.id, tickets=3)

        cancel_booking(user=user, booking_id=booking.id)
        with pytest.raises(BookingAlreadyCancelledError):
            cancel_booking(user=user, booking_id=booking.id)

        event.refresh_from_db()
        assert event.seats_available == 10

    def test_cancellation_after_event_start_rejected(self):
        from bookings.services import EventAlreadyStartedError, cancel_booking

        user = create_user("canceler_late")
        event = create_event(
            event_code="EVT-C-LATE",
            event_datetime=timezone.now() - timedelta(minutes=5),
            seats_available=5,
        )
        booking = Booking.objects.create(
            user=user,
            event=event,
            tickets=2,
            total_price=Decimal("80.00"),
            status=Booking.Status.CONFIRMED,
        )

        with pytest.raises(EventAlreadyStartedError):
            cancel_booking(user=user, booking_id=booking.id)

        event.refresh_from_db()
        booking.refresh_from_db()
        assert booking.status == Booking.Status.CONFIRMED
        assert event.seats_available == 5

    def test_cancellation_at_exact_event_start_time_rejected(self, monkeypatch):
        from bookings.services import EventAlreadyStartedError, cancel_booking

        fixed_now = datetime(2027, 6, 1, 12, 0, tzinfo=dt_timezone.utc)
        monkeypatch.setattr(timezone, "now", lambda: fixed_now)

        user = create_user("canceler_exact")
        event = create_event(
            event_code="EVT-C-EXACT",
            event_datetime=fixed_now,
            seats_available=5,
        )
        booking = Booking.objects.create(
            user=user,
            event=event,
            tickets=2,
            total_price=Decimal("80.00"),
            status=Booking.Status.CONFIRMED,
        )

        with pytest.raises(EventAlreadyStartedError):
            cancel_booking(user=user, booking_id=booking.id)

        event.refresh_from_db()
        booking.refresh_from_db()
        assert booking.status == Booking.Status.CONFIRMED
        assert event.seats_available == 5

    def test_another_users_booking_cannot_be_cancelled(self):
        from bookings.services import (
            BookingPermissionError,
            cancel_booking,
            create_booking,
        )

        owner = create_user("owner_u")
        other = create_user("other_u")
        event = create_event(event_code="EVT-C-PERM", seats_available=10)
        booking = create_booking(user=owner, event_id=event.id, tickets=2)

        with pytest.raises(BookingPermissionError):
            cancel_booking(user=other, booking_id=booking.id)

        event.refresh_from_db()
        booking.refresh_from_db()
        assert booking.status == Booking.Status.CONFIRMED
        assert event.seats_available == 8

    def test_transaction_rollback_preserves_booking_and_seats_on_cancel_error(
        self, monkeypatch
    ):
        from bookings.services import cancel_booking, create_booking

        user = create_user("cancel_rb")
        event = create_event(event_code="EVT-C-RB", seats_available=10)
        booking = create_booking(user=user, event_id=event.id, tickets=2)

        def fail_event_save(*args, **kwargs):
            raise RuntimeError("Simulated DB error on event save")

        monkeypatch.setattr(Event, "save", fail_event_save)

        with pytest.raises(RuntimeError):
            cancel_booking(user=user, booking_id=booking.id)

        event.refresh_from_db()
        booking.refresh_from_db()
        assert booking.status == Booking.Status.CONFIRMED
        assert event.seats_available == 8


@pytest.mark.django_db
class TestAddSeatsService:
    """Service-layer tests for admin seat inventory addition."""

    def test_successful_inventory_increment(self):
        from bookings.services import add_event_seats

        event = create_event(event_code="EVT-ADD-OK", seats_available=10)
        updated = add_event_seats(event_id=event.id, seats=15)

        event.refresh_from_db()
        assert updated.seats_available == 25
        assert event.seats_available == 25

    @pytest.mark.parametrize("bad_seats", [0, -3, "5", 2.5, None, True, False])
    def test_invalid_seat_quantity_rejected(self, bad_seats):
        from bookings.services import InvalidQuantityError, add_event_seats

        event = create_event(event_code="EVT-ADD-BAD", seats_available=10)

        with pytest.raises(InvalidQuantityError):
            add_event_seats(event_id=event.id, seats=bad_seats)

        event.refresh_from_db()
        assert event.seats_available == 10

    def test_missing_event_rejected(self):
        from bookings.services import EventNotFoundError, add_event_seats

        with pytest.raises(EventNotFoundError):
            add_event_seats(event_id=999999, seats=5)
