from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [
        ("rag", "0007_alter_document_file"),
    ]

    operations = [
        # Switch the generated tsvector column from the 'french' config to
        # 'simple'. A French-config column stems and stop-filters with French
        # rules, so English queries produced zero matches (websearch_to_tsquery
        # built French lexemes that never occurred in the stored vectors).
        # 'simple' does no stemming/stopword removal: tokens match literally,
        # making BM25 language-agnostic at a modest recall cost. PostgreSQL
        # generated columns cannot be ALTERed, so we drop and recreate.
        migrations.RunSQL(
            sql="""
                ALTER TABLE rag_chunk DROP COLUMN IF EXISTS text_search;
                ALTER TABLE rag_chunk
                ADD COLUMN text_search tsvector
                GENERATED ALWAYS AS (to_tsvector('simple', coalesce(text, ''))) STORED;
            """,
            reverse_sql="""
                ALTER TABLE rag_chunk DROP COLUMN IF EXISTS text_search;
                ALTER TABLE rag_chunk
                ADD COLUMN text_search tsvector
                GENERATED ALWAYS AS (to_tsvector('french', coalesce(text, ''))) STORED;
            """,
        ),
        # Recreate the GIN index on the new column
        migrations.RunSQL(
            sql="CREATE INDEX IF NOT EXISTS rag_chunk_text_search_gin ON rag_chunk USING gin (text_search);",
            reverse_sql="DROP INDEX IF EXISTS rag_chunk_text_search_gin;",
        ),
    ]
