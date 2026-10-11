"""presentation/api/deps_vocabulary.py.

Vocabulary / SRS use case + repo providers (Stage 2.1).
"""

from __future__ import annotations

from fastapi import Depends

from application.ports.repositories.vocabulary_repo import VocabularyRepo
from application.use_cases.vocabulary.create_word_uc import CreateWordUseCase
from application.use_cases.vocabulary.delete_word_uc import DeleteWordUseCase
from application.use_cases.vocabulary.get_due_words_uc import GetDueWordsUseCase
from application.use_cases.vocabulary.get_stats_uc import GetStatsUseCase
from application.use_cases.vocabulary.get_word_uc import GetWordUseCase
from application.use_cases.vocabulary.import_words_uc import ImportWordsUseCase
from application.use_cases.vocabulary.list_words_uc import ListWordsUseCase
from application.use_cases.vocabulary.submit_review_uc import SubmitReviewUseCase
from application.use_cases.vocabulary.update_word_uc import UpdateWordUseCase
from presentation.api.deps_core import get_container, resolve_dep


def get_vocab_repo(container: object = Depends(get_container)) -> VocabularyRepo:
    return resolve_dep(container, VocabularyRepo, "VocabularyRepo")  # type: ignore[type-abstract]


def get_create_word_uc(container: object = Depends(get_container)) -> CreateWordUseCase:
    return resolve_dep(container, CreateWordUseCase, "CreateWordUseCase")


def get_list_words_uc(container: object = Depends(get_container)) -> ListWordsUseCase:
    return resolve_dep(container, ListWordsUseCase, "ListWordsUseCase")


def get_get_word_uc(container: object = Depends(get_container)) -> GetWordUseCase:
    return resolve_dep(container, GetWordUseCase, "GetWordUseCase")


def get_update_word_uc(container: object = Depends(get_container)) -> UpdateWordUseCase:
    return resolve_dep(container, UpdateWordUseCase, "UpdateWordUseCase")


def get_delete_word_uc(container: object = Depends(get_container)) -> DeleteWordUseCase:
    return resolve_dep(container, DeleteWordUseCase, "DeleteWordUseCase")


def get_get_stats_uc(container: object = Depends(get_container)) -> GetStatsUseCase:
    return resolve_dep(container, GetStatsUseCase, "GetStatsUseCase")


def get_get_due_words_uc(container: object = Depends(get_container)) -> GetDueWordsUseCase:
    return resolve_dep(container, GetDueWordsUseCase, "GetDueWordsUseCase")


def get_submit_review_uc(container: object = Depends(get_container)) -> SubmitReviewUseCase:
    return resolve_dep(container, SubmitReviewUseCase, "SubmitReviewUseCase")


def get_import_words_uc(container: object = Depends(get_container)) -> ImportWordsUseCase:
    return resolve_dep(container, ImportWordsUseCase, "ImportWordsUseCase")
