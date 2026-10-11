"""Export code — concatenates all source files into one text dump."""

import os
import re
from pathlib import Path

# اسم الملف النهائي اللي رح يتجمع فيه الكود
OUTPUT_FILE = "ISSA_Codebase.txt"

# المجلدات والملفات اللي ما بدنا ننسخها
IGNORE_DIRS = {".git", "__pycache__", "venv", "env", "node_modules", ".idea", ".venv", ".ruff_cache"}
IGNORE_EXTS = {".jpg", ".jpeg", ".png", ".ico", ".pyc", ".db", ".sqlite3", ".pdf", ".zip", ".pem", ".key"}

# ملفات الإعدادات الحساسة (dotenv ليست لها لاحقة فما بتكفي IGNORE_EXTS وحدها).
IGNORE_NAMES = {
    ".env",
    ".env.example",
    ".env.local",
    ".env.production",
    ".env.development",
    ".env.test",
    ".env.staging",
}
_IS_DOT_ENV = re.compile(r"^\.env(\.|$)")

# أنماط القيم الحسّاسة اللي لازم ننقّيها (redaction) من أي ملف يُدمَّج.
_SECRET_KEY_RE = re.compile(
    r"([A-Z_]*(TOKEN|SECRET|PASSWORD|PASS|KEY|CREDENTIAL|ACCESS_KEY|PRIVATE_KEY|DSN|URL)[A-Z_]*\s*[:=]\s*)(\S+)",
    re.IGNORECASE,
)
_GENERIC_SECRET_RE = re.compile(
    r"(BEGIN (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----)[\s\S]*?(-----END (?:RSA |EC |OPENSSH |DSA )?PRIVATE KEY-----)"
)


def redact(text: str) -> str:
    """Mask secret-like values so exports never leak credentials.

    Masks ``KEY=value``/``KEY: value`` assignments whose name looks secret,
    and strips the body of PEM private-key blocks.
    """
    text = _GENERIC_SECRET_RE.sub(lambda m: m.group(1) + " [REDACTED] " + m.group(2), text)
    return _SECRET_KEY_RE.sub(lambda m: m.group(1) + "[REDACTED]", text)


def generate_dump() -> None:
    """Walk the workspace and concatenate all source files into one text dump."""
    with open(OUTPUT_FILE, "w", encoding="utf-8") as outfile:
        outfile.write("📂 ISSA PROJECT CODEBASE\n===============================\n\n")

        # اللف على كل الملفات في الـ workspace
        for root, dirs, files in os.walk("."):
            # استثناء المجلدات غير المهمة
            dirs[:] = [d for d in dirs if d not in IGNORE_DIRS]

            for file in sorted(files):
                ext = Path(file).suffix.lower()
                name = Path(file).name

                # استثناء الملف الحالي، ملف النتيجة، والصور/الملفات الثنائية،
                # وملفات الإعدادات الحسّاسة (مثل .env).
                if (
                    ext in IGNORE_EXTS
                    or name in IGNORE_NAMES
                    or _IS_DOT_ENV.match(name)
                    or file == OUTPUT_FILE
                    or file == Path(__file__).name
                ):
                    continue

                filepath = os.path.join(root, file)

                outfile.write("--------------------------------------------------\n")
                outfile.write(f"📄 File: {filepath}\n")
                outfile.write("--------------------------------------------------\n")

                try:
                    with open(filepath, encoding="utf-8") as f:
                        outfile.write(redact(f.read()) + "\n\n\n")
                except Exception:
                    outfile.write("[Binary or Unreadable File]\n\n\n")


if __name__ == "__main__":
    generate_dump()
