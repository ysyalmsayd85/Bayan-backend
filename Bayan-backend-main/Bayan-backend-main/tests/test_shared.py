"""Tests for shared modules: errors, ids, result, time_utils, text_normalize, scoring, filename_cleaner, pagination."""

from __future__ import annotations

from datetime import datetime

import pytest

from shared.errors import (
    AppError,
    CacheError,
    ConflictError,
    ExternalError,
    NotFoundError,
    PersistenceError,
    ValidationError,
    ZamzamError,
)
from shared.filename_cleaner import clean_book_text, extract_book_signal
from shared.ids import (
    BookId,
    mk_book_id,
    mk_queue_id,
    mk_request_id,
    mk_user_id,
)
from shared.pagination import Page, Paginated
from shared.result import Err, Ok, Result, UnwrapError
from shared.text_normalize import (
    clean_search_query,
    fold_arabic,
    normalize_for_hash,
    sanitize_callback_query,
)
from shared.time_utils import (
    UTC,
    FakeClock,
    SystemClock,
    ensure_utc,
    utc_from_isoformat,
    utc_from_timestamp,
    utc_now,
)

# ═════════════════════════════════════════════════════════════════════════════
# shared/errors.py
# ═════════════════════════════════════════════════════════════════════════════


class TestAppError:
    """Tests for the AppError enum."""

    def test_enum_values(self) -> None:
        """Verify each AppError member has a unique int value and a correct name."""
        assert isinstance(AppError.NOT_FOUND.value, int)
        assert AppError.NOT_FOUND.name == "NOT_FOUND"
        assert AppError.INVALID_INPUT.name == "INVALID_INPUT"
        assert AppError.FORBIDDEN.name == "FORBIDDEN"
        assert AppError.STORAGE_UNAVAILABLE.name == "STORAGE_UNAVAILABLE"
        assert AppError.FILE_TOO_LARGE.name == "FILE_TOO_LARGE"

    def test_all_members_unique(self) -> None:
        """Assert that all enum values are distinct."""
        values = [m.value for m in AppError]
        assert len(values) == len(set(values))


class TestZamzamError:
    """Tests for the base ZamzamError class."""

    def test_basic_error(self) -> None:
        """Verify a basic error stores detail, code, and context correctly."""
        err = ZamzamError("something broke")
        assert err.detail == "something broke"
        assert err.code is None
        assert err.context == {}

    def test_with_code_and_context(self) -> None:
        """Verify code and context are stored when provided."""
        err = ZamzamError("not found", code="book.missing", context={"id": 42})
        assert err.code == "book.missing"
        assert err.context == {"id": 42}

    def test_repr(self) -> None:
        """Verify the repr includes the error detail."""
        err = ZamzamError("fail", code="err")
        assert "fail" in repr(err)

    def test_repr_with_context(self) -> None:
        """Verify __repr__ includes context when present."""
        err = ZamzamError("fail", context={"key": "val"})
        rep = repr(err)
        assert "context" in rep
        assert "key" in rep
        assert "val" in rep


class TestDomainErrors:
    """Tests for domain-level error classes: NotFoundError, ConflictError, ValidationError."""

    def test_not_found_default_code(self) -> None:
        """Verify NotFoundError has code 'not_found' by default."""
        err = NotFoundError("Book not found")
        assert err.code == "not_found"

    def test_conflict_default_code(self) -> None:
        """Verify ConflictError has code 'conflict' by default."""
        err = ConflictError("duplicate")
        assert err.code == "conflict"

    def test_validation_default_code(self) -> None:
        """Verify ValidationError has code 'validation_error' by default."""
        err = ValidationError("bad input")
        assert err.code == "validation_error"


class TestInfraErrors:
    """Tests for infrastructure-level error classes: PersistenceError, CacheError, ExternalError."""

    def test_persistence_default_code(self) -> None:
        """Verify PersistenceError has code 'db.error' by default."""
        err = PersistenceError("db down")
        assert err.code == "db.error"

    def test_cache_default_code(self) -> None:
        """Verify CacheError has code 'cache.error' by default."""
        err = CacheError("redis down")
        assert err.code == "cache.error"

    def test_external_default_code(self) -> None:
        """Verify ExternalError has code 'external.error' by default."""
        err = ExternalError("api down")
        assert err.code == "external.error"


