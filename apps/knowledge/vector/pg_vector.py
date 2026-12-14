# coding=utf-8
"""
@project: kline
@Author：kline
@file： pg_vector.py
@date：2023/10/19 15:28
@desc:
"""

import json
import os
from abc import ABC, abstractmethod
from collections import defaultdict
from typing import Dict, List

import uuid_utils.compat as uuid
from django.contrib.postgres.search import SearchVector
from django.db.models import F, QuerySet, Value
from django.db.models.functions import Substr
from langchain_core.embeddings import Embeddings

from common.db.search import generate_sql_by_query_dict
from common.db.sql_execute import select_list
from common.utils.common import get_file_content
from common.utils.ts_vecto_util import to_ts_vector, to_query
from knowledge.models import Embedding, Paragraph, SearchMode, SourceType, Termbase
from knowledge.vector.base_vector import BaseVectorStore, normalize_for_embedding
from knowledge.vector.compound_retrieval import compound_plan, select_compound
from knowledge.vector.embedding_contract import checked_batch, checked_query, checked_vector, persist_vectors
from knowledge.vector.retrieval_aliases import (
    MAX_TOP, blend_candidates, candidate_limit, lexical_limit, match_alias, select_hits,
)
from kline.conf import PROJECT_DIR


class PGVector(BaseVectorStore):
    def delete_by_source_ids(self, source_ids: List[str], source_type: str):
        if len(source_ids) == 0:
            return
        QuerySet(Embedding).filter(source_id__in=source_ids, source_type=source_type).delete()

    def update_by_source_ids(self, source_ids: List[str], instance: Dict):
        QuerySet(Embedding).filter(source_id__in=source_ids).update(**instance)

    def vector_is_create(self) -> bool:
        # 项目启动默认是创建好的 不需要再创建
        return True

    def vector_create(self):
        return True

    def _save(
        self,
        text,
        source_type: SourceType,
        knowledge_id: str,
        document_id: str,
        paragraph_id: str,
        source_id: str,
        is_active: bool,
        embedding: Embeddings,
    ):
        text = normalize_for_embedding(text)
        text_embedding = checked_vector(embedding.embed_query(text))
        terms = list(
            QuerySet(Termbase)
            .filter(
                knowledge_id=knowledge_id,
            )
            .values_list("content", flat=True)
        )
        embedding = Embedding(
            id=uuid.uuid7(),
            knowledge_id=knowledge_id,
            document_id=document_id,
            is_active=is_active,
            paragraph_id=paragraph_id,
            source_id=source_id,
            embedding=text_embedding,
            source_type=source_type,
            search_vector=SearchVector(Value(to_ts_vector(text, user_words=terms)), config='simple'),
        )
        persist_vectors([embedding], lambda: False)
        return True

    def _batch_save(self, text_list: List[Dict], embedding: Embeddings, is_the_task_interrupted):
        texts = [normalize_for_embedding(row.get("text")) for row in text_list]
        embeddings = checked_batch(embedding.embed_documents(texts), len(texts))
        words = defaultdict(list)
        for kid, term in Termbase.objects.filter(
            knowledge_id__in={row["knowledge_id"] for row in text_list}
        ).values_list("knowledge_id", "content"):
            words[str(kid)].append(term)
        embedding_list = [
            Embedding(
                id=uuid.uuid7(),
                document_id=text_list[index].get("document_id"),
                paragraph_id=text_list[index].get("paragraph_id"),
                knowledge_id=text_list[index].get("knowledge_id"),
                is_active=text_list[index].get("is_active", True),
                source_id=text_list[index].get("source_id"),
                source_type=text_list[index].get("source_type"),
                embedding=embeddings[index],
                search_vector=SearchVector(
                    Value(
                        to_ts_vector(
                            texts[index],
                            user_words=words[str(text_list[index]["knowledge_id"])],
                        )
                    ),
                    config='simple',
                ),
            )
            for index in range(0, len(texts))
        ]
        persist_vectors(embedding_list, is_the_task_interrupted)
        return True

    def hit_test(
        self,
        query_text,
        knowledge_id_list: list[str],
        exclude_document_id_list: list[str],
        top_number: int,
        similarity: float,
        search_mode: SearchMode,
        embedding: Embeddings,
    ):
        if knowledge_id_list is None or len(knowledge_id_list) == 0:
            return []
        query_text = normalize_for_embedding(query_text)
        return self.query(
            query_text, embedding.embed_query(query_text), knowledge_id_list, None,
            exclude_document_id_list, None, True, top_number, similarity, search_mode,
        )

    def query(
        self,
        query_text: str,
        query_embedding: List[float],
        knowledge_id_list: list[str],
        document_id_list: list[str],
        exclude_document_id_list: list[str],
        exclude_paragraph_list: list[str],
        is_active: bool,
        top_n: int,
        similarity: float,
        search_mode: SearchMode,
        *,
        verify_blend_alias=None,
    ):
        if not knowledge_id_list:
            return []
        blend = search_mode == SearchMode.blend
        aliases = {} if is_active and (1 if blend else 2) <= top_n <= MAX_TOP else None
        if search_mode != SearchMode.keywords:
            query_embedding = checked_query(knowledge_id_list, query_embedding, aliases=aliases)
        for search_handle in search_handle_list:
            if not search_handle.support(search_mode):
                continue
            rows, lexical, plans = [], [], {}
            # Query separately so PostgreSQL can use each KB's partial HNSW index.
            for kid in knowledge_id_list:
                qs = QuerySet(Embedding).filter(knowledge_id=kid, is_active=is_active)
                if document_id_list:
                    qs = qs.filter(document_id__in=document_id_list)
                if exclude_document_id_list:
                    qs = qs.exclude(document_id__in=exclude_document_id_list)
                if exclude_paragraph_list:
                    qs = qs.exclude(paragraph_id__in=exclude_paragraph_list)
                rules, compound = (aliases or {}).get(str(kid), (None, False))
                plan = compound_plan(query_text, rules) if compound else None
                if plan and top_n == 1:
                    plan = None  # A one-slot search cannot guarantee both halves.
                elif not plan and rules:
                    plan = match_alias(query_text, rules, include_canonical=blend)
                options = {"extra": candidate_limit(top_n) - top_n} if plan else {}
                if plan and blend and not isinstance(plan, list):
                    options["alias"] = plan
                results = search_handle.handle(
                    qs, query_text, query_embedding, top_n, similarity, search_mode, knowledge_id_list, **options,
                )
                if plan:
                    plans.update({str(row["paragraph_id"]): (str(kid), plan) for row in results})
                for row in results:
                    (lexical if row.pop("lexical_candidate", False) else rows).append(row)
            if len(knowledge_id_list) > 1:
                rows.sort(key=lambda x: x.get("similarity", x.get("comprehensive_score", 0)), reverse=True)
                lexical.sort(key=lambda row: row["comprehensive_score"], reverse=True)
            if not plans:
                return rows[:top_n]
            compound = any(isinstance(plan, list) for _, plan in plans.values())
            candidates = blend_candidates(rows, lexical, top_n) if blend and not compound else None
            # Only read paragraphs that survived the original scope, exclusion and
            # score filters. One bounded lookup across all authorized KBs.
            window = candidates if candidates is not None else rows[:candidate_limit(top_n)]
            ids = [str(row["paragraph_id"]) for row in window
                   if str(row["paragraph_id"]) in plans]
            sources = {
                str(pid): (str(kid), title, content)
                for pid, kid, title, content in Paragraph.objects.filter(
                    pk__in=ids, knowledge_id__in=knowledge_id_list, is_active=True,
                    document__is_active=True, document__knowledge_id=F("knowledge_id"),
                ).values_list("pk", "knowledge_id", "title", Substr("content", 1, 8192))
            }
            if compound:
                return select_compound(rows, plans, sources, top_n, query_text)
            return select_hits(rows, plans, sources, top_n, blend_candidates=candidates,
                               verify_blend_alias=verify_blend_alias)

    def update_by_source_id(self, source_id: str, instance: Dict):
        QuerySet(Embedding).filter(source_id=source_id).update(**instance)

    def update_by_paragraph_id(self, paragraph_id: str, instance: Dict):
        QuerySet(Embedding).filter(paragraph_id=paragraph_id).update(**instance)

    def update_by_paragraph_ids(self, paragraph_id: str, instance: Dict):
        QuerySet(Embedding).filter(paragraph_id__in=paragraph_id).update(**instance)

    def delete_by_knowledge_id(self, knowledge_id: str):
        QuerySet(Embedding).filter(knowledge_id=knowledge_id).delete()

    def delete_by_knowledge_id_list(self, knowledge_id_list: List[str]):
        QuerySet(Embedding).filter(knowledge_id__in=knowledge_id_list).delete()

    def delete_by_document_id(self, document_id: str):
        QuerySet(Embedding).filter(document_id=document_id).delete()
        return True

    def delete_by_document_id_list(self, document_id_list: List[str]):
        if len(document_id_list) == 0:
            return True
        return QuerySet(Embedding).filter(document_id__in=document_id_list).delete()

    def delete_by_source_id(self, source_id: str, source_type: str):
        QuerySet(Embedding).filter(source_id=source_id, source_type=source_type).delete()
        return True

    def delete_by_paragraph_id(self, paragraph_id: str):
        QuerySet(Embedding).filter(paragraph_id=paragraph_id).delete()

    def delete_by_paragraph_ids(self, paragraph_ids: List[str]):
        QuerySet(Embedding).filter(paragraph_id__in=paragraph_ids).delete()


