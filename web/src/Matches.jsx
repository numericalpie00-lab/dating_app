import React, { useEffect, useRef, useState } from 'react'
import { api } from './api'

export default function Matches({ me, incoming }) {
  const [matches, setMatches] = useState([])
  const [active, setActive] = useState(null)
  const [messages, setMessages] = useState([])
  const [draft, setDraft] = useState('')
  const bottomRef = useRef(null)
  const activeRef = useRef(null)
  activeRef.current = active

  useEffect(() => {
    api.matches().then((d) => setMatches(d.matches))
  }, [])

  // Live events: append to the open conversation, refresh the sidebar.
  useEffect(() => {
    if (!incoming) return
    const { event } = incoming
    if (event.type === 'message') {
      const m = event.message
      if (activeRef.current && m.match_id === activeRef.current.id) {
        setMessages((prev) =>
          prev.some((x) => x.id === m.id) ? prev : [...prev, m],
        )
      }
      api.matches().then((d) => setMatches(d.matches))
    } else if (event.type === 'match') {
      api.matches().then((d) => setMatches(d.matches))
    }
  }, [incoming])

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages])

  async function openChat(match) {
    setActive(match)
    const d = await api.messages(match.id)
    setMessages(d.messages)
  }

  async function send(e) {
    e.preventDefault()
    const body = draft.trim()
    if (!body || !active) return
    setDraft('')
    const msg = await api.sendMessage(active.id, body)
    setMessages((prev) => [...prev, { ...msg, match_id: active.id }])
    api.matches().then((d) => setMatches(d.matches))
  }

  if (matches.length === 0)
    return (
      <div className="deck-empty">
        <div className="deck-empty-icon">💌</div>
        No matches yet — keep swiping!
      </div>
    )

  return (
    <div className="matches-layout">
      <aside className={`match-list ${active ? 'collapsed' : ''}`}>
        {matches.map((m) => (
          <button
            key={m.id}
            className={`match-row ${active?.id === m.id ? 'selected' : ''}`}
            onClick={() => openChat(m)}
          >
            <img src={m.other.photo_url} alt="" />
            <div className="match-row-text">
              <div className="match-row-name">{m.other.name}</div>
              <div className="match-row-preview">
                {m.last_message
                  ? (m.last_sender_id === me.id ? 'You: ' : '') + m.last_message
                  : 'Say hi! 👋'}
              </div>
            </div>
          </button>
        ))}
      </aside>

      {active ? (
        <section className="chat">
          <div className="chat-head">
            <button className="back" onClick={() => setActive(null)}>
              ←
            </button>
            <img src={active.other.photo_url} alt="" />
            <div>
              <div className="chat-name">{active.other.name}</div>
              <div className="chat-bio">{active.other.bio}</div>
            </div>
          </div>
          <div className="chat-scroll">
            {messages.map((m) => (
              <div
                key={m.id}
                className={`bubble ${m.sender_id === me.id ? 'mine' : 'theirs'}`}
              >
                {m.body}
              </div>
            ))}
            <div ref={bottomRef} />
          </div>
          <form className="chat-input" onSubmit={send}>
            <input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              placeholder={`Message ${active.other.name}…`}
              maxLength={2000}
            />
            <button className="primary" disabled={!draft.trim()}>
              Send
            </button>
          </form>
        </section>
      ) : (
        <section className="chat chat-placeholder">
          <div>Select a match to start chatting 💬</div>
        </section>
      )}
    </div>
  )
}
