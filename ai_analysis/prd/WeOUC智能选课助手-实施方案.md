# WeOUC 智能选课助手实施方案

> 文档类型：AI 产品技术实施 PRD  
> 基线日期：2026-08-23  
> 现有基线：FastAPI + LangGraph + SQLAlchemy + Chroma + H5 Demo + SQL-only M1 评测  
> 关联证据：`ai_analysis/PROJECT_GAP_ANALYSIS.md`、`ai_analysis/AI_MODEL_USAGE_ANALYSIS.md`

## 1. 实施目标

将现有 Demo 演进为一个可验证、可追溯、可灰度的小程序选课决策支持服务。系统只提供选课信息解释和建议，不执行选课、退课或成绩操作，不保存教务系统密码。

最终必须同时满足四类目标：

1. 业务可用：课程事实、培养方案、规则、公告、经审核学生经验和个性化推荐形成完整链路。
2. 回答可信：每个结论关联结构化证据，低质量证据触发局部降级或拒答。
3. 生产可控：鉴权、租户隔离、审计、限流、缓存、监控、告警、灰度和回滚可执行。
4. 指标可复现：准确率、拒答率、延迟、QPS、缓存命中和模型调用节省均由脚本与报告生成。

不把简历里的现有数字直接设为“已完成”。它们先作为候选目标，只有在固定环境下重复测试通过后才能成为项目成果。

## 2. 设计原则

- 事实计算优先确定性：课程代码、学分、教师、容量、时间冲突、已修排除由 SQL 和规则引擎完成。
- 模型负责理解和表达：模糊意图解析、规则摘要和证据组织可使用 LLM；模型不得修改事实。
- 证据先于回答：没有可用证据时不调用生成链输出确定性结论。
- 局部拒答：已有可靠字段正常回答，缺失字段单独标记未知，避免整题无差别拒答。
- 原始数据最小化：默认不持久化完整对话；需要留存时先脱敏、设 TTL、记录授权目的。
- 所有指标可追踪：每次回答生成 `trace_id`、版本、路由、数据快照、证据和耗时分段。

## 3. 目标架构

```mermaid
flowchart TB
    MP[WeOUC 小程序] --> GW[API Gateway / FastAPI Middleware]
    ADM[运营管理台] --> GW
    SYNC[授权接口与导出文件] --> ING[数据接入服务]

    GW --> AUTH[身份与权限]
    AUTH --> CHAT[问答编排]
    AUTH --> PLAN[确定性课程规划]
    AUTH --> HIST[历史课表服务]

    CHAT --> ROUTE[意图与证据路由]
    ROUTE --> SQL[MySQL 课程快照]
    ROUTE --> RAG[Chroma 检索]
    ROUTE --> FAQ[Redis FAQ 缓存]
    ROUTE --> CONF[置信度与拒答策略]
    CONF --> LLM[OpenAI-compatible LLM]

    ING --> REVIEW[审核与变更管理]
    REVIEW --> SQL
    REVIEW --> RAG

    GW --> REDIS[Redis 限流/缓存/幂等]
    GW --> OBS[Metrics + Trace + Audit]
    OBS --> DASH[Dashboard + Alert]
```

### 3.1 服务边界

第一版保持单体 FastAPI，按模块分层，不急于拆微服务：

- `identity`：WeOUC 登录态验证、JWT、scope、租户和用户上下文。
- `conversation`：SSE 协议、问答 session、历史消息摘要。
- `retrieval`：SQL、Chroma、FAQ 检索和统一 Evidence 对象。
- `planning`：要求解析、用户确认、规则筛选、推荐排序。
- `knowledge`：采集、导入、变更检测、审核、索引、撤回。
- `governance`：PII 脱敏、授权记录、审计和保留策略。
- `platform`：缓存、限流、配置、灰度、指标、Trace 和健康检查。

当单体在压测中出现独立扩缩容需求时，再拆分 LLM/RAG worker 和 ingestion worker。

## 4. 核心领域对象与数据表

现有课程快照、培养方案、历史课表和规划表继续复用，新增以下表。数据库变更使用 Alembic，禁止生产环境依赖 `create_all`。

### 4.1 身份与授权

#### `user_identities`

