import React, { useCallback, useEffect, useState } from 'react'
import { api, getToken, setToken } from './api'
import { useEvents } from './ws'
import Auth from './Auth'
import Deck from './Deck'
import Matches from './Matches'
import Profile from './Profile'
import MatchModal from './MatchModal'

export default function App() {
  const [user, setUser] = useState(null)
  const [booting, setBooting] = useState(!!getToken())
  const [tab, setTab] = useState('deck')
  const [matchPopup, setMatchPopup] = useState(null)
  const [incoming, setIncoming] = useState(null) // last ws event for children
  const [unread, setUnread] = useState(0)

  useEffect(() => {
    if (!getToken()) return
    api
      .me()
      .then(setUser)
      .catch(() => setToken(null))
      .finally(() => setBooting(false))
  }, [])

  const onEvent = useCallback(
    (event) => {
      setIncoming({ event, at: Date.now() })
      if (event.type === 'match') {
        setMatchPopup(event)
      } else if (event.type === 'message' && tab !== 'matches') {
        setUnread((n) => n + 1)
      }
    },
    [tab],
  )
  useEvents(onEvent, user?.id)

  if (booting) return <div className="boot">🔥</div>
  if (!user) return <Auth onAuthed={setUser} />

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <span className="brand-flame">🔥</span> ember
        </div>
        <nav>
          <button
            className={tab === 'deck' ? 'active' : ''}
            onClick={() => setTab('deck')}
            title="Swipe"
          >
            🃏
          </button>
          <button
            className={tab === 'matches' ? 'active' : ''}
            onClick={() => {
              setTab('matches')
              setUnread(0)
            }}
            title="Matches"
          >
            💬{unread > 0 && <span className="badge">{unread}</span>}
          </button>
          <button
            className={tab === 'profile' ? 'active' : ''}
            onClick={() => setTab('profile')}
            title="Profile"
          >
            👤
          </button>
        </nav>
      </header>

      <main className="content">
        {tab === 'deck' && <Deck onMatch={setMatchPopup} />}
        {tab === 'matches' && <Matches me={user} incoming={incoming} />}
        {tab === 'profile' && (
          <Profile
            user={user}
            onSaved={setUser}
            onLogout={() => {
              setToken(null)
              setUser(null)
            }}
          />
        )}
      </main>

      {matchPopup && (
        <MatchModal
          data={matchPopup}
          onClose={() => setMatchPopup(null)}
          onChat={() => {
            setMatchPopup(null)
            setTab('matches')
          }}
        />
      )}
    </div>
  )
}
