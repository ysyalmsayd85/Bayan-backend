Bayan Authentication – Full Root-Cause Diagnosis and Repair

You are authorized to inspect and modify both Bayan GitHub repositories:

- Backend: https://github.com/ysyalmsayd85/Bayan-backend
- Frontend: https://github.com/ysyalmsayd85/Bayan-frontend

Primary Objective

Fix the Google authentication flow that successfully authenticates users but subsequently redirects them back to the login page because the refresh session fails.

Recent backend logs indicate:

- "POST /auth/google" returns HTTP 200.
- "POST /auth/refresh" repeatedly returns HTTP 401.
- Some requests also experience CORS failures.
- The frontend fails to maintain the authenticated session after Google login.

Phase 1 – Inspect Both Repositories

Inspect the actual current code, including:

Frontend

- "middleware.ts"
- "lib/api/constants.ts"
- "lib/api/client.ts"
- "lib/api/auth.ts"
- "lib/stores/auth-store.ts"
- "lib/hooks/use-auth.ts"
- "components/auth-init.tsx"
- Authentication route guards.
- Axios request and response interceptors.
- Refresh token handling and concurrent refresh requests.

Backend

- "presentation/api/routers/auth_router.py"
- Refresh token use cases.
- Google authentication implementation.
- Token rotation and revocation logic.
- "config/settings.py"
- CORS configuration.
- Cookie configuration.
- Authentication middleware and security dependencies.

Do not assume previous diagnoses are correct. Verify every finding against the current source code.

Phase 2 – Identify and Fix the Root Cause

Pay particular attention to the cross-origin authentication architecture.

The current deployment uses separate frontend and backend origins:

- Frontend: "https://bayan-frontend-od5v.vercel.app"
- Backend: the currently configured Cloudflare Tunnel URL.

Verify whether the frontend middleware can actually access the backend-issued "bayan_refresh" cookie.

Determine whether the cookie is correctly accepted and transmitted by the browser.

Check the following:

1. "SameSite=None" and "Secure=true" for cross-site cookie authentication.
2. Correct "HttpOnly", "Path", expiration and credential settings.
3. "withCredentials: true" on all required authentication requests.
4. Backend CORS allows the exact production frontend origin.
5. "Access-Control-Allow-Credentials: true" is correctly configured.
6. No wildcard origin is used with credentialed requests.
7. Refresh requests do not accidentally omit the refresh cookie.
8. Middleware does not incorrectly interpret a backend-domain cookie as a frontend-domain cookie.
9. Access token initialization and persistence are consistent.
10. Concurrent refresh requests are coordinated through a single-flight mechanism.

Phase 3 – Implement a Secure Authentication Architecture

Choose the most reliable architecture based on the actual code.

Prefer a same-origin frontend API proxy/BFF architecture if it can be implemented safely without breaking existing API routes.

Alternatively, use a properly configured shared parent domain if the deployment supports it.

IMPORTANT:

- Do not attempt to share cookies between unrelated domains.
- Do not disable authentication middleware.
- Do not bypass backend authorization.
- Do not store refresh tokens in localStorage.
- Preserve HttpOnly refresh-token protection.
- Preserve token rotation and token revocation.
- Preserve CSRF protection.
- Never expose refresh tokens in logs.
- Do not weaken JWT validation.
- Do not remove existing security controls to make the tests pass.

Ensure that the middleware and frontend authentication store use one consistent definition of an authenticated session.

Phase 4 – Fix Refresh Token Concurrency

Inspect the Axios response interceptor and refresh logic.

Implement or correct single-flight refresh handling so that:

- Only one refresh request executes at a time.
- Other failed requests wait for the same refresh operation.
- The new access token is applied to waiting requests.
- Failed refresh requests trigger logout only when the session is genuinely invalid.
- Retried requests cannot enter an infinite loop.
- A failed API request does not unnecessarily destroy a valid session.

Phase 5 – Verify Google Authentication End-to-End

The expected flow must be:

1. User clicks Continue with Google.
2. Google authentication completes.
3. Frontend sends the Google ID token to the backend.
4. Backend validates the Google credential.
5. Backend issues access and refresh tokens.
6. Browser accepts the refresh cookie.
7. Frontend retrieves the authenticated user's profile.
8. User is redirected to the intended application page.
9. Subsequent API requests use the access token.
10. When the access token expires, refresh succeeds automatically.
11. The user remains authenticated after a page reload.
12. Invalid or revoked sessions are securely rejected.

Phase 6 – Testing

Run the available frontend and backend tests.

Add regression tests covering:

- Google login and cookie issuance.
- Cross-origin refresh requests.
- Missing refresh cookies.
- Invalid and expired refresh tokens.
- Token rotation.
- Concurrent refresh requests.
- Middleware behavior when the refresh cookie is absent.
- Middleware behavior when the session is valid.
- Logout and cookie deletion.
- CORS preflight and credential handling.
- Page reload after successful login.

Run TypeScript checks, linting, and relevant backend tests.

Do not claim that browser-level authentication works unless it has actually been verified.

Phase 7 – GitHub Changes

You are authorized to modify both repositories.

Before editing:

- Inspect Git status.
- Preserve existing user changes.
- Do not overwrite unrelated work.
- Avoid destructive Git operations.

After implementing the fix:

- Review the complete diff.
- Run the available tests.
- Commit the changes with a descriptive message.
- Push the changes to the appropriate main branches.
- Report the exact commit hashes.

Final Report

Provide:

1. The confirmed root cause.
2. The exact files modified in each repository.
3. The implemented architectural solution.
4. Security implications and mitigations.
5. Tests executed and their results.
6. Commit hashes and deployment requirements.
7. Any environment variables that must be updated in Vercel or Termux.
8. Any remaining issues that require manual verification.

Do not stop after identifying the problem. Implement the complete fix, test it, and push the verified changes.

Do not fabricate test results or claim successful deployment without evidence.

Final acceptance criterion: A user must be able to sign in using Google, enter Bayan, reload the application, continue using protected API endpoints, and remain authenticated without being unexpectedly redirected to the login page.