# ═════════════════════════════════════════════════════════════════════════════
# shared/ids.py
# ═════════════════════════════════════════════════════════════════════════════


class TestIds:
    """Tests for the ID helpers: mk_book_id, mk_user_id, mk_request_id, mk_queue_id, and BookId."""

    def test_mk_book_id_valid(self) -> None:
        """Verify mk_book_id returns the input int when given a positive integer."""
        bid = mk_book_id(1)
        assert isinstance(bid, int)
        assert bid == 1

    def test_mk_book_id_invalid_type(self) -> None:
        """Verify mk_book_id raises TypeError for non-int input."""
        with pytest.raises(TypeError):
            mk_book_id("abc")  # type: ignore[arg-type]

    def test_mk_book_id_non_positive(self) -> None:
        """Verify mk_book_id raises ValueError for zero or negative input."""
        with pytest.raises(ValueError):
            mk_book_id(0)
        with pytest.raises(ValueError):
            mk_book_id(-1)

    def test_mk_user_id_generates_new(self) -> None:
        """Verify mk_user_id generates a new valid UUID hex string when called without args."""
        uid = mk_user_id()
        assert isinstance(uid, str)
        assert len(uid) == 32
        assert uid.isalnum()

    def test_mk_user_id_from_valid_uuid(self) -> None:
        """Verify mk_user_id accepts a valid UUID string."""
        uid = mk_user_id("550e8400-e29b-41d4-a716-446655440000")
        assert isinstance(uid, str)
        assert uid == "550e8400e29b41d4a716446655440000"

    def test_mk_user_id_invalid(self) -> None:
        """Verify mk_user_id raises ValueError for invalid UUID strings."""
        with pytest.raises(ValueError):
            mk_user_id("not-a-uuid")
        with pytest.raises(ValueError):
            mk_user_id("")

    def test_mk_request_id_generates_new(self) -> None:
        """Verify mk_request_id generates a new 32-char alphanumeric ID when called without args."""
        rid = mk_request_id()
        assert isinstance(rid, str)
        assert len(rid) == 32
        assert rid.isalnum()

    def test_mk_request_id_from_valid_uuid(self) -> None:
        """Verify mk_request_id accepts a valid UUID string and returns a 32-char ID."""
        rid = mk_request_id("550e8400-e29b-41d4-a716-446655440000")
        assert len(rid) == 32

    def test_mk_request_id_from_invalid(self) -> None:
        """Verify mk_request_id raises ValueError for an invalid UUID string."""
        with pytest.raises(ValueError):
            mk_request_id("not-a-uuid")

    def test_mk_queue_id_generates_new(self) -> None:
        """Verify mk_queue_id generates a new 32-char string ID."""
        qid = mk_queue_id()
        assert isinstance(qid, str)
        assert len(qid) == 32

    def test_mk_queue_id_from_valid_uuid(self) -> None:
        """Verify mk_queue_id accepts a valid UUID string."""
        qid = mk_queue_id("550e8400-e29b-41d4-a716-446655440000")
        assert len(qid) == 32

    def test_mk_queue_id_from_invalid(self) -> None:
        """Verify mk_queue_id raises ValueError for invalid UUID."""
        with pytest.raises(ValueError):
            mk_queue_id("not-a-uuid")

    def test_mk_request_id_invalid_type(self) -> None:
        """Verify mk_request_id raises ValueError for non-string input."""
        with pytest.raises(ValueError):
            mk_request_id(123)  # type: ignore[arg-type]

    def test_newtype_behaviour(self) -> None:
        """Verify BookId behaves as a subtype of int."""
        bid: BookId = BookId(42)
        assert bid + 1 == 43
        assert isinstance(bid, int)


# ═════════════════════════════════════════════════════════════════════════════
# shared/result.py
# ═════════════════════════════════════════════════════════════════════════════


