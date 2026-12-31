import json

from django.http import FileResponse
from rest_framework import generics, permissions, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.response import Response
from rest_framework.throttling import ScopedRateThrottle
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken

from rag.models import Chunk, Conversation, Document, Message
from rag.permissions import IsOwner
from rag.services.config import (
    ALLOWED_FILE_TYPES,
    CONTEXTUALIZATION_HISTORY_TURNS,
    MAX_FILE_SIZE_MB,
)
from rag.serializers import (
    ChunkSerializer,
    ConversationDetailSerializer,
    ConversationSerializer,
    DocumentListSerializer,
    DocumentSerializer,
    MessageSerializer,
    QueryRequestSerializer,
)
from rag.tasks import ingest_document_task


class LoginView(APIView):
    permission_classes = [permissions.AllowAny]
    # Brute-force protection: anonymous requests are keyed by client IP.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "login"

    def post(self, request):
        from django.contrib.auth import authenticate

        username = request.data.get("username")
        password = request.data.get("password")

        user = authenticate(username=username, password=password)
        if user is None:
            return Response(
                {"error": "Invalid credentials"},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        refresh = RefreshToken.for_user(user)
        return Response(
            {
                "access": str(refresh.access_token),
                "refresh": str(refresh),
                "user": {
                    "id": user.id,
                    "username": user.username,
                },
            }
        )


class TokenRefreshView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        from rest_framework_simplejwt.tokens import RefreshToken

        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response(
                {"error": "Refresh token required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            refresh = RefreshToken(refresh_token)
            return Response({"access": str(refresh.access_token)})
        except Exception:
            return Response(
                {"error": "Invalid refresh token"},
                status=status.HTTP_401_UNAUTHORIZED,
            )


class LogoutView(APIView):
    """
    Blacklist the supplied refresh token so it can no longer be used to obtain
    new access tokens.  The client should discard both the access and refresh
    tokens from its storage after calling this endpoint.

    POST /api/auth/logout/
    Body: {"refresh": "<refresh_token>"}
    Returns 200 on success, 400 if the token is missing or already blacklisted.
    """

    permission_classes = [permissions.AllowAny]

    def post(self, request):
        from rest_framework_simplejwt.tokens import RefreshToken
        from rest_framework_simplejwt.exceptions import TokenError

        refresh_token = request.data.get("refresh")
        if not refresh_token:
            return Response(
                {"error": "Refresh token required"},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            token = RefreshToken(refresh_token)
            token.blacklist()
            return Response({"detail": "Successfully logged out."}, status=status.HTTP_200_OK)
        except TokenError as e:
            return Response(
                {"error": str(e)},
                status=status.HTTP_400_BAD_REQUEST,
            )



class DocumentListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated, IsOwner]
    parser_classes = [MultiPartParser, FormParser]
    # Uploads kick off the whole ingestion pipeline — cap per-user abuse.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "upload"

    def get_throttles(self):
        # Do not throttle GET polling with the upload quota.
        if self.request.method == "POST":
            return super().get_throttles()
        return []

    def get_serializer_class(self):
        if self.request.method == "POST":
            return DocumentSerializer
        return DocumentListSerializer

    def get_queryset(self):
        return Document.objects.filter(owner=self.request.user)

    def perform_create(self, serializer):
        file = self.request.FILES.get("file")
        if not file:
            raise serializer.ValidationError({"file": "This field is required."})

        file_ext = file.name.rsplit(".", 1)[-1].lower()
        if file_ext not in ALLOWED_FILE_TYPES:
            raise serializer.ValidationError(
                {
                    "file": f"Unsupported file type: .{file_ext}. "
                    f"Allowed: {', '.join(sorted(ALLOWED_FILE_TYPES))}"
                }
            )

        max_size = MAX_FILE_SIZE_MB * 1024 * 1024
        if file.size > max_size:
            raise serializer.ValidationError(
                {"file": f"File too large. Maximum size is {MAX_FILE_SIZE_MB} MB."}
            )

        doc = serializer.save(
            owner=self.request.user,
            file=file,
            file_type=file_ext,
            title=file.name,
        )
        # str(): Celery's JSON task serializer cannot encode uuid.UUID.
        ingest_document_task.delay(str(doc.id))


class DocumentDetailView(generics.RetrieveDestroyAPIView):
    permission_classes = [permissions.IsAuthenticated, IsOwner]
    serializer_class = DocumentSerializer

    def get_queryset(self):
        return Document.objects.filter(owner=self.request.user)


class DocumentFileView(APIView):
    """Stream the original uploaded file — owner-only.

    Replaces Django's unauthenticated static() media serving: raw documents
    were previously downloadable by anyone who could guess the storage path
    (AUDIT_REPORT finding #4). Ownership follows the same pattern as the
    other document views.
    """

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        doc = generics.get_object_or_404(
            Document.objects.filter(owner=request.user), pk=pk
        )
        if not doc.file:
            return Response(
                {"error": "Document has no stored file"},
                status=status.HTTP_404_NOT_FOUND,
            )
        # Title carries the original filename+extension, so FileResponse can
        # set Content-Type/Content-Disposition from it.
        return FileResponse(
            doc.file.open("rb"),
            as_attachment=request.query_params.get("download") == "1",
            filename=doc.title,
        )


class DocumentThumbnailView(APIView):
    """Stream a document's card-preview PNG — owner-only."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, pk):
        doc = generics.get_object_or_404(
            Document.objects.filter(owner=request.user), pk=pk
        )
        if not doc.thumbnail:
            return Response(
                {"error": "No thumbnail available for this document"},
                status=status.HTTP_404_NOT_FOUND,
            )
        return FileResponse(doc.thumbnail.open("rb"), content_type="image/png")


class DocumentChunksView(generics.ListAPIView):
    """Ordered chunks of one document — backs the citation viewer.

    Unpaginated on purpose: the viewer needs every chunk to render the
    document flow and scroll to the cited one.
    """

    permission_classes = [permissions.IsAuthenticated, IsOwner]
    serializer_class = ChunkSerializer
    pagination_class = None
    queryset = Chunk.objects.none()  # router safety; real QS below

    def get_queryset(self):
        return (
            Chunk.objects.filter(
                document_id=self.kwargs["pk"],
                document__owner=self.request.user,
            )
            .order_by("position")
        )


class ConversationListCreateView(generics.ListCreateAPIView):
    permission_classes = [permissions.IsAuthenticated, IsOwner]
    serializer_class = ConversationSerializer

    def get_queryset(self):
        return Conversation.objects.filter(owner=self.request.user)

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)


class ConversationDeleteView(generics.DestroyAPIView):
    permission_classes = [permissions.IsAuthenticated, IsOwner]
    serializer_class = ConversationSerializer

    def get_queryset(self):
        return Conversation.objects.filter(owner=self.request.user)


class MessageListView(generics.ListAPIView):
    permission_classes = [permissions.IsAuthenticated, IsOwner]
    serializer_class = MessageSerializer
    # Full history on purpose — silently truncating chat to the first page
    # made older messages disappear from the UI (AUDIT_REPORT finding #1).
    # A single conversation's messages are small; completeness wins.
    pagination_class = None

    def get_queryset(self):
        conversation_id = self.kwargs["pk"]
        return Message.objects.filter(
            conversation__id=conversation_id,
            conversation__owner=self.request.user,
        )


class QueryView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    # Every query triggers embedding + rerank + (usually) two Groq calls —
    # per-user throttle protects the external API budget.
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "query"

    def post(self, request, pk):
        try:
            conversation = Conversation.objects.get(id=pk, owner=request.user)
        except Conversation.DoesNotExist:
            return Response(
                {"error": "Conversation not found"},
                status=status.HTTP_404_NOT_FOUND,
            )

        serializer = QueryRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        question = serializer.validated_data["question"]

        # Auto-title only fires on the very first exchange of a conversation
        is_first_exchange = not conversation.messages.exists()

        user_message = Message.objects.create(
            conversation=conversation,
            role=Message.Role.USER,
            content=question,
        )

        # Prior turns for conversational query rewriting, most recent first.
        # The just-saved current question is excluded: retrieval must resolve
        # it against history, not against itself.
        conversation_history = list(
            conversation.messages.exclude(id=user_message.id)
            .order_by("-created_at")
            .values("role", "content")[:CONTEXTUALIZATION_HISTORY_TURNS]
        )

        from rag.services.generation import generate_answer

        titled = {"done": False}

        def autotitle_events(answer_text: str):
            """Sub-generator: set the conversation title once, emit SSE event."""
            if not is_first_exchange or titled["done"]:
                return
            titled["done"] = True
            from rag.services.llm import generate_conversation_title

            title = generate_conversation_title(question, answer_text)[:255]
            conversation.title = title
            conversation.save(update_fields=["title"])
            yield f"event: title\ndata: {json.dumps({'title': title})}\n\n"

        def event_generator():
            full_answer = []
            sources = []
            used_rag_context = False
            completed = False

            def get_formatted_sources(src_list):
                # Exact citation keys (document_id / chunk_id / position) let
                # the frontend open the precise retrieved chunk instead of
                # fuzzy-matching excerpt text.
                return [
                    {
                        "document": r.chunk.document.title,
                        # str(): JSON-safe canonical form of UUID PKs.
                        "document_id": str(r.chunk.document_id),
                        "chunk_id": str(r.chunk.pk),
                        "position": r.chunk.position,
                        "excerpt": r.chunk.text[:200],
                        "score": round(r.score, 4),
                    }
                    for r in src_list
                ]

            try:
                for token, retrieved_sources, used_rag in generate_answer(
                    question, request.user.id, conversation_history
                ):
                    full_answer.append(token)
                    sources = retrieved_sources
                    used_rag_context = used_rag
                    yield f"event: token\ndata: {json.dumps({'text': token})}\n\n"

                completed = True
                content_to_save = "".join(full_answer)
                Message.objects.create(
                    conversation=conversation,
                    role=Message.Role.ASSISTANT,
                    content=content_to_save,
                    sources=get_formatted_sources(sources),
                )

                done_data = {
                    "sources": get_formatted_sources(sources),
                    "used_rag_context": used_rag_context,
                }
                yield f"event: done\ndata: {json.dumps(done_data)}\n\n"

                # Sent after done so titling never delays the answer stream
                yield from autotitle_events(content_to_save)

            except (GeneratorExit, KeyboardInterrupt):
                if not completed:
                    partial_text = "".join(full_answer)
                    interrupted_content = (
                        f"{partial_text}\n\n⚠️ *[Query was interrupted]*"
                        if partial_text
                        else "⚠️ *[Query was interrupted]*"
                    )
                    Message.objects.create(
                        conversation=conversation,
                        role=Message.Role.ASSISTANT,
                        content=interrupted_content,
                        sources=get_formatted_sources(sources),
                    )
                    yield from autotitle_events(partial_text)
                raise
            except Exception as e:
                if not completed:
                    partial_text = "".join(full_answer)
                    err_msg = f"⚠️ *[Query was interrupted: {str(e)}]*"
                    interrupted_content = (
                        f"{partial_text}\n\n{err_msg}" if partial_text else err_msg
                    )
                    Message.objects.create(
                        conversation=conversation,
                        role=Message.Role.ASSISTANT,
                        content=interrupted_content,
                        sources=get_formatted_sources(sources),
                    )
                    yield f"event: error\ndata: {json.dumps({'error': str(e)})}\n\n"

        from django.http import StreamingHttpResponse

        response = StreamingHttpResponse(
            event_generator(), content_type="text/event-stream"
        )
        response["Cache-Control"] = "no-cache"
        response["X-Accel-Buffering"] = "no"
        return response
