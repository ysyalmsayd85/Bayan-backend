"""Phase 5 — L-17 / L-16 regression checks for the Elasticsearch adapter.

Covers:
  * 5.21 (L-17) — ``bulk_index_books`` flushes a whole batch with
    ``elasticsearch.helpers.async_bulk`` instead of one ``index()`` call per
    book, and degrades to sequential indexing when the helper is unavailable.
  * 5.22 (L-16) — ``ensure_index_template`` installs a composable index
    template declaring an Arabic analyzer + explicit mapping, falling back to
    the legacy ``_template`` API on old clusters.
"""

from __future__ import annotations

import sys
import types
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from infrastructure.search.elasticsearch_adapter import ElasticsearchAdapter


def _adapter() -> ElasticsearchAdapter:
    adapter = ElasticsearchAdapter(hosts=["http://es:9200"], index_name="books")
    indices = MagicMock()
    indices.put_index_template = AsyncMock()
    indices.put_template = AsyncMock()
    client = MagicMock()
    client.indices = indices
    client.index = AsyncMock()
    adapter._client = client
    return adapter


class TestBulkIndexBooks:
    async def test_empty_documents_is_noop(self) -> None:
        adapter = _adapter()
        await adapter.bulk_index_books([])
        adapter._client.index.assert_not_called()

    async def test_bulk_uses_async_bulk_helper(self, monkeypatch) -> None:
        adapter = _adapter()
        fake_bulk = AsyncMock(return_value=(100, []))
        helpers_mod = types.SimpleNamespace(async_bulk=fake_bulk)
        monkeypatch.setitem(sys.modules, "elasticsearch.helpers", helpers_mod)

        docs = [{"book_id": i, "title": f"كتاب {i}", "author": "مؤلف", "tags": "ara"} for i in range(100)]
        with patch.object(ElasticsearchAdapter, "ensure_index_template", new=AsyncMock()):
            await adapter.bulk_index_books(docs)

        assert fake_bulk.await_count == 1
        args, kwargs = fake_bulk.await_args
        assert args[0] is adapter._client
        actions = args[1]
        assert len(actions) == 100
        assert actions[0]["_index"] == "books"
        assert actions[0]["_id"] == "0"
        assert actions[0]["_source"]["title"] == "كتاب 0"
        assert kwargs.get("raise_on_error") is False
        assert kwargs.get("refresh") is True
        # per-book index() must NOT be used when the helper is present
        adapter._client.index.assert_not_called()

    async def test_bulk_falls_back_to_sequential_without_helper(self) -> None:
        adapter = _adapter()
        # helpers module exists but has no async_bulk attribute
        helpers_mod = types.SimpleNamespace()
        docs = [{"book_id": 7, "title": "t", "author": "a", "tags": "x"}]

        with (
            patch.dict(sys.modules, {"elasticsearch.helpers": helpers_mod}),
            patch.object(ElasticsearchAdapter, "ensure_index_template", new=AsyncMock()),
        ):
            await adapter.bulk_index_books(docs)

        adapter._client.index.assert_awaited_once_with(
            index="books",
            id="7",
            document={"title": "t", "author": "a", "tags": "x"},
        )


class TestEnsureIndexTemplate:
    async def test_composable_template_preferred(self) -> None:
        adapter = _adapter()
        await adapter.ensure_index_template()

        assert adapter._template_ready is True
        adapter._client.indices.put_index_template.assert_awaited_once()
        _args, kwargs = adapter._client.indices.put_index_template.await_args
        assert kwargs["name"] == "bayan-books-template"
        body = kwargs["body"]
        assert body["index_patterns"] == ["books*"]
        assert body["template"]["settings"]["analysis"]["analyzer"]["arabic_analyzer"] == {"type": "arabic"}
        title = body["template"]["mappings"]["properties"]["title"]
        assert title["analyzer"] == "arabic_analyzer"
        adapter._client.indices.put_template.assert_not_called()

    async def test_falls_back_to_legacy_template_on_old_cluster(self) -> None:
        adapter = _adapter()
        adapter._client.indices.put_index_template = AsyncMock(side_effect=AttributeError("no composable API"))
        await adapter.ensure_index_template()

        assert adapter._template_ready is True
        adapter._client.indices.put_template.assert_awaited_once()
        _args, kwargs = adapter._client.indices.put_template.await_args
        assert kwargs["name"] == "bayan-books-template"
        body = kwargs["body"]
        assert body["settings"]["analysis"]["analyzer"]["arabic_analyzer"] == {"type": "arabic"}

    async def test_template_installed_only_once(self) -> None:
        adapter = _adapter()
        await adapter.ensure_index_template()
        await adapter.ensure_index_template()
        adapter._client.indices.put_index_template.assert_awaited_once()

    async def test_template_failure_is_non_fatal(self) -> None:
        adapter = _adapter()
        adapter._client.indices.put_index_template = AsyncMock(side_effect=RuntimeError("cluster down"))
        adapter._client.indices.put_template = AsyncMock(side_effect=RuntimeError("cluster down"))
        await adapter.ensure_index_template()  # must not raise
        assert adapter._template_ready is False

    async def test_template_installed_before_indexing(self) -> None:
        adapter = _adapter()
        with patch.object(ElasticsearchAdapter, "ensure_index_template", wraps=adapter.ensure_index_template) as ensure:
            await adapter.index_book(1, "عنوان", "مؤلف", "ara")
            ensure.assert_awaited_once()
            adapter._client.index.assert_awaited_once()
