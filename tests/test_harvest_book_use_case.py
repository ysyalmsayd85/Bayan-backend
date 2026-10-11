# mypy: ignore-errors
"""HarvestBookUseCase integration tests — covers all execution paths.

tests/test_harvest_book_use_case.py
──────────────────────────────────────────────────────────────────────────────
اختبارات شاملة لـ ``HarvestBookUseCase`` (الحصّادة) — تغطّي كل مساراتها.

كيف تُشغَّل
──────────
    pip install pytest pytest-asyncio
    pytest tests/test_harvest_book_use_case.py -v

تعتمد على ``pytest-asyncio``. وُضع ``pytestmark = pytest.mark.asyncio`` على
مستوى الموديول فتُعامَل كل دوال الاختبار async تلقائياً (يعمل في الوضعين
strict و auto).

فلسفة الاختبار
──────────────
``HarvestBookUseCase.execute`` ينسّق أربع مراحل (بحث → تنزيل → نشر → إشعار)
عبر دوال مساعدة خاصّة. بدل تزييف عقود الـ scraper/storage/upload الكاملة،
نُزيّف **التبعيات المحقونة** بـ ``AsyncMock`` ونعترض الدوال المساعدة على
نسخة الكائن لقيادة كل فرع بدقّة. هذا يبقي الاختبارات مركّزة على منطق
التنسيق وفروع القرار — لا على تفاصيل المحوّلات.

المسارات المغطّاة
─────────────────
1. TestExecutePaths        — حارس العنصر النهائي، إصابة الكاش، فشل كل مرحلة،
                             والنجاح الكامل (مع كتابة سجل التدقيق).
2. TestNotifyAndClose      — منطق ``_notify_and_close`` بعد إصلاح المرحلة 1:
                             متى يُعلَّم الطابور FULFILLED / QUEUED / لا شيء.
3. TestHandleFailureRetry  — منطق H-10: عابر يُعاد، نهائي يُرفَض فوراً،
                             ونفاد المحاولات يُرفَض.
4. TestIsRetryable         — مصنّف الأخطاء العابرة مقابل النهائية.
"""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from application.use_cases.harvest_book_use_case import (
    _MAX_RETRIES,
    HarvestBookInput,
    HarvestBookUseCase,
    _DownloadResult,
    _SearchResult,
    is_retryable,
)
from application.use_cases.notify_user_use_case import NotifyUsersOutput
from domain.entities.book_request import RequestStatus
from domain.entities.daily_queue_item import DailyQueueItem, QueueSource
from shared.errors import AppError
from shared.ids import BookId, UserId, mk_queue_id
from shared.result import Err, Ok
from tests.conftest import DEFAULT_TEST_TENANT

pytestmark = pytest.mark.asyncio


# ══════════════════════════════════════════════════════════════════════════════
# Builders / fixtures
# ══════════════════════════════════════════════════════════════════════════════


def _make_queue_item(status: RequestStatus = RequestStatus.QUEUED) -> DailyQueueItem:
    """صف طابور صالح للاختبار (الحقول الأساسية فقط)."""
    return DailyQueueItem(
        tenant_id=DEFAULT_TEST_TENANT,
        id=mk_queue_id(),
        book_id=BookId(101),
        source=QueueSource.TELEGRAM_REQUEST.value,
        status=status,
    )


def _make_cached_book(*, has_file: bool) -> SimpleNamespace:
    """كتاب مُخزَّن مسبقاً لاختبار مسار الكاش (duck-typed)."""
    return SimpleNamespace(
        id=BookId(101),
        title="كتاب مخزّن",
        author="مؤلف",
        has_file=has_file,
        file_url="https://r2.example/cached.epub" if has_file else None,
        file_id=None,
        language="ar",
        file_size_mb=1.5,
    )


def _build_uc(*, dispatcher: AsyncMock | None = None) -> HarvestBookUseCase:
    """ينشئ ``HarvestBookUseCase`` بكل تبعياته مُزيّفة بـ AsyncMock.

    قيم افتراضية عاقلة للطابور حتى لا تنهار الدوال المساعدة الحقيقية:
      • increment_retries → Ok(1)
      • mark_status       → Ok(None)
    """
    uc = HarvestBookUseCase(
        tenant_id=DEFAULT_TEST_TENANT,
        book_repo=AsyncMock(),
        request_repo=AsyncMock(),
        queue_repo=AsyncMock(),
        audit_repo=AsyncMock(),
        scraper=AsyncMock(),
        file_storage=AsyncMock(),
        upload_use_case=AsyncMock(),
        notify_use_case=AsyncMock(),
        notification_dispatcher=dispatcher,
    )
    uc._queue_repo.increment_retries = AsyncMock(return_value=Ok(1))
    uc._queue_repo.mark_status = AsyncMock(return_value=Ok(None))
    uc._audit.log_event = AsyncMock(return_value=Ok(None))
    return uc