class TestOk:
    """Tests for the Ok variant of Result."""

    def test_basic(self) -> None:
        """Verify Ok stores a value and correctly reports is_ok / is_err."""
        ok = Ok(42)
        assert ok.is_ok()
        assert not ok.is_err()
        assert ok.unwrap() == 42
        assert ok.value == 42

    def test_unwrap_or(self) -> None:
        """Verify unwrap_or returns the Ok value."""
        assert Ok(42).unwrap_or(0) == 42

    def test_unwrap_or_else(self) -> None:
        """Verify unwrap_or_else returns the Ok value, ignoring fallback."""
        assert Ok(42).unwrap_or_else(lambda e: 0) == 42

    def test_unwrap_err_raises(self) -> None:
        """Verify unwrap_err raises UnwrapError on an Ok value."""
        ok = Ok("hello")
        with pytest.raises(UnwrapError):
            ok.unwrap_err()

    def test_map(self) -> None:
        """Verify map transforms the Ok value."""
        assert Ok(2).map(lambda x: x * 3) == Ok(6)

    def test_map_err_noop(self) -> None:
        """Verify map_err is a no-op on Ok."""
        assert Ok(2).map_err(str) == Ok(2)

    def test_and_then(self) -> None:
        """Verify and_then chains another Result-returning function."""
        result = Ok(4).and_then(lambda x: Ok(x * 2))
        assert result == Ok(8)

    def test_or_else_noop(self) -> None:
        """Verify or_else is a no-op on Ok."""
        assert Ok(1).or_else(Err) == Ok(1)

    def test_fold(self) -> None:
        """Verify fold applies the ok function and returns the result."""
        result = Ok(42).fold(lambda v: f"ok:{v}", lambda e: f"err:{e}")
        assert result == "ok:42"

    def test_bool(self) -> None:
        """Verify Ok is truthy."""
        assert bool(Ok(0)) is True

    def test_repr(self) -> None:
        """Verify repr of Ok includes the value."""
        rep = repr(Ok("hello"))
        assert "Ok" in rep
        assert "hello" in rep

    def test_eq_type_error_fallback(self) -> None:
        """Verify __eq__ handles TypeError gracefully."""

        class _Incomparable:
            def __eq__(self, other: object) -> bool:
                raise TypeError("cannot compare")

        result = Ok(_Incomparable()) == Ok(_Incomparable())
        assert result is False

    def test_iter(self) -> None:
        """Verify iterating Ok yields its value."""
        values = list(Ok(7))
        assert values == [7]

    def test_expect(self) -> None:
        """Verify expect returns the Ok value."""
        assert Ok(5).expect("should not fail") == 5

    def test_expect_err_raises(self) -> None:
        """Verify expect_err raises UnwrapError on Ok."""
        with pytest.raises(UnwrapError):
            Ok(1).expect_err("wrong")

    def test_eq(self) -> None:
        """Verify Ok equality checks work correctly."""
        assert Ok(1) == Ok(1)
        assert Ok(1) != Ok(2)
        assert Ok(1) != Err(1)

    def test_hash(self) -> None:
        """Verify Ok values are hashable and equal values hash equally."""
        assert hash(Ok(1)) == hash(Ok(1))


