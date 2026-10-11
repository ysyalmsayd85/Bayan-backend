#!/usr/bin/env python3
"""Phase 4(a) doc-link gate: every relative `[text](target)` link in the living
docs must resolve to an existing file (with optional `#anchor`).

Scope: docs/**/*.md + SYSTEM_DOCUMENTATION_AUDIT_AND_RECREATION_PLAN.md +
archive/README.md. Archive bodies are frozen history and intentionally excluded
(they reference pre-archive paths by design).

Exit 0 = all links resolve. Exit 1 = list offenders.
"""
from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LINK = re.compile(r"\[[^\]]*\]\(([^)#\s][^)\s]*)")

SCOPE = sorted((ROOT / "docs").rglob("*.md")) + [
    ROOT / "archive" / "plans" / "SYSTEM_DOCUMENTATION_AUDIT_AND_RECREATION_PLAN.md",
    ROOT / "archive" / "README.md",
]

SKIP_PREFIXES = ("http://", "https://", "mailto:", "#")


def main() -> int:
    bad: list[str] = []
    checked = 0
    for md in SCOPE:
        if not md.is_file():
            bad.append(f"{md.relative_to(ROOT)}: SCOPE FILE MISSING")
            continue
        for n, line in enumerate(md.read_text().splitlines(), 1):
            for m in LINK.finditer(line):
                target = m.group(1).split("#")[0]
                if target.startswith(SKIP_PREFIXES) or not target:
                    continue
                checked += 1
                if not (md.parent / target).is_file():
                    bad.append(f"{md.relative_to(ROOT)}:{n}: -> {target}")
    print(f"checked {checked} relative links in {len(SCOPE)} files")
    if bad:
        print("BROKEN:")
        print("\n".join(f"  {b}" for b in bad))
        return 1
    print("OK: all doc links resolve")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
