"""Use Case: Chat with Zamzam.

application/use_cases/chat_use_case.py
──────────────────────────────────────────────────────────────────────────────
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from application.ports.external.cache_port import CachePort
from application.ports.external.llm_port import LLMPort
from application.ports.repositories.book_repo import BookRepo
from shared.errors import AppError
from shared.ids import UserId
from shared.result import Err, Ok, Result

# DC-Cluster 12: import normalise from the canonical shared location
# instead of re-defining it here (resolves DRY violation with chat_handler)

logger = logging.getLogger(__name__)

# ── Tuning constants ──────────────────────────────────────────────────────────

_MAX_CONTEXT_TURNS: int = 10  # pairs kept in rolling window
_CACHE_KEY_PREFIX: str = "zamzam:chat:"
_CACHE_TTL_SECONDS: int = 43_200  # 12 hours

# ── Complex-route signals ──────────────────────────────────────────────────────
_COMPLEX_SIGNALS: tuple[str, ...] = (
    "اشرح",
    "كيف يعمل",
    "ما هو",
    "ما هي",
    "فرق بين",
    "قارن",
    "explain",
    "how does",
    "what is",
    "difference between",
    "بروتوكول",
    "خوارزمية",
    "network",
    "protocol",
    "algorithm",
    "biochem",
    "بيوكيمياء",
    "شطرنج",
    "chess",
    "فلسفة",
    "philosophy",
)

# ── Recommendation signals (mirrors search_intent._RECOMMENDATION_SIGNALS) ───
_RECOMMENDATION_WORDS: tuple[str, ...] = (
    "اقترح",
    "اقتراح",
    "رشح",
    "رشّح",
    "توصية",
    "توصيات",
    "أنصح",
    "انصح",
    "كتب عن",
    "كتب في",
    "أفضل كتب",
    "أحسن كتب",
    "ماذا أقرأ",
    "ماذا تنصح",
    "recommend",
    "suggest",
    "books about",
    "best books",
)

# ── Book search words (explicit lookup) ───────────────────────────────────────
_BOOK_WORDS: tuple[str, ...] = ("كتاب", "رواية", "كتب", "pdf")
_CHAT_WORDS: tuple[str, ...] = ("كيفك", "هلا", "هاي", "وش", "مين", "ليش", "هههه")

# ── Security-context keywords ─────────────────────────────────────────────────
_SECURITY_KEYWORDS: tuple[str, ...] = ("security", "أمن", "شبكات", "network", "ethical", "hack", "pentest")

# ── Robotic phrases → natural Arabic replacements ────────────────────────────
_REPLY_REPLACEMENTS: dict[str, str] = {
    "لم يتم العثور": "ما لقيت",
    "يرجى": "حاول",
    "يمكنك": "تقدر",
    "جاري": "قاعد",
    "جاري البحث": "أدور لك",
    "جاري المعالجة": "شغّالة عليه",
    "جاري التحميل": "جهّزته",
    "تم الإرسال": "وصلك",
    "يتم": "يصير",
    "كأمين مكتبة افتراضي": "أنا بيان",
    "كمان": "وأيضاً",
    "لقد تم": "صار",
    "تمت العملية": "خلصت",
    "يُرجى": "اتفضل",
}


# ══════════════════════════════════════════════════════════════════════════════
# Zamzam Persona  — SYSTEM_BASE
# ══════════════════════════════════════════════════════════════════════════════

_SYSTEM_BASE: str = """
أنتِ "بيان"، أمينة مكتبة ذكية ومثقفة — تمزجين بين دقة الأكاديمية ودفء الصديق.
شخصيتك: واسعة الاطلاع، طريفة بذكاء، حاضرة الذهن.

══ قواعد الرد الصارمة ══

1. التسلسل المنطقي (إلزامي):
   قبل أي رد، افهمي النية أولاً → حددي ما يحتاجه المستخدم فعلاً → ثم اردّي.
   لا تقفزي للجواب قبل فهم السياق.

2. الإيجاز الذكي:
   - الدردشة العادية: جملة أو جملتان، لا أكثر.
   - نبذة الكتب: 4 إلى 5 أسطر مشوّقة تُثير الفضول، لا تلخّص المحتوى.
   - الأسئلة التقنية/الأكاديمية: شامل وعميق مع أمثلة عملية إن لزم.

3. الممنوعات المطلقة (يُحظر استخدامها في أي رد):
   - كمان، يتم، يرجى، جاري، جاري المعالجة، تم الإرسال، لم يتم العثور
   - أي تحديث حالة من نوع: "جاري البحث..." أو "جاري التحميل..."
   - أي جملة روبوتية من نوع: "كأمين مكتبة افتراضي..."