class ISearch(ABC):
    @abstractmethod
    def support(self, search_mode: SearchMode):
        pass

    @abstractmethod
    def handle(
        self,
        query_set,
        query_text,
        query_embedding,
        top_number: int,
        similarity: float,
        search_mode: SearchMode,
        knowledge_id_list: list[str] = None,
    ):
        pass


class EmbeddingSearch(ISearch):
    def handle(
        self,
        query_set,
        query_text,
        query_embedding,
        top_number: int,
        similarity: float,
        search_mode: SearchMode,
        knowledge_id_list: list[str] = None,
        extra: int = 0,
    ):
        exec_sql, exec_params = generate_sql_by_query_dict(
            {"embedding_query": query_set},
            select_string=get_file_content(
                os.path.join(PROJECT_DIR, "apps", "knowledge", "sql", "embedding_search.sql")
            ),
            with_table_name=True,
        )
        embedding_model = select_list(
            exec_sql, [len(query_embedding), json.dumps(query_embedding), *exec_params, len(query_embedding), json.dumps(query_embedding), top_number, similarity, top_number + extra]
        )
        return embedding_model

    def support(self, search_mode: SearchMode):
        return search_mode.value == SearchMode.embedding.value


class KeywordsSearch(ISearch):
    def handle(
        self,
        query_set,
        query_text,
        query_embedding,
        top_number: int,
        similarity: float,
        search_mode: SearchMode,
        knowledge_id_list: list[str] = None,
    ):
        exec_sql, exec_params = generate_sql_by_query_dict(
            {"keywords_query": query_set},
            select_string=get_file_content(
                os.path.join(PROJECT_DIR, "apps", "knowledge", "sql", "keywords_search.sql")
            ),
            with_table_name=True,
        )
        terms = (
            list(QuerySet(Termbase).filter(knowledge_id__in=knowledge_id_list).values_list("content", flat=True))
            if knowledge_id_list
            else None
        )
        embedding_model = select_list(
            exec_sql, [to_query(query_text, user_words=terms), *exec_params, to_query(query_text, user_words=terms), similarity, top_number]
        )
        return embedding_model

    def support(self, search_mode: SearchMode):
        return search_mode.value == SearchMode.keywords.value


