from django.urls import path

from .views import AddEventSeatsView, BookEventView, CancelBookingView, MyBookingsView

urlpatterns = [
    path("events/<int:pk>/book", BookEventView.as_view(), name="event-book"),
    path(
        "events/<int:pk>/add-seats",
        AddEventSeatsView.as_view(),
        name="event-add-seats",
    ),
    path("bookings/me", MyBookingsView.as_view(), name="my-bookings"),
    path(
        "bookings/<int:pk>/cancel",
        CancelBookingView.as_view(),
        name="booking-cancel",
    ),
]
