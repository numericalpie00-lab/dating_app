let token = localStorage.getItem('ember_token') || null

export function setToken(t) {
  token = t
  if (t) localStorage.setItem('ember_token', t)
  else localStorage.removeItem('ember_token')
}

export function getToken() {
  return token
}

async function request(method, path, body) {
  const res = await fetch(path, {
    method,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (res.status === 401 && token) {
    setToken(null)
    window.location.reload()
    return
  }
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = data.detail
    const msg = Array.isArray(detail)
      ? detail.map((d) => d.msg).join('; ')
      : detail || `Request failed (${res.status})`
    throw new Error(msg)
  }
  return data
}

export const api = {
  signup: (payload) => request('POST', '/api/auth/signup', payload),
  login: (payload) => request('POST', '/api/auth/login', payload),
  me: () => request('GET', '/api/me'),
  updateMe: (patch) => request('PATCH', '/api/me', patch),
  recommendations: (limit = 10) =>
    request('GET', `/api/recommendations?limit=${limit}`),
  swipe: (targetId, liked) =>
    request('POST', '/api/swipes', { target_id: targetId, liked }),
  matches: () => request('GET', '/api/matches'),
  messages: (matchId) => request('GET', `/api/matches/${matchId}/messages`),
  sendMessage: (matchId, body) =>
    request('POST', `/api/matches/${matchId}/messages`, { body }),
}
