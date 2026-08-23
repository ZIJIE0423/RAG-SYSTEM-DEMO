# 简历描述与项目现状差距分析

## 1. 总体判断

当前项目已经具备“可运行 Demo + M1 结构化验收”的基础，核心架构方向与简历一致。但简历成果部分混合了已复现指标、目标指标和尚无证据的生产指标。若用于面试，最容易被追问的不是 FastAPI/RAG，而是 60 QPS、500 并发、7.2 秒、1.8 秒、45% 缓存命中、40% 模型降量、150 FAQ、3 天/12 小时 SLA 如何测得和持续保障。

## 2. 逐项对照

| 简历陈述 | 状态 | 代码或报告证据 | 主要缺口 |
|---|---|---|---|
| MySQL 课程快照库 | 已实现 | `app/models/planning.py`、`app/services/course_data_service.py` | 本地默认 SQLite；真实 MySQL 部署与迁移未验证 |
| Chroma 向量库与 RAG | 已实现基础链路 | `app/rag/vector_store.py`、`app/tools/rag_tools.py` | 无阈值、rerank、召回质量评测和过期治理 |
| FastAPI + LangGraph | 已实现 | `app/main.py`、`app/agent/workflow.py` | 通用问答和规划链尚未统一会话协议 |
| 结构化、官方规则、学生经验、混合问答 | 已实现基础链路 | `app/agent/workflow.py` | 学生经验开关未约束旧聊天路由；缺 E2E RAG 评测 |
| 证据分层 | 已实现基础机制 | `app/agent/policies.py`、RAG metadata filter | 主要靠提示词；缺统一策略引擎和证据冲突处理 |
| 低置信拒答 | 部分实现 | 无结果字符串触发拒答 | `confidence` 固定 0.9；无可计算置信度与阈值 |
| 流式交互 | 已实现 Web/H5 Demo | `app/api/chat.py:29`、`frontend/assets/js/chat.js` | 非真实微信小程序；缺断线续传和错误协议 |
| 课表授权 | 原型/部分实现 | 历史课表上传 API；前端 localStorage 模拟授权 | 无 WeOUC OAuth、scope、撤销授权和审计 |
| 来源展示 | 已实现 Demo | SSE 包含来源和证据；前端依据抽屉 | 证据结构仍有字符串形式，缺稳定 citation schema |
| 授权接口/导出文件/人工维护 | 部分实现 | integration API、文件导入 | integration token 为空时等于不鉴权；无管理控制台 |
| 合规定时同步与变更检测 | 部分实现 | 周任务、hash 去重、pending 审核 | scheduler 未见接入应用生命周期；无 robots/许可台账、字段级 diff |
| 人工审核后增量入库 | 已实现基础链路 | admin approve/index、incremental indexer | Admin API 无鉴权；批准和索引不是原子工作流 |
| 数据脱敏 | 部分实现且有风险 | 偏好提取提示词、匿名摘要 | 原始问题/回答明文落库；无确定性 PII 脱敏与保留策略 |
| 权限审计 | 未实现 | Admin 文件明确 TODO | 缺 RBAC、审计事件、trace/user/tenant 关联 |
| 限流缓存 | 未实现 | 仅规划文档提及 | 无 Redis、限流中间件、缓存键与失效策略 |
| 监控告警 | 未实现 | 仅规划文档提及 | 无 metrics、trace、dashboard、alert rule |
| 灰度发布 | 部分实现 | 静态功能开关 | 无用户/租户百分比灰度、配置中心和回滚记录 |
| 运营反馈闭环 | 原型/部分实现 | 偏好摘要与前端反馈页 | 反馈提交仅 localStorage；无后端审核、申诉、FAQ 生成闭环 |
| 200 条自动化评测 | 已实现，但范围较窄 | `tests/test_m1_structured_eval.py` | 仅 SQL-only 合成数据，不包含 RAG、对抗提示、Agent E2E |
| 结构化事实准确率 98% | 与当前证据不一致 | 当前报告为 100% | 应改简历或补一套真实/扰动集得到 98% |
| 拒答正确率 100% | 已证实于 M1 | 40 条缺失记录用例 | 只证明结构化缺失记录，不证明 RAG 低置信拒答 |
| SQL P95 约 1ms | 已证实于内存 SQLite 评测 | 报告 1.061 ms | 不能等同生产 MySQL 网络查询延迟 |
| 峰值 QPS 60 / 500 并发 / E2E P95 7.2s | 无证据 | 未发现压测脚本和报告 | 需 k6/Locust、固定环境、分接口指标和资源曲线 |
| 首 token 1.8s | 无证据 | 未发现 TTFT 埋点 | 需 SSE 客户端测量与模型/检索分段 tracing |
| 150 FAQ、缓存命中 45%、模型调用降低 40% | 无证据 | 未发现 FAQ 数据和缓存统计 | 需 FAQ 管线、Redis、A/B 基线和统计口径 |
| 3 天更新、12 小时纠错 SLA | 目标存在，自动保障缺失 | 版本规划文档 | 需 freshness 字段、定时检查、工单时钟与告警 |

## 3. 优先级结论

P0 是生产可信底座：身份鉴权、租户隔离、审计、PII 脱敏、真实置信度、统一错误与 trace。P1 是质量和性能证据：RAG/E2E 评测、压测、监控、Redis 缓存。P2 是运营闭环：FAQ、投稿审核、知识时效和纠错 SLA。真实小程序接入应建立在 P0 API 契约稳定之后。
