from rest_framework import serializers

from rag.models import Chunk, Conversation, Document, Message


class DocumentSerializer(serializers.ModelSerializer):
    # Write-only: accepted on upload, never serialized back out (the raw
    # storage path used to leak through GET responses). Downloads go through
    # the owner-authenticated /documents/<pk>/file/ endpoint instead.
    file = serializers.FileField(write_only=True)
    # Boolean capability flag, not a URL: thumbnails are fetched through the
    # owner-authenticated /documents/<pk>/thumbnail/ endpoint.
    has_thumbnail = serializers.SerializerMethodField()

    class Meta:
        model = Document
        # NOTE: no readable "file" or "thumbnail" storage paths — raw files
        # and card images are fetched via /documents/<pk>/file/ and
        # /thumbnail/, owner-authenticated endpoints. Serializing storage
        # paths would leak internal paths for no benefit.
        fields = [
            "id",
            "title",
            "file",
            "file_type",
            "status",
            "chunk_count",
            "error_message",
            "has_thumbnail",
            "preview_text",
            "created_at",
            "updated_at",
        ]
        read_only_fields = [
            "id",
            "title",
            "file_type",
            "status",
            "chunk_count",
            "error_message",
            "preview_text",
            "created_at",
            "updated_at",
        ]

    def get_has_thumbnail(self, obj) -> bool:
        return bool(obj.thumbnail)


class DocumentListSerializer(serializers.ModelSerializer):
    has_thumbnail = serializers.SerializerMethodField()

    class Meta:
        model = Document
        fields = [
            "id",
            "title",
            "file_type",
            "status",
            "chunk_count",
            "has_thumbnail",
            "preview_text",
            "created_at",
        ]

    def get_has_thumbnail(self, obj) -> bool:
        return bool(obj.thumbnail)


class ChunkSerializer(serializers.ModelSerializer):
    class Meta:
        model = Chunk
        fields = ["id", "text", "position", "token_count"]


class MessageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Message
        fields = ["id", "role", "content", "sources", "created_at"]
        read_only_fields = ["id", "role", "content", "sources", "created_at"]


class ConversationSerializer(serializers.ModelSerializer):
    message_count = serializers.SerializerMethodField()

    class Meta:
        model = Conversation
        fields = ["id", "title", "is_archived", "created_at", "message_count"]
        read_only_fields = ["id", "created_at", "message_count"]

    def get_message_count(self, obj):
        return obj.messages.count()


class ConversationDetailSerializer(serializers.ModelSerializer):
    messages = MessageSerializer(many=True, read_only=True)

    class Meta:
        model = Conversation
        fields = ["id", "title", "is_archived", "created_at", "messages"]
        read_only_fields = ["id", "created_at"]


class QueryRequestSerializer(serializers.Serializer):
    question = serializers.CharField(max_length=2000, trim_whitespace=True)
