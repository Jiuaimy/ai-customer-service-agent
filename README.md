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
    History --> Release[关闭历史查询 Session]
    Release --> Intent[LangGraph intent LLM]
    Intent --> Tool[ToolNode get_order]
    Tool --> Service[OrderService 归属校验]
    Service --> Repo[OrderRepository]
    Repo --> DB[(PostgreSQL)]
    Tool --> Close[关闭 Tool 独立 Session]
    Close --> Answer[LangGraph answer LLM]
    Answer --> Render[真实 Tool 字段生成回复]
    Render --> Save[新事务按 owner_id 和版本保存]
    Save --> UI
~~~

非订单意图从 intent 结束。缺少编号会询问，后续请求用短 Session 加载历史并关闭，然后执行 Graph。OrderService 仅持有 Session 工厂和可信身份，每次 Tool 调用在线程内部创建、使用并关闭独立 Session。模型网络调用期间释放数据库连接。Agent 成功后新开事务，使用会话 owner_id、version 条件原子保存，冲突返回 409。新会话仅在成功后插入，失败请求保持历史和版本原值。会话保存 LangChain 消息，使用数据库事务持久化，不启用内存 Checkpointer。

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


## 订单查询初始阶段实测记录（2026-12-02）

- pytest 共 26 项通过，运行耗时 12.28 秒。
- 前端 Oxlint、TypeScript 检查和 Vite 生产构建通过。
- Docker Compose 静态配置校验通过。
- Chrome 浏览器使用 MockLLM 和临时 SQLite 库验证登录 Cookie、本人订单卡片、跨用户拒绝、失败草稿保留、刷新后的会话恢复。
- 真实 OpenAI 兼容适配器通过 Mock HTTP Transport 验证两次模型请求及 Tool Calling 往返。
- 当前环境 Docker CLI 无法连接 Linux Engine，PostgreSQL 容器启动及完整 Compose 启动尚未验收。
- 初始阶段使用 Mock 验证，后续本地模型实测结果见工程加固章节。生产正确率尚未测量。

