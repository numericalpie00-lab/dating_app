import { useEffect, useRef } from 'react'
import { getToken } from './api'

// Single app-wide socket with auto-reconnect; components subscribe to events.
export function useEvents(onEvent, userId) {
  const handler = useRef(onEvent)
  handler.current = onEvent

  useEffect(() => {
    if (!userId) return
    let ws
    let alive = true
    let retry = 500

    function connect() {
      const token = getToken()
      if (!token || !alive) return
      const proto = window.location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${proto}://${window.location.host}/ws?token=${token}`)
      ws.onmessage = (e) => {
        try {
          handler.current(JSON.parse(e.data))
        } catch {
          /* ignore malformed frames */
        }
      }
      ws.onopen = () => {
        retry = 500
      }
      ws.onclose = () => {
        if (alive) setTimeout(connect, (retry = Math.min(retry * 2, 10000)))
      }
    }

    connect()
    const ping = setInterval(() => {
      if (ws?.readyState === WebSocket.OPEN) ws.send('ping')
    }, 25000)

    return () => {
      alive = false
      clearInterval(ping)
      ws?.close()
    }
  }, [userId])
}
