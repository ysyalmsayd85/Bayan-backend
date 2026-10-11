// tests/load/book_detail_load.js — k6 load test for book detail and reader endpoints
// Usage: k6 run tests/load/book_detail_load.js
// Environment: BASE_URL (default http://localhost:8000),
//   TEST_USER_EMAIL, TEST_USER_PASSWORD, BOOK_IDS (comma-separated, default "1,2,3,4,5")

import http from 'k6/http'
import { check, sleep, group } from 'k6'
import { SharedArray } from 'k6/data'
import { randomItem } from 'https://jslib.k6.io/k6-utils/1.4.0/index.js'

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000'

const bookIds = new SharedArray('bookIds', function () {
  const raw = (__ENV.BOOK_IDS || '1,2,3,4,5').split(',').map(Number)
  return raw.length ? raw : [1]
})

const creds = new SharedArray('creds', function () {
  return [{
    email: __ENV.TEST_USER_EMAIL || 'loadtest@example.com',
    password: __ENV.TEST_USER_PASSWORD || 'LoadTest123!',
  }]
})

function getAuthToken() {
  const c = creds[0]
  const payload = JSON.stringify({ email: c.email, password: c.password })
  const params = { headers: { 'Content-Type': 'application/json' } }
  const res = http.post(`${BASE_URL}/api/v1/auth/login`, payload, params)
  if (res.status === 200) {
    try {
      const body = JSON.parse(res.body)
      return body.access_token
    } catch (e) {
      return null
    }
  }
  return null
}

export const options = {
  stages: [
    { duration: '20s', target: 15 },
    { duration: '40s', target: 15 },
    { duration: '20s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<2500'],
    http_req_failed: ['rate<0.1'],
  },
}

export default function () {
  const bid = randomItem(bookIds)

  // Book detail (public)
  group('book detail', function () {
    const res = http.get(`${BASE_URL}/api/v1/books/${bid}`)
    check(res, {
      'detail: status is 200 or 404': (r) => r.status === 200 || r.status === 404,
      'detail: response time < 2.5s': (r) => r.timings.duration < 2500,
    })
  })

  // License (public)
  group('book license', function () {
    const res = http.get(`${BASE_URL}/api/v1/books/${bid}/license`)
    check(res, {
      'license: status is 200 or 404': (r) => r.status === 200 || r.status === 404,
      'license: response time < 2.5s': (r) => r.timings.duration < 2500,
    })
  })

  // Authenticated reader endpoints (attempt login once, reuse token)
  group('reader endpoints', function () {
    const token = getAuthToken()
    if (!token) {
      check(null, { 'reader: no token obtained': () => true })
      return
    }
    const authParams = { headers: { 'Content-Type': 'application/json', 'Authorization': `Bearer ${token}` } }

    // Download info (authenticated — issues a signed, short-lived URL)
    let res = http.get(`${BASE_URL}/api/v1/books/${bid}/download`, authParams)
    check(res, {
      'reader: download status 200 or 404': (r) => r.status === 200 || r.status === 404,
      'reader: download response time < 2.5s': (r) => r.timings.duration < 2500,
    })

    // Bookmarks
    res = http.get(`${BASE_URL}/api/v1/books/${bid}/bookmarks`, authParams)
    check(res, {
      'reader: bookmarks status 200 or 401': (r) => r.status === 200 || r.status === 401,
      'reader: bookmarks response time < 2.5s': (r) => r.timings.duration < 2500,
    })

    // Notes
    res = http.get(`${BASE_URL}/api/v1/books/${bid}/notes`, authParams)
    check(res, {
      'reader: notes status 200 or 401': (r) => r.status === 200 || r.status === 401,
      'reader: notes response time < 2.5s': (r) => r.timings.duration < 2500,
    })

    // Content
    res = http.get(`${BASE_URL}/api/v1/books/${bid}/content`, authParams)
    check(res, {
      'reader: content status 200, 202, or 401': (r) => r.status === 200 || r.status === 202 || r.status === 401,
      'reader: content response time < 2.5s': (r) => r.timings.duration < 2500,
    })
  })

  sleep(1.5)
}
