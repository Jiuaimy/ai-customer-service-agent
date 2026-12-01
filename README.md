# AI Customer Service Agent

React + TypeScript + FastAPI 单体后端订单客服。第一阶段实现安全订单查询。模型通过工具读取数据库中的订单。

## 交付状态

已实现认证、订单服务、LangGraph Tool Calling、OpenAI 兼容模型适配、持久化对话、前端登录和订单卡片。退款、工单生命周期、主管审批、人工接管业务和 Redis 集成处于规划阶段。PostgreSQL 保存会话和版本，当前无需额外 Redis 依赖。

## 架构与流程

~~~mermaid
flowchart TD
    UI[React 登录与聊天] --> API[FastAPI]
    API --> Auth[签名验证与用户存在校验]
    Auth --> History[会话归属校验]
    History --> Intent[LangGraph intent LLM]
    Intent --> Tool[ToolNode get_order]
    Tool --> Service[OrderService 归属校验]
    Service --> Repo[OrderRepository]
    Repo --> DB[(PostgreSQL)]
    Tool --> Answer[LangGraph answer LLM]
    Answer --> Render[真实 Tool 字段生成回复]
    Render --> Save[事务保存会话与版本]
    Save --> UI
~~~

非订单意图从 intent 结束。缺少编号会询问，后续请求加载历史重建 Graph 上下文。仅成功轮次原子提交，异常回滚。并发写入用版本比较拒绝，返回 409。会话保存 LangChain 消息，使用数据库事务持久化，不启用内存 Checkpointer。

### State

| 字段 | 内容 |
| --- | --- |
| messages | 消息列表，add_messages reducer |
| intent | order_query、greeting、missing_order_id、unsupported |
| order_id | 提取的订单编号 |
| tool_result | 已授权脱敏订单结果 |
| workflow_status | querying、completed |

身份仅存在于服务端 Principal 和 AgentContext 注入的 OrderService 中。Graph 使用 context_schema，ToolNode 通过 ToolRuntime 注入依赖。State 无身份或凭据字段。

### Tool Schema

~~~json
{"name":"get_order","parameters":{"type":"object","properties":{"order_id":{"type":"string","minLength":1,"maxLength":64,"pattern":"^[A-Za-z0-9_-]+$"}},"required":["order_id"],"additionalProperties":false}}
~~~

OrderService 查找订单，再比较数据库 owner_id 与 Principal.user_id。越权返回 403 ORD_NOT_ACCESSIBLE，未知订单 404 ORD_NOT_FOUND。返回字段仅含 success、order_id、status、items、total_amount、created_at。金额以十进制字符串传输。

LLM 负责意图、编号提取、调用工具和选择回答形式。订单回答使用 brief/detail 受约束格式，事实从 Tool 字段渲染。普通意图只接受有限结构化值，防止自由文本编造订单事实。该方式限制自由表达。

## 数据库

backend/app/database.py 定义三个 SQLAlchemy 模型。

- users 保存用户主键和 Argon2 密码哈希。
- orders 保存订单主键、owner_id 外键、状态、JSON 商品、Numeric 金额、UTC 创建时间。
- conversations 保存 UUID、owner_id 外键、消息 JSON、乐观锁版本和更新时间。

初始化脚本针对新数据库建表，已有生产库的增量迁移属于后续交付。

## Windows 本地启动

准备 Python 3.11、Node.js 24、Docker Desktop 或已有 PostgreSQL。已有虚拟环境或配置文件时保留文件。

~~~powershell
uv venv --python 3.11 --seed .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
Copy-Item .env.example .env
~~~

编辑本机 .env，填写 DATABASE_URL、JWT_SECRET、LLM_API_KEY、LLM_MODEL 和 LLM_BASE_URL。POSTGRES_PASSWORD 使用独立的 URL 安全随机密码，数据库 URL 使用同一密码。生成 JWT 密钥后填到本机配置：

~~~powershell
.\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(48))"
~~~

将 .env 加载到当前 PowerShell 进程：

~~~powershell
Get-Content .env | ForEach-Object {
  if ($_ -match '^([A-Z_]+)=(.*)$') {
    [Environment]::SetEnvironmentVariable($matches[1], $matches[2], 'Process')
  }
}
docker compose up -d db
.\.venv\Scripts\python.exe backend/init_db.py
~~~

