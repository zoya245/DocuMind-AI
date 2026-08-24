from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("rag", "0003_add_text_search_tsvector"),
    ]

    operations = [
        # Replace the English tsvector column with a French one.
        # PostgreSQL generated columns cannot be ALTERed, so we drop and recreate.
        migrations.RunSQL(
            sql="""
                ALTER TABLE rag_chunk DROP COLUMN IF EXISTS text_search;
                ALTER TABLE rag_chunk
                ADD COLUMN text_search tsvector
                GENERATED ALWAYS AS (to_tsvector('french', coalesce(text, ''))) STORED;
            """,
            reverse_sql="""
                ALTER TABLE rag_chunk DROP COLUMN IF EXISTS text_search;
                ALTER TABLE rag_chunk
                ADD COLUMN text_search tsvector
                GENERATED ALWAYS AS (to_tsvector('english', coalesce(text, ''))) STORED;
            """,
        ),
        # Recreate the GIN index on the new column
        migrations.RunSQL(
            sql="CREATE INDEX IF NOT EXISTS rag_chunk_text_search_gin ON rag_chunk USING gin (text_search);",
            reverse_sql="DROP INDEX IF EXISTS rag_chunk_text_search_gin;",
        ),
    ]
