# `survey.submitted` 事件格式

问卷提交成功后，服务端发出一个 `survey.submitted` 事件，供工作台的统计服务消费。
事件总线（Redis Streams）目前尚未就绪，本工单用**事务性 outbox** 作为桩：事件与答卷在
**同一个数据库事务**里落库，因此不会出现「答卷存了、事件丢了」。总线就绪后，只需要一个
消费者把 outbox 里的 pending 行发出去，payload 结构不需要改动。

## 1. 事件标识

| 项 | 值 |
| --- | --- |
| 事件名 | `survey.submitted` |
| topic | `survey` |
| 去重键 | `survey.submitted:<survey_id>:<member_id>` |
| 触发点 | `POST /api/mini/events/{event_id}/survey/responses` 成功提交后 |
| 语义 | 至少一次投递（at-least-once），消费者按去重键幂等 |

去重键天然保证「一人一问卷一条事件」：与答卷的部分唯一索引
`uq_survey_responses_active` 一一对应。

## 2. Payload

```json
{
  "event": "survey.submitted",
  "event_id": "7cc3d7c9-634c-5d7c-ae10-b53407b38f2b",
  "survey_id": "4fdf6f0a-2c28-5176-949b-685258264d2c",
  "response_id": "6a1b2c3d-4e5f-4a6b-8c7d-9e0f1a2b3c4d",
  "org_id": "e2cb0715-30c4-5af1-a963-a9bf51346421",
  "site_id": "1c9a0d4e-7b3f-4a52-9d61-2e8f5b0c4a17",
  "survey_version": 1,
  "anonymous": false,
  "member_id": "fccc9f12-8001-51d2-8f92-634786f488da",
  "submitted_at": "2026-03-18T10:02:11+00:00",
  "answer_count": 4,
  "answers": [
    {
      "question_id": "ad2e2ff8-48f6-52af-9fc9-6a10a6478334",
      "question_code": "overall",
      "type": "rating",
      "value": 4
    },
    {
      "question_id": "bc0d6600-ab4c-586b-b928-7a24a025892d",
      "question_code": "core_value",
      "type": "single_choice",
      "value": "insight"
    }
  ]
}
```

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `event` | string | 固定 `survey.submitted`，方便消费者路由 |
| `event_id` | string(uuid) | 活动 ID，用于按活动聚合 |
| `survey_id` | string(uuid) | 问卷 ID（同一活动可能有多版本问卷，以 ID 区分） |
| `response_id` | string(uuid) | 答卷 ID，可作为幂等键 |
| `org_id` / `site_id` | string(uuid) | 多租户隔离，统计服务据此分库分表 |
| `survey_version` | int | 问卷版本号，改版后旧答案仍可归位 |
| `anonymous` | bool | 问卷是否匿名 |
| `member_id` | string(uuid) | **仅非匿名问卷出现**；匿名单据里没有这个键 |
| `submitted_at` | string | 提交时间，UTC，ISO-8601 |
| `answer_count` | int | `answers` 的元素个数 |
| `answers` | array | 按题目 `seq` 升序，只包含用户实际作答的题 |
| `answers[].question_id` | string(uuid) | 题目 ID，与提交时的键一致 |
| `answers[].question_code` | string | 题目业务编码，统计口径用它更稳 |
| `answers[].type` | string | `rating` / `single_choice` / `multi_choice` / `text` |
| `answers[].value` | any | 与题型对应的值：整数 / 字符串 / 字符串数组 |

**匿名问卷的 payload 里没有 `member_id` 键**（不是 `null`），统计服务拿不到会员身份，
但仍然能按 `survey_id` / `event_id` 聚合。答卷行内保留 `member_id`，只用于防重复提交与
审计，不会进入事件，也不会进入导出。

payload 中不含手机号、邮箱、微信标识等任何联系方式字段；测试 `tests/test_events.py`
对此做了断言。

## 3. 落库位置

`survey_event_outbox`（表结构与业务表一致，带 `org_id` / `site_id` / 审计列）：

| 列 | 说明 |
| --- | --- |
| `event_type` | `survey.submitted`，带索引 |
| `topic` | `survey` |
| `dedupe_key` | 唯一约束 `uq_survey_outbox_dedupe` |
| `payload` | 上面那段 JSON（PostgreSQL 存 JSONB） |
| `status` | `pending` / `published` |
| `attempts` | 投递尝试次数，由消费者自增 |
| `published_at` | 投递成功时间 |

## 4. 对接真实总线

`src/mini_survey/events.py` 把对接点收在两个函数上：

```python
from mini_survey.events import pending_events, mark_published

rows = pending_events(session, limit=100)   # 按 created_at 升序取待投递事件
for row in rows:
    bus.publish(row.topic, row.dedupe_key, row.payload)   # 真实总线在这里
mark_published(session, rows, now)           # 标记已投递并累加 attempts
session.commit()
```

投递语义是至少一次：如果进程在 `bus.publish` 之后、`commit` 之前崩溃，这一批会被再次
投递，消费者按 `dedupe_key` 或 `response_id` 幂等即可。

环境变量 `MINI_SURVEY_EVENT_SINK` 可以切换桩的实现：

| 值 | 行为 |
| --- | --- |
| `outbox`（默认） | 只写 outbox 表 |
| `log` | 写 outbox，同时打一行 JSON 日志，便于本地观察 |
| `none` | 丢弃事件（**仅供测试**，生产不得使用） |

## 5. 统计导出

工作台的「问卷统计」读取用 `export_rows(session, survey_id)`：每行包含
`response_id`、`member_id`、`submitted_at`、`answers`。当问卷 `anonymous = true`
时，`member_id` 一律为 `null`，与事件口径保持一致。