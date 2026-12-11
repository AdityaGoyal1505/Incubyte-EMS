from django.urls import path

from .views import EventDetailView, EventListCreateView, EventSearchView

urlpatterns = [
    path("events", EventListCreateView.as_view(), name="event-list-create"),
    path("events/search", EventSearchView.as_view(), name="event-search"),
    path("events/<int:pk>", EventDetailView.as_view(), name="event-detail"),
]
