Bayan Backend — Cross-Site Authentication Cookie Fix

You are the backend engineer responsible for fixing the remaining authentication cookie issues in the Bayan project.

Repositories

Backend:
https://github.com/ysyalmsayd85/Bayan-backend

Frontend (reference only, inspect for integration compatibility):
https://github.com/ysyalmsayd85/Bayan-frontend

Current Status

The frontend API environment variable has already been corrected in Vercel, and part of the authentication issue has been resolved.

Do NOT revisit or rename the frontend API environment variable. Consider that issue resolved.

Your task is to investigate and fix the remaining cross-site cookie and session-refresh problems.

1. Confirm the Root Cause

Inspect the actual implementation in both repositories, especially:

Backend:

- "presentation/api/routers/auth_router.py"
- "presentation/api/app.py"
- "config/settings.py"

Frontend:

- "lib/api/client.ts"
- "lib/api/constants.ts"
- The actual Google authentication flow.
- The refresh and logout request implementations.

Previously identified issues:

1. The backend sets the "bayan_refresh" cookie with "SameSite=Strict".
2. The frontend and backend are hosted on different sites (Vercel frontend and Cloudflare Tunnel backend).
3. "SameSite=Strict" prevents the browser from sending the refresh cookie in cross-site requests.
4. The Axios instance in "lib/api/client.ts" uses "withCredentials: false" globally, while the refresh request has a separate credentials configuration.
5. The backend exposes authentication routes under "/api/v1".

Verify each finding against the current code before changing anything.

2. Fix Cross-Site Refresh Cookie Configuration

Inspect "_set_auth_cookies()" in:

"presentation/api/routers/auth_router.py"

For production cross-site authentication, configure the refresh cookie as follows:

- Name: "bayan_refresh"
- "HttpOnly=True"
- "Secure=True"
- "SameSite=None"
- "Path=/"
- Max-Age: 30 days

Requirements:

- Make the SameSite policy configurable through backend settings.
- Preserve compatibility with local development.
- Ensure "SameSite=None" can never be used without "Secure=True".
- Do not set a cookie Domain belonging to Vercel or Cloudflare unless a valid shared parent domain actually exists.
- Keep the refresh token inaccessible to frontend JavaScript.

Do not blindly change cookie settings without checking the actual deployment environment.

3. Fix Cookie Handling Across Authentication Endpoints

Verify that all relevant authentication flows use the same cookie configuration:

- Google login.
- Password login.
- Other supported login providers.
- Refresh token rotation.
- Logout.

Ensure:

- Successful login responses correctly issue the "bayan_refresh" cookie.
- Refresh requests can read the cookie when no refresh token is supplied in the request body.
- Refresh rotation replaces the old cookie with the new one.
- Logout clears the cookie using matching Path and cookie attributes.
- Authentication responses include "Cache-Control: no-store".

Do not introduce a second refresh-cookie mechanism.

4. Fix CORS and Credentialed Requests

Inspect:

- "presentation/api/app.py"
- "config/settings.py"

Ensure the backend CORS configuration supports credentialed cross-origin requests:

- "allow_credentials=True"
- Explicit frontend origin only.
- No wildcard origins.
- Allow required methods, including POST and OPTIONS.
- Allow required headers, including Authorization and Content-Type.
- Include any CSRF header introduced by your implementation.

Ensure OPTIONS preflight requests succeed for the actual frontend origin.

Do not weaken the existing trusted-host configuration.

5. CSRF Protection Is Mandatory

Changing the cookie to "SameSite=None" increases the importance of CSRF protection.

Review all endpoints that rely on the refresh cookie, particularly:

- "POST /api/v1/auth/refresh"
- "POST /api/v1/auth/logout"

Implement strict Origin validation against the configured trusted frontend origins for cookie-authenticated requests.

If a CSRF token or custom CSRF header is needed, implement it consistently on the backend and specify the exact frontend changes required.

Important:

- CORS alone is not sufficient CSRF protection.
- Do not accept arbitrary Origin values.
- Do not disable CSRF protections to make authentication work.
- Do not store refresh tokens in LocalStorage or SessionStorage.

6. Verify Frontend Compatibility

Inspect the frontend implementation, but do not modify the frontend repository unless explicitly authorized.

Verify that:

1. The Google login request allows the browser to accept the "Set-Cookie" response.
2. The refresh request sends credentials.
3. The logout request sends credentials.
4. Requests use the correct "/api/v1" API prefix.
5. The refresh flow does not depend on JavaScript reading the HttpOnly cookie.

If frontend modifications are required, provide the exact file paths and code changes in your final report.

The frontend API environment variable has already been corrected. Do not spend time changing it again.

7. Required Regression Tests

Add or update tests covering:

1. Google login issues the correct refresh cookie.
2. Production cookie includes "HttpOnly", "Secure", "SameSite=None", and "Path=/".
3. Development cookie configuration remains compatible with localhost.
4. Refresh reads the cookie when the request body has no refresh token.
5. Refresh rotation issues a replacement cookie.
6. Logout clears the cookie correctly.
7. Untrusted Origin values are rejected for cookie-authenticated requests.
8. Trusted frontend Origin is accepted.
9. CORS supports credentials without wildcard origins.
10. Authentication responses use "Cache-Control: no-store".
11. Refresh tokens are never written to logs.
12. Existing token rotation, reuse detection, and rate limiting remain functional.

Run the relevant existing backend test suite and report actual results.

8. Security and Scope Restrictions

Do NOT:

- Change JWT signing secrets.
- Change DATABASE_URL.
- Modify database schemas or migrations unless absolutely necessary.
- Remove HttpOnly.
- Store refresh tokens in browser storage.
- Allow wildcard CORS origins.
- Disable CSRF protections.
- Add duplicate authentication routes to hide routing problems.
- Rewrite Google ID token verification without evidence of a separate defect.
- Expose environment secrets in logs or reports.

Preserve the existing authentication architecture and security controls.

9. Final Report

When finished, provide:

1. The confirmed root cause of the remaining cookie issue.
2. Every backend file modified.
3. A precise explanation of each change.
4. Tests executed and their actual pass/fail results.
5. Required backend environment variables and their expected values, without revealing secrets.
6. Any frontend changes still required, with exact file paths and code.
7. Deployment and verification instructions.
8. Any unresolved limitations.

Do not claim the issue is fixed unless the implementation and regression tests verify the complete login → cookie issuance → refresh → cookie rotation → logout lifecycle.

Prioritize a secure, production-ready fix rather than a temporary workaround.
