# mini-survey · 会后问卷接口

会员空间平台小程序端的「会后问卷」接口：签到资格校验、按状态下发题目、一次性提交，
并在提交成功后发出 `survey.submitted` 事件供工作台统计消费。

本仓库对应工单 **S3-MINI-066**，只包含这两个接口及其资格/提交规则，不包含登录、活动
管理、签到打点和统计页面的实现。

## 目录结构

```text
.
├── src/mini_survey/
│   ├── api.py            # FastAPI 应用、两个路由、身份依赖
│   ├── service.py        # 状态机（GET 与 POST 共用）、提交事务、统计导出
│   ├── validation.py     # validate_answers：逐题校验，一次报全
│   ├── events.py         # survey.submitted 事件 + 事务性 outbox 桩
│   ├── models.py         # 6 张表（活动、签到、问卷、题目、答卷、事件 outbox）
│   ├── schemas.py        # 响应模型（exclude_none 保证非 available 时不出现 questions）
│   ├── errors.py         # 统一错误体与错误码
│   ├── clock.py          # 可注入时钟：系统时钟 / 冻结时钟
│   ├── config.py         # 只从环境变量读配置
│   ├── db.py             # Engine / Session 装配
│   └── seed.py           # 虚构演示数据集
├── migrations/           # Alembic 迁移（0001 建表）
├── scripts/
│   ├── ac_scenarios.py   # 四条验收判据的端到端复现脚本
│   └── verify_schema.py  # 迁移结果与 ORM 模型的一致性校验
├── tests/                # pytest：33 个用例
├── docs/
│   ├── api.md            # 接口契约、状态机、错误码
│   └── survey-event.md   # survey.submitted 事件格式与总线对接
└── evidence/             # 实测日志（原样输出）
```

## 环境依赖

- Python 3.11 及以上
- PostgreSQL 16（生产库需启用 `pgvector` 扩展，与本功能无直接关系，沿用平台统一实例）
- 依赖清单见 `requirements.txt`：FastAPI 0.115、SQLAlchemy 2.0、Alembic 1.14、
  Pydantic 2.10、psycopg 3.2；测试用 pytest 8.4 与 httpx 0.27

```bash
python -m venv .venv
. .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
export PYTHONPATH=src         # or: pip install -e .
```

数据库驱动已经装在依赖里，业务代码只使用 SQLAlchemy 2 的 ORM 接口，没有方言专属 SQL。

## 配置

配置与密钥**只从环境变量读取**，示例见 `.env.example`：

| 变量 | 默认值 | 说明 |
| --- | --- | --- |
| `MINI_SURVEY_DATABASE_URL` | `sqlite:///./mini_survey.db` | SQLAlchemy 连接串，生产填 PostgreSQL 16 |
| `MINI_SURVEY_SQL_ECHO` | `0` | 置 1 打印 SQL |
| `MINI_SURVEY_EVENT_SINK` | `outbox` | `outbox` / `log` / `none` |
| `MINI_SURVEY_AUTO_CREATE_SCHEMA` | `0` | 置 1 时启动即建表（仅开发环境） |
| `MINI_SURVEY_CLOCK` | 空 | ISO-8601 时间，冻结时钟，用于演示与回归 |
| `MINI_SURVEY_TEST_DATABASE_URL` | 空 | 设置后 pytest 跑真实 PostgreSQL，否则跑内存 SQLite |

仓库里没有任何真实连接串、账号或口令；`.env` 已被 `.gitignore` 忽略。

## 建表与启动

```bash
export MINI_SURVEY_DATABASE_URL='postgresql+psycopg://survey_app:<password>@db.internal:5432/mini_survey'
alembic upgrade head
uvicorn mini_survey.api:app --port 8000
```

迁移只建表，不含数据。`scripts/verify_schema.py` 会对比迁移后的库与 ORM 模型，输出
`RESULT: OK`；两者不一致时以非零码退出，避免迁移与模型漂移。

## 演示数据

```bash
python -m mini_survey.seed
```

