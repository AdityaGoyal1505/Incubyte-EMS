from rest_framework.pagination import PageNumberPagination


class BookingPagination(PageNumberPagination):
    """Pagination settings for user booking listings."""

    page_size = 10
    page_size_query_param = "page_size"
    max_page_size = 100