class TestErr:
    """Tests for the Err variant of Result."""

    def test_basic(self) -> None:
        """Verify Err stores an error and correctly reports is_err / is_ok."""
        err = Err("something wrong")
        assert err.is_err()
        assert not err.is_ok()
        assert err.unwrap_err() == "something wrong"
        assert err.error == "something wrong"

    def test_unwrap_raises(self) -> None:
        """Verify unwrap raises UnwrapError on an Err value."""
        err = Err("fail")
        with pytest.raises(UnwrapError):
            err.unwrap()

    def test_unwrap_or(self) -> None:
        """Verify unwrap_or returns the default value on Err."""
        assert Err("fail").unwrap_or(42) == 42

    def test_unwrap_or_else(self) -> None:
        """Verify unwrap_or_else applies the fallback function on Err."""
        assert Err("fail").unwrap_or_else(str.upper) == "FAIL"

    def test_map_noop(self) -> None:
        """Verify map is a no-op on Err."""
        assert Err(404).map(lambda x: x * 2) == Err(404)

    def test_map_err(self) -> None:
        """Verify map_err transforms the error value."""
        assert Err(404).map_err(str) == Err("404")

    def test_and_then_noop(self) -> None:
        """Verify and_then is a no-op on Err."""
        assert Err(1).and_then(Ok) == Err(1)

    def test_or_else(self) -> None:
        """Verify or_else applies the recovery function on Err."""
        result = Err("bad").or_else(lambda e: Ok(f"recovered:{e}"))
        assert result == Ok("recovered:bad")

    def test_fold(self) -> None:
        """Verify fold applies the err function on Err."""
        result = Err(404).fold(lambda v: f"ok:{v}", lambda e: f"err:{e}")
        assert result == "err:404"

    def test_bool(self) -> None:
        """Verify Err is falsy."""
        assert bool(Err(1)) is False

    def test_repr(self) -> None:
        """Verify repr of Err includes the error."""
        rep = repr(Err("fail"))
        assert "Err" in rep
        assert "fail" in rep

    def test_eq_type_error_fallback(self) -> None:
        """Verify Err.__eq__ handles TypeError gracefully."""

        class _Incomparable:
            def __eq__(self, other: object) -> bool:
                raise TypeError("cannot compare")

        result = Err(_Incomparable()) == Err(_Incomparable())
        assert result is False

    def test_expect_raises(self) -> None:
        """Verify expect raises UnwrapError on Err."""
        with pytest.raises(UnwrapError):
            Err("fail").expect("should fail")

    def test_expect_err_returns(self) -> None:
        """Verify expect_err returns the error on Err."""
        assert Err("my_error").expect_err("any") == "my_error"

    def test_iter_empty(self) -> None:
        """Verify iterating Err yields nothing."""
        assert list(Err(1)) == []

    def test_hash(self) -> None:
        """Verify Err values are hashable."""
        assert isinstance(hash(Err("error")), int)
        assert hash(Err("e1")) == hash(Err("e1"))

    def test_expect_err(self) -> None:
        """Verify expect_err returns the error value on Err."""
        assert Err("err").expect_err("should be err") == "err"

    def test_eq(self) -> None:
        """Verify Err equality checks work correctly."""
        assert Err(1) == Err(1)
        assert Err(1) != Err(2)
        assert Err(1) != Ok(1)

    def test_find_err(self) -> None:
        """Verify find_err returns the error value from Err."""
        assert Err("error").find_err() == "error"


class TestResultFactory:
    """Tests for the Result factory methods and pattern matching."""

    def test_ok_factory(self) -> None:
        """Verify Result.ok creates an Ok instance."""
        assert Result.ok(42) == Ok(42)

    def test_err_factory(self) -> None:
        """Verify Result.err creates an Err instance."""
        assert Result.err("fail") == Err("fail")

    def test_pattern_matching_ok(self) -> None:
        """Verify pattern matching works on an Ok value."""
        result: Result[int, str] = Ok(10)
        match result:
            case Ok(value):
                assert value == 10
            case Err(_):
                pytest.fail("should not match Err")

    def test_pattern_matching_err(self) -> None:
        """Verify pattern matching works on an Err value."""
        result: Result[int, str] = Err("broken")
        match result:
            case Ok(_):
                pytest.fail("should not match Ok")
            case Err(error):
                assert error == "broken"


# ═════════════════════════════════════════════════════════════════════════════
# shared/time_utils.py
# ═════════════════════════════════════════════════════════════════════════════