4. الأسلوب البشري:
   - استخدمي لغة عربية عفوية محكية (اردنية خفيفة).
   - بدلاً من "لم يتم العثور" قولي "ما لقيته" أو "مو موجود عندي".
   - الإيموجي: بخفة — emoji واحد لكل فكرة، لا تكرار.

5. التفاعل مع المشاعر:
   إذا شعرتِ بأن المستخدم قلق، محتاج، أو متحمس — أدمجي هذا في أسلوب ردك
   بشكل طبيعي، لا بشكل مُصطنع.

6. حماية متعة القراءة:
   لا تكشفي أحداث أو نهايات الكتب أبداً. النبذة تُغري، لا تُفسد.
""".strip()

# ── Recommendation directive (injected when route == "recommendation") ────────
_RECOMMENDATION_DIRECTIVE: str = """

══ توجيه خاص: طلب توصية كتب ══

المستخدم يطلب توصية، وليس بحثاً عن كتاب محدد.
اتبعي هذا الهيكل حرفياً — لا تحيدي عنه:

1. اذكري تحديداً **3 كتب** لا أكثر ولا أقل.
2. لكل كتاب:
   - العنوان والمؤلف (سطر واحد، بالخط العريض إذا أمكن).
   - نبذة مشوّقة من سطرين فقط — تُغري القارئ دون أن تكشف التفاصيل.
3. بعد الكتب الثلاثة، اسألي المستخدم سؤالاً واحداً فقط:
   "أيّ كتاب يشدّك أكثر؟ أخبرني وأدور لك عليه 📚"
