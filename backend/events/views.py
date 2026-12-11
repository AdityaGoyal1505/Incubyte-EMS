from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import generics, status
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.permissions import IsAdminOrAuthenticatedReadOnly

from .filters import EventSearchFilter
from .models import Event
from .pagination import EventPagination
from .serializers import EventSerializer


class EventListCreateView(generics.ListCreateAPIView):
    """List events for authenticated users or create an event (admin only)."""

    serializer_class = EventSerializer
    permission_classes = [IsAdminOrAuthenticatedReadOnly]
    pagination_class = EventPagination
    queryset = Event.objects.all().order_by("event_datetime", "id")


class EventSearchView(generics.ListAPIView):
    """Search and filter events for authenticated users."""

    serializer_class = EventSerializer
    permission_classes = [IsAuthenticated]
    pagination_class = EventPagination
    filter_backends = [DjangoFilterBackend]
    filterset_class = EventSearchFilter
    queryset = Event.objects.all().order_by("event_datetime", "id")


class EventDetailView(APIView):
    """Update or delete an existing event (admin only)."""

    permission_classes = [IsAdminOrAuthenticatedReadOnly]

    def put(self, request, pk):
        event = get_object_or_404(Event, pk=pk)
        serializer = EventSerializer(event, data=request.data)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(serializer.data, status=status.HTTP_200_OK)

    def delete(self, request, pk):
        event = get_object_or_404(Event, pk=pk)
        if event.bookings.exists():
            return Response(
                {"detail": "Cannot delete an event with existing booking history."},
                status=status.HTTP_409_CONFLICT,
            )
        try:
            event.delete()
        except ProtectedError:
            return Response(
                {"detail": "Cannot delete an event with existing booking history."},
                status=status.HTTP_409_CONFLICT,
            )
        return Response(status=status.HTTP_204_NO_CONTENT)
