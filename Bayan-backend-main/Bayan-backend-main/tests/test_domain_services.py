"""Tests for domain services: auto_categorize, book_hash, and language_detect."""

from __future__ import annotations

from domain.services.auto_categorize import (
    CAT_COMPUTING_TECHNOLOGY,
    CAT_ECONOMICS_BUSINESS,
    CAT_HISTORY_GEOGRAPHY,
    CAT_ISLAMIC_STUDIES,
    CAT_LANGUAGES_EDUCATION,
    CAT_LITERATURE_ARABIC,
    CAT_MEDICINE_HEALTH,
    CAT_NATURAL_SCIENCES,
    CAT_SELF_DEVELOPMENT,
    CAT_TRANSLATED_WORLD_FICTION,
    UNCERTAIN_CATEGORY_IDS,
    guess_category,
    guess_category_result,
    needs_llm_categorization,
)
from domain.services.book_hash import generate_book_hash
from domain.services.language_detect import detect_primary_language

# ═════════════════════════════════════════════════════════════════════════════
# domain/services/auto_categorize.py
# ═════════════════════════════════════════════════════════════════════════════


class TestAutoCategorize:
    """Tests for auto_categorize.guess_category and related functions."""

    def test_literature_arabic(self) -> None:
        """Arabic literature text should return CAT_LITERATURE_ARABIC."""
        cat = guess_category("رواية بوليسية مثيرة")
        assert cat == CAT_LITERATURE_ARABIC

    def test_islamic_studies(self) -> None:
        """Islamic studies text should return CAT_ISLAMIC_STUDIES."""
        cat = guess_category("فقه الوضوء والصلاة")
        assert cat == CAT_ISLAMIC_STUDIES

    def test_natural_sciences(self) -> None:
        """Natural sciences text should return CAT_NATURAL_SCIENCES."""
        cat = guess_category("فيزياء الكم")
        assert cat == CAT_NATURAL_SCIENCES

    def test_computing(self) -> None:
        """Computing text should return CAT_COMPUTING_TECHNOLOGY."""
        cat = guess_category("مقدمة في البرمجة بلغة Python")
        assert cat == CAT_COMPUTING_TECHNOLOGY

    def test_medicine(self) -> None:
        """Medicine text should return CAT_MEDICINE_HEALTH."""
        cat = guess_category("طب الأعشاب والتغذية العلاجية")
        assert cat == CAT_MEDICINE_HEALTH

    def test_history(self) -> None:
        """History text should return CAT_HISTORY_GEOGRAPHY."""
        cat = guess_category("تاريخ الدولة العثمانية")
        assert cat == CAT_HISTORY_GEOGRAPHY

    def test_economics(self) -> None:
        """Economics text should return CAT_ECONOMICS_BUSINESS."""
        cat = guess_category("اقتصاد السوق الحرة")
        assert cat == CAT_ECONOMICS_BUSINESS

    def test_self_development(self) -> None:
        """Self-development text should return CAT_SELF_DEVELOPMENT."""
        cat = guess_category("تطوير الذات والثقة بالنفس")
        assert cat == CAT_SELF_DEVELOPMENT

    def test_languages(self) -> None:
        """Language-learning text should return CAT_LANGUAGES_EDUCATION."""
        cat = guess_category("تعليم اللغة الإنجليزية")
        assert cat == CAT_LANGUAGES_EDUCATION

    def test_fallback_to_translated(self) -> None:
        """Unknown Arabic text falls back to CAT_TRANSLATED_WORLD_FICTION."""
        cat = guess_category("شيء غير معروف تماماً")
        assert cat == CAT_TRANSLATED_WORLD_FICTION

    def test_empty_input_returns_none(self) -> None:
        """Whitespace-only input should return None."""
        cat = guess_category("   ")
        assert cat is None

    def test_english_input_falls_back(self) -> None:
        """Unknown English text falls back to CAT_TRANSLATED_WORLD_FICTION."""
        cat = guess_category("something completely unknown")
        assert cat == CAT_TRANSLATED_WORLD_FICTION

    def test_english_computing_matches_intelligent_pattern(self) -> None:
        """Mixed text with Arabic computing keyword matches CAT_COMPUTING_TECHNOLOGY."""
        cat = guess_category("Arabic word for programming برمجة")
        assert cat == CAT_COMPUTING_TECHNOLOGY

    def test_guess_category_result_confident(self) -> None:
        """Matching input should produce a confident result with a matched pattern."""
        result = guess_category_result("رواية بوليسية")
        assert result.confident is True
        assert result.matched_pattern is not None
        assert result.category_id == CAT_LITERATURE_ARABIC

    def test_guess_category_result_not_confident(self) -> None:
        """Unknown input should produce a non-confident result."""
        result = guess_category_result("something unknown")
        assert result.confident is False
        assert result.matched_pattern is None
        assert result.category_id == CAT_TRANSLATED_WORLD_FICTION

    def test_guess_category_result_empty(self) -> None:
        """Empty input should produce a result with None category_id."""
        result = guess_category_result("")
        assert result.category_id is None
        assert result.confident is False

    def test_needs_llm_unconfident(self) -> None:
        """Unknown input should indicate LLM categorisation is needed."""
        assert needs_llm_categorization("unknown text") is True

    def test_needs_llm_confident(self) -> None:
        """Confident match should indicate LLM categorisation is not needed."""
        assert needs_llm_categorization("رواية خيال علمي") is False

    def test_needs_llm_empty(self) -> None:
        """Empty input should indicate LLM categorisation is needed."""
        assert needs_llm_categorization("") is True

    def test_uncertain_category_ids(self) -> None:
        """CAT_TRANSLATED_WORLD_FICTION should be in UNCERTAIN_CATEGORY_IDS."""
        assert CAT_TRANSLATED_WORLD_FICTION in UNCERTAIN_CATEGORY_IDS

    def test_islamic_studies_specific_vocab(self) -> None:
        """Specific Islamic vocabulary should map to CAT_ISLAMIC_STUDIES."""
        assert guess_category("فقه العبادات") == CAT_ISLAMIC_STUDIES
        assert guess_category("حديث شريف") == CAT_ISLAMIC_STUDIES

    def test_medicine_before_economics(self) -> None:
        """'تغذية علاجية' should map to medicine, not economics."""
        cat = guess_category("تغذية علاجية")
        assert cat == CAT_MEDICINE_HEALTH


