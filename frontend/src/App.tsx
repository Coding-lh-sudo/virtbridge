import { useCallback, useEffect, useRef, useState } from 'react'
import {
  api,
  type AuditEvent,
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

type Snap = { name: string; parent?: string | null; created_at: string }

export default function App() {
  const [vms, setVms] = useState<VmInfo[]>([])
  const [vm, setVm] = useState('vb-desktop-01')
  const [protocol, setProtocol] = useState<'spice' | 'vnc'>('spice')
  const [session, setSession] = useState<SessionInfo | null>(null)
  const [viewerStatus, setViewerStatus] = useState('')
  const [connecting, setConnecting] = useState(false)
  const [error, setError] = useState('')

  const [policy, setPolicy] = useState<UsbPolicy | null>(null)
  const [rules, setRules] = useState<UsbRule[]>([])
  const [autoshare, setAutoshare] = useState(false)
  const [policyDirty, setPolicyDirty] = useState(false)
  const [savedTip, setSavedTip] = useState('')

  const [snapshots, setSnapshots] = useState<Snap[]>([])
  const [snapName, setSnapName] = useState('')
  const [audit, setAudit] = useState<AuditEvent[]>([])
  const autoConnected = useRef(false)

  const currentVm = vms.find(v => v.name === vm)

  const refresh = useCallback(async () => {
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
    if (vmList.some(v => v.name === vm && v.state === 'running')) {
      api.snapshots(vm).then(setSnapshots).catch(() => undefined)
    }
  }, [vm, policyDirty])

  const connect = useCallback(
    async (targetVm: string, proto: 'spice' | 'vnc') => {
      setConnecting(true)
      setViewerStatus('negotiating')
      try {
        const s = await api.createSession(targetVm, proto)
        setSession(s)
        setError('')
      } catch (e) {
        setError(String(e))
        setViewerStatus('error')
      } finally {
        setConnecting(false)
      }
    },
    [],
  )

  const disconnect = async () => {
    if (session) {
      await api.killSession(session.id).catch(() => undefined)
    }
    setSession(null)
    setViewerStatus('')
  }

  useEffect(() => {
    refresh()
    const es = new EventSource('/api/events')
    es.onmessage = ev => {
      try {
        const data = JSON.parse(ev.data) as AuditEvent
        setAudit(prev => [data, ...prev].slice(0, 80))
      } catch {
        /* ignore */
      }
    }
    const timer = setInterval(refresh, 8000)
    return () => {
      es.close()
      clearInterval(timer)
    }
  }, [refresh])

  // 默认自动连接 SPICE，让演示首屏就有画面
  useEffect(() => {
    if (autoConnected.current || vms.length === 0) return
    const target = vms.find(v => v.name === vm && v.state === 'running') || vms.find(v => v.state === 'running')
    if (!target) return
    autoConnected.current = true
    if (target.name !== vm) setVm(target.name)
    connect(target.name, 'spice')
  }, [vms, vm, connect])

  const switchProtocol = (proto: 'spice' | 'vnc') => {
    setProtocol(proto)
    const target = vm
    setSession(null)
    setViewerStatus('')
    connect(target, proto)
  }

  const selectVm = (name: string) => {
    setVm(name)
    setSession(null)
    setViewerStatus('')
  }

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
      setSavedTip('已保存 · 下次连接生效')
      setError('')
    } catch (e) {
      setError(String(e))
    }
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

  const live = viewerStatus === 'connected' || viewerStatus === 'agent-ready'
  const agentOk = currentVm?.channels?.includes('org.qemu.guest_agent.0') ?? false
  const redirOk = (currentVm?.redirdev ?? 0) > 0
  const running = currentVm?.state === 'running'

  return (
    <div className="min-h-screen">
      {/* 顶栏 */}
      <header className="sticky top-0 z-20 border-b border-slate-200/70 bg-white/75 backdrop-blur-md">
        <div className="mx-auto flex max-w-[1560px] items-center gap-4 px-5 py-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-slate-900 text-xs font-bold text-white">
              VB
            </div>
            <div>
              <div className="text-sm font-semibold leading-tight tracking-tight">VirtBridge</div>
              <div className="label leading-tight">Native KVM / SPICE Desktop Broker</div>
            </div>
          </div>

          <div className="ml-4 hidden items-center gap-2 lg:flex">
            <StatusChip ok={running} text={running ? 'KVM RUNNING' : 'VM OFFLINE'} />
            <StatusChip ok={agentOk} text="QGA AGENT" />
            <StatusChip ok={redirOk} text={`USBREDIR ×${currentVm?.redirdev ?? 0}`} />
            <StatusChip ok={Boolean(session)} text="WS TICKET" />
          </div>

          <div className="ml-auto flex items-center gap-2">
            <div className="flex rounded-lg bg-slate-100 p-0.5">
              {(['spice', 'vnc'] as const).map(p => (
                <button
                  key={p}
                  onClick={() => switchProtocol(p)}
                  disabled={connecting || !running}
                  className={`rounded-md px-3 py-1 text-[11px] font-semibold uppercase tracking-wide transition ${
                    protocol === p ? 'bg-white text-slate-900 shadow-sm' : 'text-slate-500 hover:text-slate-700'
                  }`}
                >
                  {p}
                </button>
              ))}
            </div>
            <button className="btn-primary" onClick={() => connect(vm, protocol)} disabled={connecting || !running}>
              {connecting ? '连接中…' : '重新连接'}
            </button>
            <button className="btn" onClick={disconnect} disabled={!session}>
              断开
            </button>
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1560px] space-y-4 px-5 py-5">
        {error && (
          <div className="flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-red-700">
            <span className="mono font-semibold">ERR</span>
            <span className="break-all">{error}</span>
          </div>
        )}

        {/* 指标行 */}
        <section className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <Metric label="Domain" value={vm} mono sub={`${currentVm?.vcpus ?? '—'} vCPU · ${currentVm?.mem_mib ?? '—'} MiB`} />
          <Metric
            label="State"
            value={running ? 'RUNNING' : (currentVm?.state ?? 'unknown').toUpperCase()}
            dot={running ? 'green' : 'amber'}
            sub={`qemu:///session`}
          />
          <Metric
            label="SPICE"
            value={currentVm?.graphics?.spice ? `:${currentVm.graphics.spice.port}` : '—'}
            mono
            sub={currentVm?.graphics?.spice ? `${currentVm.graphics.spice.channels.length} channels` : 'no graphics'}
          />
          <Metric
            label="VNC"
            value={currentVm?.graphics?.vnc ? `:${currentVm.graphics.vnc.port}` : '—'}
            mono
            sub="loopback only"
          />
          <Metric
            label="Session"
            value={live ? 'CONNECTED' : session ? session.state : 'IDLE'}
            dot={live ? 'green' : session ? 'blue' : 'slate'}
            sub={session ? `${session.protocol.toUpperCase()} · ${session.id.slice(0, 8)}` : 'auto-connect on load'}
          />
          <Metric
            label="Transport"
            value={viewerStatus || '—'}
            dot={viewerStatus === 'connected' || viewerStatus === 'agent-ready' ? 'green' : 'slate'}
            sub="WSS → FastAPI → websockify → QEMU"
          />
        </section>

        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[290px_minmax(0,1fr)_360px]">
          {/* 左栏 */}
          <aside className="space-y-4">
            <div className="card p-3.5">
              <div className="mb-2.5 flex items-center justify-between">
                <span className="label">Compute Assets</span>
                <span className="badge chip-slate mono">{vms.length}</span>
              </div>
              <div className="space-y-1">
                {vms.map(v => (
                  <button
                    key={v.name}
                    onClick={() => selectVm(v.name)}
                    className={`w-full rounded-lg px-2.5 py-2 text-left transition ${
                      vm === v.name
                        ? 'bg-slate-900 text-white shadow-sm'
                        : 'hover:bg-slate-100'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="mono truncate text-xs font-medium">{v.name}</span>
                      <span
                        className={`h-1.5 w-1.5 shrink-0 rounded-full ${
                          v.state === 'running' ? 'bg-emerald-400' : 'bg-slate-400'
                        }`}
                      />
                    </div>
                    <div
                      className={`mt-0.5 flex items-center gap-2 text-[10px] ${
                        vm === v.name ? 'text-slate-300' : 'text-slate-400'
                      }`}
                    >
                      <span>{v.state}</span>
                      <span>·</span>
                      <span>{v.vcpus}vCPU</span>
                      <span>·</span>
                      <span>{v.mem_mib}M</span>
                    </div>
                  </button>
                ))}
                {vms.length === 0 && <p className="text-xs text-slate-400">未发现虚拟机</p>}
              </div>
            </div>

            <div className="card p-3.5">
              <div className="mb-2.5 flex items-center justify-between">
                <span className="label">Snapshots</span>
                <span className="badge chip-slate mono">{snapshots.length}</span>
              </div>
              <div className="mb-2 flex gap-1.5">
                <input
                  className="input mono"
                  placeholder="snap-before-usb"
                  value={snapName}
                  onChange={e => setSnapName(e.target.value)}
                />
                <button className="btn-primary shrink-0" onClick={createSnap} disabled={!running}>
                  创建
                </button>
              </div>
              <ul className="space-y-1">
                {snapshots.map(s => (
                  <li
                    key={s.name}
                    className="flex items-center justify-between gap-2 rounded-lg border border-slate-100 bg-slate-50/70 px-2 py-1.5"
                  >
                    <div className="min-w-0">
                      <div className="mono truncate text-[11px] font-medium">{s.name}</div>
                      <div className="text-[10px] text-slate-400">
                        external qcow2 · {s.created_at.slice(5, 16).replace('T', ' ')}
                      </div>
                    </div>
                    <button className="btn px-2 py-0.5 text-[10px]" onClick={() => revertSnap(s.name)}>
                      回滚
                    </button>
                  </li>
                ))}
                {snapshots.length === 0 && (
                  <li className="rounded-lg border border-dashed border-slate-200 px-2 py-3 text-center text-[11px] text-slate-400">
                    运行中创建 external disk-only 快照
                  </li>
                )}
              </ul>
            </div>

            <div className="card p-3.5">
              <div className="label mb-2.5">Protocol Channels</div>
              <div className="grid grid-cols-2 gap-1.5">
                {['main', 'display', 'inputs', 'cursor', 'playback', 'usbredir', 'port', 'webdav'].map(ch => {
                  const has = currentVm?.graphics?.spice?.channels?.includes(ch) ?? false
                  return (
                    <div
                      key={ch}
                      className={`flex items-center justify-between rounded-md px-2 py-1 text-[10px] ${
                        has ? 'bg-blue-50 text-blue-700' : 'bg-slate-50 text-slate-400'
                      }`}
                    >
                      <span className="mono">{ch}</span>
                      <span>{has ? 'ON' : '—'}</span>
                    </div>
                  )
                })}
              </div>
              <p className="mt-2 text-[10px] leading-relaxed text-slate-400">
                压缩 auto_glz · 流化 filter · 剪贴板/文件传输经 spice-vdagent
              </p>
            </div>
          </aside>

          {/* 中栏：桌面 */}
          <section className="card flex min-h-[620px] flex-col overflow-hidden">
            <div className="flex flex-wrap items-center gap-2 border-b border-slate-200/80 px-4 py-3">
              <div className="flex items-center gap-2">
                <span className="h-2 w-2 rounded-full bg-blue-500 shadow-[0_0_0_4px_rgba(37,99,235,0.12)]" />
                <span className="mono text-xs font-semibold">{vm}</span>
                <span className="badge chip-blue mono">{protocol.toUpperCase()}</span>
              </div>
              {session ? (
                <div className="ml-auto flex items-center gap-1.5">
                  <span className="badge chip-green">SESSION ACTIVE</span>
                  {protocol === 'spice' && (
                    <a className="btn" href={api.vvUrl(session.id)} download>
                      下载 .vv
                    </a>
                  )}
                  <button className="btn" onClick={disconnect}>
                    强制断开
                  </button>
                </div>
              ) : (
                <span className="ml-auto badge chip-slate">NO SESSION</span>
              )}
            </div>

            <div className="relative flex flex-1 items-center justify-center overflow-hidden bg-[#070b14]">
              <div
                className="pointer-events-none absolute inset-0 opacity-[0.16]"
                style={{
                  backgroundImage:
                    'linear-gradient(rgba(96,165,250,0.35) 1px, transparent 1px), linear-gradient(90deg, rgba(96,165,250,0.35) 1px, transparent 1px)',
                  backgroundSize: '28px 28px',
                }}
              />
              {session?.ws_url && session.state !== 'DISCONNECTED' ? (
                <div className="relative z-10 w-full">
                  {protocol === 'spice' ? (
                    <SpiceViewer
                      wsPath={session.ws_url}
                      password={session.password ?? undefined}
                      onStatus={setViewerStatus}
                    />
                  ) : (
                    <VncViewer
                      wsPath={session.ws_url}
                      password={session.password ?? undefined}
                      onStatus={setViewerStatus}
                    />
                  )}
                </div>
              ) : (
                <div className="relative z-10 flex flex-col items-center gap-2 text-center">
                  <div className="h-8 w-8 animate-spin rounded-full border-2 border-blue-400/30 border-t-blue-400" />
                  <p className="text-xs text-slate-400">
                    {connecting || !currentVm ? '正在建立桌面通道…' : '等待连接 — 点击「重新连接」'}
                  </p>
                  <p className="mono text-[10px] text-slate-600">
                    spice-html5 · WSS /console/{'{ticket}'} · QEMU SPICE loopback
                  </p>
                </div>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-slate-200/80 bg-white/70 px-4 py-2 text-[10px] text-slate-500">
              <span className="mono">state={live ? 'CONNECTED' : (session?.state ?? '—')}</span>
              <span className="mono">viewer={viewerStatus || '—'}</span>
              <span className="mono">ws={live ? 'up' : session ? 'opening' : 'down'}</span>
              <span className="mono">agent={viewerStatus === 'agent-ready' ? 'ready' : 'standby'}</span>
              <span className="mono">channels={live ? 'ready' : 'pending'}</span>
              <span className="mono">usb={session?.usb_ready ? 'attached' : 'policy-gated'}</span>
              <span className="ml-auto mono text-slate-400">ticket TTL 60s · single-use</span>
            </div>
          </section>

          {/* 右栏：策略 + 审计 */}
          <aside className="space-y-4">
            <div className="card p-3.5">
              <div className="mb-2.5 flex items-center justify-between">
                <span className="label">USB Redirect Policy</span>
                <span className="badge chip-amber">default-deny</span>
              </div>
              <div className="space-y-1.5">
                <div className="grid grid-cols-[1fr_1fr_1fr_1fr_58px_28px] gap-1 px-0.5 text-[9px] uppercase tracking-wider text-slate-400">
                  <span>class</span>
                  <span>vendor</span>
                  <span>product</span>
                  <span>version</span>
                  <span>action</span>
                  <span />
                </div>
                {rules.map((r, i) => (
                  <div key={i} className="grid grid-cols-[1fr_1fr_1fr_1fr_58px_28px] items-center gap-1">
                    {(['class', 'vendor', 'product', 'version'] as const).map(f => (
                      <input
                        key={f}
                        className="input mono px-1.5 py-1 text-[10px]"
                        value={r[f]}
                        onChange={e => editRule(i, { [f]: e.target.value })}
                      />
                    ))}
                    <select
                      className={`input px-1 py-1 text-[10px] font-semibold ${
                        r.allow === 'yes' ? 'text-emerald-700' : 'text-red-600'
                      }`}
                      value={r.allow}
                      onChange={e => editRule(i, { allow: e.target.value as 'yes' | 'no' })}
                    >
                      <option value="yes">ALLOW</option>
                      <option value="no">DENY</option>
                    </select>
                    <button
                      className="btn px-1 py-1 text-[10px]"
                      onClick={() => {
                        setRules(prev => prev.filter((_, idx) => idx !== i))
                        setPolicyDirty(true)
                      }}
                    >
                      ×
                    </button>
                  </div>
                ))}
              </div>

              <div className="mt-2.5 flex items-center gap-2">
                <button
                  className="btn"
                  onClick={() => {
                    setRules(prev => [...prev, { ...EMPTY_RULE, allow: 'yes' }])
                    setPolicyDirty(true)
                  }}
                >
                  + 规则
                </button>
                <label className="flex items-center gap-1.5 text-[11px] text-slate-600">
                  <input
                    type="checkbox"
                    checked={autoshare}
                    onChange={e => {
                      setAutoshare(e.target.checked)
                      setPolicyDirty(true)
                    }}
                  />
                  自动共享
                </label>
                <button className="btn-primary ml-auto" disabled={!policyDirty} onClick={savePolicy}>
                  保存策略
                </button>
              </div>
              {savedTip && <p className="mt-1.5 text-[11px] text-emerald-600">{savedTip}</p>}
              {policyDirty && !savedTip && (
                <p className="mt-1.5 text-[11px] text-amber-600">有未保存修改 · 保存后下次连接生效</p>
              )}

              {policy && (
                <details className="mt-2 rounded-lg border border-slate-100 bg-slate-50/80 p-2">
                  <summary className="cursor-pointer text-[11px] font-medium text-slate-500">
                    生成的 redirfilter / usb-filter
                  </summary>
                  <pre className="mono mt-1.5 overflow-x-auto whitespace-pre-wrap text-[10px] leading-relaxed text-slate-600">
                    {policy.redirfilter_xml}
                    {'\n\n'}
                    {policy.vv_usb_filter}
                  </pre>
                </details>
              )}
              <p className="mt-2 text-[10px] leading-relaxed text-slate-400">
                规则在 Broker 签发与代理通道打开时双重校验；VNC 协议自动禁用 USB 通道。
              </p>
            </div>

            <div className="card p-3.5">
              <div className="mb-2 flex items-center justify-between">
                <span className="label">Audit Stream</span>
                <span className="flex items-center gap-1 text-[10px] text-emerald-600">
                  <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-emerald-500" />
                  live SSE
                </span>
              </div>
              <ul className="mono max-h-[260px] space-y-1 overflow-y-auto pr-1 text-[10px] leading-relaxed">
                {audit.map(a => (
                  <li key={a.id} className="flex gap-2 border-b border-slate-50 pb-1 last:border-0">
                    <span className="shrink-0 text-slate-400">{a.ts.slice(11, 19)}</span>
                    <span
                      className={`shrink-0 font-semibold ${
                        a.result === 'ok' ? 'text-blue-600' : 'text-red-600'
                      }`}
                    >
                      {a.action}
                    </span>
                    <span className="truncate text-slate-500">{a.target}</span>
                  </li>
                ))}
                {audit.length === 0 && <li className="text-slate-400">等待事件…</li>}
              </ul>
            </div>

            <div className="card p-3.5">
              <div className="label mb-2">Architecture Notes</div>
              <dl className="space-y-1.5 text-[11px] leading-relaxed text-slate-500">
                <div className="flex gap-2">
                  <dt className="w-16 shrink-0 text-slate-400">控制面</dt>
                  <dd>FastAPI + SQLAlchemy · Broker / 策略 / 审计</dd>
                </div>
                <div className="flex gap-2">
                  <dt className="w-16 shrink-0 text-slate-400">数据面</dt>
                  <dd>WSS → websockify → QEMU SPICE 127.0.0.1</dd>
                </div>
                <div className="flex gap-2">
                  <dt className="w-16 shrink-0 text-slate-400">USB</dt>
                  <dd>redirdev spicevmc ×2 · redirfilter 默认拒绝</dd>
                </div>
                <div className="flex gap-2">
                  <dt className="w-16 shrink-0 text-slate-400">快照</dt>
                  <dd>external disk-only --quiesce · 回滚重启 QEMU</dd>
                </div>
              </dl>
            </div>
          </aside>
        </div>
      </main>
    </div>
  )
}

function StatusChip({ ok, text }: { ok: boolean; text: string }) {
  return (
    <span className={`badge mono ${ok ? 'chip-green' : 'chip-slate'}`}>
      <span className={`h-1.5 w-1.5 rounded-full ${ok ? 'bg-emerald-500' : 'bg-slate-400'}`} />
      {text}
    </span>
  )
}

function Metric({
  label,
  value,
  sub,
  mono,
  dot,
}: {
  label: string
  value: string
  sub?: string
  mono?: boolean
  dot?: 'green' | 'amber' | 'blue' | 'slate'
}) {
  const dotColor =
    dot === 'green'
      ? 'bg-emerald-500'
      : dot === 'amber'
        ? 'bg-amber-500'
        : dot === 'blue'
          ? 'bg-blue-500'
          : 'bg-slate-400'
  return (
    <div className="card px-3.5 py-3">
      <div className="flex items-center justify-between">
        <span className="label">{label}</span>
        {dot && <span className={`h-1.5 w-1.5 rounded-full ${dotColor}`} />}
      </div>
      <div className={`mt-1 truncate text-base font-semibold tracking-tight ${mono ? 'mono text-sm' : ''}`}>
        {value}
      </div>
      {sub && <div className="mt-0.5 truncate text-[10px] text-slate-400">{sub}</div>}
    </div>
  )
}