def _stub_happy_helpers(uc: HarvestBookUseCase) -> None:
    """يعترض المراحل الأربع على مسار النجاح حتى لا يلمس الاختبار scraper/storage."""
    uc._book_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))  # تخطّي الكاش
    uc._search_external = AsyncMock(return_value=Ok(_SearchResult(candidates=[{"id": "x"}], found_lang="ar")))
    uc._download_payload = AsyncMock(
        return_value=Ok(_DownloadResult(content=b"data", extension="epub", source="libgen"))
    )
    uc._persist_and_publish = AsyncMock(return_value=Ok("https://r2.example/file.epub"))


# ══════════════════════════════════════════════════════════════════════════════
# 1) مسارات execute()
# ══════════════════════════════════════════════════════════════════════════════


class TestExecutePaths:
    """Test all execution paths of ``execute()``: guard, cache hit, stage failures, full success."""

    async def test_terminal_item_is_skipped(self) -> None:
        """عنصر بحالة نهائية يُرفَض فوراً بـ INVALID_INPUT دون أي معالجة."""
        uc = _build_uc()
        item = _make_queue_item(status=RequestStatus.FULFILLED)

        result = await uc(HarvestBookInput(queue_item=item, book_title="t", book_author="a"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INVALID_INPUT
        # لم يحدث أي انتقال حالة (الحارس قبل mark_status(PROCESSING)).
        uc._queue_repo.mark_status.assert_not_called()

    async def test_cache_hit_skips_scrape(self) -> None:
        """عند وجود ملف مخزّن مسبقاً: لا بحث خارجي، ولا سجل تدقيق جديد."""
        uc = _build_uc()
        uc._book_repo.get_by_id = AsyncMock(return_value=Ok(_make_cached_book(has_file=True)))
        uc._search_external = AsyncMock()  # يجب ألا يُستدعى
        uc._notify_and_close = AsyncMock(return_value=1)
        item = _make_queue_item()

        result = await uc(HarvestBookInput(queue_item=item, book_title="t", book_author="a"))

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.file_url == "https://r2.example/cached.epub"
        assert out.pending_notify_count == 1
        assert out.audit_event_id == ""  # إصابة كاش → بلا سجل رفع
        uc._search_external.assert_not_called()

    async def test_search_failure_returns_not_found(self) -> None:
        """فشل مرحلة البحث يُعيد NOT_FOUND ويمرّ عبر _handle_failure."""
        uc = _build_uc()
        uc._book_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        uc._search_external = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        item = _make_queue_item()

        result = await uc(HarvestBookInput(queue_item=item, book_title="t", book_author="a"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.NOT_FOUND
        uc._queue_repo.increment_retries.assert_awaited()  # أُديرت آلية الفشل

    async def test_download_failure_returns_unavailable(self) -> None:
        """فشل التنزيل (استُنفدت المصادر) يُعيد UNAVAILABLE."""
        uc = _build_uc()
        uc._book_repo.get_by_id = AsyncMock(return_value=Err(AppError.NOT_FOUND))
        uc._search_external = AsyncMock(return_value=Ok(_SearchResult(candidates=[{"id": "x"}], found_lang="ar")))
        uc._download_payload = AsyncMock(return_value=Err((AppError.UNAVAILABLE, {"libgen", "annas"})))
        item = _make_queue_item()

        result = await uc(HarvestBookInput(queue_item=item, book_title="t", book_author="a"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.UNAVAILABLE

    async def test_publish_failure_propagates_error(self) -> None:
        """فشل مرحلة النشر يُمرّر نفس الخطأ القادم منها."""
        uc = _build_uc()
        _stub_happy_helpers(uc)
        uc._persist_and_publish = AsyncMock(return_value=Err(AppError.INTERNAL))
        item = _make_queue_item()

        result = await uc(HarvestBookInput(queue_item=item, book_title="t", book_author="a"))

        assert isinstance(result, Err)
        assert result.unwrap_err() is AppError.INTERNAL

    async def test_full_success_returns_output_and_writes_audit(self) -> None:
        """المسار الكامل: بحث→تنزيل→نشر→إشعار، مع سجل تدقيق ناجح."""
        uc = _build_uc()
        _stub_happy_helpers(uc)
        uc._notify_and_close = AsyncMock(return_value=3)
        uc._audit.log_event = AsyncMock(return_value=Ok("audit-101"))
        item = _make_queue_item()

        result = await uc(
            HarvestBookInput(
                queue_item=item,
                book_title="الكتاب",
                book_author="المؤلف",
                admin_user_id=UserId(42),
            )
        )

        assert isinstance(result, Ok)
        out = result.unwrap()
        assert out.file_url == "https://r2.example/file.epub"
        assert out.pending_notify_count == 3
        assert out.audit_event_id != ""  # سجل التدقيق كُتب
        uc._audit.log_event.assert_awaited_once()

    async def test_success_with_audit_write_failure_still_succeeds(self) -> None:
        """فشل كتابة سجل التدقيق غير قاتل: الحصاد ينجح وaudit_event_id يصير فارغاً."""
        uc = _build_uc()
        _stub_happy_helpers(uc)
        uc._notify_and_close = AsyncMock(return_value=1)
        uc._audit.log_event = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        item = _make_queue_item()

        result = await uc(HarvestBookInput(queue_item=item, book_title="t", book_author="a"))

        assert isinstance(result, Ok)
        assert result.unwrap().audit_event_id == ""


# ══════════════════════════════════════════════════════════════════════════════
# 2) منطق _notify_and_close (بعد إصلاح المرحلة 1 — الترتيب/الاتساق)
# ══════════════════════════════════════════════════════════════════════════════


class TestNotifyAndClose:
    """Test ``_notify_and_close`` logic: when to mark FULFILLED / QUEUED / leave as-is."""

    async def _call(self, uc: HarvestBookUseCase, item: DailyQueueItem) -> int:
        return await uc._notify_and_close(
            book_id=BookId(101),
            queue_item=item,
            file_url="https://r2.example/file.epub",
            requested_lang="ar",
            found_lang="ar",
        )

    async def test_notify_resolution_failure_leaves_item_processing(self) -> None:
        """فشل حلّ الإشعار لا يُعلّم العنصر FULFILLED (يبقى PROCESSING)."""
        uc = _build_uc()
        uc._notify.return_value = Err(AppError.UNAVAILABLE)
        item = _make_queue_item()

        count = await self._call(uc, item)

        assert count == 0
        uc._queue_repo.mark_status.assert_not_called()

    async def test_no_pending_intents_marks_fulfilled(self) -> None:
        """لا طلبات معلّقة → إغلاق ناجح (FULFILLED)."""
        uc = _build_uc()
        uc._notify.return_value = Ok(NotifyUsersOutput(intents=[], pending_count=0))
        item = _make_queue_item()

        count = await self._call(uc, item)

        assert count == 0
        uc._queue_repo.mark_status.assert_awaited_once_with(item.id, RequestStatus.FULFILLED)

    async def test_no_dispatcher_warns_but_marks_fulfilled(self) -> None:
        """يوجد intents لكن لا dispatcher مربوط → يُغلَق FULFILLED (مع تحذير)."""
        uc = _build_uc(dispatcher=None)
        uc._notify.return_value = Ok(NotifyUsersOutput(intents=[object()], pending_count=1))
        item = _make_queue_item()

        count = await self._call(uc, item)

        assert count == 1
        uc._queue_repo.mark_status.assert_awaited_once_with(item.id, RequestStatus.FULFILLED)

    async def test_dispatch_failure_requeues(self) -> None:
        """فشل dispatch (تعذّر الكتابة في الـ outbox) → إعادة لـ QUEUED لا FULFILLED."""
        dispatcher = AsyncMock()
        dispatcher.dispatch = AsyncMock(return_value=Err(AppError.UNAVAILABLE))
        uc = _build_uc(dispatcher=dispatcher)
        uc._notify.return_value = Ok(NotifyUsersOutput(intents=[object()], pending_count=1))
        item = _make_queue_item()

        count = await self._call(uc, item)

        assert count == 1
        uc._queue_repo.mark_status.assert_awaited_once_with(item.id, RequestStatus.QUEUED)
        # تأكيد أنه لم يُعلَّم FULFILLED إطلاقاً في هذا الفرع.
        statuses = [c.args[1] for c in uc._queue_repo.mark_status.await_args_list]
        assert RequestStatus.FULFILLED not in statuses

    async def test_dispatch_success_marks_fulfilled(self) -> None:
        """نجاح dispatch → يُعلَّم العنصر FULFILLED."""
        dispatcher = AsyncMock()
        dispatcher.dispatch = AsyncMock(return_value=Ok(None))
        uc = _build_uc(dispatcher=dispatcher)
        uc._notify.return_value = Ok(NotifyUsersOutput(intents=[object()], pending_count=2))
        item = _make_queue_item()

        count = await self._call(uc, item)

        assert count == 2
        dispatcher.dispatch.assert_awaited_once()
        uc._queue_repo.mark_status.assert_awaited_once_with(item.id, RequestStatus.FULFILLED)


# ══════════════════════════════════════════════════════════════════════════════
# 3) منطق _handle_failure (H-10: عابر يُعاد، نهائي يُرفَض فوراً)
# ══════════════════════════════════════════════════════════════════════════════


class TestHandleFailureRetry:
    """Test ``_handle_failure`` (H-10): transient requeues, terminal rejects, exhausted retries."""

    async def test_transient_error_requeues(self) -> None:
        """خطأ عابر والمحاولات متبقّية → QUEUED (إعادة)."""
        uc = _build_uc()
        uc._queue_repo.increment_retries = AsyncMock(return_value=Ok(1))
        item = _make_queue_item()

        report = await uc._handle_failure(queue_item=item, stage="download", error=AppError.UNAVAILABLE, detail="x")

        assert report.retried is True
        assert report.rejected is False
        assert report.terminal is False
        uc._queue_repo.mark_status.assert_awaited_once_with(item.id, RequestStatus.QUEUED)

    async def test_terminal_error_rejected_immediately(self) -> None:
        """خطأ نهائي (NOT_FOUND) يُرفَض فوراً دون إهدار محاولات."""
        uc = _build_uc()
        uc._queue_repo.increment_retries = AsyncMock(return_value=Ok(1))
        item = _make_queue_item()

        report = await uc._handle_failure(queue_item=item, stage="search", error=AppError.NOT_FOUND, detail="x")

        assert report.terminal is True
        assert report.rejected is True
        assert report.retried is False
        uc._queue_repo.mark_status.assert_awaited_once_with(item.id, RequestStatus.REJECTED)

    async def test_exhausted_retries_rejected(self) -> None:
        """خطأ عابر لكن نفدت المحاولات → REJECTED (terminal=False)."""
        uc = _build_uc()
        uc._queue_repo.increment_retries = AsyncMock(return_value=Ok(_MAX_RETRIES))
        item = _make_queue_item()

        report = await uc._handle_failure(queue_item=item, stage="download", error=AppError.UNAVAILABLE, detail="x")

        assert report.rejected is True
        assert report.retried is False
        assert report.terminal is False  # السبب عابر، لكن المحاولات نفدت
        uc._queue_repo.mark_status.assert_awaited_once_with(item.id, RequestStatus.REJECTED)

    async def test_increment_failure_falls_through_to_rejected(self) -> None:
        """فشل increment_retries نفسه → يُعامَل كمستنفَد → REJECTED (بلا عنصر عالق)."""
        uc = _build_uc()
        uc._queue_repo.increment_retries = AsyncMock(return_value=Err(AppError.INTERNAL))
        item = _make_queue_item()

        report = await uc._handle_failure(queue_item=item, stage="publish", error=AppError.UNAVAILABLE, detail="x")

        assert report.rejected is True
        uc._queue_repo.mark_status.assert_awaited_once_with(item.id, RequestStatus.REJECTED)


# ══════════════════════════════════════════════════════════════════════════════
# 4) مصنّف is_retryable
# ══════════════════════════════════════════════════════════════════════════════


class TestIsRetryable:
    """Test the ``is_retryable`` classifier for transient vs. terminal errors."""

    @pytest.mark.parametrize(
        "error",
        [
            AppError.RATE_LIMITED,
            AppError.UNAVAILABLE,
            AppError.EXTERNAL_ERROR,
            AppError.INTERNAL,
        ],
    )
    async def test_transient_errors_are_retryable(self, error: AppError) -> None:
        """Transient errors (RATE_LIMITED, UNAVAILABLE, EXTERNAL_ERROR, INTERNAL) are retryable."""
        assert is_retryable(error) is True

    @pytest.mark.parametrize(
        "error",
        [
            AppError.NOT_FOUND,
            AppError.INVALID_INPUT,
        ],
    )
    async def test_terminal_errors_are_not_retryable(self, error: AppError) -> None:
        """Terminal errors (NOT_FOUND, INVALID_INPUT) are not retryable."""
        assert is_retryable(error) is False
