# WeOUC AI 模型使用分析

## 1. 范围与结论

- 输入模式：源码模式。
- 分析范围：`app/agent`、`app/memory`、`app/tools`、RAG、模型配置、聊天 API、结构化规划服务和相关测试。
- 排除范围：虚拟环境、依赖缓存、密钥值、Git 历史与生成型评测明细。
- 提示词：2 个，和 `translated_prompts/INDEX.md` 一致。

项目存在两条不同的决策链：通用问答链使用规则路由 + SQL/RAG + LLM 生成；课程规划链使用确定性解析、确认和数据库筛选，不依赖 LLM。后者更适合承载可验收的个性化推荐。

## 2. 模型配置

| 场景 | Provider | Model | API Style | API Key Env | Base URL | Streaming | Tools | Reasoning | 代码位置 |
|---|---|---|---|---|---|---|---|---|---|
| 问答生成 | 环境配置；Qwen/DashScope 兼容 | `MODEL_NAME` | OpenAI-compatible / LangChain | `LLM_API_KEY_ENV` 或 `DASHSCOPE_API_KEY` | `LLM_BASE_URL` | 是 | 否 | 可配置 | `app/agent/llm.py:7` |
| 偏好提取 | 同上 | `MODEL_NAME` | OpenAI-compatible / LangChain | 同上 | 同上 | 调用时默认开启但使用一次性 invoke | 否 | 可配置 | `app/memory/preference_extractor.py:29` |

README 和 FastAPI 描述写有 Qwen3.7-max，但运行代码已改为供应商与模型名环境可配置，因此实际生产模型需要由部署配置确认。

## 3. Agent 与数据流

```mermaid
flowchart LR
    U[学生问题] --> R[规则路由]
    R --> S[SQL 课程查询]
    R --> O[官方文档 RAG]
    R --> V[学生经验 RAG]
    R --> N[公告 RAG]
    R --> H[SQL + 学生经验]
    S --> G[证据约束提示词]
    O --> G
    V --> G
    N --> G
    H --> G
    G --> L[OpenAI-compatible LLM]
    L --> SSE[SSE 流式回答]
    SSE --> M[原始对话记录与偏好提取]
```

LangGraph 用于固定节点编排。模型不自主选择工具，路由节点通过关键词决定 SQL、官方 RAG、学生经验 RAG、公告 RAG 或混合检索。聊天接口通过 `astream_events` 转发 token，但返回的 `confidence` 固定为 0.9，并非计算结果。

## 4. AI 场景

### 4.1 可追溯问答

- 触发：`POST /api/v1/chat`。
- 输入：用户问题、规则路由结果和检索证据。
- 输出：SSE 状态、回答片段、来源类型、证据与工具名。
- 提示词：`translated_prompts/course_qa_system_prompt_zh.md`。
- 已证实：SQL、官方文档、学生经验、公告和混合检索节点存在。
- 限制：缺少相似度阈值、证据冲突检测、证据新鲜度门控和真实置信度计算。

### 4.2 对话需求提取

- 触发：聊天流结束。
- 输入：原始问题和完整回答。
- 输出：结构化偏好 JSON 与需求摘要记录。
- 提示词：`translated_prompts/preference_extraction_prompt_zh.md`。
- 限制：在流结束路径同步调用第二次模型；会增加尾部延迟，且异常处理只打印日志。原始对话先于脱敏结果持久化。

### 4.3 确定性课程规划

- 触发：规划 session API。
- 输入：培养方案、课程快照、历史课程和自然语言约束。
- 输出：待确认条件及确定性推荐。
- 已证实：解析、确认、已修排除、课程快照证据和幂等导入均有代码和测试。
- 模型使用：无。该设计避免把关键课程筛选交给生成模型。

## 5. RAG 与证据工程

- 官方文档、学生评价和公告通过 Chroma metadata filter 隔离。
- 审核采集记录先进入 `pending`，批准后才能增量索引。
- RAG 当前使用向量相似度 Top-K；未发现 rerank、最低分阈值、重复证据合并、过期淘汰或撤回同步。
- 提示词规定来源等级，但来源可信度与置信度尚未成为可执行的统一策略对象。

## 6. 已证实与待确认

已证实：FastAPI、LangGraph、SQLAlchemy、Chroma、OpenAI-compatible 模型、SSE、规则路由、来源分层、审核后增量索引、结构化规划和 200 条 SQL-only M1 评测。

待确认或未实现：真实小程序登录授权、生产鉴权、审计日志、限流缓存、可观测性、压测报告、容量模型、真实低置信度计算、FAQ 资产、模型调用量统计、知识时效 SLA 自动监控。

## 7. 一致性声明

提示词确认数、翻译文件数、索引数和本报告引用数均为 2。
