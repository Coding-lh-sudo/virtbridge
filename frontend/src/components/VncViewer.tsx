import { useEffect, useRef } from 'react'
import RFB from '@novnc/novnc'

type Props = {
  wsPath: string
  password?: string
  viewOnly?: boolean
  onStatus?: (s: string) => void
}

export default function VncViewer({ wsPath, password, viewOnly, onStatus }: Props) {
  const holder = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!holder.current) return
    const url = `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${wsPath}`
    const rfb = new RFB(holder.current, url, {
      credentials: password ? { password } : undefined,
    })
    rfb.viewOnly = Boolean(viewOnly)
    rfb.scaleViewport = true
    rfb.addEventListener('connect', () => onStatus?.('connected'))
    rfb.addEventListener('disconnect', () => onStatus?.('disconnected'))
    rfb.addEventListener('securityfailure', () => onStatus?.('auth-failed'))
    return () => {
      try {
        rfb.disconnect()
      } catch {
        /* ignore */
      }
    }
  }, [wsPath, password, viewOnly])

  return <div ref={holder} className="h-[480px] w-full bg-slate-950" />
}
