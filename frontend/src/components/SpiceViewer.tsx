import { useEffect, useRef } from 'react'
import { SpiceMainConn } from '@spice-project/spice-html5/src/main.js'

type Props = {
  wsPath: string
  password?: string
  screenId?: string
  onStatus?: (s: string) => void
}

export default function SpiceViewer({
  wsPath,
  password,
  screenId = 'vb-spice-screen',
  onStatus,
}: Props) {
  const connRef = useRef<any>(null)

  useEffect(() => {
    const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${wsPath}`
    try {
      const conn = new SpiceMainConn({
        uri: url,
        screen_id: screenId,
        password: password || '',
        onerror: (e: unknown) => onStatus?.(`error: ${String(e)}`),
        onsuccess: () => onStatus?.('connected'),
        onagent: () => onStatus?.('agent-ready'),
      })
      connRef.current = conn
    } catch (e) {
      onStatus?.(`error: ${String(e)}`)
    }
    return () => {
      try {
        connRef.current?.stop()
      } catch {
        /* ignore */
      }
      connRef.current = null
    }
  }, [wsPath, password, screenId])

  return (
    <div className="h-[480px] w-full overflow-hidden bg-slate-950">
      <div id={screenId} className="h-full w-full" />
    </div>
  )
}
