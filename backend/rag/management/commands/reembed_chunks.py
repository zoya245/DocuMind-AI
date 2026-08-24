"""Re-embed all Chunk rows with the corrected E5 prefix convention.

E5 models require "passage: " on indexed text and "query: " on search
queries. Chunks embedded before this convention was adopted live in a
different embedding space than query vectors, which degrades retrieval —
especially cross-lingually. This command recomputes every chunk's
embedding from its stored text via generate_embeddings(), which applies
the "passage: " prefix.

Safe to re-run: re-embedding is deterministic given the same model and
text, so a second run is an expensive no-op.

Usage:
    python manage.py reembed_chunks [--document-id N] [--batch-size 256]
"""

from django.core.management.base import BaseCommand

from rag.models import Chunk
from rag.services.config import EMBEDDING_BATCH_SIZE
from rag.services.ingestion import generate_embeddings


class Command(BaseCommand):
    help = (
        "Re-embed all chunks with the E5 'passage: ' prefix. "
        "Required after switching to prefixed embeddings; existing rows "
        "were embedded from unprefixed text."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--document-id",
            type=int,
            default=None,
            help="Only re-embed chunks of this document id.",
        )
        parser.add_argument(
            "--batch-size",
            type=int,
            default=256,
            help="Number of chunks encoded per forward pass (memory knob).",
        )

    def handle(self, *args, **options):
        document_id = options["document_id"]
        encode_batch_size = options["batch_size"]

        qs = Chunk.objects.order_by("id")
        if document_id is not None:
            qs = qs.filter(document_id=document_id)

        total = qs.count()
        if total == 0:
            self.stdout.write(self.style.SUCCESS("No chunks to re-embed."))
            return

        self.stdout.write(f"Re-embedding {total} chunk(s) with 'passage: ' prefix...")

        updated = 0
        start = 0
        while True:
            # Keyset pagination keeps memory flat on large tables.
            batch = list(qs[start : start + encode_batch_size])
            if not batch:
                break

            texts = [c.text for c in batch]
            embeddings = generate_embeddings(texts)

            for chunk, emb in zip(batch, embeddings):
                chunk.embedding = emb.tolist()
            Chunk.objects.bulk_update(batch, ["embedding"], batch_size=encode_batch_size)

            updated += len(batch)
            start += encode_batch_size
            self.stdout.write(f"  {updated}/{total}")

        self.stdout.write(
            self.style.SUCCESS(
                f"Done: {updated} chunk(s) re-embedded with the corrected prefix."
            )
        )