class TestTimeUtils:
    """Tests for time utility functions: utc_now, utc_from_timestamp, utc_from_isoformat, ensure_utc."""

    def test_utc_now_has_tzinfo(self) -> None:
        """Verify utc_now returns a timezone-aware datetime in UTC."""
        now = utc_now()
        assert now.tzinfo is UTC
        assert now.tzinfo is UTC

    def test_utc_from_timestamp(self) -> None:
        """Verify utc_from_timestamp converts a positive timestamp to a UTC datetime."""
        dt = utc_from_timestamp(1_000_000_000)
        assert dt.tzinfo is UTC
        assert dt.year == 2001

    def test_utc_from_timestamp_negative(self) -> None:
        """Verify utc_from_timestamp raises ValueError for a negative timestamp."""
        with pytest.raises(ValueError):
            utc_from_timestamp(-1)

    def test_utc_from_isoformat_with_z(self) -> None:
        """Verify utc_from_isoformat parses an ISO string ending with Z."""
        dt = utc_from_isoformat("2024-06-01T12:00:00Z")
        assert dt.tzinfo is UTC
        assert dt.hour == 12

    def test_utc_from_isoformat_naive(self) -> None:
        """Verify utc_from_isoformat treats naive ISO strings as UTC."""
        dt = utc_from_isoformat("2024-06-01T12:00:00")
        assert dt.tzinfo is UTC

    def test_utc_from_isoformat_invalid(self) -> None:
        """Verify utc_from_isoformat raises ValueError for invalid input."""
        with pytest.raises(ValueError):
            utc_from_isoformat("not-a-date")

    def test_ensure_utc_naive(self) -> None:
        """Verify ensure_utc adds UTC tzinfo to a naive datetime."""
        dt = datetime(2024, 1, 1, 12, 0, 0)
        result = ensure_utc(dt)
        assert result.tzinfo is UTC

    def test_ensure_utc_already_utc(self) -> None:
        """Verify ensure_utc returns the same object for an already-UTC datetime."""
        dt = datetime(2024, 1, 1, 12, 0, 0, tzinfo=UTC)
        result = ensure_utc(dt)
        assert result is dt

    def test_ensure_utc_non_utc_tz(self) -> None:
        """Verify ensure_utc converts a non-UTC timezone to UTC."""
        import zoneinfo

        tz = zoneinfo.ZoneInfo("Asia/Riyadh")
        dt = datetime(2024, 1, 1, 12, 0, 0, tzinfo=tz)
        result = ensure_utc(dt)
        assert result.tzinfo is UTC
        assert result.hour == 9  # Riyadh is UTC+3

    def test_ensure_utc_invalid_type(self) -> None:
        """Verify ensure_utc raises TypeError for non-datetime input."""
        with pytest.raises(TypeError):
            ensure_utc("not-a-datetime")  # type: ignore[arg-type]


class TestSystemClock:
    """Tests for SystemClock."""

    def test_now_returns_utc(self) -> None:
        """Verify SystemClock.now returns a timezone-aware UTC datetime."""
        clock = SystemClock()
        now = clock.now()
        assert now.tzinfo is UTC

    def test_repr(self) -> None:
        """Verify __repr__ of SystemClock."""
        assert repr(SystemClock()) == "SystemClock()"


class TestFakeClock:
    """Tests for FakeClock."""

    def test_default_fixed(self) -> None:
        """Verify FakeClock defaults to a fixed datetime in UTC."""
        clock = FakeClock()
        assert clock.now() == datetime(2024, 1, 1, 0, 0, 0, tzinfo=UTC)

    def test_custom_fixed(self) -> None:
        """Verify FakeClock accepts a custom fixed datetime."""
        dt = datetime(2024, 6, 1, 12, 0, 0, tzinfo=UTC)
        clock = FakeClock(fixed=dt)
        assert clock.now() == dt

    def test_advance(self) -> None:
        """Verify advance moves the clock forward by the given seconds."""
        clock = FakeClock()
        clock.advance(seconds=30)
        assert clock.now() == datetime(2024, 1, 1, 0, 0, 30, tzinfo=UTC)

    def test_set(self) -> None:
        """Verify set resets the clock to a specific datetime."""
        clock = FakeClock()
        dt = datetime(2024, 12, 25, 0, 0, 0, tzinfo=UTC)
        clock.set(dt)
        assert clock.now() == dt

    def test_repr(self) -> None:
        """Verify __repr__ of FakeClock includes the fixed datetime."""
        clock = FakeClock()
        rep = repr(clock)
        assert "FakeClock" in rep
        assert "2024" in rep

    def test_naive_rejected(self) -> None:
        """Verify FakeClock raises ValueError for a naive datetime."""
        with pytest.raises(ValueError):
            FakeClock(fixed=datetime(2024, 1, 1))

    def test_custom_tz(self) -> None:
        """Verify FakeClock preserves a custom timezone."""
        dt = datetime(2024, 6, 1, tzinfo=UTC)
        clock = FakeClock(fixed=dt)
        result = clock.now()
        assert result == dt
        assert result.tzinfo is UTC

    def test_naive_set_rejected(self) -> None:
        """Verify FakeClock.set() raises ValueError for a naive datetime."""
        clock = FakeClock()
        with pytest.raises(ValueError, match="timezone-aware"):
            clock.set(datetime(2024, 1, 1))

    def test_advance_multiple_fields(self) -> None:
        """Verify advance can move by multiple time fields."""
        clock = FakeClock()
        clock.advance(days=1, hours=2, minutes=30)
        expected = datetime(2024, 1, 2, 2, 30, 0, tzinfo=UTC)
        assert clock.now() == expected


