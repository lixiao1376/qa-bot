# AI Coding Knowledge QA

这是一个基于《AI Coding 编程使用手册》的企业内部图文问答助手。项目将 Word 手册解析为 Markdown、图片和结构化元数据，在用户提问时把手册正文、全部图片描述、用户上传截图和会话历史一起发给大模型，生成偏技术支持风格的中文回答。

## 功能概览

- 手册问答：优先依据手册内容回答，手册未覆盖时补充通用技术分析。
- 图片辅助：将手册中的全部图片描述放入模型上下文，并在回答中返回相关图片信息。
- 截图提问：支持上传 PNG、JPG、WebP 报错截图，由多模态模型读取截图内容。
- 会话记忆：前端保存多个会话，并把当前会话的历史文本发给后端，支持指代和上下文追问。
- 使用统计：记录成功/失败次数、耗时、Token 用量和错误信息，并提供管理端查询接口。

## 技术栈

- 后端：Python、FastAPI、Uvicorn、OpenAI SDK
- 前端：原生 HTML / CSS / JavaScript
- 数据处理：python-docx、JSON、Markdown
- 统计存储：SQLite
- 部署：Docker、Docker Compose

## 目录结构

```text
app/                        后端和知识库处理脚本
  main.py                   FastAPI 入口、接口和静态资源挂载
  knowledge_qa.py           问答 Prompt 组装和模型调用
  image_retriever.py        读取全部图片元数据
  image_describer.py        调用多模态模型生成图片描述
  document_parser.py        解析 Word 手册
  analytics.py              使用统计和 SQLite 访问
frontend/                   聊天前端和管理页
knowledge_base/
  source/manual.docx        原始 Word 手册
  processed/manual.md       解析后的手册正文
  processed/chunks.json     结构化文字块
  processed/image_metadata.json
  images/                   从 Word 中提取的图片
tests/                      测试
compose.yaml                Docker Compose 配置
Dockerfile                  容器镜像定义
```

## 配置环境变量

复制示例配置并填写真实值：

```bash
cp .env.example .env
```

`.env` 内容示例：

```dotenv
DEEPSEEK_API_KEY=你的模型服务 API Key
DEEPSEEK_BASE_URL=你的 OpenAI 兼容接口地址
DEEPSEEK_MODEL=模型名称
QA_ANALYTICS_DB=
QA_ANALYTICS_RETENTION_DAYS=90
```

说明：

- `DEEPSEEK_API_KEY`：必填。缺失时后端启动会失败。
- `DEEPSEEK_BASE_URL`：模型服务的 OpenAI 兼容接口地址。
- `DEEPSEEK_MODEL`：问答和图片描述使用的模型名称。
- `QA_ANALYTICS_DB`：SQLite 路径。留空时默认使用 `data/usage.db`。
- `QA_ANALYTICS_RETENTION_DAYS`：统计数据保留天数，默认 90 天。

`.env` 已被 `.gitignore` 忽略，不要把真实 API Key 提交到仓库。

## 本地运行

建议使用 Python 3.12：

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

配置好 `.env` 后启动服务：

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000
```

访问：

```text
http://localhost:8000
```

开发时如需后端代码自动重载，可以启动：

```bash
uvicorn app.main:app --reload --port 8000
```

## Docker 部署

项目提供的 Compose 配置会将当前目录挂载到容器 `/workspace`，并把宿主机 `721` 端口映射到容器 `8000` 端口。

构建并启动：

```bash
sudo docker compose up -d --build
```

访问：

```text
http://服务器IP:721
```

常用运维命令：

```bash
# 查看实时日志
sudo docker logs -f qa-bot

# 重启服务。修改 app/ 或 frontend/ 下的代码后需要执行
sudo docker compose restart app

# 停止服务
sudo docker compose down

