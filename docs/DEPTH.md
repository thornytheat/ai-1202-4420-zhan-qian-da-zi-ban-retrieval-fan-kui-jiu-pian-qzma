# 展签大字版检索反馈纠偏的数据处理

- 领域 AI/ML / 搜索与推荐

## 功能模块

| 模块 | 操作 | 对外入口 | 核心文件 | 测试 |
|---|---|---|---|---|
| M1 词典与上下文 | 输入“放大展牌”，查找当前有效叫法“大字展签”并保留位置。 | lexicon | `src/largelabel/label_intent/contracts.py` `src/largelabel/label_intent/phrases.py` `src/largelabel/label_intent/service.py` | `tests/test_label_intent.py` |
| M2 目录增量与签发 | 展签无障碍编辑隔离坏行，签发或恢复馆内展签大字版查询相关名册。 | stage、publish、restore | `src/largelabel/tour_editions/contracts.py` `src/largelabel/tour_editions/changes.py` `src/largelabel/tour_editions/service.py` | `tests/test_tour_editions.py` |
| M3 准入和限制 | 无障碍专版具有最低字高，尚未校审不得进入标签定位。窗口与限制版本按请求时刻读取。 | restrictions | `src/largelabel/reading_access/contracts.py` `src/largelabel/reading_access/eligibility.py` `src/largelabel/reading_access/service.py` | `tests/test_reading_access.py` |
| M4 候选发现 | 在可见条目上构建倒排表，结合当前业务的第二个候选来源。 | labels | `src/largelabel/label_passages/contracts.py` `src/largelabel/label_passages/matching.py` `src/largelabel/label_passages/service.py` | `tests/test_label_passages.py` |
| M5 特征兼容 | 按采样和到达双时点读取阅读完成率，并提供明确的目录兜底。 | observations | `src/largelabel/reading_feedback/contracts.py` `src/largelabel/reading_feedback/history.py` `src/largelabel/reading_feedback/service.py` | `tests/test_reading_feedback.py` |
| M6 业务裁决 | 按照目录、匹配证据和实测信号编排收到无结果反馈后可追踪的展签定位。 | labels | `src/largelabel/format_placement/contracts.py` `src/largelabel/format_placement/selection.py` `src/largelabel/format_placement/service.py` | `tests/test_format_placement.py` |
| M7 签发和回读 | 生成收到无结果反馈后可追踪的展签定位的可追溯摘要，根据实时生效版本校验反馈与回读。 | receipt、feedback | `src/largelabel/label_wayfinding/contracts.py` `src/largelabel/label_wayfinding/audit.py` `src/largelabel/label_wayfinding/service.py` | `tests/test_label_wayfinding.py` |

## 边界与回归验证

| 编号 | 场景 | 常见错误 | 处理方式 | 实现 | 用例 |
|---|---|---|---|---|---|
| TRAP-19 | 同一短语有多个词条 | 解析顺序左右最终词 | 显式优先级和稳定平局规则 | `src/largelabel/label_intent/service.py` | `tests/test_label_intent.py::TestGlossary::test_competing_rules_have_deterministic_priority` |
| TRAP-23 | 相邻窗口共用边界 | 边界时刻重复放行 | 按半开区间读取有效窗口 | `src/largelabel/reading_access/eligibility.py` | `tests/test_reading_access.py::TestEligibility::test_adjacent_windows_are_half_open` |
| TRAP-26 | 两位审核员准备同一版增量 | 迟到签发覆盖新目录 | 发布时比较目录世代 | `src/largelabel/tour_editions/service.py` | `tests/test_tour_editions.py::TestEdition::test_concurrent_review_cannot_overwrite_newer_generation` |
| TRAP-35 | 准入条件过滤全部候选 | 空候选仍计算相关性或回退旧结果 | 掩码后无结果直接返回原因 | `src/largelabel/label_passages/service.py` | `tests/test_service_entry.py::TestBusinessEntry::test_rollback_must_not_resurrect_suspended_result` |
| TRAP-42 | 特征已采集但请求时尚未交付 | 事后看到的读数改变历史顺序 | 同时检查采样与接收时刻 | `src/largelabel/reading_feedback/history.py` | `tests/test_reading_feedback.py::TestSignal::test_future_and_late_arrival_never_enter_early_decision` |
| TRAP-43 | 可见目录为空或没有相关条目 | 空集上错误打分 | 为全过滤与无召回分别编码 | `src/largelabel/label_passages/service.py` | `tests/test_label_passages.py::TestRecall::test_empty_corpus_and_zero_relevant_terms_are_distinct` |
| TRAP-45 | 混用全角标识、组合重音与符号 | 替换时偏移落在相邻词 | 每个词保留原文位置范围 | `src/largelabel/label_intent/phrases.py` | `tests/test_label_intent.py::TestGlossary::test_original_offsets_with_fullwidth_and_combining_mark` |
| TRAP-50 | 两个通道原始分数尺度不同 | 原始分值较大的路线盖过其他候选 | 按名次融合并用固定输入对账 | `src/largelabel/label_passages/matching.py` | `tests/test_label_passages.py::TestRecall::test_reciprocal_rank_resists_raw_score_scale` |
| TRAP-53 | 无关的长查询和当前请求混跑 | 跨请求状态影响当前分数 | 每个查询用自己的词集合与上下文 | `src/largelabel/label_passages/service.py` | `tests/test_label_passages.py::TestRecall::test_prior_query_does_not_change_scores_for_current_request` |
| TRAP-54 | 更新词典、目录或权限后继续使用旧回执 | 新版本仍返回旧候选或旧证据 | 为索引键和回执绑定上游版本 | `src/largelabel/label_wayfinding/audit.py` | `tests/test_label_wayfinding.py::TestReceipt::test_stale_receipt_rejected_even_on_repeat` |
| TRAP-61 | 高完成率展签只收到一次误点 | 单次点击抬高偏好改变排位 | 正向反馈达到 `measurement_tolerance` 样本才计入 | `src/largelabel/format_placement/selection.py` | `tests/test_adjudication.py::TestFeedbackAdjudication::test_single_accidental_tap_does_not_count_as_completion` |
| TRAP-62 | 灯光刚变时无法辨读反馈先于终端读数 | 旧读数盖过现场反馈继续推荐 | 新鲜负反馈按 `half_life` 衰减加权，达标即否决 | `src/largelabel/format_placement/selection.py` | `tests/test_adjudication.py::TestFeedbackAdjudication::test_fresh_unreadable_overrides_high_reading` |
| TRAP-63 | 登记终端撤回读数 | 被撤读数继续支撑现行推荐 | `retractions` 移除读数并更替观测世代，旧回执 `edition_changed` | `src/largelabel/reading_feedback/history.py` | `tests/test_adjudication.py::TestReceiptAdjudication::test_retracted_reading_ends_dependent_current_recommendation` |
| TRAP-64 | 监测批次与撤回批次重试 | 重复生效或误伤已签发回执 | 同内容同生效时刻不重复签发世代 | `src/largelabel/reading_feedback/history.py` `src/largelabel/storage.py` | `tests/test_adjudication.py::TestReceiptAdjudication::test_retried_monitoring_batch_keeps_issued_receipt_current` |

版本、金额和数量均以响应中的来源数据复核。单候选倒排分数与解析式对账，放大一路分数后名次融合结果须保持稳定。
