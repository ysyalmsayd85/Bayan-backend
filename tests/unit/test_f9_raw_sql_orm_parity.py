"""F9 regression test — raw-SQL column set must match the ORM model.

Ensures that the columns referenced by the centralised raw-SQL SELECT
statements in ``sqlalchemy_book_repo.py`` stay in sync with the columns
defined on ``BookModel``.  If the schema drifts (a column added to the
ORM model but not to the raw SQL, or vice-versa), this test fails.

The ``search_vector`` and ``tenant_id`` columns are deliberately tracked:
``search_vector`` is an expression column used in the WHERE clause (not a
projected value), and ``tenant_id`` is projected in single-tenant paths.
"""

from __future__ import annotations

from infrastructure.adapters.sqlalchemy_book_repo import _RAW_SQL_COLUMNS
from infrastructure.database.book_models import BookModel

# Columns the ORM model declares that cannot appear in row projections:
#   - search_vector: TSVECTOR used in WHERE, not returned by _row_to_book
#   - tenant_id: handled conditionally (left unqualified in schema-per-tenant)
_EXCLUDED_RAW_COLUMNS: frozenset[str] = frozenset({"search_vector"})


def test_raw_sql_columns_match_orm_model() -> None:
    orm_columns = set(BookModel.__table__.columns.keys())
    raw_columns = set(_RAW_SQL_COLUMNS)

    assert raw_columns <= orm_columns, f"Raw SQL references columns missing from BookModel: {raw_columns - orm_columns}"

    excluded = {c for c in orm_columns if c in _EXCLUDED_RAW_COLUMNS}
    assert orm_columns - excluded == raw_columns, (
        "Raw-SQL column set diverged from BookModel. "
        f"ORM-only: {sorted(orm_columns - excluded - raw_columns)} "
        f"Raw-only: {sorted(raw_columns - orm_columns)}"
    )


def test_raw_sql_select_statements_reference_known_columns() -> None:
    """The literal SELECT column lists inside the repo must be rollups of _RAW_SQL_COLUMNS."""
    import re

    from infrastructure.adapters import sqlalchemy_book_repo as repo

    module_src = open(repo.__file__, encoding="utf-8").read()
    select_blocks = re.findall(r"SELECT\s*(.*?)\s*FROM books", module_src, re.DOTALL)

    assert select_blocks, "No raw-SQL SELECT blocks referencing books were found"

    for block in select_blocks:
        # Count queries aggregate on all rows — no column projection to verify.
        if re.search(r"COUNT\s*\(", block, re.IGNORECASE):
            continue
        cols = [c.strip() for c in block.split(",") if c.strip()]
        for col in cols:
            col_name = col.split()[-1].strip().strip(",")
            if col_name == "*":
                continue
            assert col_name in _RAW_SQL_COLUMNS, f"Raw SQL column {col_name!r} not tracked in _RAW_SQL_COLUMNS"


def test_rating_columns_are_projected_by_both_search_paths() -> None:
    """FTS and ILIKE search rowsets must include the denormalised rating fields."""
    from infrastructure.adapters import sqlalchemy_book_repo as repo

    for name, sql in (
        ("FTS", repo._FTS_SELECT_SQL),
        ("ILIKE", repo._ILIKE_SELECT_SQL),
    ):
        assert "average_rating" in sql, f"{name} SELECT missing average_rating"
        assert "review_count" in sql, f"{name} SELECT missing review_count"


def test_row_to_book_carries_rating_columns() -> None:
    """_row_to_book must surface average_rating/review_count from raw rows."""
    import types

    from infrastructure.adapters.sqlalchemy_book_repo import _row_to_book

    row = types.SimpleNamespace(
        tenant_id="t1",
        id=1,
        title="Alpha",
        author="Auth",
        author_id=None,
        description="",
        category_id=None,
        file_url=None,
        cover_url=None,
        file_id=None,
        file_unique_id=None,
        file_size=0,
        tags="",
        added_date=None,
        book_hash="",
        work_key=None,
        source_url=None,
        views=0,
        downloads=0,
        pub_year=2020,
        average_rating=4.5,
        review_count=12,
    )
    book = _row_to_book(row)
    assert book.average_rating == 4.5
    assert book.review_count == 12
