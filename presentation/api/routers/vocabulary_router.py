from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query

from application.dto.vocabulary_dto import SrsStateDTO, VocabularyStatsDTO, VocabularyWordDTO, parse_srs_answer
from application.use_cases.vocabulary.create_word_uc import CreateWordInput, CreateWordUseCase
from application.use_cases.vocabulary.delete_word_uc import DeleteWordInput, DeleteWordUseCase
from application.use_cases.vocabulary.get_due_words_uc import GetDueWordsInput, GetDueWordsUseCase
from application.use_cases.vocabulary.get_stats_uc import GetStatsInput, GetStatsUseCase
from application.use_cases.vocabulary.get_word_uc import GetWordInput, GetWordUseCase
from application.use_cases.vocabulary.import_words_uc import ImportWordItem, ImportWordsInput, ImportWordsUseCase
from application.use_cases.vocabulary.list_words_uc import ListWordsInput, ListWordsUseCase
from application.use_cases.vocabulary.submit_review_uc import SubmitReviewInput, SubmitReviewUseCase
from application.use_cases.vocabulary.update_word_uc import UpdateWordInput, UpdateWordUseCase
from presentation.api.auth_deps import get_current_user
from presentation.api.dependencies import (
    get_create_word_uc,
    get_delete_word_uc,
    get_get_due_words_uc,
    get_get_stats_uc,
    get_get_word_uc,
    get_import_words_uc,
    get_list_words_uc,
    get_submit_review_uc,
    get_update_word_uc,
    http_error,
)
from presentation.api.schemas.vocabulary_schema import (
    ImportIn,
    ImportOut,
    ReviewIn,
    ReviewOut,
    SrsOut,
    VocabularyDeleteOut,
    VocabularyListOut,
    VocabularyStatsOut,
    VocabularyWordIn,
    VocabularyWordOut,
    VocabularyWordPatchIn,
)
from shared.errors import AppError
from shared.ids import UserId

router = APIRouter(prefix="/vocabulary", tags=["vocabulary"])


def _to_word_out(word: VocabularyWordDTO) -> VocabularyWordOut:
    return VocabularyWordOut(
        id=word.id,
        user_id=str(word.user_id),
        word=word.word,
        translation=word.translation,
        source_language=word.source_language,
        target_language=word.target_language,
        book_id=word.book_id,
        book_title=word.book_title,
        sentence=word.sentence,
        paragraph_index=word.paragraph_index,
        page=word.page,
        anchor=word.anchor,
        chapter_title=word.chapter_title,
        phonetic=word.phonetic,
        part_of_speech=word.part_of_speech,
        audio_urls=word.audio_urls,
        status=word.status,
        difficulty=word.difficulty,
        srs=SrsOut(
            ease_factor=word.srs.ease_factor,
            interval=word.srs.interval,
            repetitions=word.srs.repetitions,
            next_review=word.srs.next_review,
            last_review=word.srs.last_review,
            last_answer=word.srs.last_answer,
        ),
        created_at=word.created_at,
        updated_at=word.updated_at,
        review_count=word.review_count,
        correct_count=word.correct_count,
    )


def _to_stats_out(stats: VocabularyStatsDTO) -> VocabularyStatsOut:
    return VocabularyStatsOut(
        total=stats.total,
        new=stats.new,
        learning=stats.learning,
        due=stats.due,
        difficult=stats.difficult,
        mastered=stats.mastered,
        reviewed_today=stats.reviewed_today,
        reviewedToday=stats.reviewed_today,
        streak=stats.streak,
    )


# ── Static paths (must be declared before ``/{word_id}``) ───────────────────


@router.get("/stats", response_model=VocabularyStatsOut)
async def vocabulary_stats(
    current_user: UserId = Depends(get_current_user),
    uc: GetStatsUseCase = Depends(get_get_stats_uc),
) -> VocabularyStatsOut:
    result = await uc(GetStatsInput(user_id=current_user))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return _to_stats_out(result.unwrap())


@router.get("/review/due", response_model=VocabularyListOut)
async def vocabulary_review_due(
    limit: int = Query(20, ge=1, le=100),
    current_user: UserId = Depends(get_current_user),
    uc: GetDueWordsUseCase = Depends(get_get_due_words_uc),
) -> VocabularyListOut:
    result = await uc(GetDueWordsInput(user_id=current_user, limit=limit))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return VocabularyListOut(words=[_to_word_out(w) for w in result.unwrap().words], total=len(result.unwrap().words))


