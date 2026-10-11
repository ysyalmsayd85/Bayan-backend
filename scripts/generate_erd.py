"""Generate Database ERD from SQLAlchemy ORM models via graphviz.

Rather than hand-maintaining table/column definitions (which drifted
from the real schema), this script introspects ``Base.metadata`` so the
diagram always reflects the deployed ORM models — adding any new
tables/columns/FKs automatically.

Produces:
  - docs/erd/database-erd.dot   (graphviz DOT source)
  - docs/erd/database-erd.png   (rendered diagram, if 'dot' binary available)

Usage:
    python scripts/generate_erd.py
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# ── Import every ORM model module so ALL tables register in Base.metadata ──
import infrastructure.database.api_key_models
import infrastructure.database.auth_models
import infrastructure.database.auth_models_rbac
import infrastructure.database.auth_models_session
import infrastructure.database.auth_models_user
import infrastructure.database.billing_models
import infrastructure.database.book_models
import infrastructure.database.chat_models
import infrastructure.database.compliance_models
import infrastructure.database.gamification_models
import infrastructure.database.ingestion_models
import infrastructure.database.notification_models
import infrastructure.database.orm_models
import infrastructure.database.reader_models
import infrastructure.database.review_models
import infrastructure.database.tenant_models  # noqa: F401
from infrastructure.database.models import Base

try:
    import graphviz
except ImportError:
    print("graphviz not installed. Install with: pip install graphviz")
    sys.exit(1)

DOCS_ERD = Path(__file__).resolve().parent.parent / "docs" / "erd"
DOCS_ERD.mkdir(parents=True, exist_ok=True)

AUTH_COLOR = "#D4E6F1"  # Auth domain — light blue
TENANT_COLOR = "#D5F5E3"  # Tenant domain — light green
FEATURE_COLOR = "#FADBD8"  # Feature domain — light red/pink
JUNCTION_COLOR = "#F9E79F"  # Junction tables — yellow
LEGACY_COLOR = "#E8DAEF"  # Legacy — light purple

# Tables whose columns are involved in composite primary keys (junction tables
# or associations) get the yellow junction colour.
_AUTH_PREFIXES = ("user_", "role_", "permission", "login_", "tenant", "api_key")
_LEGACY_TABLES = frozenset({"users", "users_profiles", "banned_users"})


def _table_color(table_name: str, primary_keys: tuple[str, ...], pk_count: int) -> str:
    if table_name in _LEGACY_TABLES:
        return LEGACY_COLOR
    if len(primary_keys) >= 2:
        return JUNCTION_COLOR
    if table_name.startswith(_AUTH_PREFIXES) or table_name == "admins":
        return AUTH_COLOR
    return FEATURE_COLOR


def table_node(dot: graphviz.Digraph, name: str, columns: str, color: str) -> None:
    """Add a table as an HTML-like node from a pre-formatted label."""
    dot.node(name, label=columns, shape="plaintext", fontname="Courier")


def _column_label(col_name: str, pk_mark: bool, fk_to: str | None) -> str:
    marks = []
    if pk_mark:
        marks.append("PK")
    if fk_to:
        marks.append("FK→" + fk_to.split(".")[0])
    suffix = " (" + ",".join(marks) + ")" if marks else ""
    return f"{col_name}{suffix}"


def main() -> None:
    dot = graphviz.Digraph(
        "Bayan_Database_ERD",
        format="png",
        engine="dot",
    )
    dot.attr(
        rankdir="LR",
        splines="ortho",
        fontname="Courier",
        fontsize="10",
        dpi="150",
        label="Bayan Library Backend — Database Entity-Relationship Diagram (generated from ORM metadata)",
        labelloc="t",
        labeljust="l",
        pad="0.5",
    )
    dot.attr("node", fontname="Courier", fontsize="9")
    dot.attr("edge", fontname="Courier", fontsize="8")

    edges: list[tuple[str, str, str]] = []  # (src, dst, label)
    all_tables: set[str] = set()

    for table in Base.metadata.sorted_tables:
        table_name = table.name
        all_tables.add(table_name)

        pk_cols: set[str] = {c.name for c in table.primary_key.columns}
        # col_name -> (is_pk, fk_target_table or None)
        col_info: list[tuple[str, bool, str | None]] = []
        for col in table.columns:
            fk = next(iter(col.foreign_keys), None)
            fk_target = fk.column.table.name if fk is not None else None
            col_info.append((col.name, col.name in pk_cols, fk_target))

            if fk_target and fk_target != table_name:
                edges.append((table_name, fk_target, col.name))

        color = _table_color(table_name, tuple(sorted(pk_cols)), len(pk_cols))

        label_lines = [
            '<TABLE BORDER="1" CELLBORDER="0" CELLSPACING="0" CELLPADDING="4">',
            f'<TR><TD BGCOLOR="{color}" COLSPAN="2"><B>{table_name}</B></TD></TR>',
        ]
        for col_name, is_pk, fk_target in col_info:
            pk_mark = "🔑 " if is_pk else ""
            fk_mark = "  →" if fk_target else ""
            label_lines.append(
                f'<TR><TD ALIGN="LEFT">{pk_mark}{col_name} '
                f'<FONT POINT-SIZE="8" COLOR="#666666">{_column_label(col_name, is_pk, fk_target)}</FONT></TD>'
                f'<TD ALIGN="LEFT">{fk_mark}</TD></TR>'
            )
        label_lines.append("</TABLE>>")
        table_node(dot, table_name, "".join(label_lines), color)

    # ── Relationships (edges) from FKs ───────────────────────────
    seen: set[tuple[str, str]] = set()
    for src, dst, _label in edges:
        if src not in all_tables or dst not in all_tables:
            continue
        if (src, dst) in seen:
            continue
        seen.add((src, dst))
        dot.edge(src, dst, dir="back", arrowhead="crow")

    # Write DOT file
    dot_path = DOCS_ERD / "database-erd.dot"
    dot.save(str(dot_path))
    print(f"DOT file written to {dot_path}")

    # Try rendering to PNG
    try:
        png_path = DOCS_ERD / "database-erd.png"
        dot.render(str(png_path.with_suffix("")), cleanup=False)
        print(f"PNG rendered to {png_path}")
    except Exception:
        print("PNG rendering skipped (system 'dot' binary not available)")


if __name__ == "__main__":
    main()