# 修改 requirements.txt 或 Dockerfile 后重新构建
sudo docker compose up -d --build
```

由于容器内 Uvicorn 未开启 `--reload`，修改 Python 或前端代码后需要重启容器才能生效。

## 更新知识库

### 1. 替换 Word 手册

将新的 Word 文件放到：

```text
knowledge_base/source/manual.docx
```

### 2. 解析手册

```bash
python -m app.document_parser
```

该脚本会生成或更新：

- `knowledge_base/processed/manual.md`
- `knowledge_base/processed/chunks.json`
- `knowledge_base/processed/image_metadata.json`
- `knowledge_base/images/`

解析时会尽量保留已有图片的描述和关键词，避免重复调用模型。

### 3. 生成缺失的图片描述

```bash
python -m app.image_describer
```

该脚本只会处理没有描述的图片，并逐张保存结果到 `image_metadata.json`。此步骤会调用多模态模型，需要消耗 API 额度。

### 4. 重启服务

```bash
# 本地开发模式：重启 Uvicorn
# Docker 部署模式：
sudo docker compose restart app
```

## 核心实现方式

### 问答链路

```text
用户输入 / 上传截图
        |
        v
frontend/app.js 保存会话并构造 history
        |
        v
POST /ask
        |
        v
app/main.py 校验问题、图片格式和大小
        |
        v
app/knowledge_qa.py 组装上下文
        |
        v
调用 OpenAI 兼容模型接口
        |
        v
返回回答、图片信息和用量统计
```

模型上下文包含：

1. 系统提示词：定义技术支持助手角色、回答策略和诊断规则。
2. 会话历史：当前会话内最多 200 条消息，单条最多 8000 字符，总计最多 120000 字符。
3. 手册正文：`knowledge_base/processed/manual.md`，图片 Markdown 会从正文中移除。
4. 手册图片描述：当前读取 `image_metadata.json` 中的全部图片，保持原始顺序，不做打分、过滤或重排序。
5. 用户上传截图：以多模态 `image_url` 形式附加到当前用户消息。
6. 当前问题：用户本次输入的问题。

### 会话记忆

前端将多个会话保存在浏览器 `localStorage` 中，刷新页面后仍可查看。发送新问题时，前端会抽取当前会话的文本历史，通过 `history` 字段传给后端；后端再清洗、限长，并插入模型消息列表。

会话记忆只保存在当前浏览器中，不是服务端全局记忆。更换浏览器、更换设备、清理浏览器数据或开启新对话后，模型不会记得之前的会话。

### 图片处理

1. `document_parser.py` 从 Word 中按文档顺序提取图片、标题路径和章节信息。
2. `image_describer.py` 调用多模态模型，为图片生成中文描述和检索关键词。
3. `image_retriever.py` 当前直接返回全部图片元数据，保持 JSON 原始顺序。
4. `knowledge_qa.py` 将全部图片描述写入 Prompt，并把图片元数据返回给前端展示。

### 统计分析

每次请求会写入 SQLite：

- 会话 ID、问题、成功或失败状态
- 请求耗时、回答长度、图片数量
- 模型名称、Prompt Token、Completion Token
- 错误信息

统计数据默认保存在 `data/usage.db`，并通过管理端接口查询。

## API 说明

### 健康检查

```http
GET /health
```

返回：

```json
{"status": "healthy"}
```

### 问答接口

```http
POST /ask
Content-Type: application/json
```

请求示例：

```json
{
  "question": "Windows 下如何配置 Codex？",
  "images": [],
  "history": [
    {
      "role": "user",
      "content": "我在使用 Windows。"
    },
    {
      "role": "assistant",
      "content": "好的，后续按 Windows 环境处理。"
    }
  ]
}
```

说明：

- `question`：必填。
- `images`：可选，上传截图的 Data URL，支持 PNG、JPG、WebP。
- `history`：可选，仅允许 `user` 和 `assistant` 角色。

### 管理接口

```http
GET /admin
GET /admin/stats?days=7
GET /admin/events?limit=100&offset=0
```

## 测试

安装开发依赖后运行：

```bash
pip install -r requirements-dev.txt
python -m pytest
```

## 常见问题

### 启动时报缺少 `DEEPSEEK_API_KEY`

检查项目根目录是否有 `.env`，并确认其中配置了有效的 `DEEPSEEK_API_KEY`。

### 请求返回 `Request timed out`

当前模型请求单次超时时间为 180 秒，并配置了 1 次自动重试。如果模型服务持续较慢，可能需要降低 `reasoning_effort`、减少上下文长度，或联系模型服务管理员。

### Docker 命令提示 permission denied

如果当前用户没有 Docker 权限，需要使用 `sudo`，或者请管理员将用户加入 `docker` 用户组。

### 修改代码后没有生效

Docker 部署模式下需要重启容器：

```bash
sudo docker compose restart app
```

如果修改了依赖文件，则需要重新构建镜像。
