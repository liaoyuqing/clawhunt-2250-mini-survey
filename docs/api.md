# 接口约定

两个接口，均属于小程序端（mini）会话，身份由统一的登录网关注入。本工单不负责登录，
注入方式见「身份对接点」。

| 方法 | 路径 | 说明 | 成功状态码 |
| --- | --- | --- | --- |
| GET | `/api/mini/events/{event_id}/survey` | 取当前用户在该活动下的问卷视图 | 200 |
| POST | `/api/mini/events/{event_id}/survey/responses` | 一次性提交答案 | 201 |

所有时间字段均为带时区的 ISO-8601 字符串（UTC）。所有 ID 均为 UUID 字符串。

## 1. GET /api/mini/events/{event_id}/survey

### 判定顺序

服务端按下面的顺序判定，命中即返回，后面的条件不再计算：

| 序号 | 条件 | `state` | HTTP |
| --- | --- | --- | --- |
| 1 | 活动不存在或已软删除 | — | 404 `EVENT_NOT_FOUND` |
| 2 | 当前用户在该活动没有有效签到记录（`event_checkins.status = checked_in` 且未软删除） | `not_eligible` | 200 |
| 3 | 活动没有任何问卷，或最新问卷 `status = draft` | `not_eligible` | 200 |
| 4 | 当前用户已有有效答卷 | `submitted` | 200 |
| 5 | 问卷 `status = closed`（管理员手动停收） | `closed` | 200 |
| 6 | 当前时间早于 `open_at` | `not_open` | 200 |
| 7 | 当前时间大于等于 `close_at` | `closed` | 200 |
| 8 | 以上都不命中 | `available` | 200 |

把「已提交」放在时间窗之前是刻意的：用户交卷之后再去查看，即使问卷已经过期，也应当看到
`submitted`，而不是被时间窗挡成一个无法解释的 `closed`。由管理员控制的闸门
（问卷未发布、问卷停收）仍然优先于「已提交」。

时间窗为左闭右开区间 `[open_at, close_at)`。

### 响应

`available` 是唯一携带 `questions` 的 state：

```json
{
  "state": "available",
  "event_id": "7cc3d7c9-634c-5d7c-ae10-b53407b38f2b",
  "survey_id": "4fdf6f0a-2c28-5176-949b-685258264d2c",
  "title": "年度会员日 · 会后反馈",
  "intro": "感谢到场，花一分钟告诉我们你的感受。",
  "anonymous": false,
  "open_at": "2026-03-18T09:00:00+00:00",
  "close_at": "2026-03-18T11:00:00+00:00",
  "questions": [
    {
      "id": "ad2e2ff8-48f6-52af-9fc9-6a10a6478334",
      "code": "overall",
      "seq": 1,
      "type": "rating",
      "title": "整体体验打分",
      "required": true,
      "min_value": 1,
      "max_value": 5,
      "options": null,
      "min_selections": null,
      "max_selections": null,
      "max_length": null
    },
    {
      "id": "bc0d6600-ab4c-586b-b928-7a24a025892d",
      "code": "core_value",
      "seq": 2,
      "type": "single_choice",
      "title": "本场活动对你最有价值的部分",
      "required": true,
      "options": [
        {"value": "resources", "label": "资源对接"},
        {"value": "insight", "label": "内容洞察"},
        {"value": "network", "label": "同侪人脉"},
        {"value": "followup", "label": "后续合作"}
      ]
    }
  ]
}
```

其余四个 state **不返回 `questions` 字段**（字段整体缺失，不是 `null`，也不是空数组），
也只有在语义上需要时附带时间信息：

| state | 附带字段 |
| --- | --- |
| `not_eligible` | 仅 `state`、`event_id` |
| `not_open` | `state`、`event_id`、`open_at`、`close_at` |
| `closed` | `state`、`event_id`、`close_at` |
| `submitted` | `state`、`event_id`、`submitted_at` |

实现方式：响应模型全部字段可选，序列化时 `response_model_exclude_none=True` 把值为
`None` 的字段整个丢掉。这样小程序端可以直接写 `if (body.questions)`，不必区分
「没有这个字段」和「空数组」。

## 2. POST /api/mini/events/{event_id}/survey/responses

### 请求体

```json
{
  "answers": {
    "ad2e2ff8-48f6-52af-9fc9-6a10a6478334": 4,
    "bc0d6600-ab4c-586b-b928-7a24a025892d": "insight",
    "5c5bfb8f-4a30-52f8-bacf-960f1fa01159": ["capital", "talent"],
    "f0b1c2d3-4e5f-4a6b-8c7d-9e0f1a2b3c4d": "希望增加圆桌环节"
  }
}
```

- 键是 `question_id`（UUID 字符串），不是 `code`。
- 值按题型：`rating` 整数、`single_choice` 选项 `value` 字符串、
  `multi_choice` 字符串数组、`text` 字符串。
- 选填题可以整个键不出现，也可以传空白字符串。
- 服务端对文本做 `strip()` 后存库；多选去重并保持提交顺序。

### 成功响应：201

```json
{
  "state": "submitted",
  "event_id": "7cc3d7c9-634c-5d7c-ae10-b53407b38f2b",
  "survey_id": "4fdf6f0a-2c28-5176-949b-685258264d2c",
  "response_id": "6a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
  "submitted_at": "2026-03-18T10:02:11+00:00",
  "answers_count": 4,
  "anonymous": false
}
```

