# VidSum · 视频字幕智能总结与分析

> 输入 B站 / 抖音 长视频链接 → 自动提取字幕或语音转写 → 长文本分段 → 大模型逐段总结 → 合并生成结构化「知识卡片」→ Web 页面展示 / 保存 / 导出。

一个为**简历作品集**打造的端到端 AI 全栈项目，覆盖「内容提取 → 文本处理 → 大模型总结 → 前端展示」的完整链路。

---

## ✨ 功能特性

- **多平台支持**
  - B站：直接调用字幕 API（CC 字幕 / AI 字幕），无字幕时自动回退到本地语音识别。
  - 抖音：无字幕 API，统一走「`yt-dlp` 下载音频 + 本地 Whisper 转写」。
- **两段式总结（核心）**：先并发逐段总结，再调用一次大模型合并为结构化知识卡片。
- **知识卡片**：一句话概述 / 核心要点 / 时间线 / 金句概念 / 延伸问题 / 行动建议。
- **流式进度**：基于 SSE（Server-Sent Events）实时推送「提取 → 分段 → 总结第 i/N 段 → 合并」进度。
- **持久化与导出**：SQLite 保存历史卡片，支持导出 Markdown / JSON，以及浏览器打印为 PDF。
- **低成本 & 隐私友好**：大模型默认 DeepSeek（OpenAI 兼容），语音识别完全本地离线。
- **零配置演示模式**：未填 API Key 时自动进入 MOCK 模式，无需密钥即可跑通全链路看效果。

---

## 🏗 技术架构

```
用户输入链接
    ↓
[extractors] 提取字幕 / 语音转写
   ├─ BilibiliExtractor：字幕 API（主） + ASR 兜底
   └─ DouyinExtractor ：yt-dlp 下载 + faster-whisper 转写
    ↓
[pipeline.segmenter] 长文本分段（按句边界，可重叠，映射时间戳）
    ↓
[pipeline.llm] 大模型客户端（异步并发 + JSON 模式，含 MOCK）
    ↓
[pipeline.card] 两段式总结
   ├─ summarize_segments：逐段并发总结
   └─ build_card：合并为知识卡片
    ↓
[db] SQLite 持久化
    ↓
[FastAPI + SSE] 流式推进度 + 提供 REST API
    ↓
[前端单页] 输入 / 进度 / 卡片渲染 / 我的卡片 / 导出
```

### 目录结构

```
vidsum/
├── README.md
├── requirements.txt
├── .env.example
├── test_e2e.py              # 端到端自测（MOCK 模式，无需密钥）
└── backend/
    ├── main.py              # FastAPI 入口：SSE 分析接口 / CRUD / 导出 / 静态托管
    ├── config.py            # 读取 .env，集中配置
    ├── db.py                # SQLite 存储
    ├── schemas.py           # Pydantic 数据模型
    ├── extractors/
    │   ├── base.py          # 提取器抽象基类
    │   ├── bilibili.py      # B站字幕 API + ASR 兜底
    │   ├── douyin.py        # 抖音下载 + 转写
    │   └── asr.py           # faster-whisper 封装（惰性加载、线程安全）
    ├── pipeline/
    │   ├── segmenter.py     # 长文本分段 + 时间戳映射
    │   ├── llm.py           # 大模型客户端（异步并发 + MOCK）
    │   └── card.py          # 两段式总结 → 知识卡片
    └── static/              # 前端单页（零构建）
        ├── index.html
        ├── app.js
        └── style.css
```

---

## 🚀 快速开始

### 1. 安装依赖

```bash
cd vidsum
pip install -r requirements.txt
```

> `faster-whisper` 首次使用会按需下载语音识别模型（默认 `small`，约 240MB）。

### 2. 配置

复制配置模板并填入你的大模型 Key：

```bash
cp .env.example .env
```

编辑 `.env`（至少填 `LLM_API_KEY`）：

```ini
LLM_BASE_URL=https://api.deepseek.com/v1
LLM_API_KEY=你的_deepseek_key        # 不填则自动进入演示(MOCK)模式
LLM_MODEL=deepseek-chat
WHISPER_MODEL=small                  # 中文建议 small 及以上
```

> 没有 Key 也能跑：不填 `LLM_API_KEY` 时项目自动进入 MOCK 模式，全链路可演示（卡片为占位结构）。

### 3. 运行

```bash
python -m backend.main
```

打开浏览器访问 <http://localhost:8000> ，粘贴 B站 / 抖音 链接即可。

> 或用 uvicorn：`uvicorn backend.main:app --reload --port 8000`

---

## 🧪 自测

项目内置端到端测试（MOCK 模式，不依赖外网与密钥）：

```bash
python test_e2e.py
```

会验证：长文本分段 → 两段式总结 → SSE 流水线 → 卡片落库 → Markdown/JSON 导出 → 列表与删除。

---

## ⚙️ 关键配置项（.env）

| 配置 | 说明 | 默认 |
| --- | --- | --- |
| `LLM_BASE_URL` | OpenAI 兼容接口地址 | `https://api.deepseek.com/v1` |
| `LLM_API_KEY` | 大模型 Key（为空则 MOCK） | 空 |
| `LLM_MODEL` | 模型名 | `deepseek-chat` |
| `SEGMENT_MAX_CHARS` | 每段最大字符数 | `1500` |
| `SEGMENT_OVERLAP` | 段间重叠字符数 | `0` |
| `LLM_CONCURRENCY` | 逐段总结并发数 | `4` |
| `WHISPER_MODEL` | ASR 模型（tiny/base/small…） | `small` |
| `WHISPER_DEVICE` | 推理设备 | `cpu` |
| `WHISPER_COMPUTE_TYPE` | 量化类型 | `int8` |
| `BILI_COOKIE` | 可选，B站限流时提升字幕成功率 | 空 |
| `DOUYIN_COOKIES` | 可选，抖音下载所需 cookies.txt 路径 | 空 |

---

## 📌 说明与边界

- **B站字幕**：多数带字幕视频可直接提取；极少数无字幕视频会自动走本地 Whisper 转写（需下载音频，首次较慢）。若某些视频返回空字幕，可在 `.env` 配置 `BILI_COOKIE`。
- **抖音**：无公开字幕 API，必须下载音频后本地转写；部分视频需要登录态，配置 `DOUYIN_COOKIES=cookies.txt` 即可。
- **大模型**：支持任意 OpenAI 兼容服务（DeepSeek / OpenAI / 通义 / 本地 Ollama 等），改 `.env` 即可切换。

---

## 💡 简历亮点（可直接引用）

- **端到端 AI 流水线**：自主设计「内容提取 → 长文本分段 → 并发总结 → 结构化合并」的完整处理链路。
- **多平台适配**：B站字幕 API 直取 + 抖音/无字幕视频的「下载音频 + 本地 Whisper 离线 ASR」兜底方案。
- **工程能力**：FastAPI 异步并发、SSE 流式进度、Pydantic 校验、SQLite 持久化、零构建前端、适配器模式（Extractor 抽象）。
- **成本与隐私意识**：默认选用低成本 DeepSeek，语音识别本地离线，可配置多 LLM；提供 MOCK 模式便于演示与测试。
- **可扩展设计**：Extractor / LLMClient 均为可替换抽象，新增平台或模型仅需实现同一接口。

---

## 🔧 后续可扩展

- 接入 RAG：把历史卡片向量化，做跨视频问答。
- 批量处理：支持播放列表 / 合集一次性总结。
- 用户系统：多用户、登录与私有卡片。
- 更高质量 ASR：支持 `large-v3` 或火山/讯飞等中文 ASR 服务。
