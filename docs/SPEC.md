# 展签大字版检索反馈纠偏接口约定

## 查询

请求使用 JSON 对象。`request_id` 在同一读者下唯一，完全相同的重试读取已签发回执。`subject` 关联同一次业务，`text` 是原始查询。`district`、`category` 可限制地区与媒介类型，`font_pt` 描述请求规格。`amount` 与 `limit` 为正整数。`from_request` 关联本读者同一业务的前序回执。

`at` 是 UTC Unix 秒，可省略。目录、词典和观测取当时版本。历史请求仍需通过现在的授权和禁令。目录条目、关闭令和有效期均使用 `[opens, closes)`。

## 目录与限制

一个目录条目由 `identifier`、`title`、`detail`、`source`、`district`、`category`、`tags`、`audience`、`opens`、`closes`、`capacity`、`font_pt`、`quality`、`fallback`、`flags` 和 `partner` 给出。`sequence` 为来源端单调游标，`upsert` 替换条目，`withdraw` 保留游标并移出当前目录。`fallback` 的单位为 pct，在没有可用观测时使用。无障碍专版具有最低字高，尚未校审不得进入标签定位。

`POST /api/admin/stage` 使用 `draft, expected_generation, changes` 准备增量，`publish` 使用 `draft, effective_at` 签发，`restore` 使用 `target_generation, expected_generation, effective_at` 恢复旧内容并保留当前游标。相同编号和版本的相同操作可重试，提交到旧世代会得到 409。`restrictions` 用 `rules` 全量替换现行限制，包含 `kind, selector, subject, opens, closes, reason`。授权的 `subject` 为 `principal:role`，角色须出现在条目 `audience`。

## 检索与在线特征

主通道采用BM25L 长文修正，只统计可见且通过准入的目录。第二候选来源为 `dispatch_tags`。系统以 `weight / (rrf_floor + rank)` 合并两个通道，原始分数不跨通道直接比较。名次和平分按标识稳定打破。

`observations` 用 `rows` 追加 `read_rate`，包含 `identifier, field, sampled, received, schema, unit, value, origin`。`lexicon` 用 `entries` 提交 `source, target, priority, scope`。两者均带 `expected_generation` 与 `effective_at`。第 2 版使用 pct，第 1 版的 ratio 按 `legacy_factor` 转换。采样与交付两时刻都不晚于查询时才可用，并受 `feature_ttl` 约束。按采样时间及来源稳定选择最近快照，同一采样时刻有多个来源时优先 `preferred_observer`。

`observations` 可同时携带 `retractions`，元素为 `identifier, sampled, received, schema, origin`，用于登记终端撤回已交付的读数；未命中现存读数的撤回按 `retraction_unmatched` 退回。撤回生效后观测世代更替，靠被撤读数签发的回执回读时得到 `edition_changed`。同一批 `rows` 或 `retractions` 以相同 `effective_at` 重试时内容不变、不重复签发世代，已签发的现行回执照常可用；迟到的记录只进入新世代，不改写已签发的历史排位。

裁决实测与反馈的冲突时，单次 `located` 反馈可能只是误点，样本达到 `measurement_tolerance` 前不计入偏好；比读数采样时刻更新的 `unreadable` 反馈按 `half_life` 秒半衰期加权，权重累计达到一次新鲜反馈即否决该展签本次推荐（灯光刚变时反馈可先于终端发现反光）；读数比反馈更新时以读数为准。缺测候选使用目录 `fallback` 兜底并标注原因，`quantile_pct` 为高完成率门槛。

## 签发与反馈

`legible_labels` 是最终列表，`selection` 是给公共展厅数字资料员的业务摘要。`rejected` 给出过滤原因汇总，未授权条目不参与候选统计。`details.adjudication` 逐候选交代裁定结论、读数来源（`live`/`converted`/`baseline`）、反馈样本（`located`/`unreadable` 计数与衰减权重）和缺测原因；被新鲜"无法辨读"反馈否决的展签列入 `excluded_by_feedback`，不进入当天排位。`binding` 记录目录、词典、限制和观测版本。上游换版后旧回执返回 `edition_changed`，客户端以新请求编号重新查询。反馈字段为 `request_id, action_id, kind, item_id, note`，同一 `action_id` 可安全重试。
