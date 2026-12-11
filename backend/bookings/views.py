from rest_framework import generics, status
from rest_framework.permissions import IsAdminUser, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from events.serializers import EventSerializer

from .models import Booking
from .pagination import BookingPagination
from .serializers import AddSeatsSerializer, BookingCreateSerializer, BookingSerializer
from .services import (
    BookingAlreadyCancelledError,
    BookingError,
    BookingNotFoundError,
    BookingPermissionError,
    EventAlreadyStartedError,
    EventNotFoundError,
    InsufficientSeatsError,
    InvalidQuantityError,
    add_event_seats,
    cancel_booking,
    create_booking,
)

_EXCEPTION_STATUS_MAP = {
    InvalidQuantityError: status.HTTP_400_BAD_REQUEST,
    BookingPermissionError: status.HTTP_403_FORBIDDEN,
    EventNotFoundError: status.HTTP_404_NOT_FOUND,
    BookingNotFoundError: status.HTTP_404_NOT_FOUND,
    InsufficientSeatsError: status.HTTP_409_CONFLICT,
    EventAlreadyStartedError: status.HTTP_409_CONFLICT,
    BookingAlreadyCancelledError: status.HTTP_409_CONFLICT,
}


def _booking_error_response(exc):
    http_status = _EXCEPTION_STATUS_MAP.get(
        type(exc), status.HTTP_400_BAD_REQUEST
    )
    return Response({"detail": str(exc)}, status=http_status)


class BookEventView(APIView):
    """Book tickets for an event (authenticated users)."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        serializer = BookingCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            booking = create_booking(
                user=request.user,
                event_id=pk,
                tickets=serializer.validated_data["tickets"],
            )
        except BookingError as exc:
            return _booking_error_response(exc)

        return Response(
            BookingSerializer(booking).data,
            status=status.HTTP_201_CREATED,
        )


class MyBookingsView(generics.ListAPIView):
    """List bookings belonging to the authenticated user."""

    permission_classes = [IsAuthenticated]
    serializer_class = BookingSerializer
    pagination_class = BookingPagination

    def get_queryset(self):
        return Booking.objects.filter(user=self.request.user).order_by(
            "-booking_datetime", "-id"
        )


class CancelBookingView(APIView):
    """Cancel a confirmed booking owned by the authenticated user."""

    permission_classes = [IsAuthenticated]

    def post(self, request, pk):
        try:
            booking = cancel_booking(user=request.user, booking_id=pk)
        except BookingError as exc:
            return _booking_error_response(exc)

        return Response(
            BookingSerializer(booking).data,
            status=status.HTTP_200_OK,
        )


class AddEventSeatsView(APIView):
    """Add seat inventory to an existing event (admin only)."""

    permission_classes = [IsAdminUser]

    def post(self, request, pk):
        serializer = AddSeatsSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        try:
            event = add_event_seats(
                event_id=pk,
                seats=serializer.validated_data["seats"],
            )
        except BookingError as exc:
            return _booking_error_response(exc)

        return Response(
            EventSerializer(event).data,
            status=status.HTTP_200_OK,
        )