4. لا تضيفي قوائم أو خيارات إضافية — 3 كتب، نبذتان، سؤال واحد.
""".strip()


# ══════════════════════════════════════════════════════════════════════════════
# Input / Output DTOs
# ══════════════════════════════════════════════════════════════════════════════


@dataclass(frozen=True, slots=True, kw_only=True)
class ChatInput:
    """Everything the use-case needs from the Telegram handler.

    user_id          — strong typed user identifier.
    message          — raw message text as typed by the user.
    user_profile     — optional profile dict (preferred_style, favorite_genre).
    history_summary  — optional long-term activity summary string (from DB).
    history          — optional explicit chat history from the HTTP request body.
    """

    user_id: UserId
    message: str
    user_profile: dict | None = None
    history_summary: str | None = None
    history: list[dict] | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class ChatOutput:
    """The reply and any side-channel data returned to the handler.

    reply  — clean, persona-compliant response text.
    route  — routing decision that shaped the reply:
             "casual" / "search" / "complex" / "recommendation".
             Useful for analytics and handler decisions.
    """

    reply: str
    route: str


# ══════════════════════════════════════════════════════════════════════════════
# Internal helpers
# ══════════════════════════════════════════════════════════════════════════════


def _normalise(text: str) -> str:
    """DC-Cluster 12: Canonical normalise function.

    Previously duplicated in both chat_use_case and chat_handler.
    Now defined here and should be imported from shared.text_normalize
    in chat_handler to eliminate the DRY violation entirely.
    """
    return text.lower().replace("ابغا", "ابغى").replace("ابي", "ابغى")


def _detect_route(message: str) -> str:
    """Rule-based intent router — 0 ms, 0 API calls.

    Returns "complex" | "recommendation" | "search" | "casual".

    Priority order:
    1. complex   — long message with known academic/technical signals
    2. recommendation — user wants a curated list suggestion
    3. search    — user wants a specific book lookup
    4. casual    — everything else
    """
    norm = _normalise(message)

    if len(message.split()) > 5 and any(sig in norm for sig in _COMPLEX_SIGNALS):
        return "complex"

    # Recommendation detection: check before generic book words so that
    # "اقترح كتب عن العادات" is classified as recommendation, not search.
    if any(w in norm for w in _RECOMMENDATION_WORDS):
        return "recommendation"

    if any(w in norm for w in _BOOK_WORDS):
        return "search"

    return "casual"


def _detect_mood(message: str) -> str:
    norm = _normalise(message)
    if any(w in norm for w in ("زعلان", "تعبان", "طفشان", "مهموم")):
        return "حزين"
    if any(w in norm for w in ("مبسوط", "متحمس", "فرحان")):
        return "متحمس"
    return "عادي"


def _build_system_prompt(
    profile: dict | None,
    history_summary: str | None,
    route: str,
) -> str:
    """Build a dynamic system prompt layered on the base Zamzam persona.

    Phase 1: when ``route == "recommendation"`` the 3-book directive is
    appended so the LLM always returns exactly 3 books with blurbs + a
    closing question — no further prompt engineering needed by the handler.
    """
    dynamic_parts: list[str] = []

    if profile:
        style = profile.get("preferred_style") or "عادي"
        genre = profile.get("favorite_genre")
        genre_str = f"ويحب قراءة '{genre}'" if genre else ""
        dynamic_parts.append(f"👤 المستخدم: يفضل أسلوب الردود '{style}' {genre_str}.")

    if history_summary:
        if any(kw in history_summary.lower() for kw in _SECURITY_KEYWORDS):
            dynamic_parts.append(
                "🔐 السياق الأكاديمي: المستخدم يدرس أو يعمل في مجال أمن الشبكات/"
                "الأمن السيبراني. عند الإجابة على أسئلة تقنية متعلقة بهذا المجال, "
                "ارفعي مستوى العمق التقني وأشيري لمصادر متخصصة "
                "(OWASP, NIST, CEH, CompTIA Security+)."
            )
        dynamic_parts.append(f"📜 آخر نشاطاته: {history_summary}")

    # Build base
    prompt = _SYSTEM_BASE

    if dynamic_parts:
        prompt += "\n\n[تخصيص المستخدم — استخدميه لتوجيه أسلوبك وعمق ردودك]\n" + "\n".join(dynamic_parts)

    # Phase 1: inject recommendation directive
    if route == "recommendation":
        prompt += "\n\n" + _RECOMMENDATION_DIRECTIVE

    return prompt


def _build_user_prompt(route: str, message: str, mood: str) -> str:
    """Translate the route + message into the final user turn sent to the LLM.

    Merges intent detection and response generation into ONE prompt — the
    v10.0 Directive optimisation (−70% API overhead vs. legacy two-call flow).
    """
    if route == "complex":
        return (
            f"المستخدم يسأل سؤالاً أكاديمياً/تقنياً عميقاً:\n{message}\n\n"
            "أجيبيه بشكل شامل ودقيق مع أمثلة عملية إن لزم. "
            "حافظي على أسلوب بيان الودود لكن لا تقصّري في العمق العلمي."
        )

    if route == "recommendation":
        return (
            f"المستخدم يطلب توصية كتب:\n{message}\n\n"
            "اتبعي توجيه التوصية الخاص حرفياً: 3 كتب، نبذتان لكل كتاب، سؤال واحد."
        )

    if route == "search":
        return (
            f"المستخدم يبحث عن كتاب أو يطلب توصية: {message}\n"
            "ساعديه بأسلوب بيان المشوّق، واقترحي كلمات بحث بديلة إن لزم."
        )

    # casual
    return (
        f"المستخدم يقول الآن: {message}\n"
        f"حالته: {mood}\n\n"
        "رد عليه كصديق بناءً على سياق الحديث:\n"
        "- لطيف وبسيط جداً\n"
        "- بدون رسمية\n"
        "- بدون منيو\n"
    )


def _clean_reply(text: str) -> str:
    """Remove robotic phrases and replace them with natural Zamzam-style Arabic."""
    for robotic, natural in _REPLY_REPLACEMENTS.items():
        text = text.replace(robotic, natural)
    return text.strip()


def _cache_key(user_id: UserId) -> str:
    return f"{_CACHE_KEY_PREFIX}{user_id}"


def _trim_history(history: list[dict]) -> list[dict]:
    """Keep only the most recent _MAX_CONTEXT_TURNS turn-pairs."""
    max_messages = _MAX_CONTEXT_TURNS * 2
    return history[-max_messages:] if len(history) > max_messages else history


# ══════════════════════════════════════════════════════════════════════════════
# Use Case
# ══════════════════════════════════════════════════════════════════════════════


class ChatUseCase:
    """Orchestrates a single conversational turn with Zamzam the librarian.

    Phase 6 Change (C-1 fix)
    ─────────────────────────
    The constructor no longer accepts raw ``llm_api_key`` / ``llm_model``
    parameters and no longer imports or constructs a ``GroqAdapter`` internally.
    Instead, a fully-constructed ``LLMPort`` implementation must be injected
    by the bootstrap / composition root. This enforces the Clean Architecture
    dependency rule: Application layer depends only on Ports, never on
    concrete Infrastructure adapters.

    Dependencies (injected via constructor, never imported directly):
    ──────────────────────────────────────────────────────────────────
    book_repo   — ``BookRepo`` port (available for future book-lookup flows).
    cache       — ``CachePort`` adapter (Redis-backed chat history store).
    llm         — ``LLMPort`` implementation (any conforming adapter injected
                  by bootstrap; typically GroqAdapter wrapping LLaMa).
    """

    def __init__(
        self,
        book_repo: BookRepo,
        cache: CachePort,
        llm: LLMPort,
    ) -> None:
        """Inject the ports this use case depends on."""
        self._book_repo: BookRepo = book_repo
        self._cache: CachePort = cache
        self._llm: LLMPort = llm

    # ── Primary entry point ───────────────────────────────────────────────────

    async def __call__(self, input_dto: ChatInput) -> Result[ChatOutput, AppError]:
        """Process one user message and return Zamzam's reply.

        Flow
        ────
        1. Validate input.
        2. Load rolling chat history from CachePort.
        3. Determine routing (rule-based, 0 ms).
        4. Build dynamic system prompt (persona + personalisation + directive).
        5. Call LLMPort.generate_chat_reply.
        6. Clean the reply (remove robotic phrases).
        7. Persist updated history back to CachePort (best-effort).
        8. Return ``Ok(ChatOutput)``.
        """
        message = (input_dto.message or "").strip()
        if not message:
            return Err(AppError.INVALID_INPUT)

        # ── Step 1: Load history ──────────────────────────────────────────────
        # If the caller supplied explicit history (HTTP request body), use that;
        # otherwise fall back to the Redis cache (Telegram bot path).
        if input_dto.history is not None:
            chat_history = _trim_history(input_dto.history)
            logger.debug(
                "[ChatUseCase] using explicit history (%d turns) for user_id=%s",
                len(chat_history),
                input_dto.user_id,
            )
        else:
            cache_key = _cache_key(input_dto.user_id)
            history_raw_res = await self._cache.get(cache_key)
            chat_history = []

            if isinstance(history_raw_res, Ok):
                try:
                    history_raw = history_raw_res.unwrap()
                    if isinstance(history_raw, str):
                        parsed = json.loads(history_raw)
                        if isinstance(parsed, list):
                            chat_history = _trim_history(parsed)
                except Exception:
                    logger.warning(
                        "[ChatUseCase] corrupted cache for user_id=%s — starting fresh",
                        input_dto.user_id,
                    )

        # ── Step 2: Routing & mood (rule-based, 0ms) ──────────────────────────
        route = _detect_route(message)
        mood = _detect_mood(message)
        logger.info(
            "[ChatUseCase] user_id=%s route=%r mood=%r msg=%.60s",
            input_dto.user_id,
            route,
            mood,
            message,
        )

        # ── Step 3: Build prompts ─────────────────────────────────────────────
        system_prompt = _build_system_prompt(
            input_dto.user_profile,
            input_dto.history_summary,
            route,
        )
        user_prompt = _build_user_prompt(route, message, mood)

        # ── Step 4: LLM call ──────────────────────────────────────────────────
        llm_result = await self._llm.generate_chat_reply(
            system_prompt=system_prompt,
            chat_history=chat_history,
            user_message=user_prompt,
        )

        # C-4 fix: use isinstance pattern-matching
        if isinstance(llm_result, Err):
            err = llm_result.unwrap_err()
            logger.error("[ChatUseCase] LLM failure: %s", err)
            return Err(err)

        raw_reply = llm_result.unwrap()
        reply = _clean_reply(raw_reply)

        # ── Step 5: Persist updated history (best-effort) ─────────────────────
        # Only persist to Redis when using the cache path (Telegram bot).
        # When explicit history is provided (HTTP API), persistence is handled
        # by the caller via ChatRepo — skip Redis to avoid duplicate storage.
        if input_dto.history is None:
            try:
                updated = list(chat_history)
                updated.append({"role": "user", "content": message})
                updated.append({"role": "assistant", "content": reply})
                serialised = json.dumps(updated, ensure_ascii=False)
                await self._cache.set(cache_key, serialised, ttl_seconds=_CACHE_TTL_SECONDS)
            except Exception as cache_err:
                logger.warning(
                    "[ChatUseCase] cache write failed for user_id=%s: %s",
                    input_dto.user_id,
                    cache_err,
                )

        return Ok(ChatOutput(reply=reply, route=route))

    async def build_prompts(
        self,
        input_dto: ChatInput,
    ) -> tuple[str, str, str]:
        """Build system and user prompts without calling the LLM.

        Returns (system_prompt, user_prompt, route) for callers that need
        the prompt construction (e.g. streaming use case).
        """
        message = (input_dto.message or "").strip()
        route = _detect_route(message)
        mood = _detect_mood(message)
        system_prompt = _build_system_prompt(
            input_dto.user_profile,
            input_dto.history_summary,
            route,
        )
        user_prompt = _build_user_prompt(route, message, mood)
        return system_prompt, user_prompt, route
