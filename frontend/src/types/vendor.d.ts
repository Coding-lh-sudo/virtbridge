declare module '@spice-project/spice-html5/src/main.js' {
  export class SpiceMainConn {
    constructor(opts: {
      uri: string
      screen_id: string
      password?: string
      onerror?: (e: unknown) => void
      onsuccess?: () => void
      onagent?: () => void
    })
    stop(): void
  }
}

declare module '@novnc/novnc' {
  export default class RFB {
    constructor(
      target: HTMLElement,
      url: string,
      options?: { credentials?: { password?: string } },
    )
    viewOnly: boolean
    scaleViewport: boolean
    addEventListener(name: string, cb: (e: unknown) => void): void
    disconnect(): void
  }
}