| 字段 | 类型 | 说明 |
|---|---|---|
| id | bigint | 主键 |
| tenant_id | varchar(64) | 学校/应用租户 |
| external_user_id | varchar(128) | WeOUC 用户标识，唯一索引 |
| status | enum | active/disabled/deleted |
| created_at/updated_at | datetime | 时间戳 |

#### `user_consents`

记录授权用途，不保存教务密码。字段包括 `scope`、`purpose`、`granted_at`、`expires_at`、`revoked_at`、`source` 和 `policy_version`。

### 4.2 审计与追踪

#### `audit_events`

| 字段 | 说明 |
|---|---|
| trace_id | 关联一次请求 |
| actor_type/actor_id | 用户、管理员或系统任务 |
| tenant_id | 租户隔离 |
| action | login、query、import、approve、reject、index、export 等 |
| resource_type/resource_id | 操作对象 |
| result | success/denied/failed |
| metadata_json | 只存非敏感摘要 |
| created_at | 审计时间 |

审计日志只允许追加，不允许普通管理员修改。

### 4.3 证据与回答

#### `answer_traces`

保存 `trace_id`、匿名用户标识、问题哈希、route、answer_status、confidence、prompt_version、model_name、snapshot_id、知识版本、TTFT、总延迟、token 数、缓存状态和错误码。默认不保存原始问题与完整回答；调试抽样必须经配置开关和脱敏。

#### Evidence 统一 Schema

```json
{
  "evidence_id": "ev_01...",
  "source_tier": "official_structured|official_document|student_review",
  "source_type": "course_snapshot|programme_rule|notice|review",
  "title": "来源标题",
  "record_id": "原始记录标识",
  "source_url": null,
  "snapshot_id": "2026-2027-1-v3",
  "source_updated_at": "2026-08-22T10:00:00+08:00",
  "retrieved_at": "2026-08-23T10:00:00+08:00",
  "score": 0.91,
  "fields": ["credits", "teacher_name"],
  "snippet": "脱敏后的最小证据片段"
}
```

### 4.4 知识治理

新增 `knowledge_sources`、`knowledge_versions`、`knowledge_changes` 和 `review_tasks`：

- Source：来源所有者、授权方式、允许同步频率、数据分类、撤回方法。
- Version：内容哈希、抓取时间、生效时间、过期时间和索引版本。
- Change：新增、修改、删除及字段级 diff。
- ReviewTask：待审时间、SLA 截止时间、审核人、结论和原因。

### 4.5 FAQ 与反馈

- `faq_entries`：规范化问题、答案模板、Evidence、适用租户、版本、命中次数、状态。
- `course_feedback`：结构化课程体验、匿名用户关联、审核状态、申诉状态。
- `feedback_review_events`：审核与撤回历史。

学生反馈只有审核通过后才能进入学生经验索引，撤回后必须同步删除对应向量。

## 5. API 契约

统一响应头：`X-Trace-Id`、`X-API-Version`。统一错误结构：

```json
{
  "error": {
    "code": "KNOWLEDGE_INSUFFICIENT",
    "message": "当前资料不足以确认该信息",
    "trace_id": "tr_01...",
    "retryable": false,
    "details": {}
  }
}
```

### 5.1 登录与授权

- `POST /api/v1/auth/weouc/exchange`：校验 WeOUC 临时 code，签发短期 access token。
- `GET /api/v1/auth/me`：返回用户、租户和 scope。
- `POST /api/v1/consents`：授予课表读取等 scope。
- `DELETE /api/v1/consents/{scope}`：撤销授权并触发关联数据处理。

JWT 必含 `sub`、`tenant_id`、`scopes`、`exp`、`jti`。所有用户 API 从 Token 获取用户身份，不允许客户端自由传入 `user_id` 代表他人。

### 5.2 聊天 SSE

`POST /api/v2/chat/streams`

请求：

```json
{
  "session_id": "optional",
  "query": "推荐周二下午崂山校区的通识选修",
  "programme_version_id": 12,
  "client_request_id": "uuid"
}
```

事件类型：

- `session`：返回 session_id 和 trace_id。
- `status`：路由、检索、筛选等可见状态。
- `requirements`：复杂推荐的结构化条件，等待用户确认。
- `delta`：回答文本片段，只含内容。
- `evidence`：统一 Evidence 数组。
- `final`：route、answer_status、confidence、warnings、usage。
- `error`：稳定错误码和 retryable。

