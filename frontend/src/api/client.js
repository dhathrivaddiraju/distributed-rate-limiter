const BASE = '/api/v1'

async function request(path, options = {}) {
  const res = await fetch(`${BASE}${path}`, {
    headers: {
      'Content-Type': 'application/json',
      ...(options.headers || {}),
    },
    ...options,
  })
  if (res.status === 204) return null
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    throw new Error(data.detail || data.message || `HTTP ${res.status}`)
  }
  return data
}

export const api = {
  getOverview: () => request('/metrics/overview'),
  getTimeseries: (points = 24) => request(`/metrics/timeseries?points=${points}`),
  getTenantMetrics: () => request('/metrics/tenants'),
  getTopOffenders: (limit = 10) => request(`/metrics/top-offenders?limit=${limit}`),
  getBreaches: (limit = 50, tenantId = '') =>
    request(`/metrics/breaches?limit=${limit}${tenantId ? `&tenant_id=${tenantId}` : ''}`),
  toggleLimiter: (enabled) =>
    request('/metrics/limiter-toggle', {
      method: 'POST',
      body: JSON.stringify({ enabled }),
    }),
  resetMetrics: () => request('/metrics/reset', { method: 'POST' }),
  simulateTraffic: (apiKey, count = 30, endpoint = '/api/v1/gateway/ping') =>
    request('/metrics/simulate', {
      method: 'POST',
      body: JSON.stringify({ api_key: apiKey, count, endpoint }),
    }),

  // Tenants & Rules
  getTenants: () => request('/tenants'),
  createTenant: (payload) =>
    request('/tenants', { method: 'POST', body: JSON.stringify(payload) }),
  updateTenant: (id, payload) =>
    request(`/tenants/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  rotateTenantKey: (id) => request(`/tenants/${id}/rotate-key`, { method: 'POST' }),
  deleteTenant: (id) => request(`/tenants/${id}`, { method: 'DELETE' }),

  createRule: (payload) =>
    request('/rules', { method: 'POST', body: JSON.stringify(payload) }),
  updateRule: (id, payload) =>
    request(`/rules/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteRule: (id) => request(`/rules/${id}`, { method: 'DELETE' }),

  // Alerts
  getAlertRules: () => request('/alerts/rules'),
  createAlertRule: (payload) =>
    request('/alerts/rules', { method: 'POST', body: JSON.stringify(payload) }),
  deleteAlertRule: (id) => request(`/alerts/rules/${id}`, { method: 'DELETE' }),
  getAlertEvents: (status = '') =>
    request(`/alerts/events${status ? `?status=${status}` : ''}`),
  acknowledgeAlert: (id) => request(`/alerts/events/${id}/acknowledge`, { method: 'POST' }),
  resolveAlert: (id) => request(`/alerts/events/${id}/resolve`, { method: 'POST' }),

  // Single live gateway call for header inspection
  probeGateway: async (apiKey, endpoint = '/api/v1/gateway/ping') => {
    const res = await fetch(endpoint, {
      method: endpoint.endsWith('/infer') || endpoint.endsWith('/orders') ? 'POST' : 'GET',
      headers: {
        'Content-Type': 'application/json',
        'X-API-Key': apiKey,
      },
      ...(endpoint.endsWith('/infer')
        ? { body: JSON.stringify({ prompt: 'Rate limit probe', max_tokens: 64 }) }
        : {}),
    })
    const body = await res.json().catch(() => ({}))
    return {
      status: res.status,
      headers: {
        limit: res.headers.get('x-ratelimit-limit'),
        remaining: res.headers.get('x-ratelimit-remaining'),
        reset: res.headers.get('x-ratelimit-reset'),
        algorithm: res.headers.get('x-ratelimit-algorithm'),
        statusLabel: res.headers.get('x-ratelimit-status'),
        overheadMs: res.headers.get('x-ratelimit-overhead-ms'),
        retryAfter: res.headers.get('retry-after'),
      },
      body,
    }
  },
}
