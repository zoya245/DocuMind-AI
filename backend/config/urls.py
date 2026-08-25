from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import (
    SpectacularAPIView,
    SpectacularSwaggerView,
    SpectacularRedocView,
)

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("rag.urls")),
    # OpenAPI schema
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="swagger-ui"),
    path("api/redoc/", SpectacularRedocView.as_view(url_name="schema"), name="redoc"),
]
# NOTE: MEDIA_* is intentionally NOT served here. Uploaded files and
# thumbnails go through owner-authenticated API views
# (DocumentFileView / DocumentThumbnailView) instead of static().
# If Django static() media serving is ever reintroduced for dev, keep it
# strictly behind DEBUG=True — a real deployment must serve files from
# Nginx/S3/CDN, never from the application process.