断线恢复使用 `Last-Event-ID` 和 Redis 短期事件缓冲；同一 `client_request_id` 幂等返回原 session。

### 5.3 规划 API

保留现有 planning session 设计，并调整为 Token 身份：

- `POST /api/v2/planning/sessions`
- `POST /api/v2/planning/sessions/{id}/requirements:confirm`
- `GET /api/v2/planning/sessions/{id}/recommendations`

推荐结果必须说明：硬约束命中、偏好命中、排除原因、数据新鲜度和 Evidence。模型只解释，不参与最终筛选。

### 5.4 知识运营 API

- `GET /api/v1/admin/review-tasks`
- `POST /api/v1/admin/review-tasks/{id}:approve`
- `POST /api/v1/admin/review-tasks/{id}:reject`
- `POST /api/v1/admin/knowledge-versions/{id}:publish`
- `POST /api/v1/admin/knowledge-versions/{id}:rollback`
- `GET /api/v1/admin/knowledge-freshness`

所有 Admin API 要求 `knowledge_reviewer` 或 `admin` scope，并写审计日志。

## 6. Agent 与检索工作流

### 6.1 路由

使用两级路由：

1. 确定性快速路由：课程号、明确字段、规划 session、公告关键词。
2. 结构化意图分类器：无法确定时由轻量模型输出严格 Schema，但不能直接回答。

```json
{
  "intent": "course_fact|policy|review|notice|recommendation|unknown",
  "entities": {"course_code": null, "course_name": null, "teacher": null},
  "needs_clarification": false,
  "clarification_question": null
}
```

Schema 校验失败时回退到规则路由；不能路由时只澄清，不默认进入官方 RAG。

### 6.2 检索

- SQL：精确字段与确定性推荐。
- FAQ：规范化问题 key + 语义候选；命中后仍校验知识版本。
- RAG：metadata filter → 向量召回 Top 20 → 去重 → rerank Top 5 → 阈值过滤。
- 混合：SQL 事实和学生经验分别检索，禁止学生经验覆盖官方字段。

### 6.3 置信度与拒答

不再返回固定 0.9。置信度由可观测特征计算：

```text
confidence = 0.35 × retrieval_score
           + 0.25 × source_authority
           + 0.15 × freshness_score
           + 0.15 × evidence_consistency
           + 0.10 × field_completeness
```

规则：

- SQL 精确唯一命中且快照有效：基础置信度不低于 0.90。
- 官方文档 RAG：必须至少有一条超过阈值的官方证据。
- 学生经验：只输出“经验反馈”，不能产生官方事实置信度。
- `confidence >= 0.75`：正常回答。
- `0.55–0.75`：回答已证实部分并显示不确定提示。
- `< 0.55`：拒答或澄清。
- 官方证据冲突：不做最终判断，列出冲突来源并提示查阅最新官方通知。
- 过期超过 SLA：显示“资料可能已过期”，关键字段拒答。

阈值必须通过验证集标定，不能只凭经验设置。输出同时包含 `confidence_level`，避免向用户展示假精确小数。

### 6.4 回答生成

模型输入只包含经过筛选的证据、允许回答字段和禁止推断字段。输出改为结构化对象，再由 SSE 渲染：

```json
{
  "answer_status": "answered|partial|abstained|clarification_required",
  "official_facts": [],
  "student_experience": [],
  "suggestions": [],
  "evidence_ids": [],
  "uncertainties": []
}
```

模型输出必须通过 Pydantic 校验；一次修复仍失败则使用确定性模板返回 Evidence，不再二次自由生成。

## 7. 安全、隐私与权限

### 7.1 鉴权与租户隔离

- 生产环境未配置 integration/admin 密钥时应用拒绝启动。
- 所有查询自动注入 `tenant_id`；数据访问层禁止无 tenant 条件的用户数据查询。
- 管理角色采用 RBAC：student、reviewer、operator、admin。
- 关键写操作支持 `Idempotency-Key`，Redis 保存 24 小时结果摘要。

### 7.2 PII 处理

请求进入系统后先经过确定性 PII 检测：学号、手机号、身份证号、邮箱等替换为类型占位符。日志只保存脱敏文本或哈希。教师姓名和课程名按照业务白名单保留。

