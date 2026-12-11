from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.db.models.functions import Lower


class Event(models.Model):
    """Event model with case-insensitive unique event code and non-negative constraints."""

    event_code = models.CharField(max_length=50)
    name = models.CharField(max_length=255)
    venue = models.CharField(max_length=255)
    category = models.CharField(max_length=100)
    event_datetime = models.DateTimeField()
    ticket_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    seats_available = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                Lower("event_code"),
                name="unique_event_code_case_insensitive",
            ),
            models.CheckConstraint(
                condition=models.Q(ticket_price__gte=Decimal("0.00")),
                name="event_ticket_price_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(seats_available__gte=0),
                name="event_seats_available_non_negative",
            ),
        ]

    def __str__(self):
        return f"{self.event_code} - {self.name}"
