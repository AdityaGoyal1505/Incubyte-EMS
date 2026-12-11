from decimal import Decimal

from django.utils import timezone
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from .models import Event


class TimezoneAwareDateTimeField(serializers.DateTimeField):
    """DateTimeField that explicitly rejects naive datetimes without a timezone offset."""

    def to_internal_value(self, value):
        if isinstance(value, str):
            parsed = parse_datetime(value)
            if parsed is not None and timezone.is_naive(parsed):
                raise serializers.ValidationError(
                    "Event datetime must include a timezone offset."
                )
        elif hasattr(value, "tzinfo") and timezone.is_naive(value):
            raise serializers.ValidationError(
                "Event datetime must include a timezone offset."
            )
        return super().to_internal_value(value)


class EventSerializer(serializers.ModelSerializer):
    """Serializer for creating, listing, and updating events."""

    event_datetime = TimezoneAwareDateTimeField()
    ticket_price = serializers.DecimalField(
        max_digits=10,
        decimal_places=2,
        min_value=Decimal("0.00"),
    )
    seats_available = serializers.IntegerField(min_value=0)

    class Meta:
        model = Event
        fields = (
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
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def validate_event_code(self, value):
        queryset = Event.objects.filter(event_code__iexact=value)
        if self.instance is not None:
            queryset = queryset.exclude(pk=self.instance.pk)
        if queryset.exists():
            raise serializers.ValidationError(
                "An event with this event code already exists."
            )
        return value