工具运行时上下文的实现依据 [LangChain ToolRuntime 文档](https://docs.langchain.com/oss/python/langchain/tools)。

## 工程加固验证

Session 回归测试覆盖模型等待期间连接已归还、Tool Session 的线程归属、意图和回答节点异常、Tool 异常、越权、超时，以及并发请求的成功和 409 冲突。失败请求同时检查已有会话的消息、版本及新会话数量。

真实模型测试位于 backend/tests/test_live_model.py，默认跳过。开启后通过真实 ChatOpenAI 适配器访问配置的服务，订单来自隔离的临时 SQLite 库。测试会向服务发送演示消息并产生模型费用。先按上面的 PowerShell 命令加载本机 .env，再执行：

~~~powershell
$env:RUN_LIVE_MODEL_TESTS = '1'
.\.venv\Scripts\python.exe -m pytest backend/tests/test_live_model.py -q --tb=short
Remove-Item Env:RUN_LIVE_MODEL_TESTS
~~~

测试包含问候、本人订单、缺少编号、跨用户订单、恶意工具参数和真实 HTTP 客户端超时。最后一项将请求超时设为 1 毫秒以验证超时处理，未测量服务端长期无响应。恶意参数测试允许模型拒绝指令、服务端拒绝额外参数或订单服务拒绝越权，实际输出由服务决定。

strict=True 保持现有默认行为。真实服务拒绝参数时，测试仅保留 HTTP 状态及白名单参数名作为诊断。Mock HTTP 适配器测试单独保留为基础回归。

### 本地模型配置

本机探测到 Ollama 0.40.19 和 qwen3.5:2b，模型地址为 http://127.0.0.1:11434/v1。Qwen/Qwen3.8-Flash-Next 未安装。本地 Ollama 联调使用被 Git 忽略的 .env，LLM_API_KEY 填 Ollama 接受的占位值，JWT 和本地数据库密码独立随机生成。数据库初始化仍按前面的启动步骤执行。

本地联调使用 LLM_REASONING_EFFORT=none 和 LLM_TEMPERATURE=0。两项均可选，留空时请求不发送对应参数，保留其他模型原有调用行为。本地模型的默认 temperature 为 1，测试曾出现订单意图被误判为问候，已加强路由提示词并记录最终完整用例结果。容器连接宿主 Ollama 时，服务地址需使用 http://host.docker.internal:11434/v1。

本地接口配置依据 [Ollama OpenAI 兼容文档](https://docs.ollama.com/api/openai-compatibility)。

### GitHub Actions

.github/workflows/quality.yml 在 Push 和 Pull Request 时并行运行 Python 3.11 依赖安装及 pytest、Node.js 24 的 npm ci/lint/TypeScript 检查和生产构建、Docker Compose 配置校验。仅使用只读仓库权限及非敏感测试配置，无需真实模型密钥。基础测试包含 Mock LLM 和 Mock HTTP；六项真实模型测试在 CI 默认跳过，需本机显式启用。测试失败会使相应 Job 失败。

工作流运行记录可在 [GitHub Actions](https://github.com/Jiuaimy/ai-customer-service-agent/actions/workflows/quality.yml) 查看。

工程加固提交 f20e370 的 [Push CI](https://github.com/Jiuaimy/ai-customer-service-agent/actions/runs/46809757183) 和 [Pull Request CI](https://github.com/Jiuaimy/ai-customer-service-agent/actions/runs/46809800784) 均已成功。backend、frontend、compose 三个 Job 全部通过，PR 后端日志为 40 passed、6 skipped，耗时 6.35 秒。真实模型六项测试单独在本机执行，结果见下表。

### 工程加固实测结果（2026-12-02）

| 检查 | 实测结果 |
| --- | --- |
| 本地基础 pytest | 40 项通过，六项需显式开启的真实模型测试默认跳过 |
| 真实 Ollama 模型测试 | 六项通过，102.30 秒，使用 qwen3.5:2b |
| 真实 ModelScope 模型测试 | 六项通过，25.99 秒，使用 Qwen/Qwen3.8-27B |
| 真实测试场景 | 问候、本人订单、缺少编号、跨用户订单、恶意工具参数、客户端超时 |
| strict=True | 已验证请求级兼容及正常 Tool Calling，后端继续强制 Schema 与归属校验 |
| 前端 | npm ci、lint、TypeScript 检查、生产构建通过 |
| Compose | 使用非敏感参数完成配置校验 |

真实模型测试没有使用 Mock HTTP。订单数据库仍为隔离的临时 SQLite 测试库。联调初期发现订单意图误判，最终通过明确路由优先级的提示词及本地模型配置完成完整六项验证，原有权限和错误断言保留。

已知限制包括 Qwen/Qwen3.8-Flash-Next 尚未实测、PostgreSQL 集成与容器实际启动待验收、本地 CPU 推理有较大延迟，以及六个有限用例无法证明生产正确率和正常率达到 99%。客户端超时测试验证 1 毫秒期限下的错误路径，服务端持续无响应需单独验证。

### ModelScope 联调记录

2026-12-02 使用 https://api-inference.modelscope.cn/v1 和 Qwen/Qwen3.8-27B 完成六项真实模型测试，全部通过，耗时 25.99 秒。测试包含问候、本人订单、缺少编号、跨用户订单、恶意工具参数和客户端超时。订单来自隔离测试库，模型 HTTP 请求真实发往 ModelScope。

现有 ChatOpenAI.bind_tools(strict=True, parallel_tool_calls=False) 请求通过联调，无需参数降级。远程测试使用服务默认采样与思考设置，本地 Ollama 的 LLM_REASONING_EFFORT 和 LLM_TEMPERATURE 配置留空。后端 Schema 校验、会话隔离及订单归属检查继续强制执行。

当前本机 .env 已切换至上述 ModelScope 服务。Token 仅保存于被 Git 忽略的本地文件，仓库中的 .env.example 保持无凭据模板。

Session 的线程归属与短事务边界参考 [SQLAlchemy Session 文档](https://docs.sqlalchemy.org/en/20/orm/session_basics.html#is-the-session-thread-safe-is-asyncsession-safe-to-share-in-concurrent-tasks)。
