import { useCallback, useEffect, useState } from 'react'
import {
  api,
  type AuditEvent,
  type Me,
  type SessionInfo,
  type UsbPolicy,
  type UsbRule,
  type VmInfo,
} from './api'
import SpiceViewer from './components/SpiceViewer'
import VncViewer from './components/VncViewer'

const EMPTY_RULE: UsbRule = {
  class: '-1',
  vendor: '-1',
  product: '-1',
  version: '-1',
  allow: 'no',
}

export default function App() {
  const [me, setMe] = useState<Me | null>(null)
  const [booting, setBooting] = useState(true)
  const [error, setError] = useState('')

  const [vms, setVms] = useState<VmInfo[]>([])
  const [policy, setPolicy] = useState<UsbPolicy | null>(null)
  const [rules, setRules] = useState<UsbRule[]>([])
  const [autoshare, setAutoshare] = useState(false)
  const [policyDirty, setPolicyDirty] = useState(false)
  const [savedTip, setSavedTip] = useState('')

  const [vm, setVm] = useState('vb-desktop-01')
  const [protocol, setProtocol] = useState<'spice' | 'vnc'>('spice')
  const [session, setSession] = useState<SessionInfo | null>(null)
  const [viewerStatus, setViewerStatus] = useState('')
  const [snapshots, setSnapshots] = useState<{ name: string; created_at: string }[]>([])
  const [snapName, setSnapName] = useState('')
  const [audit, setAudit] = useState<AuditEvent[]>([])

  const refresh = useCallback(async () => {
    try {
      const [vmList, pol, aud] = await Promise.all([
        api.vms().catch(() => [] as VmInfo[]),
        api.policy().catch(() => null),
        api.audit().catch(() => [] as AuditEvent[]),
      ])
      setVms(vmList)
      if (pol) {
        setPolicy(pol)
        if (!policyDirty) {
          setRules(pol.rules)
          setAutoshare(pol.autoshare)
        }
      }
      setAudit(aud)
      for (const v of vmList) {
        if (v.name === vm && v.state === 'running') {
          api.snapshots(vm).then(setSnapshots).catch(() => undefined)
          break
        }
      }
    } catch (e) {
      console.error(e)
    }
  }, [vm, policyDirty])

  useEffect(() => {
    api
      .me()
      .then(setMe)
      .catch(() => setMe(null))
      .finally(() => setBooting(false))
  }, [])

  useEffect(() => {
    if (!me) return
    refresh()
    const es = new EventSource('/api/events')
    es.onmessage = ev => {
      try {
        const data = JSON.parse(ev.data) as AuditEvent
        setAudit(prev => [data, ...prev].slice(0, 60))
      } catch {
        /* ignore */
      }
    }
    return () => es.close()
  }, [me, refresh])

  if (booting) return <div className="p-10 text-sm text-slate-500">加载中…</div>
  if (!me) return <Login onLogin={setMe} />

  const editRule = (idx: number, patch: Partial<UsbRule>) => {
    setRules(prev => prev.map((r, i) => (i === idx ? { ...r, ...patch } : r)))
    setPolicyDirty(true)
    setSavedTip('')
  }

  const savePolicy = async () => {
    try {
      const updated = await api.savePolicy(rules, autoshare)
      setPolicy(updated)
      setRules(updated.rules)
      setPolicyDirty(false)
      setSavedTip('已保存，下次连接生效')
      setError('')
    } catch (e) {
      setError(String(e))
    }
  }

  const connect = async () => {
    try {
      setViewerStatus('')
      const s = await api.createSession(vm, protocol)
      setSession(s)
      setError('')
    } catch (e) {
      setError(String(e))
    }
  }

  const kill = async () => {
    if (!session) return
    await api.killSession(session.id)
    setSession({ ...session, state: 'DISCONNECTED' })
  }

  const createSnap = async () => {
    if (!snapName.trim()) return
    try {
      await api.createSnapshot(vm, snapName.trim())
      setSnapName('')
      setSnapshots(await api.snapshots(vm))
      setError('')
    } catch (e) {
      setError(String(e))
    }
  }

  const revertSnap = async (name: string) => {
    try {
      await api.revertSnapshot(vm, name)
      setError('')
      refresh()
    } catch (e) {
      setError(String(e))
    }
  }

  return (
    <div className="mx-auto max-w-[1400px] p-4">
      <header className="mb-4 flex flex-wrap items-center gap-3">
        <h1 className="text-lg font-semibold tracking-tight">VirtBridge</h1>
        <span className="text-xs text-slate-500">桌面连接控制台</span>
        <div className="ml-auto flex items-center gap-2 text-xs">
          <span className="badge bg-slate-100 text-slate-700">{me.username}</span>
          <span className="badge bg-slate-900 text-white">{me.role}</span>
          <button className="btn" onClick={() => api.logout().then(() => setMe(null))}>
            退出
          </button>
        </div>
      </header>

      {error && (
        <div className="mb-3 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700">
          {error}
        </div>
      )}

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[240px_1fr_340px]">
        {/* 左栏：资产与快照 */}
        <section className="space-y-4">
          <div className="card p-3">
            <h2 className="mb-2 text-sm font-semibold">资产</h2>
            <ul className="space-y-1 text-sm">
              {vms.length === 0 && <li className="text-xs text-slate-400">未发现虚拟机</li>}
              {vms.map(v => (
                <li
                  key={v.name}
                  onClick={() => setVm(v.name)}
                  className={`cursor-pointer rounded-md px-2 py-1.5 ${
                    vm === v.name ? 'bg-slate-900 text-white' : 'hover:bg-slate-100'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="truncate">{v.name}</span>
                    <span
                      className={`badge ${
                        v.state === 'running'
                          ? 'bg-emerald-100 text-emerald-700'
                          : 'bg-slate-200 text-slate-600'
                      }`}
                    >
                      {v.state}
                    </span>
                  </div>
                  <div className="mt-0.5 text-[11px] opacity-70">
                    {v.vcpus}vCPU · {v.mem_mib}MiB · redirdev {v.redirdev}
                  </div>
                </li>
              ))}
            </ul>
          </div>

          <div className="card p-3">
            <h2 className="mb-2 text-sm font-semibold">快照 / {vm}</h2>
            <div className="mb-2 flex gap-2">
              <input
                className="input"
                placeholder="snap-before-usb"
                value={snapName}
                onChange={e => setSnapName(e.target.value)}
              />
              <button className="btn-primary" onClick={createSnap}>
                创建
              </button>
            </div>
            <ul className="space-y-1 text-xs">
              {snapshots.length === 0 && <li className="text-slate-400">暂无快照</li>}
              {snapshots.map(s => (
                <li key={s.name} className="flex items-center justify-between gap-2">
                  <span className="truncate font-mono">{s.name}</span>
                  <button className="btn px-2 py-0.5 text-xs" onClick={() => revertSnap(s.name)}>
                    回滚
                  </button>
                </li>
              ))}
            </ul>
          </div>
        </section>

        {/* 中栏：桌面 */}
        <section className="card overflow-hidden">
          <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 p-3">
            <span className="text-sm font-medium">{vm}</span>
            <div className="ml-auto flex items-center gap-2">
              <select
                className="input w-28"
                value={protocol}
                onChange={e => setProtocol(e.target.value as 'spice' | 'vnc')}
              >
                <option value="spice">SPICE</option>
                <option value="vnc">VNC</option>
              </select>
              <button className="btn-primary" onClick={connect}>
                连接
              </button>
              {session && (
                <button className="btn" onClick={kill}>
                  强制断开
                </button>
              )}
              {session && protocol === 'spice' && (
                <a className="btn" href={api.vvUrl(session.id)} download>
                  原生客户端 .vv
                </a>
              )}
            </div>
          </div>

          {session && session.ws_url && session.state !== 'DISCONNECTED' ? (
            protocol === 'spice' ? (
              <SpiceViewer wsPath={session.ws_url} onStatus={setViewerStatus} />
            ) : (
              <VncViewer wsPath={session.ws_url} onStatus={setViewerStatus} />
            )
          ) : (
            <div className="flex h-[480px] items-center justify-center bg-slate-950 text-sm text-slate-400">
              未连接。选择协议后点击「连接」。
            </div>
          )}

          <div className="flex items-center gap-3 border-t border-slate-200 p-2 text-xs text-slate-500">
            <span>会话状态：{session?.state ?? '—'}</span>
            <span>画面：{viewerStatus || '—'}</span>
            <span>通道就绪：{session?.channel_ready ? '是' : '否'}</span>
            <span>USB：{session?.usb_ready ? '是' : '否'}</span>
            <span>Agent：{session?.agent_alive ? '是' : '否'}</span>
          </div>
        </section>

        {/* 右栏：策略 + 审计 */}
        <section className="space-y-4">
          <div className="card p-3">
            <h2 className="mb-2 text-sm font-semibold">USB 重定向策略</h2>
            <div className="space-y-2 text-xs">
              {rules.map((r, i) => (
                <div key={i} className="grid grid-cols-6 gap-1">
                  {(['class', 'vendor', 'product', 'version'] as const).map(f => (
                    <input
                      key={f}
                      className="input px-1.5 py-1 text-xs"
                      title={f}
                      value={r[f]}
                      disabled={me.role !== 'admin'}
                      onChange={e => editRule(i, { [f]: e.target.value })}
                    />
                  ))}
                  <select
                    className="input px-1 py-1 text-xs"
                    value={r.allow}
                    disabled={me.role !== 'admin'}
                    onChange={e => editRule(i, { allow: e.target.value as 'yes' | 'no' })}
                  >
                    <option value="yes">允许</option>
                    <option value="no">拒绝</option>
                  </select>
                  <button
                    className="btn px-1 py-1 text-xs"
                    disabled={me.role !== 'admin'}
                    onClick={() => {
                      setRules(prev => prev.filter((_, idx) => idx !== i))
                      setPolicyDirty(true)
                    }}
                  >
                    删
                  </button>
                </div>
              ))}
              <div className="flex items-center gap-2">
                <button
                  className="btn"
                  disabled={me.role !== 'admin'}
                  onClick={() => {
                    setRules(prev => [...prev, { ...EMPTY_RULE, allow: 'yes' }])
                    setPolicyDirty(true)
                  }}
                >
                  添加规则
                </button>
                <label className="flex items-center gap-1">
                  <input
                    type="checkbox"
                    checked={autoshare}
                    disabled={me.role !== 'admin'}
                    onChange={e => {
                      setAutoshare(e.target.checked)
                      setPolicyDirty(true)
                    }}
                  />
                  自动共享
                </label>
                <button
                  className="btn-primary ml-auto"
                  disabled={me.role !== 'admin' || !policyDirty}
                  onClick={savePolicy}
                >
                  保存
                </button>
              </div>
              {savedTip && <p className="text-emerald-600">{savedTip}</p>}
              {policy && (
                <details className="rounded-md bg-slate-50 p-2">
                  <summary className="cursor-pointer text-slate-600">生成的 redirfilter / usb-filter</summary>
                  <pre className="mt-1 overflow-x-auto text-[10px] leading-relaxed text-slate-700">
                    {policy.redirfilter_xml}
                    {'\n\n'}
                    {policy.vv_usb_filter}
                  </pre>
                </details>
              )}
            </div>
          </div>

          <div className="card p-3">
            <h2 className="mb-2 text-sm font-semibold">审计流</h2>
            <ul className="max-h-64 space-y-1 overflow-y-auto text-[11px]">
              {audit.map(a => (
                <li key={a.id} className="flex gap-2">
                  <span className="text-slate-400">{a.ts.slice(11, 19)}</span>
                  <span className={a.result === 'ok' ? 'text-slate-700' : 'text-red-600'}>
                    {a.action}
                  </span>
                  <span className="truncate text-slate-500">{a.target}</span>
                </li>
              ))}
            </ul>
          </div>
        </section>
      </div>
    </div>
  )
}

function Login({ onLogin }: { onLogin: (me: Me) => void }) {
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [err, setErr] = useState('')

  const submit = async (e: React.FormEvent) => {
    e.preventDefault()
    try {
      const me = await api.login(username, password)
      onLogin(me)
    } catch {
      setErr('用户名或密码错误')
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center p-4">
      <form onSubmit={submit} className="card w-full max-w-sm space-y-3 p-6">
        <h1 className="text-lg font-semibold">VirtBridge</h1>
        <p className="text-xs text-slate-500">桌面连接控制台 · 登录</p>
        <input
          className="input"
          placeholder="用户名"
          value={username}
          onChange={e => setUsername(e.target.value)}
        />
        <input
          className="input"
          type="password"
          placeholder="密码"
          value={password}
          onChange={e => setPassword(e.target.value)}
        />
        {err && <p className="text-xs text-red-600">{err}</p>}
        <button className="btn-primary w-full" type="submit">
          登录
        </button>
      </form>
    </div>
  )
}
