from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("rag", "0001_initial"),
    ]

    operations = [
        migrations.RunSQL(
            sql="CREATE INDEX IF NOT EXISTS rag_chunk_embedding_hnsw ON rag_chunk USING hnsw (embedding vector_cosine_ops);",
            reverse_sql="DROP INDEX IF EXISTS rag_chunk_embedding_hnsw;",
        ),
    ]