@router.post("/review", response_model=ReviewOut)
async def vocabulary_review(
    body: ReviewIn,
    current_user: UserId = Depends(get_current_user),
    uc: SubmitReviewUseCase = Depends(get_submit_review_uc),
) -> ReviewOut:
    result = await uc(
        SubmitReviewInput(
            user_id=current_user,
            word_id=body.word_id,
            answer=parse_srs_answer(body.answer),
            quality=body.quality,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    out = result.unwrap()
    return ReviewOut(
        word_id=out.word_id,
        next_review=out.next_review,
        interval=out.interval,
        ease_factor=out.ease_factor,
    )


@router.post("/import", response_model=ImportOut)
async def vocabulary_import(
    body: ImportIn,
    current_user: UserId = Depends(get_current_user),
    uc: ImportWordsUseCase = Depends(get_import_words_uc),
) -> ImportOut:
    items = [
        ImportWordItem(
            word=item.word,
            translation=item.translation,
            source_language=item.source_language,
            target_language=item.target_language,
            sentence=item.sentence,
            phonetic=item.phonetic,
            part_of_speech=item.part_of_speech,
        )
        for item in body.items
    ]
    result = await uc(ImportWordsInput(user_id=current_user, items=items))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return ImportOut(imported_count=result.unwrap().imported_count)


# ── Word CRUD ───────────────────────────────────────────────────────────────


@router.get("", response_model=VocabularyListOut)
async def vocabulary_list(
    status: str | None = None,
    book_id: int | None = Query(None, alias="bookId"),
    language: str | None = None,
    search: str | None = None,
    sort: str = "updated_at",
    page: int = Query(1, ge=1),
    limit: int = Query(20, ge=1, le=100),
    current_user: UserId = Depends(get_current_user),
    uc: ListWordsUseCase = Depends(get_list_words_uc),
) -> VocabularyListOut:
    result = await uc(
        ListWordsInput(
            user_id=current_user,
            status=status,
            book_id=book_id,
            language=language,
            search=search,
            sort=sort,
            page=page,
            limit=limit,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    output = result.unwrap()
    return VocabularyListOut(
        words=[_to_word_out(w) for w in output.words],
        total=output.total,
        stats=_to_stats_out(output.stats),
    )


@router.post("", response_model=VocabularyWordOut, status_code=201)
async def vocabulary_create(
    body: VocabularyWordIn,
    current_user: UserId = Depends(get_current_user),
    uc: CreateWordUseCase = Depends(get_create_word_uc),
) -> VocabularyWordOut:
    result = await uc(
        CreateWordInput(
            user_id=current_user,
            word=body.word,
            translation=body.translation,
            source_language=body.source_language,
            target_language=body.target_language,
            book_id=body.book_id,
            book_title=body.book_title,
            sentence=body.sentence,
            paragraph_index=body.paragraph_index,
            page=body.page,
            anchor=body.anchor,
            chapter_title=body.chapter_title,
            phonetic=body.phonetic,
            part_of_speech=body.part_of_speech,
            audio_urls=body.audio_urls,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return _to_word_out(result.unwrap())


@router.get("/{word_id}", response_model=VocabularyWordOut)
async def vocabulary_get(
    word_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: GetWordUseCase = Depends(get_get_word_uc),
) -> VocabularyWordOut:
    result = await uc(GetWordInput(user_id=current_user, word_id=word_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    return _to_word_out(result.unwrap())


@router.patch("/{word_id}", response_model=VocabularyWordOut)
async def vocabulary_update(
    word_id: str,
    body: VocabularyWordPatchIn,
    current_user: UserId = Depends(get_current_user),
    uc: UpdateWordUseCase = Depends(get_update_word_uc),
) -> VocabularyWordOut:
    srs = None
    if body.srs is not None:
        srs = SrsStateDTO(
            ease_factor=body.srs.ease_factor if body.srs.ease_factor is not None else 2.5,
            interval=body.srs.interval if body.srs.interval is not None else 0,
            repetitions=body.srs.repetitions if body.srs.repetitions is not None else 0,
            next_review=body.srs.next_review or _now(),
            last_review=body.srs.last_review,
            last_answer=parse_srs_answer(body.srs.last_answer),
        )
    result = await uc(
        UpdateWordInput(
            user_id=current_user,
            word_id=word_id,
            status=body.status,
            difficulty=body.difficulty,
            sentence=body.sentence,
            srs=srs,
        )
    )
    if result.is_err():
        raise http_error(result.unwrap_err())
    return _to_word_out(result.unwrap())


@router.delete("/{word_id}", response_model=VocabularyDeleteOut)
async def vocabulary_delete(
    word_id: str,
    current_user: UserId = Depends(get_current_user),
    uc: DeleteWordUseCase = Depends(get_delete_word_uc),
) -> VocabularyDeleteOut:
    result = await uc(DeleteWordInput(user_id=current_user, word_id=word_id))
    if result.is_err():
        raise http_error(result.unwrap_err())
    if result.unwrap() == 0:
        raise http_error(AppError.NOT_FOUND)
    return VocabularyDeleteOut(deleted_count=result.unwrap())


def _now() -> datetime:
    return datetime.now(tz=UTC)
