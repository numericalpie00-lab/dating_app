import React, { useState } from 'react'
import { api, setToken } from './api'

const GENDERS = [
  ['woman', 'Woman'],
  ['man', 'Man'],
  ['nonbinary', 'Non-binary'],
]
const PREFS = [...GENDERS, ['everyone', 'Everyone']]

export default function Auth({ onAuthed }) {
  const [mode, setMode] = useState('login')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [form, setForm] = useState({
    email: '',
    password: '',
    name: '',
    birthdate: '',
    gender: 'woman',
    pref_gender: 'everyone',
    bio: '',
  })

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value })

  async function submit(e) {
    e.preventDefault()
    setError('')
    setBusy(true)
    try {
      let data
      if (mode === 'login') {
        data = await api.login({ email: form.email, password: form.password })
      } else {
        const payload = { ...form }
        // Use browser location if permitted; fall back to San Francisco so
        // the demo geo feed still works.
        const pos = await new Promise((resolve) =>
          navigator.geolocation
            ? navigator.geolocation.getCurrentPosition(resolve, () => resolve(null), {
                timeout: 3000,
              })
            : resolve(null),
        )
        payload.lat = pos ? pos.coords.latitude : 37.7749
        payload.lng = pos ? pos.coords.longitude : -122.4194
        data = await api.signup(payload)
      }
      setToken(data.token)
      onAuthed(data.user)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="auth-wrap">
      <div className="auth-card">
        <div className="auth-logo">🔥</div>
        <h1>ember</h1>
        <p className="tagline">Swipe. Match. Chat.</p>

        <form onSubmit={submit}>
          {mode === 'signup' && (
            <>
              <input
                placeholder="Your name"
                value={form.name}
                onChange={set('name')}
                required
                maxLength={80}
              />
              <label className="field-label">Birthday</label>
              <input
                type="date"
                value={form.birthdate}
                onChange={set('birthdate')}
                required
              />
              <div className="row">
                <div>
                  <label className="field-label">I am</label>
                  <select value={form.gender} onChange={set('gender')}>
                    {GENDERS.map(([v, l]) => (
                      <option key={v} value={v}>
                        {l}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="field-label">Show me</label>
                  <select value={form.pref_gender} onChange={set('pref_gender')}>
                    {PREFS.map(([v, l]) => (
                      <option key={v} value={v}>
                        {l}
                      </option>
                    ))}
                  </select>
                </div>
              </div>
              <textarea
                placeholder="A short bio…"
                value={form.bio}
                onChange={set('bio')}
                rows={2}
                maxLength={500}
              />
            </>
          )}
          <input
            type="email"
            placeholder="Email"
            value={form.email}
            onChange={set('email')}
            required
          />
          <input
            type="password"
            placeholder="Password (8+ characters)"
            value={form.password}
            onChange={set('password')}
            minLength={8}
            required
          />
          {error && <div className="error">{error}</div>}
          <button className="primary" disabled={busy}>
            {busy ? '…' : mode === 'login' ? 'Log in' : 'Create account'}
          </button>
        </form>

        <button
          className="link"
          onClick={() => {
            setMode(mode === 'login' ? 'signup' : 'login')
            setError('')
          }}
        >
          {mode === 'login'
            ? 'New here? Create an account'
            : 'Already have an account? Log in'}
        </button>
        <p className="hint">
          Demo login: <code>demo@ember.app</code> / <code>password123</code>
        </p>
      </div>
    </div>
  )
}
