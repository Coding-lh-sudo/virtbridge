export type Role = 'viewer' | 'operator' | 'admin'
export type Me = { id: number; username: string; role: Role }

export type VmInfo = {
  name: string
  uuid: string
  state: string
  vcpus: number
  mem_mib: number
  graphics: Record<string, { port: number; tls_port: number; channels: string[] }>
  redirdev: number
  channels: string[]
}

export type UsbRule = {
  class: string
  vendor: string
  product: string
  version: string
  allow: 'yes' | 'no'
}

export type UsbPolicy = {
  name: string
  rules: UsbRule[]
  autoshare: boolean
  redirfilter_xml: string
  vv_usb_filter: string
}

export type SessionInfo = {
  id: string
  vm: string
  protocol: 'spice' | 'vnc'
  state: string
  ws_alive: boolean
  agent_alive: boolean
  channel_ready: boolean
  usb_ready: boolean
  ws_url?: string | null
  password?: string | null
}

export type AuditEvent = {
  id: number
  ts: string
  action: string
  target: string
  result: string
  session_id?: string | null
}

async function req<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, {
    credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', ...(init?.headers || {}) },
    ...init,
  })
  if (!res.ok) {
    const text = await res.text()
    throw new Error(`${res.status} ${text.slice(0, 200)}`)
  }
  return res.json() as Promise<T>
}

export const api = {
  me: () => req<Me>('/api/auth/me'),
  login: (username: string, password: string) =>
    req<Me>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  logout: () => req<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),
  vms: () => req<VmInfo[]>('/api/vms'),
  policy: () => req<UsbPolicy>('/api/policies/usb'),
  savePolicy: (rules: UsbRule[], autoshare: boolean) =>
    req<UsbPolicy>('/api/policies/usb', {
      method: 'PUT',
      body: JSON.stringify({ rules, autoshare }),
    }),
  snapshots: (vm: string) =>
    req<{ name: string; parent?: string | null; created_at: string }[]>(
      `/api/vms/${vm}/snapshots`,
    ),
  createSnapshot: (vm: string, name: string) =>
    req<{ name: string }>(`/api/vms/${vm}/snapshots`, {
      method: 'POST',
      body: JSON.stringify({ name }),
    }),
  revertSnapshot: (vm: string, snap: string) =>
    req<{ ok: boolean }>(`/api/vms/${vm}/snapshots/${snap}/revert`, {
      method: 'POST',
      body: JSON.stringify({}),
    }),
  createSession: (vm: string, protocol: 'spice' | 'vnc') =>
    req<SessionInfo>('/api/sessions', {
      method: 'POST',
      body: JSON.stringify({ vm, protocol }),
    }),
  getSession: (id: string) => req<SessionInfo>(`/api/sessions/${id}`),
  killSession: (id: string) =>
    req<{ ok: boolean }>(`/api/sessions/${id}/kill`, { method: 'POST' }),
  audit: () => req<AuditEvent[]>('/api/audit?limit=50'),
  vvUrl: (sid: string) => `/api/sessions/${sid}/viewer-vv`,
}
