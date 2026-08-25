from celery import shared_task
from django.db import transaction


@shared_task(
    bind=True,
    autoretry_for=(Exception,),
    retry_backoff=True,
    retry_backoff_max=600,
    retry_jitter=True,
    max_retries=5,
)
def ingest_document_task(self, document_id: str):
    from rag.models import Document
    from rag.services.ingestion import ingest_document

    with transaction.atomic():
        doc = Document.objects.select_for_update().get(id=document_id)
        doc.status = Document.Status.PROCESSING
        doc.save()

    try:
        ingest_document(document_id)
    except Exception as e:
        mark_ingest_failed(document_id, e)
        raise


def mark_ingest_failed(document_id: str, exc: Exception) -> None:
    """Best-effort terminal-failure marker (audit finding #7).

    Uses a queryset update instead of instance .save(): the document may have
    been deleted while the task was running, and saving a stale instance
    would silently re-insert the row (UPDATE hitting 0 rows falls back to
    INSERT), resurrecting a zombie document with an orphaned file.
    """
    from rag.models import Document

    Document.objects.filter(pk=document_id).update(
        status=Document.Status.ERROR,
        error_message=str(exc)[:500],
    )
