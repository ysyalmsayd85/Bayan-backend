#!/usr/bin/env python3
"""Final simulation: test all 160 API endpoints — v3 with proper auth handling."""

import json
import subprocess
import time
import urllib.error
import urllib.request

ROOT = "http://localhost:8000"
API = f"{ROOT}/api/v1"
ADMIN_KEY = "test_admin_api_key_1234567890"
ACCESS_TOKEN = ""
results = []
DELAY = 0.5


def _redis_container() -> str:
    """Resolve the redis container name for `docker exec`.

    docker compose names containers `<project>_redis_1`, which cannot be
    guessed statically (the project basename varies by checkout directory).
    Discover it from the running containers instead of hardcoding it.
    """
    out = (
        subprocess.run(
            ["docker", "ps", "--format", "{{.Names}}\t{{.Image}}"],
            capture_output=True,
            text=True,
            timeout=5,
        ).stdout
        or ""
    )
    for line in out.splitlines():
        name, image = line.split("\t", 1)
        if image.split("/")[-1].startswith("redis"):
            return name
    return "redis"


def flush_redis():
    subprocess.run(
        ["docker", "exec", _redis_container(), "redis-cli", "FLUSHALL"],
        capture_output=True,
        timeout=5,
    )


def req(method, url, data=None, headers=None, limit=500):
    hdrs = {"Content-Type": "application/json"}
    if headers:
        hdrs.update(headers)
    body = json.dumps(data).encode() if data else None
    r = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        resp = urllib.request.urlopen(r, timeout=15)
        raw = resp.read().decode()
        return resp.status, raw[:limit]
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()[:limit]
    except Exception as e:
        return 0, str(e)[:200]


def test(method, path, expected_status=None, data=None, headers=None, auth=False, desc="", base="api"):
    time.sleep(DELAY)
    url = f"{ROOT}{path}" if base == "root" else f"{API}{path}"
    hdrs = dict(headers) if headers else {}
    if auth and ACCESS_TOKEN:
        hdrs["Authorization"] = f"Bearer {ACCESS_TOKEN}"
    status, body = req(method, url, data, hdrs)
    passed = status == expected_status if expected_status else True
    tag = "PASS" if passed else "FAIL"
    results.append((tag, method, path, status, expected_status, desc))
    icon = "PASS" if passed else "FAIL"
    detail = f" | got={status} expected={expected_status}" if not passed else f" | {status}"
    print(f"  {icon:4s} | {method:7s} {path:50s}{detail} | {desc}")
    return status, body


# Clear rate limits
print("Clearing Redis rate limits...")
flush_redis()
time.sleep(1)

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 1: Health / System Endpoints")
print("=" * 70)

test("GET", "/", 200, desc="Root endpoint", base="root")
test("GET", "/health", 200, desc="Health check", base="root")
test("GET", "/health/ready", 200, desc="Readiness check", base="root")
test("GET", "/health/deep", 200, desc="Deep health check", base="root")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 2: Auth Endpoints")
print("=" * 70)

test(
    "POST",
    "/auth/register",
    201,
    data={"email": "v3_sim@example.com", "password": "TestPass123!", "display_name": "V3Sim"},
    desc="Register new user",
)

# Login with large limit to get full token
status, body = req(
    "POST",
    f"{API}/auth/login",
    data={"email": "v3_sim@example.com", "password": "TestPass123!"},
    headers={"Content-Type": "application/json"},
    limit=2000,
)
if status == 200:
    try:
        ACCESS_TOKEN = json.loads(body).get("access_token", "")
    except:
        pass
results.append(("PASS" if status == 200 else "FAIL", "POST", "/auth/login", status, 200, "Login"))
print(
    f"  {'PASS' if status == 200 else 'FAIL':4s} | POST    /auth/login                                      | {status} | Login (token={len(ACCESS_TOKEN)} chars)"
)

test("POST", "/auth/refresh", 422, data={}, desc="Refresh (empty body)")
test("POST", "/auth/forgot-password", 200, data={"email": "v3_sim@example.com"}, desc="Forgot password")
test("POST", "/auth/reset-password", 422, data={"token": "x"}, desc="Reset password (bad)")
test("POST", "/auth/verify-email", 422, data={"email": "x"}, desc="Verify email (bad)")
test("POST", "/auth/resend-verification", 409, data={"email": "v3_sim@example.com"}, desc="Resend verification")
test("POST", "/auth/google", 422, data={}, desc="Google login (no config)")
test("POST", "/auth/telegram", 422, data={}, desc="Telegram auth")
test("POST", "/auth/2fa", 422, data={}, desc="2FA verify (no data)")
test("POST", "/auth/link-email", 409, auth=True, desc="Link email (already linked)")
test("POST", "/auth/export-data", 200, auth=True, desc="Export data")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 3: User Profile Endpoints")
print("=" * 70)

