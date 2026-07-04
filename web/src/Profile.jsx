import React, { useState } from 'react'
import { api } from './api'

const PREFS = [
  ['woman', 'Women'],
  ['man', 'Men'],
  ['nonbinary', 'Non-binary people'],
  ['everyone', 'Everyone'],
]

export default function Profile({ user, onSaved, onLogout }) {
  const [form, setForm] = useState({
    name: user.name,
    bio: user.bio,
    pref_gender: user.pref_gender,
    pref_min_age: user.pref_min_age,
    pref_max_age: user.pref_max_age,
    pref_radius_km: user.pref_radius_km,
  })
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState('')

  const set = (k, num) => (e) =>
    setForm({ ...form, [k]: num ? Number(e.target.value) : e.target.value })

  async function save(e) {
    e.preventDefault()
    setError('')
    try {
      const updated = await api.updateMe(form)
      onSaved(updated)
      setSaved(true)
      setTimeout(() => setSaved(false), 1500)
    } catch (err) {
      setError(err.message)
    }
  }

  return (
    <div className="profile">
      <img className="profile-photo" src={user.photo_url} alt={user.name} />
      <form onSubmit={save}>
        <label className="field-label">Name</label>
        <input value={form.name} onChange={set('name')} maxLength={80} required />

        <label className="field-label">Bio</label>
        <textarea value={form.bio} onChange={set('bio')} rows={3} maxLength={500} />

        <label className="field-label">Show me</label>
        <select value={form.pref_gender} onChange={set('pref_gender')}>
          {PREFS.map(([v, l]) => (
            <option key={v} value={v}>
              {l}
            </option>
          ))}
        </select>

        <div className="row">
          <div>
            <label className="field-label">Age {form.pref_min_age}–{form.pref_max_age}</label>
            <input
              type="range"
              min="18"
              max="99"
              value={form.pref_min_age}
              onChange={set('pref_min_age', true)}
            />
            <input
              type="range"
              min="18"
              max="99"
              value={form.pref_max_age}
              onChange={set('pref_max_age', true)}
            />
          </div>
          <div>
            <label className="field-label">
              Within {form.pref_radius_km} km
            </label>
            <input
              type="range"
              min="1"
              max="500"
              value={form.pref_radius_km}
              onChange={set('pref_radius_km', true)}
            />
          </div>
        </div>

        {error && <div className="error">{error}</div>}
        <button className="primary">{saved ? 'Saved ✓' : 'Save'}</button>
      </form>
      <button className="link danger" onClick={onLogout}>
        Log out
      </button>
    </div>
  )
}
