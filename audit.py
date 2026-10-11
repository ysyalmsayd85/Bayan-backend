#!/usr/bin/env python3
"""🔥 ULTIMATE MERGED AUDIT - VERSION 4.0 🔥.

يجمع أفضل ما في:
- audit(1).py: فحوصات معمارية، توثيق، تبعيات، تعقيد، كود ميت
- audit(3).py: إحصائيات، كشف الأعطال (None access)، AST دقيق، كتابة الأخطاء في التقرير
"""

import ast
import hashlib
import logging
import os
import shutil
import subprocess  # nosec B404 - subprocess is used with fixed, trusted command lists only
import sys
from collections.abc import Iterator
from datetime import datetime
from typing import TextIO

REPORT_FILE = "ultimate_audit_report.txt"

logger = logging.getLogger(__name__)


def _ast_dump_structural(node: ast.AST) -> str:
    """``ast.dump`` without the attribute-noise fields (lineno/col_offset/…).

    ``include_attributes`` was deprecated in Python 3.13 and slated for
    removal, so we suppress the deprecation while it exists and fall back to a
    plain dump on versions where it is removed (structural dedup still works;
    only line/col differences would be ignored, which is harmless).
    """
    import warnings

    if sys.version_info >= (3, 15):
        return ast.dump(node)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return ast.dump(node, include_attributes=False)


# ==========================================
# 🔧 Core Utils (from audit 3.0 - improved error handling)
# ==========================================


def run(cmd: list[str]) -> tuple[str, str, bool]:
    """تشغيل أمر وإرجاع (stdout, stderr, success)."""
    result = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return result.stdout, result.stderr, result.returncode == 0


def write_section(f: TextIO, title: str, stdout: str, stderr: str = "", success: bool = True) -> None:
    """كتابة قسم في التقرير مع عرض الأخطاء إن وجدت."""
    f.write("\n" + "=" * 60 + "\n")
    f.write(f"🔴 {title}\n")
    f.write("=" * 60 + "\n\n")
    if stdout:
        f.write(stdout + "\n")
    if stderr:
        f.write(f"\n⚠️ STDERR:\n{stderr}\n")
    if not success:
        f.write("\n❌ فشل تنفيذ الأمر!\n")


def check_and_install_tools() -> None:
    """تثبيت الأدوات المطلوبة."""
    tools = ["ruff", "mypy", "bandit", "pytest", "pytest-cov", "coverage", "vulture", "radon"]
    missing = []
    for tool in tools:
        check_tool = tool.replace("pytest-cov", "pytest")
        if not shutil.which(check_tool):
            missing.append(tool)
    if missing:
        subprocess.run([sys.executable, "-m", "pip", "install", *missing, "-q"], check=False)


# ==========================================
# 🛠️ Internal Helpers
# ==========================================


def _walk_py_files(startpath: str) -> Iterator[tuple[str, str]]:
    """التجول في ملفات Python مع تجاهل المجلدات غير المرغوبة."""
    for root, dirs, files in os.walk(startpath):
        dirs[:] = [d for d in dirs if d not in {".git", "__pycache__", ".venv", "venv", "env"}]
        for file in files:
            if file.endswith(".py"):
                yield file, os.path.join(root, file).replace("\\", "/")


def _safe_parse_ast(filepath: str) -> ast.Module | None:
    """تحليل الملف إلى AST بشكل آمن."""
    try:
        with open(filepath, encoding="utf-8") as f:
            return ast.parse(f.read())
    except Exception as e:
        logger.debug("[audit] Failed to parse %s: %s", filepath, e)
        return None


# ==========================================
# 📊 1. إحصائيات المشروع (from audit 3.0)
# ==========================================


