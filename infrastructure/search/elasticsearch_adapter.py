"""infrastructure/search/elasticsearch_adapter.py — Elasticsearch search backend.

Implements SearchPort using Elasticsearch for full-text search with
fuzzy matching, field boosting, and autocomplete support.
"""

from __future__ import annotations

import logging
from typing import Any, ClassVar

from application.ports.external.search_port import SearchPort, SearchResult

logger = logging.getLogger(__name__)

try:  # elasticsearch is an optional dependency (lazy-loaded below)
    from elasticsearch import NotFoundError as _ESNotFoundError
except ImportError:  # pragma: no cover
    _ESNotFoundError = ()


class ElasticsearchAdapter(SearchPort):
    """Elasticsearch-backed search adapter.

    Parameters
    ----------
    hosts:
        List of Elasticsearch host URLs, e.g. ``["http://localhost:9200"]``.
    index_name:
        The Elasticsearch index name (default: ``books``).
    """

    _TEMPLATE_NAME = "bayan-books-template"

    _MAPPINGS: ClassVar[dict[str, Any]] = {
        "properties": {
            "title": {
                "type": "text",
                "analyzer": "arabic_analyzer",
                "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
            },
            "author": {
                "type": "text",
                "analyzer": "arabic_analyzer",
                "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
            },
            "tags": {
                "type": "text",
                "analyzer": "arabic_analyzer",
                "fields": {"keyword": {"type": "keyword", "ignore_above": 256}},
            },
        }
    }

    _ANALYSIS: ClassVar[dict[str, Any]] = {
        "analyzer": {
            # L-16: the built-in `arabic` analyzer applies arabic_normalization,
            # arabic_stem, and arabic_stop so searching a root form matches
            # derived inflections (e.g. "كتاب" matches "كتبت", "كتابة").
            "arabic_analyzer": {"type": "arabic"},
        }
    }

    def __init__(self, hosts: list[str], index_name: str = "books") -> None:
        self._hosts = hosts
        self._index = index_name
        self._client: Any = None
        self._template_ready = False

    async def _get_client(self) -> Any:
        if self._client is None:
            try:
                from elasticsearch import AsyncElasticsearch
            except ImportError:
                raise RuntimeError("elasticsearch package not installed. Install with: pip install elasticsearch")

            try:
                from elasticsearch import AsyncConnectionPool
            except ImportError:  # older elasticsearch releases (pre-8.x)
                AsyncConnectionPool = None  # noqa: N806

            if AsyncConnectionPool is not None:
                self._client = AsyncElasticsearch(
                    self._hosts,
                    connection_pool_class=AsyncConnectionPool,
                    maxsize=10,
                )
            else:
                self._client = AsyncElasticsearch(self._hosts, maxsize=10)
            logger.info("[ES] Connected to %s", self._hosts)
        return self._client

    async def ensure_index_template(self) -> None:
        """Install the index template (Arabic analyzer + explicit mapping).

        L-16: ``index_book`` previously relied on dynamic mapping, so ES picked
        the default ``standard`` analyzer — Arabic search terms were not
        normalized/stemmed and inflected forms did not match.  This template
        pre-declares ``title`` / ``author`` / ``tags`` with an Arabic analyzer
        so the mapping is applied to the index (or to future matching indices)
        instead of drifting with whatever the first auto-created index chose.

        Composable templates (``PUT /_index_template``) are preferred; legacy
        ``PUT /_template`` is used as a fallback for pre-7.8 clusters.
        """
        if self._template_ready:
            return

        client = await self._get_client()
        composable_body = {
            "index_patterns": [f"{self._index}*"],
            "priority": 200,
            "template": {
                "settings": {"analysis": self._ANALYSIS},
                "mappings": self._MAPPINGS,
            },
        }
        legacy_body = {
            "index_patterns": [f"{self._index}*"],
            "settings": {"analysis": self._ANALYSIS},
            "mappings": self._MAPPINGS,
        }

        try:
            # ES 7.8+ composable index templates.
            await client.indices.put_index_template(
                name=self._TEMPLATE_NAME,
                body=composable_body,
            )
            self._template_ready = True
            logger.info("[ES] Index template %s installed (composable)", self._TEMPLATE_NAME)
            return
        except (AttributeError, TypeError):
            pass
        except Exception as exc:
            logger.debug("[ES] Composable index template failed (%s) — trying legacy _template", exc)

        try:
            # Legacy (pre-7.8) index templates.
            await client.indices.put_template(
                name=self._TEMPLATE_NAME,
                body=legacy_body,
            )
            self._template_ready = True
            logger.info("[ES] Index template %s installed (legacy)", self._TEMPLATE_NAME)
        except Exception as exc:
            logger.warning("[ES] Could not install index template %s: %s", self._TEMPLATE_NAME, exc)

    async def search(
        self,
        query: str,
        *,
        page: int = 1,
        page_size: int = 20,
    ) -> list[SearchResult]:
        client = await self._get_client()
        from_ = (page - 1) * page_size

        try:
            result = await client.search(
                index=self._index,
                query={
                    "multi_match": {
                        "query": query,
                        "fields": ["title^3", "author^2", "tags"],
                        "type": "best_fields",
                        "fuzziness": "AUTO",
                    }
                },
                from_=from_,
                size=page_size,
            )
            hits = result.get("hits", {}).get("hits", [])
            return [
                SearchResult(
                    book_id=int(hit["_id"]),
                    score=hit.get("_score", 0.0),
                    title=hit["_source"].get("title", ""),
                    author=hit["_source"].get("author", ""),
                )
                for hit in hits
            ]
        except Exception as exc:
            if isinstance(exc, _ESNotFoundError):
                logger.warning("[ES] Index %s not found; returning empty results", self._index)
                return []
            logger.error("[ES] Search failed: %s", exc)
            raise

    async def index_book(self, book_id: int, title: str, author: str, tags: str) -> None:
        client = await self._get_client()
        await self.ensure_index_template()
        try:
            await client.index(
                index=self._index,
                id=str(book_id),
                document={
                    "title": title,
                    "author": author,
                    "tags": tags,
                },
            )
        except Exception as exc:
            logger.error("[ES] Index book %d failed: %s", book_id, exc)

    async def bulk_index_books(self, documents: list[dict[str, Any]]) -> None:
        """Bulk-index a list of book documents in a single request.

        L-17: books were previously indexed one ``index()`` call at a time,
        adding a full round-trip per book.  This uses
        ``elasticsearch.helpers.async_bulk`` to flush the whole batch with one
        request (chunked by the helper), so a 100-book reindex completes in a
        few seconds instead of dozens of sequential round-trips.

        Each document in *documents* is expected to contain the keys
        ``book_id`` (int), ``title`` (str), ``author`` (str), ``tags`` (str).
        """
        if not documents:
            return

        client = await self._get_client()
        await self.ensure_index_template()
        actions = [
            {
                "_index": self._index,
                "_id": str(doc["book_id"]),
                "_source": {
                    "title": str(doc.get("title", "")),
                    "author": str(doc.get("author", "")),
                    "tags": str(doc.get("tags", "")),
                },
            }
            for doc in documents
        ]

        try:
            from elasticsearch.helpers import async_bulk
        except (ImportError, AttributeError):
            async_bulk = None

        if async_bulk is None:
            # Older elasticsearch releases pre-8.1: fall back to per-book
            # indexing so bulk support degrades gracefully instead of raising.
            logger.warning("[ES] async_bulk helper unavailable — indexing %d books sequentially", len(documents))
            for action in actions:
                try:
                    await client.index(index=action["_index"], id=action["_id"], document=action["_source"])
                except Exception as exc:
                    logger.error("[ES] Index book %s failed: %s", action["_id"], exc)
            return

        try:
            success_count, _errors = await async_bulk(
                client,
                actions,
                raise_on_error=False,
                refresh=True,
                chunk_size=500,
                request_timeout=60,
            )
            logger.info("[ES] bulk_index_books: %d/%d documents indexed", success_count, len(documents))
        except Exception as exc:
            logger.error("[ES] bulk_index_books failed for %d documents: %s", len(documents), exc)

    async def remove_book(self, book_id: int) -> None:
        client = await self._get_client()
        try:
            await client.delete(index=self._index, id=str(book_id))
        except Exception as exc:
            logger.warning("[ES] Remove book %d failed (may not exist): %s", book_id, exc)

    async def close(self) -> None:
        if self._client is not None:
            await self._client.close()
            self._client = None