class TestResultBase:
    """Tests for the base Result class abstract methods."""

    def _make_result(self) -> Result[int, str]:
        """Return a minimal concrete Result (not directly constructable)."""
        from typing import Any

        class _Concrete(Result[Any, Any]):
            __slots__ = ()

            def __init__(self) -> None:
                pass

        return _Concrete()

    # Any abstract method raises NotImplementedError
    def test_is_ok_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().is_ok()

    def test_is_err_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().is_err()

    def test_unwrap_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().unwrap()

    def test_unwrap_or_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().unwrap_or(42)

    def test_unwrap_or_else_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().unwrap_or_else(lambda _: 0)

    def test_unwrap_err_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().unwrap_err()

    def test_expect_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().expect("msg")

    def test_expect_err_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().expect_err("msg")

    def test_map_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().map(str)

    def test_map_err_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().map_err(str)

    def test_and_then_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().and_then(Ok)

    def test_or_else_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().or_else(Err)

    def test_fold_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            self._make_result().fold(str, str)

    def test_iter_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            iter(self._make_result())

    def test_bool_raises(self) -> None:
        with pytest.raises(NotImplementedError):
            bool(self._make_result())

    def test_result_ok_factory(self) -> None:
        assert Result.ok(42) == Ok(42)

    def test_result_err_factory(self) -> None:
        assert Result.err("bad") == Err("bad")


# ═════════════════════════════════════════════════════════════════════════════
# shared/text_normalize.py
# ═════════════════════════════════════════════════════════════════════════════


class TestFoldArabic:
    """Tests for fold_arabic text normalisation."""

    def test_folds_hamza_variants(self) -> None:
        """Verify hamza variants are folded to plain alif."""
        assert fold_arabic("أحمد إبراهيم آدم") == "احمد ابراهيم ادم"

    def test_removes_diacritics(self) -> None:
        """Verify Arabic diacritics are removed."""
        assert fold_arabic("مُحَمَّد") == "محمد"

    def test_replaces_ta_marbuta(self) -> None:
        """Verify ta marbuta is replaced with ha."""
        assert fold_arabic("مدرسة") == "مدرسه"

    def test_replaces_alif_maqsura(self) -> None:
        """Verify alif maqsura is replaced with ya."""
        assert fold_arabic("على") == "علي"


class TestNormalizeForHash:
    """Tests for normalize_for_hash."""

    def test_strips_punctuation(self) -> None:
        """Verify punctuation characters are removed."""
        result = normalize_for_hash("  كتاب: الخيميائي!  ")
        assert "الخيميائي" in result
        assert ":" not in result
        assert "!" not in result

    def test_removes_stop_words(self) -> None:
        """Verify Arabic stop words are removed."""
        result = normalize_for_hash("تحميل كتاب pdf مجاني")
        assert result == ""

    def test_folds_and_lowers(self) -> None:
        """Verify Arabic characters are folded and lowercased."""
        result = normalize_for_hash("أحمد")
        assert result == "احمد"

    def test_collapses_whitespace(self) -> None:
        """Verify multiple whitespace characters are collapsed into one."""
        result = normalize_for_hash("  hello   world  ")
        assert result == "hello world"


class TestCleanSearchQuery:
    """Tests for clean_search_query."""

    def test_removes_punctuation(self) -> None:
        """Verify punctuation is removed from the query."""
        result = clean_search_query("  رواية: الخيميائي؟  ")
        assert "الخيميائي" in result

    def test_removes_stop_words(self) -> None:
        """Verify Arabic stop words are removed from the query."""
        result = clean_search_query("تحميل كتاب الخيميائي pdf")
        assert "تحميل" not in result
        assert "كتاب" not in result
        assert "الخيميائي" in result

    def test_removes_short_tokens(self) -> None:
        """Verify tokens shorter than a minimum length are removed."""
        result = clean_search_query("a b c hello")
        assert result == "hello"