def collect_statistics(startpath: str) -> dict[str, int]:
    """جمع إحصائيات عن المشروع."""
    stats = {
        "total_files": 0,
        "total_lines": 0,
        "total_functions": 0,
        "total_classes": 0,
        "async_functions": 0,
        "empty_functions": 0,
    }
    for _file, path in _walk_py_files(startpath):
        stats["total_files"] += 1
        try:
            with open(path, encoding="utf-8") as f:
                lines = f.readlines()
                stats["total_lines"] += len(lines)
        except Exception as e:
            logger.debug("[audit] Failed to read %s: %s", path, e)
        tree = _safe_parse_ast(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                stats["total_functions"] += 1
                if isinstance(node, ast.AsyncFunctionDef):
                    stats["async_functions"] += 1
                if not node.body or (len(node.body) == 1 and isinstance(node.body[0], ast.Pass)):
                    stats["empty_functions"] += 1
            elif isinstance(node, ast.ClassDef):
                stats["total_classes"] += 1
    return stats


# ==========================================
# 🧠 2. نقاط الدخول (AST دقيق من audit 3.0)
# ==========================================


def detect_entry_points(startpath: str) -> tuple[str, int]:
    """البحث عن entry points باستخدام AST بدلاً من البحث النصي."""
    entry_points = []
    total_files = 0
    for _file, path in _walk_py_files(startpath):
        total_files += 1
        tree = _safe_parse_ast(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.If) and isinstance(node.test, ast.Compare):
                left = node.test.left
                if isinstance(left, ast.Name) and left.id == "__name__":
                    entry_points.append(f"🎯 {path}")
                    break
            if (
                isinstance(node, ast.FunctionDef)
                and node.name == "main"
                and path not in [ep.replace("🎯 ", "") for ep in entry_points]
            ):
                entry_points.append(f"🎯 {path} (دالة main)")
                break
    result = "\n".join(entry_points) if entry_points else "❌ لم يتم العثور على entry points"
    return result, total_files


# ==========================================
# 🏛️ 3. تصنيف الملفات المعماري (from audit 1.0)
# ==========================================


def _get_file_role(file: str, path: str) -> str:
    """تصنيف ملف واحد حسب دوره المعماري."""
    name = file.lower()
    if any(k in name for k in ["main", "app", "server", "bot"]):
        return "Entry Point / Core"
    if "handler" in name or "controller" in name or "api" in name:
        return "Presentation Layer"
    if "use_case" in name or "service" in name:
        return "Application Layer"
    if "entity" in name or "model" in name or "domain" in path:
        return "Domain Layer"
    if "repo" in name or "db" in name or "adapter" in name or "infrastructure" in path:
        return "Infrastructure Layer"
    return "General Component"


def classify_files(startpath: str) -> str:
    """تصنيف جميع ملفات المشروع حسب الطبقة المعمارية."""
    lines = []
    for file, path in _walk_py_files(startpath):
        role = _get_file_role(file, path)
        lines.append(f"📄 {path}\n   └── الدور: {role}")
    return "\n".join(lines)


# ==========================================
# 🧱 4. فحص المعمارية النظيفة (from audit 1.0)
# ==========================================


def _check_layer_violations(filepath: str, tree: ast.Module) -> list[str]:
    """فحص انتهاكات الطبقات لملف واحد."""
    violations: list[str] = []
    layer = "unknown"
    if "domain" in filepath:
        layer = "domain"
    elif "application" in filepath:
        layer = "application"
    if layer == "unknown":
        return violations
    for node in ast.walk(tree):
        module = ""
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
        elif isinstance(node, ast.Import):
            module = node.names[0].name
        if module:
            if layer == "domain" and any(f in module for f in ["infrastructure", "presentation", "application"]):
                violations.append(f"❌ انتهاك: Domain ({filepath}) يستدعي [{module}]")
            elif layer == "application" and any(f in module for f in ["infrastructure", "presentation"]):
                violations.append(f"❌ انتهاك: Application ({filepath}) يستدعي [{module}]")
    return violations


def enforce_clean_architecture(startpath: str) -> str:
    """التحقق من قواعد المعمارية النظيفة في كل المشروع."""
    all_violations = []
    for _file, path in _walk_py_files(startpath):
        tree = _safe_parse_ast(path)
        if tree is not None:
            all_violations.extend(_check_layer_violations(path, tree))
    return "\n".join(all_violations) if all_violations else "✅ المعمارية نظيفة."


# ==========================================
# 🔁 5. ازدواجية الكود (من audit 3.0 – بدون تجاهل الدوال القصيرة)
# ==========================================


def detect_code_duplication(startpath: str) -> tuple[str, int, int]:
    """اكتشاف التكرار في جميع الدوال (حتى القصيرة)."""
    duplicates: dict[str, list[str]] = {}
    analyzed = 0
    for file, path in _walk_py_files(startpath):
        tree = _safe_parse_ast(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                analyzed += 1
                try:
                    logic_hash = hashlib.md5(  # nosec B324 - used for structural dedup only, not security
                        _ast_dump_structural(node).encode(),
                        usedforsecurity=False,
                    ).hexdigest()
                    duplicates.setdefault(logic_hash, []).append(f"{file}:{node.name}()")
                except Exception as e:
                    logger.debug("[audit] Failed to hash %s:%s: %s", file, node.name, e)
    real = {k: v for k, v in duplicates.items() if len(v) > 1}
    if real:
        lines = []
        for locations in real.values():
            lines.append("⚠️ تكرار منطقي في:\n   - " + "\n   - ".join(locations))
        result = "\n\n".join(lines)
    else:
        result = "✅ لا يوجد تكرار منطقي."
    return result, analyzed, len(real)


# ==========================================
# ⚡ 6. فحص الأداء غير المتزامن (من audit 1.0)
# ==========================================


def detect_async_blocking(startpath: str) -> str:
    """اكتشاف استدعاءات حاجبة داخل دوال async."""
    violations = []
    blocking_calls = ["requests.", "time.sleep", "subprocess.run", "sqlite3.", "open(", "os.remove"]
    for file, path in _walk_py_files(startpath):
        tree = _safe_parse_ast(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.AsyncFunctionDef):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call):
                        try:
                            call_str = ast.unparse(child.func)
                        except Exception as e:
                            logger.debug("[audit] Failed to unparse %s: %s", file, e)
                            call_str = ""
                        if any(b in call_str for b in blocking_calls):
                            violations.append(
                                f"⚠️ اختناق في {file} (دالة {node.name}): استخدام [{call_str}] داخل Async!"
                            )
    return "\n".join(violations) if violations else "✅ الأداء سليم."


# ==========================================
# 🗺️ 7. Call Graph شامل (من audit 3.0)
# ==========================================


def generate_call_graph(startpath: str) -> str:
    """رسم جميع الاستدعاءات (بدون قيود سابقة)."""
    call_map: list[str] = []
    skip = {"print", "len", "range", "str", "int", "super", "isinstance", "type", "list", "dict", "set"}
    for _file, path in _walk_py_files(startpath):
        tree = _safe_parse_ast(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for child in ast.walk(node):
                    if isinstance(child, ast.Call):
                        if isinstance(child.func, ast.Name):
                            func_called = child.func.id
                        elif isinstance(child.func, ast.Attribute):
                            func_called = child.func.attr
                        else:
                            continue
                        if func_called and func_called not in skip:
                            call_map.append(f"🔗 {node.name} → {func_called}")
    result = "\n".join(sorted(set(call_map))[:150]) if call_map else "❌ لم يتم العثور على استدعاءات"
    return result


# ==========================================
# 📦 8. التبعيات (Impact Map) من audit 1.0
# ==========================================


def generate_impact_map(startpath: str) -> str:
    """عرض تبعيات كل ملف (الـ imports)."""
    ignore_stdlib = {"os", "sys", "typing", "datetime", "asyncio", "abc", "hashlib", "subprocess", "shutil"}
    lines = []
    for file, path in _walk_py_files(startpath):
        tree = _safe_parse_ast(path)
        if tree is None:
            continue
        imports: set[str] = set()
        for node in ast.walk(tree):
            mod = ""
            if isinstance(node, ast.ImportFrom):
                mod = node.module or ""
            elif isinstance(node, ast.Import):
                mod = node.names[0].name
            if mod and mod.split(".")[0] not in ignore_stdlib:
                imports.add(mod)
        if imports:
            lines.append(f"📍 {file} يعتمد على: " + ", ".join(sorted(imports)))
    return "\n".join(lines)


# ==========================================
# 📝 9. استخراج المكونات والتوثيق (من audit 1.0)
# ==========================================


def extract_system_components(startpath: str) -> str:
    """استخراج الكلاسات والدوال مع docstrings."""
    output = ""
    for file, path in _walk_py_files(startpath):
        tree = _safe_parse_ast(path)
        if tree is None:
            continue
        comps = []
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                doc = ast.get_docstring(node)
                comps.append(f"  📦 Class: {node.name} - {doc.splitlines()[0] if doc else 'بدون وصف'}")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                doc = ast.get_docstring(node)
                comps.append(f"  ⚙️ Func: {node.name} - {doc.splitlines()[0] if doc else 'بدون عمل'}")
        if comps:
            output += f"📄 {file}:\n" + "\n".join(comps) + "\n\n"
    return output


# ==========================================
# 💥 10. كشف مخاطر الانهيار (من audit 3.0)
# ==========================================


def detect_crash_risks(startpath: str) -> tuple[str, list[str]]:
    """اكتشاف None access، dict.get بدون default، next() بدون default."""
    risks = []
    for file, path in _walk_py_files(startpath):
        tree = _safe_parse_ast(path)
        if tree is None:
            continue
        for node in ast.walk(tree):
            # subscript بدون حماية
            if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name):
                risks.append(f"⚠️ خطر (None access) → {file}: سطر {node.lineno}")
            # dict.get بدون قيمة افتراضية
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "get"
                and len(node.args) < 2
            ):
                risks.append(f"⚠️ خطر (dict.get بدون default) → {file}: سطر {node.lineno}")
            # next() بدون default
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id == "next"
                and len(node.args) < 2
            ):
                risks.append(f"⚠️ خطر (next() بدون default) → {file}: سطر {node.lineno}")
    result = "\n".join(risks) if risks else "✅ لا توجد مخاطر واضحة"
    return result, risks


