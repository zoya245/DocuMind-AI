"""Tests for RAG-vs-general-knowledge fallback branching.

All external boundaries (retrieval, Groq streaming) are mocked, so these
tests run without a database connection or API access:

    cd backend && python manage.py test rag
"""

import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.base import ContentFile
from django.db import IntegrityError, transaction
from django.test import SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from rag.models import Chunk, Conversation, Document, Message
from rag.services import generation
from rag.services.ingestion import store_chunks
from rag.services.thumbnails import (
    PREVIEW_TEXT_MAX_CHARS,
    THUMBNAIL_MAX_WIDTH,
    extract_preview_text,
    generate_thumbnail,
    rasterize_pdf_first_page,
)


def make_source(score, text="chunk text about the topic", title="Doc", position=0):
    """Fake RetrievalResult — only the attributes generate_answer touches."""
    chunk = SimpleNamespace(
        text=text, position=position, document=SimpleNamespace(title=title)
    )
    return SimpleNamespace(chunk=chunk, score=score)


class FallbackBranchingTests(SimpleTestCase):
    def _run(self, sources, mode="vector", reranking=False, threshold=0.55):
        captured = {}

        def fake_stream(prompt):
            captured["prompt"] = prompt
            yield "token1"
            yield "token2"

        with patch.object(
            generation, "retrieve_relevant_chunks", return_value=sources
        ), patch.object(
            generation, "query_llm_streaming", side_effect=fake_stream
        ), patch.object(
            generation, "RETRIEVAL_MODE", mode
        ), patch.object(
            generation, "ENABLE_RERANKING", reranking
        ), patch.object(
            generation, "RAG_SIMILARITY_THRESHOLD", threshold
        ):
            outputs = list(generation.generate_answer("What is X?", user_id=1))

        tokens = [t for t, _, _ in outputs]
        src_lists = [s for _, s, _ in outputs]
        used_flags = [u for _, _, u in outputs]
        return captured["prompt"], tokens, src_lists, used_flags

    def test_strong_match_uses_rag_path(self):
        sources = [make_source(0.82)]
        prompt, tokens, src_lists, used_flags = self._run(sources)

        self.assertEqual(tokens, ["token1", "token2"])
        self.assertTrue(all(used_flags))
        self.assertTrue(all(s == sources for s in src_lists))
        self.assertIn("[Source 1]", prompt)
        self.assertIn("chunk text about the topic", prompt)
        self.assertIn("Question: What is X?", prompt)

    def test_no_matching_context_uses_fallback_path(self):
        prompt, tokens, src_lists, used_flags = self._run([])

        self.assertEqual(tokens, ["token1", "token2"])
        self.assertFalse(any(used_flags))
        self.assertTrue(all(s == [] for s in src_lists))
        self.assertIn("Question: What is X?", prompt)
        self.assertNotIn("[Source 1]", prompt)
        self.assertNotIn("Context:", prompt)
        self.assertNotIn("search", prompt.lower())

    def test_top_chunk_below_threshold_uses_fallback_path(self):
        prompt, _, src_lists, used_flags = self._run([make_source(0.31)])

        self.assertFalse(any(used_flags))
        self.assertTrue(all(s == [] for s in src_lists))
        self.assertNotIn("Context:", prompt)
        self.assertIn("Question: What is X?", prompt)

    def test_threshold_is_configurable(self):
        # 0.60 clears the default 0.55 but not a raised threshold of 0.75.
        _, _, _, used_flags = self._run([make_source(0.60)], threshold=0.75)

        self.assertFalse(any(used_flags))

    def test_non_cosine_stage_scores_bypass_cosine_threshold(self):
        # Cross-encoder logits are not cosine similarities; a strong logit
        # must still take the RAG path despite being numerically above 0.55.
        _, _, _, used_flags = self._run(
            [make_source(3.4)], mode="hybrid", reranking=True
        )
        self.assertTrue(all(used_flags))

    def test_rag_prompt_contains_irrelevance_safety_net(self):
        prompt = generation.assemble_prompt("Q?", [make_source(0.9)])

        self.assertIn(
            "If the provided context is not actually relevant to answering "
            "the question, ignore it and answer using your own knowledge",
            prompt,
        )
        self.assertIn(
            "Never tell the user the context was irrelevant", prompt
        )

    def test_fallback_prompt_has_no_context_or_search_mention(self):
        prompt = generation.assemble_fallback_prompt("Ma question ?")
        lowered = prompt.lower()

        self.assertNotIn("context:", lowered)
        self.assertNotIn("search", lowered)
        self.assertIn("Ma question ?", prompt)


