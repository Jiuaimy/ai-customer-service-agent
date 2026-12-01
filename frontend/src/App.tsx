import { useEffect, useState, type FormEvent } from 'react'

type ConnectionStatus = 'Checking…' | 'Connected' | 'Disconnected'

type ChatExchange = {
  message: string
  reply: string
}

const apiBaseUrl = import.meta.env.VITE_API_BASE_URL?.trim().replace(/\/+$/, '')

export default function App() {
  const [status, setStatus] = useState<ConnectionStatus>('Checking…')
  const [message, setMessage] = useState('')
  const [exchanges, setExchanges] = useState<ChatExchange[]>([])
  const [isSending, setIsSending] = useState(false)
  const [error, setError] = useState('')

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

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (isSending) return

    const text = message.trim()
    if (!text) {
      setError('请输入消息。')
      return
    }

    setError('')
    setIsSending(true)

    try {
      if (!apiBaseUrl) {
        throw new Error('缺少后端地址')
      }

      const response = await fetch(`${apiBaseUrl}/api/v1/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text }),
        signal: AbortSignal.timeout(5000),
      })

      if (!response.ok) {
        throw new Error(`HTTP ${response.status}`)
      }

      const data = await response.json()
      if (typeof data?.reply !== 'string') {
        throw new Error('响应缺少 reply 字段')
      }

      const reply: string = data.reply
      setExchanges((previous) => [...previous, { message: text, reply }])
      setMessage('')
    } catch {
      setError('发送失败，请稍后重试。')
    } finally {
      setIsSending(false)
    }
  }

  return (
    <main>
      <h1>AI Customer Service Agent</h1>
      <p>面向客户服务场景的应用。目前可以查看后端服务是否在线。</p>
      <p role="status">后端连接状态：{status}</p>
      <section aria-labelledby="chat-heading">
        <h2 id="chat-heading">客服对话</h2>

        {exchanges.length > 0 && (
          <ol>
            {exchanges.map((exchange, index) => (
              <li key={index}>
                <p>你：{exchange.message}</p>
                <p>客服：{exchange.reply}</p>
              </li>
            ))}
          </ol>
        )}

        <form onSubmit={handleSubmit}>
          <label htmlFor="chat-message">你的消息</label>
          <textarea
            id="chat-message"
            value={message}
            onChange={(event) => {
              setMessage(event.target.value)
              setError('')
            }}
            readOnly={isSending}
            rows={3}
          />
          <button type="submit" disabled={isSending}>
            {isSending ? '发送中…' : '发送'}
          </button>
          {error && <p role="alert">{error}</p>}
        </form>
      </section>
    </main>
  )
}