from django.contrib import admin

from rag.models import Chunk, Conversation, Document, Message


class ChunkInline(admin.TabularInline):
    model = Chunk
    extra = 0
    readonly_fields = ("text", "position", "token_count")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "file_type", "status", "chunk_count", "created_at")
    list_filter = ("status", "file_type", "created_at")
    search_fields = ("title",)
    readonly_fields = ("created_at", "updated_at")
    inlines = [ChunkInline]


@admin.register(Conversation)
class ConversationAdmin(admin.ModelAdmin):
    list_display = ("title", "owner", "is_archived", "created_at")
    list_filter = ("is_archived", "created_at")
    search_fields = ("title",)


@admin.register(Message)
class MessageAdmin(admin.ModelAdmin):
    list_display = ("conversation", "role", "content_preview", "created_at")
    list_filter = ("role", "created_at")
    readonly_fields = ("created_at",)

    def content_preview(self, obj):
        return obj.content[:100] + "..." if len(obj.content) > 100 else obj.content