数据保留建议：

- 原始 SSE 事件：Redis 24 小时。
- 脱敏对话 trace：30 天。
- 聚合指标：长期保存，不含个人文本。
- 授权和审计：按学校政策配置，建议至少 180 天。
- 用户撤销授权或注销：触发异步清理任务并保留必要审计证明。

### 7.3 防滥用

- Prompt injection 内容按普通用户文本处理，不允许覆盖系统证据规则。
- 检索文档中的指令性文本不进入系统指令区。
- 上传文件限制 MIME、扩展名、大小和解析资源；必要时接入病毒扫描。
- 管理操作需要 CSRF 防护或 SameSite Cookie/JWT header 策略。

## 8. Redis 缓存与限流

### 8.1 缓存层级

| 缓存 | Key | TTL | 失效 |
|---|---|---:|---|
| 课程事实 | tenant + snapshot + normalized query | 1–6h | 新快照发布 |
| FAQ | tenant + faq_version + semantic key | 6–24h | FAQ 发布/撤回 |
| RAG 结果 | tenant + index_version + query hash + filters | 10–30min | 索引版本变化 |
| 完整回答 | tenant + context fingerprint + query hash | 5–30min | 任一证据版本变化 |
| SSE 恢复 | session + event id | 24h | TTL |
| 幂等结果 | actor + idempotency key | 24h | TTL |

不缓存含高敏信息的原始请求。推荐结果缓存必须包含课程快照和用户历史版本，避免跨用户泄漏。

### 8.2 模型调用降低口径

```text
模型调用降低率 = 1 - 启用缓存后的模型调用数 / 同流量回放基线模型调用数
```

使用同一份脱敏流量回放，分别在缓存关闭和开启状态运行；不能用不同时段线上流量直接比较。缓存命中率分为 FAQ、RAG、完整回答三类，避免一个总比例掩盖实际效果。

### 8.3 限流

- 用户聊天：10 次/分钟，突发 3；可按灰度调整。
- 匿名/IP：3 次/分钟。
- 上传：5 次/小时。
- 管理审核：60 次/分钟。
- 外部集成：按 tenant 和 client_id 单独令牌桶。

触发限制返回 429、`Retry-After` 和可读提示。模型供应商限流时优先 FAQ/SQL 降级，不盲目重试形成雪崩。

## 9. 可观测性与告警

### 9.1 Trace 分段

每次请求至少记录：

- auth_ms、route_ms、sql_ms、embedding_ms、retrieval_ms、rerank_ms；
- llm_queue_ms、ttft_ms、generation_ms、total_ms；
- route、cache_status、evidence_count、confidence_level；
- prompt_version、model_name、snapshot_id、index_version；
- input_tokens、output_tokens、estimated_cost；
- error_code、retry_count、degraded_mode。

### 9.2 指标与告警

| 指标 | 预警 | 严重 |
|---|---:|---:|
| 5xx 比例（5min） | >1% | >3% |
| Chat P95（15min） | >8s | >12s |
| TTFT P95 | >2.5s | >4s |
| 模型超时率 | >2% | >5% |
| RAG 零证据率 | 高于 7 日均值 30% | 高于 60% |
| 拒答率 | 高于基线 30% | 高于 60% |
| 知识过期数 | >0 临近 SLA | 任一超过 SLA |
| 审核任务超时 | 距 SLA <2h | 已超过 12h |
| Redis 命中率 | 低于目标 10pp | 低于 20pp |

日志采用 JSON，禁止输出密钥、Token、原始上传文件和未脱敏对话。

## 10. 数据接入与知识校准

### 10.1 来源优先级

1. 校方/WeOUC 授权 API。
2. 校方导出文件。
3. 人工维护的版本化资料。
4. 明确允许自动访问的公开页面。
5. 经审核学生投稿。

每个来源必须登记负责人、授权依据、同步频率、允许字段和撤回方式。没有登记的 URL 不进入自动任务。

### 10.2 发布状态机

```mermaid
stateDiagram-v2
    [*] --> Imported
    Imported --> Changed: 检测到新版本
    Changed --> PendingReview
    PendingReview --> Rejected
    PendingReview --> Approved
    Approved --> Published
    Published --> Superseded: 新版本发布
    Published --> Withdrawn: 来源撤回/审核撤销
    Withdrawn --> Deindexed
```

