from rest_framework import serializers

from .models import Booking


class StrictPositiveIntegerField(serializers.IntegerField):
    """IntegerField that explicitly rejects boolean values."""

    def to_internal_value(self, data):
        if isinstance(data, bool):
            raise serializers.ValidationError("A valid integer is required.")
        return super().to_internal_value(data)


class BookingCreateSerializer(serializers.Serializer):
    """Request serializer for POST /api/events/{id}/book."""

    tickets = StrictPositiveIntegerField(min_value=1)


class AddSeatsSerializer(serializers.Serializer):
    """Request serializer for POST /api/events/{id}/add-seats."""

    seats = StrictPositiveIntegerField(min_value=1)


class BookingSerializer(serializers.ModelSerializer):
    """Read-only serializer for Booking responses."""

    class Meta:
        model = Booking
        fields = (
            "id",
            "event",
            "tickets",
            "total_price",
            "booking_datetime",
            "status",
        )
        read_only_fields = fields