# ==========================================
# 🚀 11. التشغيل النهائي (دمج كل شيء)
# ==========================================


def run_audit() -> None:
    """Run the full audit: check tools, collect stats, analyse, and report."""
    check_and_install_tools()

    stats = collect_statistics(".")
    ep_result, _ep_total = detect_entry_points(".")
    dup_result, dup_analyzed, _dup_groups = detect_code_duplication(".")
    crash_result, crash_list = detect_crash_risks(".")

    with open(REPORT_FILE, "w", encoding="utf-8") as f:
        # رأس التقرير والإحصائيات
        f.write("🔥 ULTIMATE MERGED AUDIT - VERSION 4.0 🔥\n")
        f.write(f"📅 {datetime.now()}\n\n")
        f.write("📊 إحصائيات المشروع:\n")
        f.write(f"   - ملفات Python: {stats['total_files']}\n")
        f.write(f"   - سطور كود: {stats['total_lines']}\n")
        f.write(f"   - دوال: {stats['total_functions']}\n")
        f.write(f"   - دوال async: {stats['async_functions']}\n")
        f.write(f"   - دوال فارغة: {stats['empty_functions']}\n")
        f.write(f"   - كلاسات: {stats['total_classes']}\n\n")

        # الفحوصات الأساسية
        write_section(f, "Entry Points (بدقة AST)", ep_result)
        write_section(f, f"Code Duplication (حللت {dup_analyzed} دالة)", dup_result)
        write_section(f, "Call Graph (جميع الاستدعاءات)", generate_call_graph("."))
        write_section(f, f"Crash Risks (تم العثور على {len(crash_list)})", crash_result)

        # فحوصات معمارية متقدمة من audit 1.0
        write_section(f, "Project Classification", classify_files("."))
        write_section(f, "Architecture Guard", enforce_clean_architecture("."))
        write_section(f, "Async Performance Check", detect_async_blocking("."))
        write_section(f, "System Components & Docstrings", extract_system_components("."))
        write_section(f, "Impact & Dependencies", generate_impact_map("."))

        # الأدوات الخارجية
        out, err, ok = run(["ruff", "check", "."])
        write_section(f, "Ruff Linter", out, err, ok)

        out, err, ok = run(["mypy", ".", "--ignore-missing-imports"])
        write_section(f, "Mypy Type Check", out, err, ok)

        out, err, ok = run(["bandit", "-r", ".", "-ll"])
        write_section(f, "Bandit Security", out, err, ok)

        out, err, ok = run(["vulture", "."])
        write_section(f, "Vulture (Dead Code)", out, err, ok)

        out, err, ok = run(["radon", "cc", ".", "-s"])
        write_section(f, "Radon (Cyclomatic Complexity)", out, err, ok)

        out, err, ok = run(["pytest", "--cov=.", "--cov-report=term", "-q"])
        write_section(f, "Pytest Coverage", out, err, ok)

        # ملخص ختامي
        f.write("\n" + "=" * 60 + "\n")
        f.write("🔴 ملخص الفحص\n")
        f.write("=" * 60 + "\n\n")
        f.write(f"✅ اكتمل التدقيق في {datetime.now()}\n")
        if crash_list:
            f.write(f"⚠️ تم العثور على {len(crash_list)} خطر محتمل من None access\n")


if __name__ == "__main__":
    run_audit()
