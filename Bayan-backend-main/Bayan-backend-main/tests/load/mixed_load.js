// tests/load/mixed_load.js — k6 load test mixing all scenarios
// Usage: k6 run tests/load/mixed_load.js
// Environment: BASE_URL (default http://localhost:8000),
//   TEST_USER_EMAIL, TEST_USER_PASSWORD, BOOK_IDS (comma-separated)

import http from 'k6/http'
import { check, sleep, group } from 'k6'
import { SharedArray } from 'k6/data'
import { randomItem } from 'https://jslib.k6.io/k6-utils/1.4.0/index.js'

const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000'

const keywords = new SharedArray('keywords', function () {
  return ['javascript', 'python', 'machine learning', 'history', 'data structures',
          'algorithms', 'physics', 'chemistry', 'literature', 'philosophy',
          'economics', 'biology', 'calculus', 'linear algebra', 'statistics',
          'computer science', 'engineering', 'medicine', 'art', 'music']
})

const bookIds = new SharedArray('bookIds', function () {
  const raw = (__ENV.BOOK_IDS || '1,2,3,4,5,6,7,8,9,10').split(',').map(Number)
  return raw.length ? raw : [1]
})

const credentials = new SharedArray('credentials', function () {
  return [{ email: __ENV.TEST_USER_EMAIL || 'loadtest@example.com', password: __ENV.TEST_USER_PASSWORD || 'LoadTest123!' }]
})

function loginFlow() {
  const cred = credentials[0]
  const payload = JSON.stringify({ email: cred.email, password: cred.password })
  const params = { headers: { 'Content-Type': 'application/json' } }
  const res = http.post(`${BASE_URL}/api/v1/auth/login`, payload, params)
  check(res, {
    'login: status 200 or 401': (r) => r.status === 200 || r.status === 401,
    'login: response time < 3s': (r) => r.timings.duration < 3000,
  })
  return res.status === 200 ? (JSON.parse(res.body).access_token || null) : null
}

function searchFlow() {
  const q = randomItem(keywords)
  const res = http.get(`${BASE_URL}/api/v1/books/search?q=${encodeURIComponent(q)}&page_size=10`)
  check(res, {
    'search: status 200': (r) => r.status === 200,
    'search: response time < 2s': (r) => r.timings.duration < 2000,
  })
}

function detailFlow() {
  const bid = randomItem(bookIds)
  const res = http.get(`${BASE_URL}/api/v1/books/${bid}`)
  check(res, {
    'detail: status 200 or 404': (r) => r.status === 200 || r.status === 404,
    'detail: response time < 2.5s': (r) => r.timings.duration < 2500,
  })
}

function readerFlow(token) {
  if (!token) return
  const bid = randomItem(bookIds)
  const params = { headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' } }
  const res = http.get(`${BASE_URL}/api/v1/books/${bid}/content`, params)
  check(res, {
    'reader: content status 200, 202, or 401': (r) => r.status === 200 || r.status === 202 || r.status === 401,
    'reader: content response time < 2.5s': (r) => r.timings.duration < 2500,
  })
}

function downloadFlow(token) {
  const bid = randomItem(bookIds)
  const params = { headers: { 'Authorization': `Bearer ${token}`, 'Content-Type': 'application/json' } }
  const res = http.get(`${BASE_URL}/api/v1/books/${bid}/download`, params)
  check(res, {
    'download: status 200 or 404': (r) => r.status === 200 || r.status === 404,
    'download: response time < 2.5s': (r) => r.timings.duration < 2500,
  })
}

export const options = {
  stages: [
    { duration: '30s', target: 30 },
    { duration: '1m', target: 30 },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<3000'],
    http_req_failed: ['rate<0.15'],
  },
}

export default function () {
  // Weighted mix of scenarios per VU iteration
  const roll = Math.random()

  if (roll < 0.15) {
    // 15% auth-only
    group('auth', function () { loginFlow() })
  } else if (roll < 0.40) {
    // 25% search-only
    group('search', function () { searchFlow() })
  } else if (roll < 0.55) {
    // 15% detail-only
    group('detail', function () { detailFlow() })
  } else if (roll < 0.70) {
    // 15% authenticated download
    group('download', function () {
      const token = loginFlow()
      downloadFlow(token)
    })
  } else {
    // 30% authenticated reader flow: login + reader endpoint
    group('auth+reader', function () {
      const token = loginFlow()
      readerFlow(token)
    })
  }

  sleep(1)
}