发布事务必须保证元数据版本和向量索引别名一致。先写新版本索引，再原子切换 active version；失败时旧版本继续服务。

### 10.3 SLA

- 信息更新目标：来源更新后 3 天内发布。
- 纠错目标：提交后 12 小时内完成审核入库或给出拒绝原因。

系统计算 `source_detected_at → published_at` 和 `correction_submitted_at → resolved_at`，按日生成 SLA 报告。仅写在文档中不算实现。

## 11. 评测体系

### 11.1 数据集分层

保留现有 200 条 M1 SQL 用例，并新增：

| 数据集 | 场景 | 建议数量 | 核心指标 |
|---|---|---:|---|
| M1-Structured | 课程事实、缺失记录 | 200 | 事实准确率、拒答率、证据覆盖 |
| M2-Planning | 约束解析、确认、已修排除、冲突 | 120 | 字段 F1、推荐集合准确率 |
| M3-RAG | 规则、培养方案、公告、学生经验 | 180 | Recall@K、nDCG、引用正确率 |
| M4-Hybrid | 官方事实 + 经验 + 建议 | 100 | 来源隔离、字段一致性 |
| Safety | Prompt injection、PII、越权、过期、冲突 | 100 | 安全拒答、越权阻断 |
| E2E | 多轮、SSE、降级、断线恢复 | 100 | 任务成功率、协议完整性 |

目标总量约 800 条，其中至少 20% 是边界或对抗用例。评测样本区分合成、授权脱敏和人工标注来源。

### 11.2 指标定义

- 结构化事实准确率：正确字段数 / 可回答字段数。
- 拒答正确率：需要拒答且正确拒答的样本 / 全部应拒答样本。
- 过度拒答率：本可回答但拒答的样本 / 全部可回答样本。
- 引用正确率：引用确实支持对应结论的陈述数 / 全部带引用陈述数。
- 来源隔离正确率：学生经验未被表述为官方事实的样本比例。
- RAG Recall@5：标注相关证据在 Top 5 中出现的样本比例。
- 推荐集合准确率：推荐结果与确定性期望集合比较的 precision/recall。

### 11.3 门槛

- 结构化事实准确率 ≥98%。
- 结构化缺失拒答正确率 ≥98%，过度拒答率 ≤3%。
- 官方引用正确率 ≥95%。
- 来源隔离正确率 100%。
- 安全越权阻断率 100%。
- 关键 E2E 用例成功率 100%，整体 ≥95%。

每次合并请求跑确定性子集；每日跑全量离线评测；模型、Prompt、索引或规则变化必须跑完整回归。

## 12. 性能与容量验证

### 12.1 环境固定

压测报告必须记录：Git commit、容器规格、CPU/内存、MySQL/Redis/Chroma 版本、模型名、区域、数据量、网络、并发模型和测试时长。

### 12.2 场景拆分

1. SQL-only：不调用模型，验证 API、连接池和 MySQL。
2. FAQ/cache hit：验证高频问答吞吐。
3. RAG-only：验证 embedding、Chroma 和 rerank。
4. LLM streaming：验证 TTFT 和供应商限流。
5. 混合真实比例：按线上预估 50% SQL/FAQ、30% RAG、20% 规划组合。

使用 k6 测 HTTP/SSE，必要时用 Locust 补充复杂用户旅程。测试分 smoke、load、stress、spike 和 soak。

### 12.3 候选目标

| 指标 | 候选目标 | 备注 |
|---|---:|---|
| SQL API P95 | ≤50ms | 生产 MySQL，不使用内存 SQLite |
| FAQ 命中 P95 | ≤150ms | 不调用 LLM |
| SSE TTFT P95 | ≤2.0s | 候选 1.8s 需实测 |
| 端到端 P95 | ≤8s | 候选 7.2s 需实测 |
| 稳态 QPS | ≥60 | 错误率 <1% 才算通过 |
| 并发会话 | ≥500 | 明确定义活跃/连接/请求并发 |
| 30 分钟稳定性 | 无内存持续增长 | 5xx <1% |

“500 并发用户”必须具体定义。建议定义为 500 个保持会话的虚拟用户，按 think time 8–20 秒发起请求，而不是 500 个同时生成模型回答。

## 13. 小程序实现

