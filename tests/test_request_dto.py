"""Tests for application/dto/request_dto.py."""

from __future__ import annotations

from application.dto.request_dto import (
    BookRequestDTO,
    BookRequestResultDTO,
    RequestPriority,
    RequestSource,
)


class TestBookRequestDTO:
    def test_minimal(self) -> None:
        dto = BookRequestDTO(user_id="u1", title="Test Book")
        assert dto.user_id == "u1"
        assert dto.title == "Test Book"
        assert dto.priority == RequestPriority.NORMAL
        assert dto.source == RequestSource.API
        assert dto.request_id is not None

    def test_has_identification_title(self) -> None:
        dto = BookRequestDTO(user_id="u1", title="Book")
        assert dto.has_identification() is True

    def test_has_identification_isbn(self) -> None:
        dto = BookRequestDTO(user_id="u1", isbn="978-3-16-148410-0")
        assert dto.has_identification() is True

    def test_has_identification_external_id(self) -> None:
        dto = BookRequestDTO(user_id="u1", external_id="abc123")
        assert dto.has_identification() is True

    def test_has_identification_false(self) -> None:
        dto = BookRequestDTO(user_id="u1")
        assert dto.has_identification() is False

    def test_preferred_identifier_isbn(self) -> None:
        dto = BookRequestDTO(user_id="u1", isbn="978-3", external_id="ext123")
        assert dto.preferred_identifier() == "978-3"

    def test_preferred_identifier_external_id(self) -> None:
        dto = BookRequestDTO(user_id="u1", external_id="ext123")
        assert dto.preferred_identifier() == "ext123"

    def test_preferred_identifier_none(self) -> None:
        dto = BookRequestDTO(user_id="u1")
        assert dto.preferred_identifier() is None

    def test_validate_notes_length_no_notes(self) -> None:
        dto = BookRequestDTO(user_id="u1", title="B")
        assert dto.validate_notes_length() is True

    def test_validate_notes_length_within(self) -> None:
        dto = BookRequestDTO(user_id="u1", title="B", notes="short note")
        assert dto.validate_notes_length(max_chars=500) is True

    def test_validate_notes_length_exceeded(self) -> None:
        dto = BookRequestDTO(user_id="u1", title="B", notes="x" * 600)
        assert dto.validate_notes_length(max_chars=500) is False

    def test_is_high_priority_normal(self) -> None:
        dto = BookRequestDTO(user_id="u1", title="B")
        assert dto.is_high_priority() is False

    def test_is_high_priority_high(self) -> None:
        dto = BookRequestDTO(user_id="u1", title="B", priority=RequestPriority.HIGH)
        assert dto.is_high_priority() is True

    def test_is_high_priority_critical(self) -> None:
        dto = BookRequestDTO(user_id="u1", title="B", priority=RequestPriority.CRITICAL)
        assert dto.is_high_priority() is True

    def test_from_isbn(self) -> None:
        dto = BookRequestDTO.from_isbn(user_id="u1", isbn="978-3-16-148410-0")
        assert dto.isbn == "978-3-16-148410-0"
        assert dto.user_id == "u1"
        assert dto.title is None

    def test_from_title_author(self) -> None:
        dto = BookRequestDTO.from_title_author(user_id="u1", title="Book", author="Auth")
        assert dto.title == "Book"
        assert dto.author == "Auth"

    def test_internal_defaults(self) -> None:
        dto = BookRequestDTO.internal(user_id="u1", isbn="978-3")
        assert dto.source == RequestSource.INTERNAL
        assert dto.priority == RequestPriority.HIGH


class TestBookRequestResultDTO:
    def test_minimal(self) -> None:
        r = BookRequestResultDTO(
            request_id="r1",
            domain_request_id="dr1",
            status="pending",
            message="Request created",
        )
        assert r.request_id == "r1"
        assert r.is_duplicate is False

    def test_is_pending_true(self) -> None:
        r = BookRequestResultDTO(
            request_id="r1",
            domain_request_id="dr1",
            status="pending",
            message="OK",
        )
        assert r.is_pending is True

    def test_is_pending_false_duplicate(self) -> None:
        r = BookRequestResultDTO(
            request_id="r1",
            domain_request_id="dr1",
            status="pending",
            message="Duplicate",
            is_duplicate=True,
        )
        assert r.is_pending is False

    def test_is_pending_false_other_status(self) -> None:
        r = BookRequestResultDTO(
            request_id="r1",
            domain_request_id="dr1",
            status="fulfilled",
            message="Done",
        )
        assert r.is_pending is False

    def test_is_pending_false_empty_status(self) -> None:
        r = BookRequestResultDTO(
            request_id="r1",
            domain_request_id="dr1",
            status="",
            message="",
        )
        assert r.is_pending is False