打印一组固定 UUID：一个活动、一张已发布问卷（4 题）、两个会员（一个已签到、一个未签到）。
数据全部是虚构的，不含任何真实机构或个人信息。时钟锚点为 `2026-03-18T10:00:00Z`，
问卷开放区间是 `[09:00, 11:00)`，因此锚点时刻处于可作答状态。

## 接口

| 方法 | 路径 | 说明 |
| --- | --- | --- |
| GET | `/api/mini/events/{event_id}/survey` | 返回 `state` 与（仅 available 时）题目 |
| POST | `/api/mini/events/{event_id}/survey/responses` | 一次性提交，201 |
| GET | `/healthz` | 存活探针 |

状态与错误码的完整契约见 [docs/api.md](docs/api.md)，事件格式见
[docs/survey-event.md](docs/survey-event.md)。要点：

- GET 的 `state` 取值：`available` / `not_eligible` / `not_open` / `closed` / `submitted`；
  **只有 `available` 带 `questions`**，其余四个 state 的响应里这个字段整体不存在。
- POST 的资格失败返回 409，`code` 为 `NOT_ELIGIBLE` / `NOT_OPEN` / `CLOSED` /
  `ALREADY_SUBMITTED`；校验失败返回 422，`errors` 数组**逐题**列出 `question_id`。
- 提交成功后答卷不可修改：没有更新/删除路由，数据库用部分唯一索引兜底并发重复提交。

## 测试

```bash
python -m pytest -q                      # SQLite 内存库，约 3 秒
```

```bash
export MINI_SURVEY_TEST_DATABASE_URL='postgresql+psycopg://survey_app:<password>@db.internal:5432/mini_survey_test'
python -m pytest -q                      # 同一套用例跑真实 PostgreSQL 16
```

33 个用例：资格与状态机（11）、提交与幂等（7）、逐题校验（9）、事件与匿名（6）。
测试通过依赖注入的 `FrozenClock` 冻结时间，不依赖真实时钟，因此「截止之后提交」这类
判据在任何时候跑都稳定。

## 四条验收判据的复现

```bash
python scripts/ac_scenarios.py
```

脚本用进程内 ASGI 客户端启动真实应用，逐条打印判定结果并以 0/1 退出。预期输出：

```text
database: sqlite
clock frozen at 2026-03-18T10:00:00+00:00
------------------------------------------------------------------------------
[PASS] AC1 not_eligible without questions: status=200 state='not_eligible' keys=['event_id', 'state']
[PASS] AC2 submission after close_at: clock=2026-03-18T11:01:00+00:00 status=409 code='CLOSED'
[PASS] AC3 duplicate submission: first_status=201 second_status=409 code='ALREADY_SUBMITTED'
[PASS] AC4 missing required answers: status=422 code='VALIDATION_ERROR' question_ids=[...] error_codes=['REQUIRED', 'REQUIRED', 'REQUIRED']
------------------------------------------------------------------------------
RESULT: 4/4 acceptance criteria passed
```

| 判据 | 复现命令 | 期望 |
| --- | --- | --- |
| 1. 未签到用户 GET 返回 `not_eligible`，响应中没有 `questions` | `python -m pytest tests/test_get_survey.py -q` | 11 passed |
| 2. `close_at` 之后提交返回 409 `CLOSED` | `python -m pytest tests/test_submit.py -q` | 7 passed |
| 3. 重复提交返回 409 `ALREADY_SUBMITTED` | `python -m pytest tests/test_submit.py -q` | 7 passed |
| 4. 必填题缺失返回 422，错误体逐题列出 `question_id` | `python -m pytest tests/test_validation.py -q` | 9 passed |

实测日志（原样输出）在 `evidence/`：

| 文件 | 内容 |
| --- | --- |
| `evidence/pytest-sqlite.log` | 全量用例，SQLite 内存库 |
| `evidence/pytest-postgres16.log` | 全量用例，真实 PostgreSQL 16 |
| `evidence/ac-scenarios.log` | `scripts/ac_scenarios.py` 的四条判据输出 |
| `evidence/alembic-and-schema.log` | `alembic upgrade head` 与 `verify_schema.py` |
| `evidence/environment.log` | Python 与依赖版本 |

