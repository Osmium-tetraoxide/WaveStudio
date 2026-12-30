export type WsEventHandler = (event: { type: string; ts: string; payload: Record<string, unknown> }) => void
export type CaptureCallback = (widthPx: number, heightPx: number) => Promise<string>

class WaveStudioWsClient {
  private ws: WebSocket | null = null
  private url = ''
  private reconnectTimer: number | null = null
  private closedByUser = false
  private onEvent: WsEventHandler | null = null
  private captureCb: CaptureCallback | null = null

  registerCaptureCallback(cb: CaptureCallback | null): void {
    this.captureCb = cb
  }

  connect(wsUrl: string, onEvent: WsEventHandler): void {
    this.url = wsUrl
    this.onEvent = onEvent
    this.closedByUser = false
    this.openSocket()
  }

  private openSocket(): void {
    if (!this.url || this.closedByUser) return
    try {
      this.ws = new WebSocket(this.url)
    } catch {
      this.scheduleReconnect()
      return
    }

    this.ws.onmessage = async (evt) => {
      try {
        const msg = JSON.parse(String(evt.data)) as {
          type: string
          ts: string
          payload: Record<string, unknown>
        }
        if (msg.type === 'viewport.capture_request') {
          const reqId = String(msg.payload?.request_id ?? '')
          const w = Number(msg.payload?.width_px ?? 800)
          const h = Number(msg.payload?.height_px ?? 800)
          if (this.captureCb && reqId) {
            try {
              const b64 = await this.captureCb(w, h)
              this.send('viewport.capture_response', {
                request_id: reqId,
                ok: true,
                mime_type: 'image/png',
                data_base64: b64
              })
            } catch (err) {
              this.send('viewport.capture_response', {
                request_id: reqId,
                ok: false,
                error: err instanceof Error ? err.message : String(err)
              })
            }
          } else if (reqId) {
            this.send('viewport.capture_response', {
              request_id: reqId,
              ok: false,
              error: 'No 3D viewport mounted'
            })
          }
          return
        }
        this.onEvent?.(msg)
      } catch {
        // ignore malformed event
      }
    }

    this.ws.onclose = () => {
      this.ws = null
      if (!this.closedByUser) this.scheduleReconnect()
    }
    this.ws.onerror = () => {
      this.ws?.close()
    }
  }

  private scheduleReconnect(): void {
    if (this.reconnectTimer !== null) return
    this.reconnectTimer = window.setTimeout(() => {
      this.reconnectTimer = null
      this.openSocket()
    }, 2000)
  }

  send(type: string, payload: Record<string, unknown>): void {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ type, ts: new Date().toISOString(), payload }))
    }
  }

  disconnect(): void {
    this.closedByUser = true
    if (this.reconnectTimer !== null) {
      window.clearTimeout(this.reconnectTimer)
      this.reconnectTimer = null
    }
    this.ws?.close()
    this.ws = null
  }
}

export const wsClient = new WaveStudioWsClient()
