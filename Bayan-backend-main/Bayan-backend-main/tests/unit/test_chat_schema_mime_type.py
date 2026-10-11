"""Unit tests for ChatImageOut schema — plan 2.2.

Verifies that the ``mime_type`` field is present in the schema and
populated correctly when serialised.
"""

from __future__ import annotations

from presentation.api.schemas.chat_schema import ChatImageOut


class TestChatImageOutMimeType:
    def test_mime_type_included_in_output(self) -> None:
        img = ChatImageOut(
            id="img-1",
            url="https://example.com/img.png",
            mime_type="image/png",
            width=120,
            height=80,
            alt="preview",
        )
        data = img.model_dump()
        assert data["mime_type"] == "image/png"
        assert "url" in data
        assert "width" in data

    def test_mime_type_default_is_empty(self) -> None:
        img = ChatImageOut(url="https://example.com/img.jpg")
        assert img.mime_type == ""
        assert img.model_dump()["mime_type"] == ""

    def test_parse_from_dict_with_mime_type(self) -> None:
        data = {"url": "https://example.com/img.webp", "mime_type": "image/webp"}
        img = ChatImageOut(**data)
        assert img.mime_type == "image/webp"

    def test_parse_from_dict_without_mime_type(self) -> None:
        data = {"url": "https://example.com/img.png"}
        img = ChatImageOut(**data)
        assert img.mime_type == ""
