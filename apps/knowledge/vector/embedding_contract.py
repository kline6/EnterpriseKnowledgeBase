"""Consistency checks for newly generated vectors; never backfill or rebuild user data."""

import hashlib
import math
import re

from django.db import transaction
from django.db.models import Func, IntegerField, OuterRef, Subquery
from django.utils.translation import gettext_lazy as _

from common.exception.app_exception import AppApiException
from knowledge.models import Embedding, Knowledge
from knowledge.vector.compound_retrieval import COMPOUND_KEY
from knowledge.vector.retrieval_aliases import META_KEY


def _label(value):
    # Do not duplicate paths, URLs or deployment-specific options into vector rows.
    if not value or re.fullmatch(r"[\w.-]+(?:/[\w.-]+)?", value):
        return value
    return "sha256:" + hashlib.sha256(value.encode()).hexdigest()


def checked_vector(values):
    try:
        vector = [float(x) for x in values]
    except (TypeError, ValueError, OverflowError) as exc:
        raise AppApiException(400, _("Embedding output is not a numeric vector.")) from exc
    # pgvector stores float32 components. Zero vectors have no cosine direction.
    if (not any(vector) or len(vector) > 16000
            or any(not math.isfinite(v) or abs(v) > 3.4028234663852886e38 for v in vector)):
        raise AppApiException(400, _("Invalid embedding output: expected a finite, nonzero vector."))
    return vector


def checked_batch(values, expected_count):
    vectors = [checked_vector(v) for v in values]
    if len(vectors) != expected_count or len({len(v) for v in vectors}) > 1:
        raise AppApiException(400, _("Embedding output count or dimensions do not match the input batch."))
    return vectors


def contracts(knowledge_ids, dim, *, aliases=None):
    # Keep this lookup bounded: one sample per KB, no scan of all historical rows.
    sample = Embedding.objects.filter(knowledge_id=OuterRef("pk")).order_by()
    dims = sample.annotate(dims=Func("embedding", function="vector_dims", output_field=IntegerField()))
    fields = [f"meta__{META_KEY}", f"meta__{COMPOUND_KEY}"] if aliases is not None else []
    rows = Knowledge.objects.filter(pk__in=knowledge_ids).annotate(
        stored_dim=Subquery(dims.values("dims")[:1]),
        stored_meta=Subquery(sample.values("meta")[:1]),
    ).values(
        "pk", "embedding_model_id", "embedding_model__provider", "embedding_model__model_name",
        "stored_dim", "stored_meta", *fields,
    )
    result = {}
    for row in rows:
        expected = {
            "provider": _label(row["embedding_model__provider"]),
            "model": _label(row["embedding_model__model_name"]),
            "model_id": str(row["embedding_model_id"]),
            "dim": dim,
        }
        if not row["embedding_model_id"] or not expected["provider"]:
            raise AppApiException(400, _("The embedding model for this knowledge base is unavailable."))
        if row["stored_dim"] is not None and row["stored_dim"] != dim:
            raise AppApiException(400, _("Embedding dimension mismatch. Check the selected model and rebuild the index."))
        prior = row["stored_meta"] or {}
        # Legacy vector metadata was empty. Never invent a model identity for it.
        if isinstance(prior, dict) and expected.keys() <= prior.keys() and any(
            prior.get(key) != value for key, value in expected.items()
        ):
            raise AppApiException(400, _("The embedding model has changed. Rebuild the knowledge index."))
        if aliases is not None:
            rules = row[f"meta__{META_KEY}"]
            compound = row[f"meta__{COMPOUND_KEY}"] is True
            if rules or compound:
                aliases[str(row["pk"])] = (rules, compound)
        result[str(row["pk"])] = expected
    return result


def checked_query(knowledge_ids, values, *, aliases=None):
    vector = checked_vector(values)
    contracts(knowledge_ids, len(vector), aliases=aliases)
    return vector


@transaction.atomic
def persist_vectors(rows, interrupted):
    if not rows:
        return
    ids = {r.knowledge_id for r in rows}
    # Serialize first writes for a given KB, not inference or other workspaces.
    locked = list(Knowledge.objects.filter(pk__in=ids).order_by("pk")
                  .select_for_update(no_key=True).values_list("pk", flat=True))
    if interrupted():
        return
    expected = contracts(locked, len(rows[0].embedding))
    for row in rows:
        contract = expected.get(str(row.knowledge_id))
        if not contract or contract["dim"] != len(row.embedding):
            raise AppApiException(400, _("Knowledge base or embedding dimensions changed during indexing."))
        row.meta = {**row.meta, **contract}
    Embedding.objects.bulk_create(rows)