## 关键实现说明

**身份注入。** 本工单不做登录。`get_member_id` 依赖读取 `X-Mini-Member-Id`
请求头（由登录工单的会话中间件解析并注入会员 UUID）；头缺失或非法返回 401。
接入登录工单时替换这个依赖即可，路由层不动。

**状态机只有一份。** GET 与 POST 共用 `service.resolve()`，因此不会出现「GET 说可以
提交、POST 说不行」的不一致。判定顺序把「已提交」排在时间窗之前：交卷后即使过了
`close_at`，用户看到的仍然是 `submitted`，而不是让人困惑的 `closed`。

**字段存在性而非空值。** 非 `available` 时不返回 `questions`，靠响应模型的
`response_model_exclude_none=True` 实现，字段整体缺失。测试用 `set(body)` 严格断言
键集合，避免把「空数组」误当成「没有题目」。

**一次性提交的两道闸。** 应用层先查一次是否存在答卷（快路径，给出 `submitted_at`），
数据库层再用部分唯一索引 `uq_survey_responses_active` 兜住并发；撞索引时回滚并返回
同一个 409 `ALREADY_SUBMITTED`，不会把 500 抛给小程序。

**校验一次报全。** `validate_answers` 遍历全部题目而不是首错即停，`errors` 按题目
`seq` 升序，前端可以一次性把每道题标红。

**事件与答卷同事务。** 事件写进 `survey_event_outbox`，与 `survey_responses` 在同一个
事务提交：要么都成功，要么都回滚。总线就绪后由 `pending_events` / `mark_published`
两个函数把 pending 行发出去，payload 结构不变；投递语义是至少一次，消费者按
`dedupe_key` 幂等。

**匿名不等于无痕。** 匿名问卷的答卷行仍然保存 `member_id`（防重复提交与审计需要），
但统计导出 `export_rows()` 与 `survey.submitted` 事件都不带会员身份，两者口径一致。

**时间可注入。** `Clock` 协议 + `FrozenClock` 让「截止之后提交」这类判据不依赖真实
时间；生产环境用 `SystemClock`，也可以由 `MINI_SURVEY_CLOCK` 在演示环境冻结。

**表结构约定。** 6 张表统一使用 UUID 主键与 `org_id`、`site_id`、`created_at`、
`created_by`、`updated_at`、`deleted_at` 审计列，删除一律软删（`deleted_at`），
唯一索引都带 `WHERE deleted_at IS NULL` 的部分条件。本功能不涉及金额。

## 与其他工单的对接点

| 对接点 | 现状 | 接入方式 |
| --- | --- | --- |
| 会员身份（登录工单） | 请求头接口桩 | 替换 `api.get_member_id` |
| 签到记录（签到工单） | 只读 `event_checkins`，演示数据由 seed 写入 | 签到流程往同一张表写 `status = checked_in` 的行 |
| 问卷配置（管理端） | 表结构与 `seed` 演示数据 | 管理端写入 `surveys` / `survey_questions`，发布时置 `status = published` 并写 `published_at` |
| 事件总线（平台基础设施） | 事务性 outbox 桩 | 消费者调用 `pending_events` / `mark_published` |
| 活动主数据 | 只读 `events` | 沿用平台活动表 |

## 已知限制

- 同一活动存在多版本问卷时，取 `version` 最大的一张；没有对 `(event_id, version)`
  建唯一约束，改版重发由管理端负责。
- 问卷的开放区间与发布时间是管理员填写的绝对时间，本功能不做时区换算之外的业务日历处理。
- 事件消费者不在本仓库：outbox 只保证事件不丢，投递与重试由总线侧负责。
- 统计导出接口 `export_rows()` 是给工作台复用的查询函数，没有对外暴露成 HTTP 路由。

## 数据与隐私

仓库内所有数据（活动名、问卷题目、会员 ID、选项文案）均为虚构演示数据。响应体与事件
payload 都不含手机号、邮箱、微信标识等联系方式字段，`tests/test_get_survey.py` 与
`tests/test_events.py` 对这一点有断言。
