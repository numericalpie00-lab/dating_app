import React from 'react'

export default function MatchModal({ data, onClose, onChat }) {
  const other = data.with || {}
  return (
    <div className="modal-backdrop" onClick={onClose}>
      <div className="match-modal" onClick={(e) => e.stopPropagation()}>
        <div className="match-title">It's a match! 🔥</div>
        {other.photo_url && (
          <img className="match-photo" src={other.photo_url} alt={other.name} />
        )}
        <p>
          You and <strong>{other.name || 'someone'}</strong> liked each other.
        </p>
        <button className="primary" onClick={onChat}>
          Send a message
        </button>
        <button className="link" onClick={onClose}>
          Keep swiping
        </button>
      </div>
    </div>
  )
}
