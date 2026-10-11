// tests/load/search_load.js — k6 load test for book search endpoint
// Usage: k6 run tests/load/search_load.js
// Requires: k6 installed (https://k6.io/)
// Environment: BASE_URL (default http://localhost:8000)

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

const categories = new SharedArray('categories', function () {
  return [1, 2, 3, 5, 8, 13, 21]
})

const sortOptions = ['relevance', 'newest', 'views', 'downloads']

export const options = {
  stages: [
    { duration: '30s', target: 20 },
    { duration: '1m', target: 20 },
    { duration: '30s', target: 0 },
  ],
  thresholds: {
    http_req_duration: ['p(95)<2000'],
    http_req_failed: ['rate<0.1'],
  },
}

function textSearch() {
  const q = randomItem(keywords)
  const res = http.get(`${BASE_URL}/api/v1/books/search?q=${encodeURIComponent(q)}`)
  check(res, {
    'text-search: status is 200': (r) => r.status === 200,
    'text-search: response time < 2s': (r) => r.timings.duration < 2000,
    'text-search: valid JSON': (r) => {
      try { JSON.parse(r.body); return true } catch { return false }
    },
  })
}

function categorySearch() {
  const catId = randomItem(categories)
  const sort = randomItem(sortOptions)
  const res = http.get(`${BASE_URL}/api/v1/books/search?category_id=${catId}&sort=${sort}&page_size=10`)
  check(res, {
    'category-search: status is 200': (r) => r.status === 200,
    'category-search: response time < 2s': (r) => r.timings.duration < 2000,
  })
}

function filteredSearch() {
  const q = randomItem(keywords)
  const catId = randomItem(categories)
  const sort = randomItem(sortOptions)
  const res = http.get(
    `${BASE_URL}/api/v1/books/search?q=${encodeURIComponent(q)}&category_id=${catId}&sort=${sort}&page=1&page_size=5`
  )
  check(res, {
    'filtered-search: status is 200': (r) => r.status === 200,
    'filtered-search: response time < 2s': (r) => r.timings.duration < 2000,
  })
}

function emptySearch() {
  const res = http.get(`${BASE_URL}/api/v1/books/search?q=zzzzzzzznonexistent999999`)
  check(res, {
    'empty-search: status is 200': (r) => r.status === 200,
    'empty-search: returns 0 results': (r) => {
      try { const b = JSON.parse(r.body); return b.total === 0 } catch { return false }
    },
  })
}

export default function () {
  group('text search', function () { textSearch() })
  group('category search', function () { categorySearch() })
  group('filtered search', function () { filteredSearch() })
  if (Math.random() < 0.2) {
    group('empty search', function () { emptySearch() })
  }
  sleep(1)
}
