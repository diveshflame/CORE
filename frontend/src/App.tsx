import { useEffect, useState } from 'react'

type ConnectionStatus = 'checking' | 'connected' | 'unreachable'

function App() {
  const [status, setStatus] = useState<ConnectionStatus>('checking')

  useEffect(() => {
    let cancelled = false

    fetch('/api/health')
      .then((res) => {
        if (!res.ok) {
          throw new Error(`HTTP ${res.status}`)
        }
        return res.json()
      })
      .then((data: { status?: string }) => {
        if (!cancelled) {
          setStatus(data.status === 'ok' ? 'connected' : 'unreachable')
        }
      })
      .catch(() => {
        if (!cancelled) {
          setStatus('unreachable')
        }
      })

    return () => {
      cancelled = true
    }
  }, [])

  return (
    <main style={{ fontFamily: 'system-ui, sans-serif', padding: '2rem' }}>
      <h1>C.O.R.E.</h1>
      <p>Contextual Operations &amp; Recovery Engine</p>
      <p>
        {status === 'checking' && 'Checking backend...'}
        {status === 'connected' && 'Backend connected'}
        {status === 'unreachable' && 'Backend unreachable'}
      </p>
    </main>
  )
}

export default App