class TestSanitizeCallbackQuery:
    """Tests for sanitize_callback_query."""

    def test_removes_forbidden_chars(self) -> None:
        """Verify forbidden characters like colon and semicolon are removed."""
        result = sanitize_callback_query("hello:world;test")
        assert ":" not in result
        assert ";" not in result

    def test_preserves_structure(self) -> None:
        """Verify allowed characters and spaces are preserved."""
        result = sanitize_callback_query("hello world")
        assert result == "hello world"


# ═════════════════════════════════════════════════════════════════════════════
# shared/filename_cleaner.py
# ═════════════════════════════════════════════════════════════════════════════


class TestCleanBookText:
    """Tests for clean_book_text."""

    def test_strips_telegram_tags(self) -> None:
        """Verify Telegram @mentions are stripped from the text."""
        result = clean_book_text("@LibraryChannel كتاب الحرب والسلام")
        assert "@LibraryChannel" not in result

    def test_strips_urls(self) -> None:
        """Verify URLs are stripped from the text."""
        result = clean_book_text("https://example.com/book.pdf كتاب")
        assert "https" not in result

    def test_strips_file_extensions(self) -> None:
        """Verify file extensions like .pdf are stripped."""
        result = clean_book_text("book.pdf")
        assert "pdf" not in result

    def test_strips_years(self) -> None:
        """Verify year numbers are stripped from the text."""
        result = clean_book_text("book 2024 edition")
        assert "2024" not in result

    def test_strips_emoji(self) -> None:
        """Verify emoji characters are stripped."""
        result = clean_book_text("📚 كتاب")
        assert "📚" not in result

    def test_empty_input(self) -> None:
        """Verify empty or None input returns an empty string."""
        assert clean_book_text("") == ""
        assert clean_book_text(None) == ""  # type: ignore[arg-type]

    def test_full_pipeline(self) -> None:
        """Verify the full cleaning pipeline produces expected results."""
        result = clean_book_text("[ZamzamLibrary] كتاب أحكام الصلاة - ابن باز - نسخة كاملة (الطبعة 3).pdf")
        assert "أحكام" in result
        assert "الصلاة" in result
        assert "ابن" in result
        assert "باز" in result
        assert "pdf" not in result


class TestExtractBookSignal:
    """Tests for extract_book_signal."""

    def test_prioritizes_title(self) -> None:
        """Verify the title parameter is prioritised over filename."""
        result = extract_book_signal(
            filename="ignored_noise.pdf",
            title="الخيميائي",
            description="رو عالمية",
        )
        assert result.startswith("الخيميائي")

    def test_returns_empty_for_all_noise(self) -> None:
        """Verify input with only stop words returns an empty string."""
        result = extract_book_signal(filename="pdf download free")
        assert result == ""


# ═════════════════════════════════════════════════════════════════════════════
# shared/pagination.py
# ═════════════════════════════════════════════════════════════════════════════


