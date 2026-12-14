"""Serialize first-use index DDL only for workers indexing the same knowledge base."""

from django.db import connection, transaction

from common.utils.logger import kline_logger
from knowledge.models import Knowledge


@transaction.atomic
def maintain_knowledge_index(knowledge_id, *, drop):
    if knowledge_id is None:
        return
    # A separate statement after the row lock sees the previous worker's commit
    # under READ COMMITTED. CREATE INDEX IF NOT EXISTS alone still races in pg_class.
    owner = (
        Knowledge.objects.select_for_update(no_key=True)
        .filter(pk=knowledge_id)
        .values_list("pk", flat=True)
        .first()
    )
    if owner is None:
        return

    name = f"embedding_hnsw_idx_{owner}"
    quoted = connection.ops.quote_name(name)
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
            "WHERE i.indrelid = 'embedding'::regclass AND c.relname = %s",
            [name],
        )
        exists = cursor.fetchone() is not None
        if drop:
            if exists:
                cursor.execute(f"DROP INDEX {quoted}")
                kline_logger.info("Dropped index for knowledge ID: %s", owner)
            return
        if exists:
            return

        cursor.execute("SELECT vector_dims(embedding) FROM embedding WHERE knowledge_id = %s LIMIT 1", [owner])
        row = cursor.fetchone()
        if row is None or not 0 < row[0] < 2000:
            return
        cursor.execute(
            f"CREATE INDEX {quoted} ON embedding USING hnsw "
            f"((embedding::vector({int(row[0])})) vector_cosine_ops) WHERE knowledge_id = %s",
            [owner],
        )
        kline_logger.info("Created index for knowledge ID: %s", owner)