class RelevanceGateTests(SimpleTestCase):
    def test_empty_sources_are_never_relevant(self):
        self.assertFalse(generation._has_relevant_context([]))

    def test_single_vector_result_is_gated_by_cosine_threshold(self):
        with patch.object(generation, "RETRIEVAL_MODE", "vector"), \
                patch.object(generation, "ENABLE_RERANKING", False), \
                patch.object(generation, "RAG_SIMILARITY_THRESHOLD", 0.55):
            self.assertTrue(generation._has_relevant_context([make_source(0.9)]))
            self.assertFalse(generation._has_relevant_context([make_source(0.2)]))


def _write_sample_pdf(path: str) -> None:
    """Create a genuine one-page PDF via PyMuPDF (no fixtures needed)."""
    import fitz

    pdf = fitz.open()
    page = pdf.new_page(width=612, height=792)
    page.insert_text((72, 90), "Quarterly Retrieval Report", fontsize=20,
                     fontname="helv")
    for i in range(14):
        page.insert_text(
            (72, 140 + i * 16),
            f"Paragraph {i}: dense passage about embeddings and recall.",
            fontsize=10,
            fontname="helv",
        )
    pdf.save(path)
    pdf.close()


class ThumbnailServiceTests(SimpleTestCase):
    def test_pdf_first_page_rasterizes_to_png_within_width_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = str(Path(tmp) / "sample.pdf")
            _write_sample_pdf(pdf_path)

            png_bytes = rasterize_pdf_first_page(pdf_path)

        self.assertIsNotNone(png_bytes)
        self.assertTrue(png_bytes.startswith(b"\x89PNG"))
        # Width lives at a fixed offset in the IHDR chunk; reading it
        # directly avoids PyMuPDF-version-specific decode APIs.
        pixel_width = int.from_bytes(png_bytes[16:20], "big")
        self.assertLessEqual(pixel_width, THUMBNAIL_MAX_WIDTH)

    def test_preview_text_is_truncated_to_budget(self):
        with tempfile.TemporaryDirectory() as tmp:
            txt_path = Path(tmp) / "notes.txt"
            txt_path.write_text("line\n" * 500, encoding="utf-8")

            head = extract_preview_text(str(txt_path))

        self.assertEqual(len(head), PREVIEW_TEXT_MAX_CHARS)

    def test_generate_thumbnail_survives_missing_file(self):
        doc = MagicMock()
        doc.id = 42
        doc.file_type = "pdf"
        doc.file.path = "Z:/does/not/exist.pdf"
        doc.thumbnail = None

        # Must not raise — preview failure can never break ingestion.
        generate_thumbnail(doc)
        doc.save.assert_not_called()

    def test_generate_thumbnail_ignores_unsupported_types(self):
        doc = MagicMock()
        doc.id = 7
        doc.file_type = "docx"

        generate_thumbnail(doc)
        doc.save.assert_not_called()


def _make_user(username: str):
    return get_user_model().objects.create_user(username=username, password="pw12345!")


def _make_document(owner) -> Document:
    return Document.objects.create(owner=owner, title="t.pdf", file_type="pdf")


@patch("rag.services.ingestion._count_tokens", return_value=5)
class ChunkStorageIdempotencyTests(TestCase):
    """Re-ingesting the same document must never duplicate index entries.

    Regression test for AUDIT_REPORT finding #2: a Celery retry after a
    partial insert used to duplicate every chunk of the document.
    """

    def _chunks(self, prefix: str):
        return [
            {"text": f"{prefix} chunk zero", "position": 0},
            {"text": f"{prefix} chunk one", "position": 1},
            {"text": f"{prefix} chunk two", "position": 2},
        ]

    # VectorField(dimensions=1024) — placeholder vectors matching that shape.
    _EMB = [[0.1] * 1024] * 3

    def test_second_ingest_replaces_chunks(self, _mock_tok):
        user = _make_user("alice")
        doc = _make_document(user)

        first = store_chunks(doc, self._chunks("first"), self._EMB)
        self.assertEqual(first, 3)
        self.assertEqual(Chunk.objects.filter(document=doc).count(), 3)

        # Simulate a retry with different content (e.g. new chunking params).
        second = store_chunks(doc, self._chunks("second"), self._EMB)
        self.assertEqual(second, 3)
        rows = Chunk.objects.filter(document=doc).order_by("position")
        self.assertEqual(rows.count(), 3)
        self.assertTrue(all(r.text.startswith("second") for r in rows))
        positions = [r.position for r in rows]
        self.assertEqual(positions, [0, 1, 2])

    def test_duplicate_position_insert_is_blocked_by_constraint(self, _mock_tok):
        user = _make_user("bob")
        doc = _make_document(user)
        store_chunks(doc, self._chunks("a"), self._EMB)

        with self.assertRaises(IntegrityError), transaction.atomic():
            Chunk.objects.create(
                document=doc,
                text="duplicate position",
                position=0,
                token_count=2,
            )