初始化交互设置 user_a、user_b 的密码，最少 12 字符且不回显。ORD001 属于 user_a，ORD002 属于 user_b，均是演示订单。已有用户的密码保持原值。

~~~powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
~~~

另一个终端：

~~~powershell
Copy-Item frontend/.env.example frontend/.env.local
npm.cmd --prefix frontend run dev -- --host localhost --port 5173 --strictPort
~~~

浏览器打开 http://localhost:5173，前端 VITE_API_BASE_URL 使用 http://localhost:8000，确保 Cookie 两端主机一致。改 .env.local 后重启 Vite。COOKIE_SECURE=false 适用于本地 HTTP，HTTPS 环境设为 true。

### Docker 开发启动

配置好 .env 后：

~~~powershell
docker compose up -d db
docker compose build
docker compose run --rm backend python init_db.py
docker compose up -d backend frontend
~~~

前端容器运行 Vite 开发服务。生产部署仍需 TLS、登录限流、账号生命周期、数据库迁移及运维配置。

## API

| 方法和路径 | 说明 |
| --- | --- |
| GET /api/v1/health | 公开存活检查，status/service/version |
| POST /api/v1/auth/login | username/password，返回 Bearer Token 并设置 HttpOnly Cookie |
| POST /api/v1/auth/logout | 清除浏览器 Cookie |
| GET /api/v1/auth/me | 校验 Cookie 或 Bearer Token |
| POST /api/v1/chat | message、可选 conversation_id |
| GET /api/v1/conversations | 本用户最近 50 个会话 |
| GET /api/v1/conversations/{id} | 授权后的历史 |
| GET /docs | Swagger |

聊天返回 reply、order、conversation_id、workflow_status。前端通过 credentials: include 使用 HttpOnly Cookie，令牌不会保存到浏览器存储。Cookie 写操作验证 Origin。API 客户端登录时带 Origin: http://localhost:8000，后续使用 Authorization: Bearer token。令牌有效期 30 分钟。退出仅清 Cookie，已签发的 Bearer Token 到期前仍有效。

错误为 {"detail":{"code":"..."}}，输入错误保留 FastAPI 标准 422。常见码为 AUTH_REQUIRED/AUTH_INVALID (401)、ORD_NOT_ACCESSIBLE (403)、ORD_NOT_FOUND (404)、CONVERSATION_NOT_ACCESSIBLE (403)、CONVERSATION_CONFLICT (409)、DATABASE_UNAVAILABLE (503)、AGENT_UNAVAILABLE/TOOL_INVALID_CALL (502)、AGENT_TIMEOUT (504)。

## 自动化验证

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
npm.cmd --prefix frontend run lint
npm.cmd --prefix frontend run build
~~~

基础测试使用临时 SQLite 测试库和 MockLLM，实际执行 LangGraph、ToolNode、服务层和 API，无需真实模型密钥。PostgreSQL 与真实模型集成需在相应环境配置后验收。

订单正确率和 Tool 正常率 ≥99%、越权为零是业务目标，有限测试用例不能证明生产流量指标。重复工单指标待工单阶段验证。


## 本轮实测结果（2026-12-02）

- pytest 共 26 项通过，运行耗时 12.28 秒。
- 前端 Oxlint、TypeScript 检查和 Vite 生产构建通过。
- Docker Compose 静态配置校验通过。
- Chrome 浏览器使用 MockLLM 和临时 SQLite 库验证登录 Cookie、本人订单卡片、跨用户拒绝、失败草稿保留、刷新后的会话恢复。
- 真实 OpenAI 兼容适配器通过 Mock HTTP Transport 验证两次模型请求及 Tool Calling 往返。
- 当前环境 Docker CLI 无法连接 Linux Engine，PostgreSQL 容器启动及完整 Compose 启动尚未验收。
- 当前尚未配置真实 LLM_API_KEY，未调用真实模型服务，未测量生产正确率。

工具运行时上下文的实现依据 [LangChain ToolRuntime 文档](https://docs.langchain.com/oss/python/langchain/tools)。
