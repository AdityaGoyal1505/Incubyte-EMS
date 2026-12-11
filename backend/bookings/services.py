from django.db import transaction
from django.utils import timezone

from events.models import Event

from .models import Booking


class BookingError(Exception):
    """Base exception for booking domain errors."""


class InvalidQuantityError(BookingError):
    """Raised when a ticket or seat quantity is not a positive integer."""


class InsufficientSeatsError(BookingError):
    """Raised when requested tickets exceed available event seats."""


class EventAlreadyStartedError(BookingError):
    """Raised when booking or cancelling at or after event start time."""


class BookingAlreadyCancelledError(BookingError):
    """Raised when attempting to cancel an already cancelled booking."""


class BookingPermissionError(BookingError):
    """Raised when a user attempts to cancel another user's booking."""


class EventNotFoundError(BookingError):
    """Raised when the target event does not exist."""


class BookingNotFoundError(BookingError):
    """Raised when the target booking does not exist."""


def _validate_positive_int(value, field_name):
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise InvalidQuantityError(f"{field_name} must be a positive integer.")


def create_booking(user, event_id, tickets):
    """Atomically book tickets for an event while locking the Event row."""
    _validate_positive_int(tickets, "tickets")

    with transaction.atomic():
        try:
            event = Event.objects.select_for_update().get(pk=event_id)
        except Event.DoesNotExist as exc:
            raise EventNotFoundError("Event not found.") from exc

        if event.event_datetime <= timezone.now():
            raise EventAlreadyStartedError(
                "Cannot book tickets for an event that has already started."
            )

        if tickets > event.seats_available:
            raise InsufficientSeatsError("Not enough seats available.")

        total_price = event.ticket_price * tickets
        event.seats_available -= tickets
        event.save(update_fields=["seats_available", "updated_at"])

        return Booking.objects.create(
            user=user,
            event=event,
            tickets=tickets,
            total_price=total_price,
            status=Booking.Status.CONFIRMED,
        )


def cancel_booking(user, booking_id):
    """Atomically cancel a confirmed booking and restore seats (Booking -> Event lock)."""
    with transaction.atomic():
        try:
            booking = Booking.objects.select_for_update().get(pk=booking_id)
        except Booking.DoesNotExist as exc:
            raise BookingNotFoundError("Booking not found.") from exc

        if booking.user_id != user.id:
            raise BookingPermissionError(
                "You do not have permission to cancel this booking."
            )

        if booking.status != Booking.Status.CONFIRMED:
            raise BookingAlreadyCancelledError(
                "Booking has already been cancelled."
            )

        event = Event.objects.select_for_update().get(pk=booking.event_id)

        if event.event_datetime <= timezone.now():
            raise EventAlreadyStartedError(
                "Cannot cancel a booking after the event has started."
            )

        booking.status = Booking.Status.CANCELLED
        booking.save(update_fields=["status"])

        event.seats_available += booking.tickets
        event.save(update_fields=["seats_available", "updated_at"])

        return booking


def add_event_seats(event_id, seats):
    """Atomically increment available seats for an event."""
    _validate_positive_int(seats, "seats")

    with transaction.atomic():
        try:
            event = Event.objects.select_for_update().get(pk=event_id)
        except Event.DoesNotExist as exc:
            raise EventNotFoundError("Event not found.") from exc

        event.seats_available += seats
        event.save(update_fields=["seats_available", "updated_at"])

        return event