class MessageHistoryTests(TestCase):
    """The message-list endpoint must return the FULL history (finding #1).

    Global DRF pagination (PAGE_SIZE=20) used to silently truncate chat
    history to the first 20 messages.
    """

    def test_conversation_with_more_than_20_messages_returns_all(self):
        user = _make_user("carol")
        conv = Conversation.objects.create(owner=user, title="Long chat")
        Message.objects.bulk_create(
            [
                Message(
                    conversation=conv,
                    role=Message.Role.USER if i % 2 == 0 else Message.Role.ASSISTANT,
                    content=f"msg {i}",
                )
                for i in range(25)
            ]
        )

        client = APIClient()
        client.force_authenticate(user=user)
        res = client.get(f"/api/conversations/{conv.id}/messages/")

        self.assertEqual(res.status_code, 200)
        data = res.json()
        # A plain list — no pagination envelope, nothing dropped.
        self.assertIsInstance(data, list)
        self.assertEqual(len(data), 25)
        ids = [m["id"] for m in data]
        self.assertEqual(ids, sorted(ids))

    def test_other_users_cannot_read_conversation_history(self):
        owner = _make_user("dave")
        intruder = _make_user("eve")
        conv = Conversation.objects.create(owner=owner, title="Private")
        Message.objects.create(conversation=conv, role=Message.Role.USER, content="hi")

        client = APIClient()
        client.force_authenticate(user=intruder)
        res = client.get(f"/api/conversations/{conv.id}/messages/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json(), [])


_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x02\x00\x00\x00" + b"\x90wS\xde" + b"\x00\x00\x00\x00IEND\xaeB`\x82"
)


class MediaAccessControlTests(TestCase):
    """Raw files and thumbnails are only reachable by their owner (finding #4).

    These endpoints replaced Django's unauthenticated static() media serving.
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = override_settings(MEDIA_ROOT=Path(tmp.name))
        patcher.enable()
        self.addCleanup(patcher.disable)

        self.owner = _make_user("mediaowner")
        self.intruder = _make_user("mediaintruder")
        self.doc = Document.objects.create(
            owner=self.owner, title="secret report.pdf", file_type="pdf"
        )
        self.doc.file.save("stored.pdf", ContentFile(b"%PDF-1.4 secret"), save=True)
        self.doc.thumbnail.save("t.png", ContentFile(_PNG_BYTES), save=True)

    def test_owner_can_download_original(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)
        res = client.get(f"/api/documents/{self.doc.id}/file/")
        self.assertEqual(res.status_code, 200)
        # Exhausting the stream releases the file handle (Windows locks dirs).
        self.assertTrue(b"".join(res.streaming_content).startswith(b"%PDF"))

    def test_original_supports_attachment_disposition(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)
        res = client.get(f"/api/documents/{self.doc.id}/file/?download=1")
        self.assertEqual(res.status_code, 200)
        self.assertIn("attachment", res["Content-Disposition"])
        b"".join(res.streaming_content)

    def test_intruder_cannot_fetch_file_or_thumbnail(self):
        client = APIClient()
        client.force_authenticate(user=self.intruder)
        self.assertEqual(client.get(f"/api/documents/{self.doc.id}/file/").status_code, 404)
        self.assertEqual(client.get(f"/api/documents/{self.doc.id}/thumbnail/").status_code, 404)

    def test_anonymous_gets_401_not_the_file(self):
        client = APIClient()
        self.assertEqual(client.get(f"/api/documents/{self.doc.id}/file/").status_code, 401)
        self.assertEqual(client.get(f"/api/documents/{self.doc.id}/thumbnail/").status_code, 401)

    def test_owner_can_fetch_thumbnail_content_type_is_png(self):
        client = APIClient()
        client.force_authenticate(user=self.owner)
        res = client.get(f"/api/documents/{self.doc.id}/thumbnail/")
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "image/png")
        b"".join(res.streaming_content)

    def test_missing_file_returns_404_for_owner_too(self):
        doc = Document.objects.create(owner=self.owner, title="empty.pdf", file_type="pdf")
        client = APIClient()
        client.force_authenticate(user=self.owner)
        self.assertEqual(client.get(f"/api/documents/{doc.id}/file/").status_code, 404)
        self.assertEqual(client.get(f"/api/documents/{doc.id}/thumbnail/").status_code, 404)


class LoginThrottleTests(TestCase):
    """Brute-force protection: repeated login failures hit HTTP 429 (finding #3)."""

    def setUp(self):
        cache.clear()

    def test_repeated_failed_logins_are_throttled(self):
        client = APIClient()
        statuses = [
            client.post(
                "/api/auth/login/",
                {"username": "ghost", "password": "wrong"},
                format="json",
            ).status_code
            for _ in range(11)
        ]
        self.assertTrue(all(s == 401 for s in statuses[:10]))
        self.assertEqual(statuses[-1], 429)


class UploadThrottleTests(TestCase):
    """Per-user upload throttle engages after the configured rate."""

    def setUp(self):
        cache.clear()
        self.user = _make_user("uploader")

    @override_settings(REST_FRAMEWORK={"DEFAULT_THROTTLE_RATES": {"upload": "2/min"}})
    def test_uploads_beyond_rate_are_throttled(self):
        from unittest.mock import MagicMock

        from django.core.files.uploadedfile import SimpleUploadedFile

        client = APIClient()
        client.force_authenticate(user=self.user)
        statuses = []
        # ScopedRateThrottle caches DEFAULT_THROTTLE_RATES at import time;
        # patch the class attribute to inject the test rate.
        with patch("rag.views.ingest_document_task.delay", new=MagicMock()):
            with patch("rag.views.ScopedRateThrottle.THROTTLE_RATES", {"upload": "2/min"}):
                for i in range(3):
                    f = SimpleUploadedFile(f"doc{i}.txt", b"hello", content_type="text/plain")
                    res = client.post("/api/documents/", {"file": f}, format="multipart")
                    statuses.append(res.status_code)
        self.assertEqual(statuses[:2], [201, 201])
        self.assertEqual(statuses[-1], 429)


class DocumentUploadTests(TestCase):
    """Regression (Phase 2): removing "file" from the serializer fields
    silently dropped uploaded files on create. The file must reach disk,
    the row, and the ingest task; storage paths must stay out of responses.
    """

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = override_settings(MEDIA_ROOT=Path(tmp.name))
        patcher.enable()
        self.addCleanup(patcher.disable)
        self.user = _make_user("uploadowner")

    def test_upload_persists_file_and_hides_path_in_response(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        client = APIClient()
        client.force_authenticate(user=self.user)
        f = SimpleUploadedFile("hello doc.txt", b"hello world", content_type="text/plain")
        with patch("rag.views.ingest_document_task.delay", new=MagicMock()) as mock_delay:
            res = client.post("/api/documents/", {"file": f}, format="multipart")
        self.assertEqual(res.status_code, 201)
        doc = Document.objects.get(id=res.data["id"])
        self.assertTrue(doc.file.name, "uploaded file was not attached to the row")
        self.assertTrue(Path(doc.file.path).exists(), "file bytes missing on disk")
        self.assertEqual(doc.file_type, "txt")
        self.assertEqual(doc.title, "hello doc.txt")
        mock_delay.assert_called_once_with(doc.id)
        self.assertNotIn("file", res.data)

    def test_upload_without_file_is_rejected(self):
        client = APIClient()
        client.force_authenticate(user=self.user)
        res = client.post("/api/documents/", {}, format="multipart")
        self.assertEqual(res.status_code, 400)


class MarkIngestFailedTests(TestCase):
    """tasks.mark_ingest_failed must never resurrect a deleted document.

    Regression (Phase 2 e2e): the old instance-based doc.save() re-inserted
    rows deleted mid-task, because Django's save() falls back to INSERT when
    its UPDATE matches nothing.
    """

    def test_marks_existing_document_as_error(self):
        from rag.tasks import mark_ingest_failed

        user = _make_user("failmarker")
        doc = _make_document(user)
        mark_ingest_failed(doc.id, ValueError("boom"))
        doc.refresh_from_db()
        self.assertEqual(doc.status, Document.Status.ERROR)
        self.assertEqual(doc.error_message, "boom")

    def test_missing_document_is_a_silent_noop(self):
        from rag.tasks import mark_ingest_failed

        mark_ingest_failed(999999, ValueError("boom"))  # must not raise/create
        self.assertEqual(Document.objects.filter(id=999999).count(), 0)

    def test_error_message_is_truncated(self):
        from rag.tasks import mark_ingest_failed

        user = _make_user("failmarker2")
        doc = _make_document(user)
        mark_ingest_failed(doc.id, ValueError("x" * 5000))
        doc.refresh_from_db()
        self.assertLessEqual(len(doc.error_message), 500)