### 资格不满足：409

```json
{
  "code": "CLOSED",
  "message": "问卷已过截止时间，不能再提交。",
  "event_id": "7cc3d7c9-634c-5d7c-ae10-b53407b38f2b",
  "survey_id": "4fdf6f0a-2c28-5176-949b-685258264d2c",
  "close_at": "2026-03-18T11:00:00+00:00"
}
```

| `code` | 含义 | 附带字段 |
| --- | --- | --- |
| `NOT_ELIGIBLE` | 没有签到记录，或活动无已发布问卷 | `event_id` |
| `NOT_OPEN` | 还没到 `open_at` | `open_at`、`close_at` |
| `CLOSED` | 已过 `close_at`，或问卷被管理员停收 | `close_at` |
| `ALREADY_SUBMITTED` | 该用户在本问卷已有答卷 | `submitted_at`、`response_id` |

判定顺序与 GET 完全一致，只是 409 的 code 取代了 state。

### 校验失败：422

```json
{
  "code": "VALIDATION_ERROR",
  "message": "答案未通过校验。",
  "event_id": "7cc3d7c9-634c-5d7c-ae10-b53407b38f2b",
  "survey_id": "4fdf6f0a-2c28-5176-949b-685258264d2c",
  "errors": [
    {"question_id": "ad2e2ff8-48f6-52af-9fc9-6a10a6478334", "question_code": "overall", "seq": 1, "code": "REQUIRED", "message": "该题必填。"},
    {"question_id": "bc0d6600-ab4c-586b-b928-7a24a025892d", "question_code": "core_value", "seq": 2, "code": "REQUIRED", "message": "该题必填。"}
  ]
}
```

- `errors` 逐题列出，顺序按题目 `seq` 升序，**不是只报第一条**：小程序端可以一次把
  所有问题标注在对应的题上。
- 每项都带 `question_id`，方便客户端定位；同时带 `question_code` 便于日志排查。
- 校验失败的请求不会写入 `survey_responses`，也不会产生事件。

| 错误码 | 含义 |
| --- | --- |
| `REQUIRED` | 必填题缺失或为空 |
| `INVALID_TYPE` | 值的类型与题型不符 |
| `INVALID_OPTION` | 选项不在题目选项内 |
| `OUT_OF_RANGE` | 评分超出 `min_value` / `max_value` |
| `TOO_LONG` | 文本超过 `max_length`（未配置时按 2000 字符兜底） |
| `TOO_FEW_SELECTIONS` / `TOO_MANY_SELECTIONS` | 多选数量越界 |
| `UNKNOWN_QUESTION` | 传入了不属于本问卷的 `question_id` |

## 3. 提交后的不可变性

提交是一次性写入：接口层没有更新或删除答卷的路由，数据库层用部分唯一索引
`uq_survey_responses_active (survey_id, member_id) WHERE deleted_at IS NULL` 兜底。
并发两次提交时，后到的事务会撞上唯一索引，服务端捕获 `IntegrityError` 后回滚，
转化为同一个 409 `ALREADY_SUBMITTED`，而不是 500。

## 4. 请求体上限与文本上限

- 整个请求体受 `MINI_SURVEY_MAX_BODY_BYTES`（默认 65536 字节）约束：`Content-Length`
  超限直接拒绝，分块上传按累计字节拦截，返回 413 `PAYLOAD_TOO_LARGE`，响应体带
  `max_body_bytes` 便于客户端提示。
- 文本题若未配置 `max_length`，服务端按 2000 字符兜底，超出返回 422 `TOO_LONG`；
  这样 free-text 不会无上限入库。

```json
{"code": "PAYLOAD_TOO_LARGE", "message": "请求体超过上限，请精简答案后重试", "max_body_bytes": 65536}
```

## 5. 身份对接点（默认不允许头身份）

本工单不实现微信登录。生产上由登录网关完成会话验签，把**已验证**的会员 ID 注入
`src/mini_survey/api.py` 的 `get_member_id` 依赖；替换这个依赖即可，路由与业务逻辑不动。

- 默认 `MINI_SURVEY_ALLOW_HEADER_AUTH=0`：任何请求都返回 401
  `IDENTITY_REQUIRES_GATEWAY`，错误信息要求由登录网关注入已验证身份。
  「读一个请求头就当身份」不构成认证，任何客户端都能声称任意 ID，因此默认关闭。
- 只有显式置 `MINI_SURVEY_ALLOW_HEADER_AUTH=1`（本地演示、测试、`scripts/ac_scenarios.py`）
  才接受 `X-Mini-Member-Id` 头；此时头缺失或 UUID 非法仍返回 401 `UNAUTHENTICATED`。
- 网关侧责任：校验微信会话、确认会员属于该 `org_id`，并丢弃客户端自带的同名头。

## 6. 隐私

- 响应体只包含问卷内容与状态，不含手机号、邮箱、微信号、openid、unionid 等任何联系方式字段。
- `anonymous = true` 的问卷：`survey_responses` 行内仍然记录 `member_id`（用于防重复
  提交与审计追溯），但统计导出 `export_rows()` 返回的 `member_id` 为 `null`，
  `survey.submitted` 事件的 payload 里也**没有** `member_id` 键。