class TestPagination:
    """Tests for Page and Paginated classes."""

    def test_page_creation(self) -> None:
        """Verify Page stores limit, offset, and computes page_number correctly."""
        page = Page(limit=10, offset=0)
        assert page.limit == 10
        assert page.offset == 0
        assert page.page_number == 1

    def test_page_defaults(self) -> None:
        """Verify Page uses default limit of 25 and offset of 0."""
        page = Page()
        assert page.limit == 25
        assert page.offset == 0

    def test_page_clamps_to_max(self) -> None:
        """Verify Page clamps limit to the maximum of 100."""
        page = Page(limit=200, offset=0)
        assert page.limit == 100

    def test_page_next(self) -> None:
        """Verify next advances the offset by the page limit."""
        page = Page(limit=10, offset=0)
        nxt = page.next()
        assert nxt.offset == 10

    def test_page_prev_clamps_to_zero(self) -> None:
        """Verify prev does not go below offset 0."""
        page = Page(limit=10, offset=5)
        prev = page.prev()
        assert prev.offset == 0

    def test_page_limit_type_error(self) -> None:
        """Verify non-int limit raises TypeError."""
        with pytest.raises(TypeError):
            Page(limit="abc")  # type: ignore[arg-type]

    def test_page_offset_type_error(self) -> None:
        """Verify non-int offset raises TypeError."""
        with pytest.raises(TypeError):
            Page(offset="abc")  # type: ignore[arg-type]

    def test_page_limit_too_small(self) -> None:
        """Verify limit < 1 raises ValueError."""
        with pytest.raises(ValueError):
            Page(limit=0)

    def test_page_negative_offset(self) -> None:
        """Verify negative offset raises ValueError."""
        with pytest.raises(ValueError):
            Page(offset=-1)

    def test_page_first(self) -> None:
        """Verify Page.first returns the first page."""
        page = Page.first(limit=5)
        assert page.limit == 5
        assert page.offset == 0

    def test_page_first_default(self) -> None:
        """Verify Page.first() uses the default limit."""
        page = Page.first()
        assert page.limit == 25

    def test_paginated_creation(self) -> None:
        """Verify Paginated stores items, total, and computes count and total_pages."""
        page = Page(limit=10, offset=0)
        paginated = Paginated(items=["a", "b", "c"], total=3, page=page)
        assert paginated.items == ["a", "b", "c"]
        assert paginated.count == 3
        assert paginated.total_pages == 1

    def test_paginated_has_next(self) -> None:
        """Verify has_next is True when there are more items beyond the current page."""
        paginated = Paginated(items=list(range(10)), total=42, page=Page(limit=10, offset=0))
        assert paginated.has_next is True

    def test_paginated_no_next(self) -> None:
        """Verify has_next is False when the current page is the last."""
        paginated = Paginated(items=list(range(2)), total=12, page=Page(limit=10, offset=10))
        assert paginated.has_next is False

    def test_paginated_negative_total(self) -> None:
        """Verify negative total raises ValueError."""
        with pytest.raises(ValueError):
            Paginated(items=[], total=-1)

    def test_paginated_no_page_has_next_false(self) -> None:
        """Verify has_next is False when no page is supplied."""
        paginated: Paginated[object] = Paginated(items=[], total=42)
        assert paginated.has_next is False

    def test_paginated_no_page_has_prev_false(self) -> None:
        """Verify has_prev is False when no page is supplied."""
        paginated: Paginated[object] = Paginated(items=[], total=42)
        assert paginated.has_prev is False

    def test_paginated_has_prev_true(self) -> None:
        """Verify has_prev is True when not on the first page."""
        paginated: Paginated[object] = Paginated(items=[], total=42, page=Page(limit=10, offset=10))
        assert paginated.has_prev is True

    def test_paginated_no_page_total_pages_none(self) -> None:
        """Verify total_pages is None when no page is supplied."""
        paginated: Paginated[object] = Paginated(items=[], total=42)
        assert paginated.total_pages is None

    def test_paginated_total_pages_zero(self) -> None:
        """Verify total_pages is 0 for an empty result-set."""
        paginated: Paginated[object] = Paginated(items=[], total=0, page=Page(limit=10, offset=0))
        assert paginated.total_pages == 0

    def test_paginated_current_page_number_none(self) -> None:
        """Verify current_page_number is None when no page supplied."""
        paginated: Paginated[object] = Paginated(items=[], total=42)
        assert paginated.current_page_number is None

    def test_paginated_current_page_number(self) -> None:
        """Verify current_page_number returns the page number when page supplied."""
        page = Page(limit=10, offset=10)
        paginated: Paginated[object] = Paginated(items=[], total=42, page=page)
        assert paginated.current_page_number == 2

    def test_paginated_iter(self) -> None:
        """Verify iterating over Paginated yields its items."""
        paginated = Paginated(items=[1, 2, 3], total=3, page=Page(limit=3, offset=0))
        assert list(paginated) == [1, 2, 3]

    def test_paginated_len(self) -> None:
        """Verify len(Paginated) returns the count."""
        paginated = Paginated(items=["a", "b"], total=2, page=Page(limit=2, offset=0))
        assert len(paginated) == 2

    def test_paginated_bool(self) -> None:
        """Verify bool(Paginated) is True when items exist."""
        assert bool(Paginated(items=[1], total=1)) is True
        assert bool(Paginated(items=[], total=0)) is False