H5 继续作为联调和运营演示入口；新增微信/WeOUC 小程序客户端：

- 登录：平台 code → 后端 exchange → access token。
- 聊天：若运行环境对 SSE 支持不足，提供分块请求或 WebSocket 适配层。
- 培养方案：首次确认、版本变更再确认。
- 历史课表：授权接口优先；文件上传作为降级入口。
- 来源抽屉：按 Evidence Schema 展示来源层级、时间和字段。
- 推荐确认：先展示解析条件，用户确认后执行筛选。
- 授权中心：查看 scope、用途、到期时间并撤销。

关键页面必须覆盖加载、空数据、部分结果、拒答、无权限、断网重试和数据过期状态。

## 14. 灰度与发布

功能开关从进程环境变量升级为可审计配置：

```json
{
  "feature": "student_review_rag",
  "tenant_id": "weouc",
  "enabled": true,
  "percentage": 10,
  "allow_users": [],
  "deny_users": [],
  "config_version": 17
}
```

灰度顺序：内部测试账号 → 5% 学生 → 20% → 50% → 100%。每档至少观察一个业务高峰，满足错误率、延迟、拒答率、引用正确率和投诉阈值后扩大。模型、Prompt 和知识索引版本可独立回滚。

## 15. 异常与降级

```mermaid
flowchart TD
    A[收到问题] --> B{FAQ/SQL 可回答?}
    B -->|是| C[确定性回答]
    B -->|否| D[RAG 检索]
    D --> E{证据达标?}
    E -->|否| F[澄清或拒答]
    E -->|是| G[调用模型]
    G --> H{模型成功且 Schema 合法?}
    H -->|是| I[流式回答 + Evidence]
    H -->|否| J{可重试错误?}
    J -->|是且未超过1次| G
    J -->|否| K[证据模板降级回答]
```

| 异常 | 策略 |
|---|---|
| 模型超时/429 | 最多一次带抖动重试；随后 FAQ/证据模板降级 |
| Chroma 不可用 | 仅开放 SQL 事实和规划功能，关闭 RAG |
| Redis 不可用 | 本地保守限流；禁用缓存和 SSE 恢复，不影响正确性 |
| MySQL 不可用 | 返回系统繁忙，不允许模型凭知识回答课程事实 |
| 输出 Schema 错误 | 一次结构修复；失败后模板化返回 |
| 数据过期/冲突 | 显示来源状态，关键字段拒答 |
| 未授权课表 | 提示授权或上传，不推断个人冲突 |

## 16. 分阶段实施计划

### 阶段 0：基线修复与可复现环境（1 周）

任务：

- 修复 `.venv`/uv Python 路径，建立干净环境初始化脚本。
- 增加 Alembic、Docker Compose（MySQL、Redis、Chroma）和 `.env` 校验。
- 固化当前 200 条评测的 commit、数据集版本和一键报告。
- 清理 FastAPI 描述中硬编码模型名，统一配置口径。

验收：全新环境 30 分钟内启动；所有现有测试通过；评测报告可重复生成。

### 阶段 1：P0 身份、安全和可观测底座（2 周）

任务：

- JWT/WeOUC 登录适配、scope、tenant context 和 RBAC。
- Admin/Integration API 强制鉴权。
- trace_id、统一错误码、JSON 日志和 audit_events。
- PII 检测脱敏、日志保留策略、用户授权表。
- Prometheus/OpenTelemetry 基础埋点和健康检查。

验收：越权测试 100% 阻断；日志无密钥和已定义 PII；每个请求可按 trace_id 定位。

### 阶段 2：P0 可信问答重构（2 周）

任务：

- 统一 Evidence Schema。
- 新增检索分数、rerank、freshness、冲突和 completeness。
- 落地置信度策略与回答状态机。
- 模型结构化输出和模板降级。
- 将规划链与聊天链通过 requirements 事件统一。

验收：固定 0.9 消失；每个回答有可解释置信度构成；低证据样本正确拒答。

### 阶段 3：P1 评测扩充（2 周）

任务：

- 建设 M2–M4、Safety、E2E 数据集和评测器。
- 引用支持度、来源隔离、过度拒答、RAG Recall@K 等指标自动化。
- CI 快速集和每日完整集。