class BlendSearch(ISearch):
    def handle(
        self,
        query_set,
        query_text,
        query_embedding,
        top_number: int,
        similarity: float,
        search_mode: SearchMode,
        knowledge_id_list: list[str] = None,
        extra: int = 0,
        alias=None,
    ):
        filename = "blend_alias_search.sql" if alias else "blend_search.sql"
        exec_sql, exec_params = generate_sql_by_query_dict(
            {"embedding_query": query_set},
            select_string=get_file_content(os.path.join(PROJECT_DIR, "apps", "knowledge", "sql", filename)),
            with_table_name=True,
        )
        terms = (
            list(QuerySet(Termbase).filter(knowledge_id__in=knowledge_id_list).values_list("content", flat=True))
            if knowledge_id_list
            else None
        )
        if alias:
            # The compiler expands the same scope twice but returns its parameters once.
            # Use the index tokenizer (including single digits), never query operators.
            anchors = to_ts_vector(f"{alias.entity} {alias.topic}", user_words=terms)
            vector = [len(query_embedding), json.dumps(query_embedding)]
            return select_list(exec_sql, [
                *exec_params, anchors, anchors, lexical_limit(top_number),
                *vector, *exec_params, *vector, top_number,
                *vector, to_query(query_text, user_words=terms), similarity, top_number + extra,
            ])
        embedding_model = select_list(
            exec_sql,
            [
                len(query_embedding),
                json.dumps(query_embedding),
                *exec_params,
                len(query_embedding),
                json.dumps(query_embedding),
                top_number,
                to_query(query_text, user_words=terms),
                similarity,
                top_number + extra,
            ],
        )
        return embedding_model

    def support(self, search_mode: SearchMode):
        return search_mode.value == SearchMode.blend.value


search_handle_list = [EmbeddingSearch(), KeywordsSearch(), BlendSearch()]
