"""Remove duplicate Chunk rows, keeping the most recent per (document, position).

Backstop cleanup for the pre-idempotent ingestion era (AUDIT_REPORT finding #2).
Safe to re-run: with zero duplicates it is a no-op. The database-level
UniqueConstraint added in migration 0006 makes future duplicates impossible.

Usage:
    python manage.py dedup_chunks [--dry-run]
"""

from django.core.management.base import BaseCommand
from django.db import connection

from rag.models import Chunk


class Command(BaseCommand):
    help = "Delete duplicate chunks (same document + position), keeping the newest row."

    def add_arguments(self, parser):
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Report what would be deleted without deleting anything.",
        )

    def handle(self, *args, **options):
        dry_run = options["dry_run"]

        total_before = Chunk.objects.count()
        self.stdout.write(f"Total chunk rows before: {total_before}")

        with connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT c.document_id, c.position, COUNT(*) AS n,
                       MAX(c.id) AS keep_id
                FROM rag_chunk c
                GROUP BY c.document_id, c.position
                HAVING COUNT(*) > 1
                ORDER BY c.document_id, c.position
                """
            )
            groups = cursor.fetchall()

        if not groups:
            self.stdout.write(self.style.SUCCESS("No duplicate chunks found — nothing to do."))
            return

        doc_names = dict(Chunk.objects.values_list("document_id", "document__title").distinct())

        delete_ids = []
        for document_id, position, count, keep_id in groups:
            stale_ids = list(
                Chunk.objects.filter(document_id=document_id, position=position)
                .exclude(id=keep_id)
                .values_list("id", flat=True)
            )
            title = doc_names.get(document_id, f"doc {document_id}")
            self.stdout.write(
                f"  doc {document_id} ({title}) position {position}: "
                f"{count} rows -> keep id={keep_id}, delete {len(stale_ids)}: {stale_ids}"
            )
            delete_ids.extend(stale_ids)

        if dry_run:
            self.stdout.write(f"[DRY RUN] Would delete {len(delete_ids)} rows.")
            return

        deleted_total, _ = Chunk.objects.filter(id__in=delete_ids).delete()
        total_after = Chunk.objects.count()
        self.stdout.write(
            self.style.SUCCESS(
                f"Deleted {deleted_total} duplicate rows. Rows after: {total_after} "
                f"(was {total_before})."
            )
        )
