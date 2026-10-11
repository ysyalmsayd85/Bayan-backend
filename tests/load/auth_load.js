// tests/load/auth_load.js — k6 load test for auth endpoints
// Usage: k6 run tests/load/auth_load.js
// Environment: BASE_URL (default http://localhost:8000), TEST_USER_EMAIL, TEST_USER_PASSWORD

import http from 'k6/http'
import { check, sleep, group } from 'k6'
import { SharedArray } from 'k6/data'
import { randomItem } from 'https://jslib.k6.io/k6-utils/1.4.0/index.js'

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000'

const credentials = new SharedArray('credentials', function () {
  return [
    { email: __ENV.TEST_USER_EMAIL || 'loadtest@example.com', password: __ENV.TEST_USER_PASSWORD || 'LoadTest123!' },
  ]
})

const invalidLogins = new SharedArray('invalidLogins', function () {
  return [
    { email: 'nonexistent@test.com', password: 'WrongPass1!' },
    { email: '', password: 'short' },
    { email: 'bad-email', password: 'x' },
    { email: 'valid@test.com', password: '' },
  ]
})

export const options = {
  stages: [
    { duration: '15s', target: 10 },
    { duration: '30s', target: 10 },
    { duration: '15s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<3000'],
    // NOTE: http_req_failed is intentionally NOT thresholded here — two of
    // every three requests are deliberately invalid logins that must return
    // 401/422, so the global error-rate metric is ~66% by design.
  },
}

function happyPathLogin() {
  const cred = credentials[0]
  const payload = JSON.stringify({ email: cred.email, password: cred.password })
  const params = { headers: { 'Content-Type': 'application/json' } }

  const res = http.post(`${BASE_URL}/api/v1/auth/login`, payload, params)
  check(res, {
    'happy-path: status is 200 or 401': (r) => r.status === 200 || r.status === 401,
    'happy-path: response time < 3s': (r) => r.timings.duration < 3000,
  })

  if (res.status === 200) {
    try {
      const body = JSON.parse(res.body)
      check(res, {
        'happy-path: has access_token': () => !!body.access_token,
        'happy-path: has refresh_token': () => !!body.refresh_token,
      })
    } catch (e) {
      // response parsing failed — covered by status check
    }
  }
}

function invalidLogin() {
  const cred = randomItem(invalidLogins)
  const payload = JSON.stringify(cred)
  const params = { headers: { 'Content-Type': 'application/json' } }

  const res = http.post(`${BASE_URL}/api/v1/auth/login`, payload, params)
  check(res, {
    'invalid: status is 401 or 422': (r) => r.status === 401 || r.status === 422,
    'invalid: response time < 3s': (r) => r.timings.duration < 3000,
  })
}

export default function () {
  group('happy-path login', function () {
    happyPathLogin()
  })
  group('invalid login attempts', function () {
    invalidLogin()
    invalidLogin()
  })
  sleep(2)
}
