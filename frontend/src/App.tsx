import { useEffect, useState, type FormEvent } from 'react'

type Order = { order_id: string; status: string; total_amount: string; created_at: string; items: { name: string; quantity: number }[] }
type Message = { role: string; content: string; order?: Order }
const base = import.meta.env.VITE_API_BASE_URL?.trim().replace(/\/+$/, '')

async function api(path: string, body?: unknown, signal?: AbortSignal) {
  const response = await fetch(base + path, {
    method: body === undefined ? 'GET' : 'POST', credentials: 'include',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: signal || AbortSignal.timeout(45000),
  })
  const data = await response.json()
  if (!response.ok) throw new Error(data?.detail?.code || '请求失败')
  return data
}

export default function App() {
  const [status, setStatus] = useState('Checking…')
  const [loggedIn, setLoggedIn] = useState(false)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [message, setMessage] = useState('')
  const [messages, setMessages] = useState<Message[]>([])
  const [conversationId, setConversationId] = useState<string | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [conversations, setConversations] = useState<{ id: string }[]>([])

  async function restore(signal?: AbortSignal) {
    await api('/api/v1/auth/me', undefined, signal)
    const rows = await api('/api/v1/conversations', undefined, signal)
    setLoggedIn(true)
    setConversations(rows)
  }

  useEffect(() => {
    const controller = new AbortController()
    async function health() {
      try {
        const data = await api('/api/v1/health', undefined, AbortSignal.any([controller.signal, AbortSignal.timeout(3000)]))
        if (!controller.signal.aborted) setStatus(data.status === 'ok' ? 'Connected' : 'Disconnected')
      } catch {
        if (!controller.signal.aborted) setStatus('Disconnected')
      }
    }
    // oxlint-disable-next-line react/set-state-in-effect -- synchronizes with the external health API
    void health()
    // oxlint-disable-next-line react/set-state-in-effect -- restores the external authenticated session
    void restore(controller.signal).catch(() => {})
    const timer = window.setInterval(health, 5000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [])

  async function login(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      await api('/api/v1/auth/login', { username, password })
      setPassword('')
      await restore()
    } catch {
      setError('登录失败，请检查账号、密码及网络。')
    } finally { setBusy(false) }
  }

  async function send(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const text = message.trim()
    if (!text) { setError('请输入消息。'); return }
    setBusy(true)
    setError('')
    try {
      const data = await api('/api/v1/chat', { message: text, conversation_id: conversationId })
      setMessages(previous => [...previous, { role: 'human', content: text }, { role: 'ai', content: data.reply, order: data.order }])
      setConversationId(data.conversation_id)
      setMessage('')
      setConversations(previous => previous.some(row => row.id === data.conversation_id)
        ? previous : [{ id: data.conversation_id }, ...previous])
    } catch (reason) {
      const code = reason instanceof Error ? reason.message : '发送失败'
      if (code.startsWith('AUTH_')) { setLoggedIn(false); setMessages([]); setConversationId(null) }
      setError(code + '，请重试。')
    } finally { setBusy(false) }
  }

  async function history(id: string) {
    setBusy(true)
    setError('')
    try {
      const data = await api('/api/v1/conversations/' + id)
      setMessages(data.messages)
      setConversationId(id)
    } catch { setError('历史加载失败，请重试。') }
    finally { setBusy(false) }
  }

  async function logout() {
    setBusy(true)
    try {
      await api('/api/v1/auth/logout', {})
      setLoggedIn(false); setMessages([]); setConversations([]); setConversationId(null); setMessage(''); setError('')
    } catch { setError('退出失败，请重试。') }
    finally { setBusy(false) }
  }

  return <main>
    <h1>AI Customer Service Agent</h1>
    <p>登录后查询订单，或继续之前的客服对话。</p>
    <p role="status">后端连接状态：{status}</p>
    {!loggedIn ? <form onSubmit={login}>
      <label htmlFor="username">账号</label>
      <input id="username" autoComplete="username" required value={username} onChange={e => setUsername(e.target.value)} />
      <label htmlFor="password">密码</label>
      <input id="password" type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} />
      <button disabled={busy}>{busy ? '登录中…' : '登录'}</button>
    </form> : <>
      <button disabled={busy} onClick={() => void logout()}>退出登录</button>
      <button disabled={busy} onClick={() => { setConversationId(null); setMessages([]); setError('') }}>新对话</button>
      <label htmlFor="history">历史会话</label>
      <select id="history" disabled={busy} value={conversationId || ''} onChange={e => void history(e.target.value)}>
        <option value="" disabled>选择会话</option>
        {conversations.map(row => <option key={row.id} value={row.id}>{row.id}</option>)}
      </select>
      <section aria-label="客服对话">
        <ol>{messages.map((entry, index) => <li key={index}>
          <p>{entry.role === 'human' ? '你' : '客服'}：{entry.content}</p>
          {entry.order && <dl>
            <dt>订单编号</dt><dd>{entry.order.order_id}</dd>
            <dt>状态</dt><dd>{entry.order.status}</dd>
            <dt>金额</dt><dd>{entry.order.total_amount}</dd>
            <dt>创建时间</dt><dd>{entry.order.created_at}</dd>
            <dt>商品</dt><dd>{entry.order.items.map(item => item.name + ' × ' + item.quantity).join('，')}</dd>
          </dl>}
        </li>)}</ol>
        <form onSubmit={send}>
          <label htmlFor="chat-message">你的消息</label>
          <textarea id="chat-message" rows={3} maxLength={4000} readOnly={busy} value={message} onChange={e => setMessage(e.target.value)} />
          <button disabled={busy}>{busy ? '发送中…' : '发送'}</button>
        </form>
      </section>
    </>}
    {error && <p role="alert">{error}</p>}
  </main>
}
