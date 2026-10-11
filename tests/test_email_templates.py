"""Tests for shared/email_templates.py — email template rendering."""

from shared.email_templates import (
    VERIFICATION_EMAIL_AR,
    VERIFICATION_EMAIL_EN,
    WELCOME_EMAIL_AR,
    WELCOME_EMAIL_EN,
    render_verification_email,
    render_welcome_email,
)


class TestTemplatesExist:
    def test_verification_ar_defined(self) -> None:
        assert "{code}" in VERIFICATION_EMAIL_AR
        assert "{ttl_minutes}" in VERIFICATION_EMAIL_AR

    def test_verification_en_defined(self) -> None:
        assert "{code}" in VERIFICATION_EMAIL_EN
        assert "{ttl_minutes}" in VERIFICATION_EMAIL_EN

    def test_welcome_ar_defined(self) -> None:
        assert "{name}" in WELCOME_EMAIL_AR

    def test_welcome_en_defined(self) -> None:
        assert "{name}" in WELCOME_EMAIL_EN


class TestRenderVerificationEmail:
    def test_renders_arabic_by_default(self) -> None:
        result = render_verification_email(code="ABC123", ttl_minutes=10)
        assert "ABC123" in result
        assert "10" in result

    def test_renders_english(self) -> None:
        result = render_verification_email(code="XYZ789", ttl_minutes=5, lang="en")
        assert "XYZ789" in result

    def test_renders_arabic_explicit(self) -> None:
        result = render_verification_email(code="123", ttl_minutes=15, lang="ar")
        assert "123" in result

    def test_ttl_appears_in_output(self) -> None:
        result = render_verification_email(code="C", ttl_minutes=30, lang="en")
        assert "30" in result


class TestRenderWelcomeEmail:
    def test_renders_arabic_by_default(self) -> None:
        result = render_welcome_email(name="أحمد")
        assert "أحمد" in result

    def test_renders_english(self) -> None:
        result = render_welcome_email(name="Ahmed", lang="en")
        assert "Ahmed" in result

    def test_renders_arabic_explicit(self) -> None:
        result = render_welcome_email(name="محمد", lang="ar")
        assert "محمد" in result
