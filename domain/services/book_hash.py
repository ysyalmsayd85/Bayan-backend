"""Pure domain service: stable collision-resistant book fingerprint.

domain/services/book_hash.py
Produces a stable, collision-resistant fingerprint for a book based on
its title and author.

The hash is used to detect duplicate submissions across import pipelines,
Telegram uploads, and manual entries — regardless of minor spelling
differences in the raw input.

Zero external dependencies — only stdlib ``hashlib``.
Normalisation is delegated to ``shared.text_normalize`` so that the
canonicalisation rules live in exactly one place.

PHASE 2 VERIFICATION
────────────────────
File reviewed; no structural changes required.

DC-Cluster 7 NOTE
─────────────────
Vulture flags ``generate_book_hash`` as unused.  The function IS the
canonical de-duplication primitive for the system (see comment in
``infrastructure/database/models.py`` describing the
``books.book_hash UNIQUE`` column as a "SHA-256 hex digest" — exactly
what this function produces).  Phase 9 will wire it into
``postgres_book_repo.add`` so that the ``ON CONFLICT (book_hash)``
constraint is satisfied by a single source of truth instead of inline
hash computations scattered across the codebase.

SECURITY UPGRADE (ACTIVATED)
─────────────────────────────
The original implementation used MD5, which is cryptographically broken
and unsuitable for any security-sensitive context.  Even for
deduplication, MD5's well-documented collision vulnerabilities mean that
a malicious actor could craft two distinct (title, author) pairs that
produce the same hash, silently suppressing legitimate entries.

The hash algorithm has been upgraded to SHA-256:
  • Collision resistance is astronomically stronger (2¹²⁸ vs 2⁶⁴).
  • Same stdlib module — zero additional dependencies.
  • Output is 64 hex characters instead of 32; all storage columns
    must be widened accordingly (VARCHAR(64) / CHAR(64) in SQL).
  • This is a **breaking change** for existing stored hashes.
    A one-time migration script must re-hash all existing rows before
    deploying this version to production.
"""

from __future__ import annotations

import hashlib

from shared.text_normalize import normalize_for_hash

# Separator that can never appear in a normalised string, preventing
# the pathological collision:  title="ab" author="cd"  ==  title="a" author="bcd"
_SEP: str = "\x00"


def generate_book_hash(title: str, author: str) -> str:
    """Return a stable SHA-256 hex digest for a (title, author) pair.

    Both inputs are normalised with
    :func:`shared.text_normalize.normalize_for_hash` before hashing, so
    trivial surface differences (extra whitespace, mixed case, diacritics,
    punctuation) do not produce distinct hashes for the same logical book.

    Parameters
    ----------
    title:
        Raw book title as supplied by the caller.
    author:
        Raw author name as supplied by the caller.

    Returns
    -------
    str
        64-character lowercase hexadecimal SHA-256 digest.

    Examples
    --------
    >>> h1 = generate_book_hash("  الخيميائي  ", "باولو كويلو")
    >>> h2 = generate_book_hash("الخيميائي", "باولو كويلو")
    >>> h1 == h2
    True
    >>> len(generate_book_hash("any title", "any author"))
    64

    Notes
    -----
    SHA-256 is chosen for its strong collision resistance, which protects the
    deduplication pipeline against both accidental and adversarial hash
    collisions.  The digest is **not** used as a cryptographic secret (no
    HMAC, no key material), so its one-way property is a bonus rather than
    a requirement.

    Migration note
    --------------
    Existing rows hashed with MD5 (32-char digests) are incompatible with
    this output.  Run the provided migration script to re-hash all rows
    before deploying to production.

    """
    normalised_title: str = normalize_for_hash(title)
    normalised_author: str = normalize_for_hash(author)

    payload: str = f"{normalised_title}{_SEP}{normalised_author}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