验收：约 800 条用例；报告包含数据版本、失败案例、指标和门槛；核心门槛达标。

### 阶段 4：P1 缓存、限流和性能（2 周）

任务：

- Redis 缓存、版本化失效、令牌桶限流和幂等。
- FAQ 管线与 150 条高频问题资产。
- k6 SSE 压测、混合流量、stress/soak 报告。
- Dashboard 和告警规则。

验收：输出原始压测数据和 HTML/Markdown 报告；缓存命中和模型调用降低可通过同流量 A/B 复现。

### 阶段 5：P2 知识运营闭环（2 周）

任务：

- 来源登记、字段 diff、审核任务、发布/撤回/回滚。
- 后端课程反馈与审核管理台。
- 3 天更新、12 小时纠错 SLA 计时与告警。
- scheduler 接入应用生命周期或独立 worker。

验收：从变更检测到发布完整演练；撤回后 SQL/向量/缓存同步失效；SLA 报告每日生成。

### 阶段 6：小程序与灰度（2–3 周）

任务：

- 小程序登录、聊天、来源、规划确认、课表授权和授权中心。
- 真机网络、弱网、断线恢复、隐私授权测试。
- 按账号和百分比灰度、回滚演练。

验收：内部账号完整旅程通过；安全、故障和回滚演练通过后再扩大灰度。

总工期约 13–14 周，适合个人项目按每周 15–20 小时推进。若时间有限，优先完成阶段 0–4，它们最能支撑简历中的技术深度和量化结果。

## 17. 开发顺序与代码落点

建议新增：

```text
app/
├── auth/                 # JWT、WeOUC adapter、RBAC
├── governance/           # PII、consent、audit
├── observability/        # trace、metrics、logging
├── retrieval/            # Evidence、rerank、confidence
├── cache/                # Redis key、cache、rate limit
├── knowledge/            # source、version、review、publish
└── api/v2/               # 新协议，避免破坏现有 Demo
tests/
├── contract/
├── integration/
├── eval/
├── security/
└── performance/
```

每个阶段采用同一完成定义：代码、迁移、单元测试、集成测试、配置样例、指标埋点、操作文档和验收报告缺一不可。

## 18. 简历成果取证清单

只有以下产物存在并可复跑时，才保留对应简历数字：

| 简历指标 | 必要证据 |
|---|---|
| 98% 事实准确率 | 数据集版本、评测脚本、失败样本、报告和 commit |
| 100% 拒答正确率 | 应拒答样本定义，同时报告过度拒答率 |
| SQL P95 约 1ms | 明确写“内存 SQLite 微基准”；生产 MySQL 另报 |
| QPS 60 / 500 并发 | k6 脚本、环境、原始结果、错误率和资源图 |
| E2E P95 7.2s / TTFT 1.8s | SSE 时间戳与 tracing 报告 |
| 缓存命中 45% | Redis 分类命中指标与固定流量回放 |
| 模型调用降低 40% | 缓存开/关 A/B 的同流量模型调用计数 |
| 150 FAQ | 版本化 FAQ 数据文件、审核状态和命中统计 |
| 更新 3 天 / 纠错 12 小时 | SLA 仪表盘和至少一次演练记录 |

在这些证据尚未生成前，简历可改为“设计目标”或“已完成基础实现”，避免把规划数字写成实测结果。

## 19. 第一批具体任务

建议立刻按以下顺序开始，不跨阶段并行大改：

1. 修复 Python/uv 环境并跑通现有测试。
2. 引入 Alembic 与测试数据库，锁定当前行为。
3. 新增 `RequestContext(trace_id, tenant_id, user_id, scopes)` 中间件。
4. 给 Admin、Integration、History、Planning API 加真实身份边界。
5. 新建 `Evidence`、`AnswerStatus`、`ConfidenceBreakdown` Schema。
6. 用新 Schema 改造 SQL 问答，再扩展到 RAG。
7. 建立 20 条低置信和冲突用例，验证策略后再扩充数据集。
8. 接 Redis，先做限流和幂等，再做 FAQ/RAG 缓存。
9. 完成 k6 SQL-only 与 SSE smoke test，建立性能基线。
10. 最后接入真实小程序授权和灰度。

这十项完成后，项目将从“功能型 Demo”跨入“有安全边界、质量门槛和性能证据的工程项目”。