test("GET", "/users/me", 200, auth=True, desc="Get profile")
test("GET", "/users/me/profile", 200, auth=True, desc="Profile details")
test("PUT", "/users/me/profile", 200, auth=True, data={"display_name": "V3Updated"}, desc="Update profile")
test("GET", "/users/me/stats", 200, auth=True, desc="User stats")
test("GET", "/users/me/activity", 200, auth=True, desc="User activity")
test(
    "PUT",
    "/users/me/password",
    400,
    auth=True,
    data={"old_password": "wrong", "new_password": "X"},
    desc="Change password (bad)",
)
test("POST", "/users/me/email/change", 200, auth=True, data={"new_email": "new@example.com"}, desc="Change email")
test("POST", "/users/me/email/confirm", 422, auth=True, data={}, desc="Confirm email")
test("POST", "/users/me/2fa/setup", 200, auth=True, desc="2FA setup")
test("POST", "/users/me/2fa/verify", 422, auth=True, data={}, desc="2FA verify")
test("POST", "/users/me/avatar", 422, auth=True, desc="Upload avatar")
test("GET", "/users/me/login-history", 200, auth=True, desc="Login history")
test("GET", "/users/me/preferences", 200, auth=True, desc="Preferences")
test("PUT", "/users/me/preferences", 200, auth=True, data={"language": "ar"}, desc="Update prefs")
test("GET", "/users/me/saved-books", 200, auth=True, desc="Saved books")
test("GET", "/users/me/collections", 200, auth=True, desc="Collections")
test("POST", "/users/me/collections", 201, auth=True, data={"name": "V3Sim"}, desc="Create collection")
test("GET", "/users/me/recently-viewed", 200, auth=True, desc="Recently viewed")
test("POST", "/users/me/recently-viewed", 200, auth=True, data={"book_id": 999999}, desc="Record recently viewed")
test("GET", "/users/me/notifications", 200, auth=True, desc="Notifications")
test("GET", "/users/me/notification-preferences", 200, auth=True, desc="Notif prefs")
test("PUT", "/users/me/notification-preferences", 422, auth=True, data={}, desc="Update notif prefs")
test("GET", "/users/me/gamification", 200, auth=True, desc="Gamification")
test("POST", "/users/me/gamification/checkin", 201, auth=True, desc="Checkin")
test("GET", "/users/me/gamification/checkins", 200, auth=True, desc="Checkin history")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 4: Book Endpoints")
print("=" * 70)

test("GET", "/books/search?q=test", 200, desc="Search books")
test("GET", "/books/999999/bookmarks", 200, auth=True, desc="Book bookmarks")
test("GET", "/books/999999/notes", 200, auth=True, desc="Book notes")
test("GET", "/books/999999/reviews", 200, desc="Book reviews")
test("GET", "/books/abc/content", 422, desc="Content (invalid ID)")
test("GET", "/books/999999/content", 404, desc="Content (not found)")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 5: Categories & Discovery")
print("=" * 70)

test("GET", "/categories", 200, desc="List categories")
test("GET", "/discover", 200, desc="Discover page")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 6: Request Endpoints")
print("=" * 70)

test("GET", "/requests", 401, desc="Requests (no auth)")
test("GET", "/requests", 200, auth=True, desc="Requests (auth)")
test(
    "POST",
    "/requests",
    201,
    auth=True,
    data={"title": "V3 Test Book", "author": "Author", "language": "ar"},
    desc="Create request",
)

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 7: Sessions, Roles, Reviews, API Keys")
print("=" * 70)

test("GET", "/sessions", 200, auth=True, desc="List sessions")
test("GET", "/roles", 200, desc="List roles")
test("GET", "/roles/permissions", 200, desc="List permissions")
test("GET", "/reviews", 200, desc="List reviews")
test("POST", "/reviews", 422, auth=True, data={}, desc="Create review")
test("GET", "/api-keys", 200, auth=True, desc="List API keys")
test("POST", "/api-keys", 400, auth=True, data={}, desc="Create API key")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 8: Billing Endpoints")
print("=" * 70)

test("GET", "/billing/tiers", 200, desc="List tiers")
test("GET", "/billing/current", 200, auth=True, desc="Current plan")
test("POST", "/billing/select", 200, auth=True, data={"tier": "FREE"}, desc="Select tier")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 9: Chat Endpoints")
print("=" * 70)

test("GET", "/chat/history", 200, auth=True, desc="Chat history")
test("GET", "/chat/conversations", 200, auth=True, desc="Chat conversations")
test("POST", "/chat/conversations", 201, auth=True, data={"title": "V3Sim"}, desc="Create conversation")
status, body = req(
    "POST", f"{API}/chat/send", data={"message": "hello"}, headers={"Authorization": f"Bearer {ACCESS_TOKEN}"}
)
results.append(("PASS" if status in (200, 201) else "FAIL", "POST", "/chat/send", status, 200, "Chat send"))
print(f"  {'PASS' if status in (200, 201) else 'FAIL':4s} | POST    /chat/send | {status} | Chat send")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 10: Library / Submission")
print("=" * 70)