# ═════════════════════════════════════════════════════════════════════════════
# domain/services/book_hash.py
# ═════════════════════════════════════════════════════════════════════════════


class TestBookHash:
    """Tests for book_hash.generate_book_hash."""

    def test_returns_64_char_hex(self) -> None:
        """Hash should be a 64-character hex string."""
        h = generate_book_hash("الخيميائي", "باولو كويلو")
        assert len(h) == 64
        assert all(c in "0123456789abcdef" for c in h)

    def test_same_title_author_produces_same_hash(self) -> None:
        """Same title and author should produce identical hashes."""
        h1 = generate_book_hash("الخيميائي", "باولو كويلو")
        h2 = generate_book_hash("الخيميائي", "باولو كويلو")
        assert h1 == h2

    def test_normalised_equivalence(self) -> None:
        """Whitespace-normalised inputs should produce the same hash."""
        h1 = generate_book_hash("  الخيميائي  ", "باولو كويلو")
        h2 = generate_book_hash("الخيميائي", "باولو كويلو")
        assert h1 == h2

    def test_different_books_different_hashes(self) -> None:
        """Different books should produce different hashes."""
        h1 = generate_book_hash("الخيميائي", "باولو كويلو")
        h2 = generate_book_hash("الأمير الصغير", "سانت إكزوبيري")
        assert h1 != h2

    def test_different_authors_different_hash(self) -> None:
        """Different authors should produce different hashes."""
        h1 = generate_book_hash("الخيميائي", "باولو كويلو")
        h2 = generate_book_hash("الخيميائي", "مؤلف مختلف")
        assert h1 != h2


# ═════════════════════════════════════════════════════════════════════════════
# domain/services/language_detect.py
# ═════════════════════════════════════════════════════════════════════════════


