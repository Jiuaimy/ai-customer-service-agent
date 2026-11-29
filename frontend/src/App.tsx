import { useEffect, useState } from 'react'

type ConnectionStatus = 'Checking…' | 'Connected' | 'Disconnected'

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim().replace(/\/+$/, '')

export default function App() {
  const [status, setStatus] = useState<ConnectionStatus>('Checking…')

  useEffect(() => {
    const controller = new AbortController()

    async function checkHealth() {
      let nextStatus: ConnectionStatus = 'Disconnected'

      try {
        if (apiBaseUrl) {
          const response = await fetch(`${apiBaseUrl}/api/v1/health`, {
            cache: 'no-store',
            signal: AbortSignal.any([
              controller.signal,
              AbortSignal.timeout(3000),
            ]),
          })

          if (response.ok) {
            const data = await response.json()
            if (data?.status === 'ok') {
              nextStatus = 'Connected'
            }
          }
        }
      } catch {
        // 网络断开、超时或响应无法解析时，使用默认的 Disconnected。
      }

      if (!controller.signal.aborted) {
        setStatus(nextStatus)
      }
    }

    void checkHealth()
    const timer = window.setInterval(checkHealth, 5000)

    return () => {
      window.clearInterval(timer)
      controller.abort()
    }
  }, [])

  return (
    <main>
      <h1>AI Customer Service Agent</h1>
      <p>面向客户服务场景的应用。目前可以查看后端服务是否在线。</p>
      <p role="status">后端连接状态：{status}</p>
    </main>
  )
}