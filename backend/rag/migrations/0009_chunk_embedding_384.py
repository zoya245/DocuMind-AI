from django.db import migrations
import pgvector.django.vector


class Migration(migrations.Migration):
    dependencies = [
        ("rag", "0008_simple_text_search_config"),
    ]

    operations = [
        migrations.RunSQL(
            sql="DROP INDEX IF EXISTS rag_chunk_embedding_hnsw;",
            reverse_sql=migrations.RunSQL.noop,
        ),
        migrations.AlterField(
            model_name="chunk",
            name="embedding",
            field=pgvector.django.vector.VectorField(
                blank=True, dimensions=384, null=True
            ),
        ),
        migrations.RunSQL(
            sql=(
                "CREATE INDEX IF NOT EXISTS rag_chunk_embedding_hnsw "
                "ON rag_chunk USING hnsw (embedding vector_cosine_ops);"
            ),
            reverse_sql="DROP INDEX IF EXISTS rag_chunk_embedding_hnsw;",
        ),
    ]
