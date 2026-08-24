from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("rag", "0002_add_embedding_hnsw_index"),
    ]

    operations = [
        # Add a generated tsvector column from the text column.
        # to_tsvector('english', coalesce(text, '')) automatically normalizes
        # words to their lexemes for English full-text search.
        migrations.RunSQL(
            sql="""
                ALTER TABLE rag_chunk
                ADD COLUMN IF NOT EXISTS text_search tsvector
                GENERATED ALWAYS AS (to_tsvector('english', coalesce(text, ''))) STORED;
            """,
            reverse_sql="""
                ALTER TABLE rag_chunk DROP COLUMN IF EXISTS text_search;
            """,
        ),
        # GIN index on the tsvector column for fast full-text search.
        migrations.RunSQL(
            sql="CREATE INDEX IF NOT EXISTS rag_chunk_text_search_gin ON rag_chunk USING gin (text_search);",
            reverse_sql="DROP INDEX IF EXISTS rag_chunk_text_search_gin;",
        ),
    ]