class TestLanguageDetect:
    """Tests for language_detect.detect_primary_language."""

    def test_arabic_text(self) -> None:
        """Arabic text should be detected as 'ar'."""
        assert detect_primary_language("الخيميائي — رواية باولو كويلو") == "ar"

    def test_english_text(self) -> None:
        """English text should be detected as 'en'."""
        assert detect_primary_language("The Alchemist by Paulo Coelho") == "en"

    def test_numeric_text_falls_back_to_ar(self) -> None:
        """Numeric-only text should fall back to 'ar'."""
        assert detect_primary_language("123 456") == "ar"

    def test_empty_text_falls_back_to_ar(self) -> None:
        """Empty text should fall back to 'ar'."""
        assert detect_primary_language("") == "ar"

    def test_mixed_text_below_threshold(self) -> None:
        """Mixed text below Latin threshold should fall back to 'ar'."""
        assert detect_primary_language("Hello مرحبا Hello مرحبا") == "ar"

    def test_strong_latin_dominance(self) -> None:
        """Strongly Latin-dominant text should be detected as 'en'."""
        assert detect_primary_language("Hello world this is English text") == "en"


# ═════════════════════════════════════════════════════════════════════════════
# domain/services/filename_parser.py
# ═════════════════════════════════════════════════════════════════════════════

from domain.services.filename_parser import parse_filename


class TestFilenameParser:
    """Tests for filename_parser.parse_filename."""

    def test_latin_separator(self) -> None:
        """Title - Author.ext with Latin hyphen."""
        result = parse_filename("The Alchemist - Paulo Coelho.pdf")
        assert result.title == "The Alchemist"
        assert result.author == "Paulo Coelho"
        assert result.extension == "pdf"

    def test_arabic_separator(self) -> None:
        """Title ـ Author.ext with Arabic tatweel."""
        result = parse_filename("الخيميائي ـ باولو كويلو.pdf")
        assert result.title == "الخيميائي"
        assert result.author == "باولو كويلو"
        assert result.extension == "pdf"

    def test_em_dash_separator(self) -> None:
        """Title — Author.ext with em-dash."""
        result = parse_filename("1984 — George Orwell.epub")
        assert result.title == "1984"
        assert result.author == "George Orwell"
        assert result.extension == "epub"

    def test_no_separator(self) -> None:
        """Filename without separator returns stem as title, empty author."""
        result = parse_filename("somebook.pdf")
        assert result.title == "somebook"
        assert result.author == ""
        assert result.extension == "pdf"

    def test_multiple_extensions(self) -> None:
        """Only the last extension is stripped (splitext behaviour)."""
        result = parse_filename("My.File.Name - Author.tar.gz")
        assert result.title == "My.File.Name"
        assert result.author == "Author.tar"
        assert result.extension == "gz"

    def test_no_extension(self) -> None:
        """Filename without extension works."""
        result = parse_filename("Title - Author")
        assert result.title == "Title"
        assert result.author == "Author"
        assert result.extension == ""

    def test_dr_prefix_author(self) -> None:
        """د. prefix flips direction to Author - Title."""
        result = parse_filename("د. أحمد خالد توفيق - رواية يوتوبيا.pdf")
        assert result.title == "رواية يوتوبيا"
        assert result.author == "د. أحمد خالد توفيق"
        assert result.extension == "pdf"

    def test_latin_dr_prefix(self) -> None:
        """Dr. prefix flips direction to Author - Title."""
        result = parse_filename("Dr. Seuss - Cat in the Hat.epub")
        assert result.title == "Cat in the Hat"
        assert result.author == "Dr. Seuss"
        assert result.extension == "epub"

    def test_author_first_looks_like_name(self) -> None:
        """Author - Title detected when first part looks like a name."""
        result = parse_filename("Coelho Paulo - The Alchemist.mobi")
        assert result.title == "The Alchemist"
        assert result.author == "Coelho Paulo"
        assert result.extension == "mobi"

    def test_whitespace_around_separator(self) -> None:
        """Extra whitespace around separator is stripped."""
        result = parse_filename("  Title   -   Author  .PDF")
        assert result.title == "Title"
        assert result.author == "Author"
        assert result.extension == "pdf"
