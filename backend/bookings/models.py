from decimal import Decimal

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Booking(models.Model):
    """Booking model preserving historical total price and protecting related records."""

    class Status(models.TextChoices):
        CONFIRMED = "CONFIRMED", "Confirmed"
        CANCELLED = "CANCELLED", "Cancelled"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    event = models.ForeignKey(
        "events.Event",
        on_delete=models.PROTECT,
        related_name="bookings",
    )
    tickets = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    total_price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.00"))],
    )
    booking_datetime = models.DateTimeField(auto_now_add=True)
    status = models.CharField(
        max_length=20,
        choices=Status.choices,
        default=Status.CONFIRMED,
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(tickets__gte=1),
                name="booking_tickets_at_least_one",
            ),
            models.CheckConstraint(
                condition=models.Q(total_price__gte=Decimal("0.00")),
                name="booking_total_price_non_negative",
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["CONFIRMED", "CANCELLED"]),
                name="booking_valid_status",
            ),
        ]

    def __str__(self):
        return f"Booking #{self.pk} - {self.user} - {self.event}"
