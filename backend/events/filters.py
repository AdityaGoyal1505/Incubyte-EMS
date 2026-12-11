from decimal import Decimal

import django_filters
from django import forms
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from .models import Event


class TimezoneAwareDateTimeFormField(forms.DateTimeField):
    """Form field requiring a valid ISO-8601 datetime with an explicit timezone offset."""

    def to_python(self, value):
        if value in self.empty_values:
            return None
        if isinstance(value, str):
            try:
                parsed = parse_datetime(value)
            except ValueError as exc:
                raise forms.ValidationError(
                    "Enter a valid ISO-8601 datetime with a timezone offset."
                ) from exc
            if parsed is None:
                raise forms.ValidationError(
                    "Enter a valid ISO-8601 datetime with a timezone offset."
                )
            if timezone.is_naive(parsed):
                raise forms.ValidationError(
                    "Datetime must include an explicit timezone offset."
                )
            return parsed
        return super().to_python(value)


class TimezoneAwareDateTimeFilter(django_filters.Filter):
    """Filter using TimezoneAwareDateTimeFormField."""

    field_class = TimezoneAwareDateTimeFormField


class EventSearchFilterForm(forms.Form):
    """Validates cross-field date and price range constraints."""

    def clean(self):
        cleaned_data = super().clean()

        start_date = cleaned_data.get("start_date")
        end_date = cleaned_data.get("end_date")
        if start_date and end_date and start_date > end_date:
            raise forms.ValidationError(
                "start_date must not be later than end_date."
            )

        min_price = cleaned_data.get("min_price")
        max_price = cleaned_data.get("max_price")
        if (
            min_price is not None
            and max_price is not None
            and min_price > max_price
        ):
            raise forms.ValidationError(
                "min_price must not be greater than max_price."
            )

        return cleaned_data


class EventSearchFilter(django_filters.FilterSet):
    """FilterSet for GET /api/events/search."""

    name = django_filters.CharFilter(method="filter_trimmed_icontains")
    venue = django_filters.CharFilter(method="filter_trimmed_icontains")
    category = django_filters.CharFilter(method="filter_trimmed_iexact")
    start_date = TimezoneAwareDateTimeFilter(
        field_name="event_datetime", lookup_expr="gte"
    )
    end_date = TimezoneAwareDateTimeFilter(
        field_name="event_datetime", lookup_expr="lte"
    )
    min_price = django_filters.NumberFilter(
        field_name="ticket_price", lookup_expr="gte", min_value=Decimal("0.00")
    )
    max_price = django_filters.NumberFilter(
        field_name="ticket_price", lookup_expr="lte", min_value=Decimal("0.00")
    )

    class Meta:
        model = Event
        form = EventSearchFilterForm
        fields = [
            "name",
            "venue",
            "category",
            "start_date",
            "end_date",
            "min_price",
            "max_price",
        ]

    def filter_trimmed_icontains(self, queryset, name, value):
        cleaned = value.strip() if value else ""
        if not cleaned:
            return queryset
        return queryset.filter(**{f"{name}__icontains": cleaned})

    def filter_trimmed_iexact(self, queryset, name, value):
        cleaned = value.strip() if value else ""
        if not cleaned:
            return queryset
        return queryset.filter(**{f"{name}__iexact": cleaned})