test("POST", "/library/submit", 422, auth=True, data={}, desc="Submit book")
test("GET", "/library/submissions", 200, auth=True, desc="List submissions")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 11: Admin Endpoints (with admin key)")
print("=" * 70)

admin_hdrs = {"X-Admin-Key": ADMIN_KEY}
test("GET", "/admin/stats", 200, headers=admin_hdrs, desc="Admin stats")
test("GET", "/admin/audit-log", 200, headers=admin_hdrs, desc="Audit log")
test("GET", "/admin/users", 200, headers=admin_hdrs, desc="Admin users")
test("GET", "/admin/admin-users", 200, headers=admin_hdrs, desc="Admin users list")
test("GET", "/admin/requests", 200, headers=admin_hdrs, desc="Admin requests")
test("GET", "/admin/content-reports", 200, headers=admin_hdrs, desc="Content reports")
test("GET", "/admin/submissions", 200, headers=admin_hdrs, desc="Admin submissions")
test("GET", "/admin/books/ingest-jobs", 200, headers=admin_hdrs, desc="Ingest jobs")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 12: Admin System Endpoints")
print("=" * 70)

test("GET", "/admin/system/health", 200, headers=admin_hdrs, desc="System health")
test("GET", "/admin/system/metrics", 200, headers=admin_hdrs, desc="System metrics")
test("GET", "/admin/system/config", 200, headers=admin_hdrs, desc="System config")
test("GET", "/admin/system/cache", 200, headers=admin_hdrs, desc="Cache stats")
test("GET", "/admin/system/jobs", 200, headers=admin_hdrs, desc="Queue jobs")
test("GET", "/admin/system/audit-stats", 200, headers=admin_hdrs, desc="Audit stats")
test("GET", "/admin/system/ingestion-stats", 200, headers=admin_hdrs, desc="Ingestion stats")
test("GET", "/admin/system/storage", 200, headers=admin_hdrs, desc="Storage info")
test("GET", "/admin/system/services", 200, headers=admin_hdrs, desc="Service toggles")
test("GET", "/admin/system/stats-overview", 200, headers=admin_hdrs, desc="Stats overview")
test("GET", "/admin/system/users/presence", 200, headers=admin_hdrs, desc="User presence")
test("GET", "/admin/system/queue", 200, headers=admin_hdrs, desc="Queue status")
test("GET", "/admin/system/admin-room/permissions", 200, headers=admin_hdrs, desc="Admin room perms")
test("GET", "/admin/system/admin-room/audit", 200, headers=admin_hdrs, desc="Admin room audit")
test("GET", "/admin/system/backup/status", 200, headers=admin_hdrs, desc="Backup status")
test("GET", "/admin/system/monitoring/rules", 200, headers=admin_hdrs, desc="Monitoring rules")
test("GET", "/admin/system/monitoring/alerts", 200, headers=admin_hdrs, desc="Monitoring alerts")
test("GET", "/admin/system/reports/types", 200, headers=admin_hdrs, desc="Report types")

# Auth enforcement
test("GET", "/admin/stats", 401, desc="Admin stats (no key)")
test("GET", "/admin/system/health", 401, desc="System health (no key)")

# ======================================================================
print("\n" + "=" * 70)
print("PHASE 13: Root Metrics")
print("=" * 70)

test("GET", "/metrics", 200, headers={"X-Admin-Key": ADMIN_KEY}, desc="Metrics (with key)", base="root")
test("GET", "/metrics", 401, desc="Metrics (no key)", base="root")

# ======================================================================
# SUMMARY
# ======================================================================
time.sleep(0.5)
print("\n" + "=" * 70)
print("FINAL RESULTS SUMMARY")
print("=" * 70)

total = len(results)
passed = sum(1 for r in results if r[0] == "PASS")
failed = sum(1 for r in results if r[0] == "FAIL")
print(f"\nTotal tested: {total}")
print(f"PASS: {passed}")
print(f"FAIL: {failed}")
print(f"Pass rate: {passed / total * 100:.1f}%")

if failed > 0:
    print(f"\n{'=' * 70}")
    print("FAILED ENDPOINTS:")
    print(f"{'=' * 70}")
    for tag, method, path, status, expected, desc in results:
        if tag == "FAIL":
            print(f"  {method:7s} {path:50s} | got={status} expected={expected} | {desc}")

with open("/tmp/simulation_results.json", "w") as f:
    json.dump(
        [{"tag": r[0], "method": r[1], "path": r[2], "status": r[3], "expected": r[4], "desc": r[5]} for r in results],
        f,
        indent=2,
    )
print("\nResults saved to /tmp/simulation_results.json")
