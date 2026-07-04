import React, { useEffect, useRef, useState } from 'react'
import { api } from './api'

const SWIPE_THRESHOLD = 110

export default function Deck({ onMatch }) {
  const [cards, setCards] = useState([])
  const [loading, setLoading] = useState(true)
  const [drained, setDrained] = useState(false)
  const fetching = useRef(false)

  async function refill(existing) {
    if (fetching.current) return
    fetching.current = true
    try {
      const { profiles } = await api.recommendations(10)
      const known = new Set(existing.map((c) => c.id))
      const fresh = profiles.filter((p) => !known.has(p.id))
      if (fresh.length === 0 && existing.length === 0) setDrained(true)
      if (fresh.length > 0) {
        setDrained(false)
        setCards((prev) => {
          const have = new Set(prev.map((c) => c.id))
          return [...prev, ...fresh.filter((p) => !have.has(p.id))]
        })
      }
    } finally {
      fetching.current = false
      setLoading(false)
    }
  }

  useEffect(() => {
    refill([])
  }, [])

  function handleSwiped(card, liked) {
    setCards((prev) => {
      const next = prev.filter((c) => c.id !== card.id)
      if (next.length <= 3) refill(next)
      return next
    })
    api
      .swipe(card.id, liked)
      .then((res) => {
        if (res.matched && !res.duplicate) {
          onMatch({
            type: 'match',
            match_id: res.match?.id,
            with: {
              name: card.name,
              photo_url: card.photo_url,
              id: String(card.id),
            },
          })
        }
      })
      .catch(() => {}) // swipe is retried server-side idempotently
  }

  if (loading) return <div className="deck-empty">Finding people near you…</div>
  if (cards.length === 0)
    return (
      <div className="deck-empty">
        <div className="deck-empty-icon">🌵</div>
        {drained ? "You've seen everyone nearby." : 'Loading…'}
        <button className="primary" onClick={() => refill([])}>
          Refresh
        </button>
      </div>
    )

  // Render up to 3 cards; the last rendered element is the top of the deck.
  const visible = cards.slice(0, 3)
  return (
    <div className="deck">
      {visible
        .map((card, i) => (
          <SwipeCard
            key={card.id}
            card={card}
            depth={i}
            interactive={i === 0}
            onSwiped={handleSwiped}
          />
        ))
        .reverse()}
    </div>
  )
}

function SwipeCard({ card, depth, interactive, onSwiped }) {
  const ref = useRef(null)
  const drag = useRef(null)
  const [leaving, setLeaving] = useState(null)

  function setTransform(dx, dy, animate) {
    const el = ref.current
    if (!el) return
    el.style.transition = animate ? 'transform 0.3s ease, opacity 0.3s ease' : 'none'
    el.style.transform = `translate(${dx}px, ${dy}px) rotate(${dx / 18}deg)`
    const like = el.querySelector('.stamp.like')
    const nope = el.querySelector('.stamp.nope')
    if (like) like.style.opacity = Math.min(Math.max(dx / SWIPE_THRESHOLD, 0), 1)
    if (nope) nope.style.opacity = Math.min(Math.max(-dx / SWIPE_THRESHOLD, 0), 1)
  }

  function fling(liked) {
    if (leaving) return
    setLeaving(liked ? 'like' : 'nope')
    const el = ref.current
    if (el) {
      el.style.transition = 'transform 0.35s ease-in, opacity 0.35s ease-in'
      el.style.transform = `translate(${liked ? 600 : -600}px, -40px) rotate(${liked ? 30 : -30}deg)`
      el.style.opacity = '0'
    }
    setTimeout(() => onSwiped(card, liked), 250)
  }

  function onPointerDown(e) {
    if (!interactive || leaving) return
    // Don't start a drag (and capture the pointer) from the ✕/♥ buttons,
    // or their click events get retargeted to the card and never fire.
    if (e.target.closest('.card-actions')) return
    drag.current = { x: e.clientX, y: e.clientY }
    ref.current?.setPointerCapture(e.pointerId)
  }
  function onPointerMove(e) {
    if (!drag.current || leaving) return
    setTransform(e.clientX - drag.current.x, e.clientY - drag.current.y, false)
  }
  function onPointerUp(e) {
    if (!drag.current || leaving) return
    const dx = e.clientX - drag.current.x
    drag.current = null
    if (dx > SWIPE_THRESHOLD) fling(true)
    else if (dx < -SWIPE_THRESHOLD) fling(false)
    else setTransform(0, 0, true)
  }

  return (
    <div
      ref={ref}
      className={`card depth-${depth}`}
      onPointerDown={onPointerDown}
      onPointerMove={onPointerMove}
      onPointerUp={onPointerUp}
      onPointerCancel={onPointerUp}
    >
      <img src={card.photo_url} alt={card.name} draggable={false} />
      <div className="stamp like">LIKE</div>
      <div className="stamp nope">NOPE</div>
      <div className="card-info">
        <div className="card-title">
          {card.name} <span className="card-age">{card.age}</span>
        </div>
        {card.distance_km != null && (
          <div className="card-distance">📍 {card.distance_km} km away</div>
        )}
        <div className="card-bio">{card.bio}</div>
      </div>
      {interactive && (
        <div className="card-actions">
          <button className="action nope-btn" onClick={() => fling(false)}>
            ✕
          </button>
          <button className="action like-btn" onClick={() => fling(true)}>
            ♥
          </button>
        </div>
      )}
    </div>
  )
}
