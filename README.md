# AI Customer Service Agent

面向客户服务场景的前后端分离项目。TASK-001 提供 FastAPI 健康检查和 React 连接状态首页。

## 项目结构

- `backend/main.py` 定义健康检查接口和本地开发 CORS。
- `backend/requirements.txt` 声明 FastAPI 和 Uvicorn 依赖。
- `frontend/src/App.tsx` 展示产品简介和后端连接状态。
- `frontend/.env.example` 提供本地后端地址示例。
- `frontend/package.json` 和 `frontend/package-lock.json` 记录前端依赖。

## Windows PowerShell 启动方式

准备 Git、Node.js（项目使用 Node.js 24 开发）、npm 和 uv。以下两个终端都从项目根目录开始。

### 终端一：后端

首次初始化 Python 3.11 虚拟环境并安装依赖：

```powershell
uv python install 3.11
uv venv --python 3.11 --seed .venv
.\.venv\Scripts\python.exe -m pip install -r .\backend\requirements.txt
```

启动后端：

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload
```

### 终端二：前端

首次从仓库启动时，安装依赖并创建本地配置：

```powershell
Set-Location .\frontend
npm.cmd ci
Copy-Item .env.example .env.local
```

如果已有 `.env.local`，保留原文件并确认 `VITE_API_BASE_URL` 指向后端。默认地址是 `http://127.0.0.1:8000`。

在 `frontend` 目录启动前端：

```powershell
npm.cmd run dev -- --host localhost --port 5173 --strictPort
```

## 验收

1. 打开 http://127.0.0.1:8000/docs，确认 Swagger 列出 `GET /api/v1/health`。
2. 用下面的 PowerShell 命令请求健康接口，确认状态码和 JSON。
3. 打开 http://localhost:5173，确认页面显示产品名称、简介和 `Connected`。
4. 只停止后端，确认首页自动显示 `Disconnected`。重启后端后，确认首页自动恢复为 `Connected`。

```powershell
$response = Invoke-WebRequest -UseBasicParsing -Uri 'http://127.0.0.1:8000/api/v1/health'
$response.StatusCode
$response.Content
```

预期状态码为 `200`，响应体为：

```json
{"status":"ok","service":"ai-customer-service-agent","version":"0.1.0"}
```


## 客服对话

首页可以发送消息并展示客服回复。当前后端使用固定回复，对话只保留在当前页面中，刷新后清空。

`POST /api/v1/chat` 接收 JSON：

```json
{"message":"你好，我需要帮助"}
```

成功时返回 HTTP `200`：

```json
{"reply":"你好，我已经收到你的消息。"}
```

消息去掉首尾空白后如果为空，接口返回 HTTP `422`。

### 对话验收

1. 正常发送消息，确认页面显示提问和回复，输入框清空。
2. 输入纯空格，确认页面提示「请输入消息」。
3. 停止后端后发送消息，确认有失败提示且输入保留。
4. 重启后端后直接重试，确认收到回复，之前的对话仍在。