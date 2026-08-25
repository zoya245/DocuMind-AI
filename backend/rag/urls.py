from django.urls import path

from rag import views

urlpatterns = [
    # Auth
    path("auth/login/", views.LoginView.as_view(), name="login"),
    path("auth/refresh/", views.TokenRefreshView.as_view(), name="token-refresh"),
    path("auth/logout/", views.LogoutView.as_view(), name="logout"),
    # Documents
    path("documents/", views.DocumentListCreateView.as_view(), name="document-list"),
    path(
        "documents/<uuid:pk>/",
        views.DocumentDetailView.as_view(),
        name="document-detail",
    ),
    path(
        "documents/<uuid:pk>/file/",
        views.DocumentFileView.as_view(),
        name="document-file",
    ),
    path(
        "documents/<uuid:pk>/thumbnail/",
        views.DocumentThumbnailView.as_view(),
        name="document-thumbnail",
    ),
    path(
        "documents/<uuid:pk>/chunks/",
        views.DocumentChunksView.as_view(),
        name="document-chunks",
    ),
    # Conversations
    path(
        "conversations/",
        views.ConversationListCreateView.as_view(),
        name="conversation-list",
    ),
    path(
        "conversations/<uuid:pk>/",
        views.ConversationDeleteView.as_view(),
        name="conversation-delete",
    ),
    path(
        "conversations/<uuid:pk>/messages/",
        views.MessageListView.as_view(),
        name="message-list",
    ),
    path(
        "conversations/<uuid:pk>/query/",
        views.QueryView.as_view(),
        name="query",
    ),
]
