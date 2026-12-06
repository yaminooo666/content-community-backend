# FastAPI 内容社区后端

`Python` `FastAPI` `PostgreSQL` `SQLAlchemy` `Alembic` `Pydantic` `pytest` `JWT` `Gemini`

一个基于 FastAPI 的内容社区后端项目，支持用户注册与登录、帖子管理、评论、点赞、搜索分页及 AI 摘要功能。

项目在基础业务功能之上，重点进行了数据库迁移、并发写入一致性、外部服务容错、输入边界校验及自动化测试等工程化升级，关注数据完整性、接口稳定性和项目可复现性。

| 自动化测试 | 已记录的验收结果 |
| --- | --- |
| SQLite 常规回归测试 | 41 passed, 3 skipped |
| PostgreSQL 并发专项测试 | 3 passed |
| PostgreSQL 数据库迁移 | 空库建表、关键约束及索引验证通过 |
| PostgreSQL 业务验证 | 点赞统计、分类查询、搜索、分页及外键级联验证通过 |

常规回归中跳过的三项测试为需要独立 PostgreSQL 环境的并发专项，已单独运行并通过验收。详细记录见 [ROADMAP.md](ROADMAP.md)。

## 目录

- [核心工程亮点](#核心工程亮点)
- [系统架构](#系统架构)
- [主要功能与 API](#主要功能与-api)
- [自动化测试与质量保障](#自动化测试与质量保障)
- [本地运行](#本地运行)
- [测试与复现](#测试与复现)
- [项目目录结构](#项目目录结构)
- [验证范围与开发路线](#验证范围与开发路线)

## 核心工程亮点

### 1. 并发写入与事务一致性

**问题：** 并发注册或重复点赞时，两个请求可能同时通过应用层查重，导致仅依赖业务层查询无法保证数据一致性。

**实现：**

- 使用 PostgreSQL 唯一性约束及联合主键保证用户名、邮箱和点赞记录的唯一性。
- 捕获 SQLAlchemy `IntegrityError`，根据 PostgreSQL SQLSTATE 和具体约束名称识别预期的写入冲突。
- 显式回滚失败事务，将已识别的冲突转换为符合原有业务约定的 HTTP `400` 或 `409` 响应。
- 对未识别的异常保留原始异常处理路径，避免将其他数据库错误误判为重复写入。

**验证：** 使用 pytest 参数化测试、ThreadPoolExecutor 和 Barrier，使两个独立数据库连接在提交前会合，稳定复现竞争条件，并验证真实数据库约束冲突、接口响应、事务回滚状态及最终记录数。

相关代码：[注册路由](routers/auth.py#L50) · [点赞路由](routers/vote.py#L37) · [PostgreSQL 并发专项测试](tests/test_write_conflicts_postgresql.py)

### 2. PostgreSQL 数据库迁移与查询兼容性

**问题：** 原有 SQLite 环境能够执行的部分聚合查询，在 PostgreSQL 中不满足 GROUP BY 的分组规则；应用启动时自动建表也不利于数据库结构的版本管理。

**实现：**

- 将 PostgreSQL 作为主要本地运行示例，通过 Psycopg 驱动连接数据库。
- 使用 Alembic 管理数据库结构，实现应用启动与数据库建表职责分离。
- 将点赞统计拆分为独立的聚合子查询（Subquery），再通过 LEFT JOIN 与帖子关联，避免分类字段与外层 GROUP BY 产生冲突。
- 使用 COALESCE 处理未匹配的点赞统计结果，保证零赞帖子正常返回。
- 保留帖子分类加载、搜索、作者筛选和分页等业务行为。

**验证：** 在独立 PostgreSQL 测试库中完成空库迁移、迁移版本检查、关键约束和索引检查，并实际验证帖子详情、列表查询、搜索分页及删帖时的外键级联行为。

相关代码：[初始迁移](alembic/versions/20261204_initial_schema.py) · [聚合查询](routers/posts.py#L119) · [验证记录](ROADMAP.md)

### 3. 自动化测试与测试环境隔离

**问题：** 测试需要可重复执行，同时避免误操作开发数据库或依赖真实外部 AI 服务。

**实现：**

- 使用 pytest 和 FastAPI TestClient 编写自动化接口测试。
- 常规回归使用独立的临时 SQLite 数据库。
- 使用 FastAPI Dependency Override 替换数据库依赖，控制测试环境中的 Session。
- PostgreSQL 并发专项使用独立测试库，执行前核对数据库名称、实际约束及事务隔离级别。
- 使用 pytest 参数化机制覆盖不同的并发冲突场景。
- PostgreSQL 专项测试结束后清理本次创建的合成数据。

**验证：** 已记录 41 项常规回归测试通过，以及 3 项 PostgreSQL 并发专项测试通过。

相关代码：[测试夹具](tests/conftest.py) · [测试目录](tests/) · [并发专项](tests/test_write_conflicts_postgresql.py)

### 4. Gemini 外部摘要服务容错

**问题：** 外部 AI 服务可能发生调用超时、接口异常或返回不合格的摘要，影响正常的帖子业务。

**实现：**

- Gemini 摘要功能默认关闭，启用后按需调用。
- 支持配置外部摘要服务调用超时。
- 调用异常或输出不合格时，使用本地文本作为摘要兜底。
- 在自动化测试中使用测试替身模拟 Gemini 响应，避免依赖真实外部服务。

**验证：** 测试覆盖外部服务超时、异常、无效输出及本地摘要兜底，并验证发帖和编辑时的保存行为。

相关代码：[摘要逻辑](routers/posts.py#L25) · [摘要测试](tests/test_summaries.py) · [发帖与编辑测试](tests/test_post_summary_api.py)

### 5. 业务权限与输入边界验证

**问题：** 非法输入、越权操作和软删除数据暴露可能破坏业务规则及数据完整性。

**实现：**

- 使用 Pydantic 进行请求数据校验。
- 对帖子输入、注册邮箱等业务字段进行边界处理。
- 对相关写入操作进行用户身份与权限检查。
- 评论采用软删除机制，在数据库中保留删除标记，并从公开查询结果中隐藏已删除评论。

**验证：** 自动化回归测试覆盖评论软删除、作者权限、帖子输入校验及注册邮箱域名处理等场景。

相关代码：[评论测试](tests/test_comments.py) · [帖子校验](tests/test_post_validation.py) · [注册校验](tests/test_registration_validation.py)

## 系统架构

以下为项目的逻辑架构，展示业务接口、数据库访问、外部摘要服务、数据库迁移及测试体系之间的关系。

```mermaid
flowchart TD
    Client["API Client / Swagger UI"] --> API["FastAPI"]

    API --> Validation["Pydantic 输入校验"]
    API --> Auth["JWT 用户认证"]

    API --> Routers["业务路由 routers/"]

    Routers --> Users["用户注册与登录"]
    Routers --> Posts["帖子与分类"]
    Routers --> Comments["评论管理"]
    Routers --> Votes["点赞管理"]

    Users --> ORM["SQLAlchemy ORM / Session"]
    Posts --> ORM
    Comments --> ORM
    Votes --> ORM

    ORM --> PG[("PostgreSQL")]

    Posts --> Summary["摘要逻辑"]
    Summary --> Gemini["Gemini API"]
    Summary --> Fallback["本地文本摘要兜底"]

    Alembic["Alembic 迁移"] --> PG

    Tests["pytest / FastAPI TestClient"] --> API
    Tests --> SQLite[("临时 SQLite 回归测试库")]
    Tests --> PGTest[("独立 PostgreSQL 专项测试库")]
    Tests --> Mock["Gemini 测试替身"]
```

应用通过 SQLAlchemy 访问数据库，Alembic 独立管理表结构。测试通过临时数据库、依赖覆盖和外部服务替身控制运行环境。

上述架构为逻辑职责划分，不表示项目采用了独立微服务或额外的服务层。

## 主要功能与 API

| 功能模块 | 主要功能 |
| --- | --- |
| 用户认证 | 用户注册、登录、JWT 身份认证 |
| 帖子管理 | 发布、编辑、删除及详情查询 |
| 分类管理 | 创建分类及帖子分类关联 |
| 评论管理 | 发布评论、评论查询及软删除 |
| 点赞管理 | 点赞操作及重复点赞限制 |
| 搜索与分页 | 帖子搜索、作者筛选、分页及总数统计 |
| AI 摘要 | Gemini 摘要生成及本地文本兜底 |

### 主要 API 接口

| Method | Endpoint | Description |
| --- | --- | --- |
| POST | `/auth/register` | 用户注册 |
| POST | `/auth/login` | 用户登录 |
| GET | `/auth/user/me` | 获取当前用户信息 |
| GET | `/posts/` | 帖子列表、搜索和分页 |
| GET | `/posts/{id}` | 帖子详情及点赞统计 |
| POST | `/posts/` | 发布帖子 |
| DELETE | `/posts/{id}` | 删除帖子 |
| POST | `/posts/categories` | 创建分类 |
| GET | `/posts/{id}/comments` | 获取公开评论列表 |
| POST | `/posts/{id}/comments` | 发布评论 |
| POST | `/vote/` | 点赞相关操作 |

以上为部分主要接口。完整请求参数、认证要求及响应结构以应用启动后生成的 Swagger UI 文档为准。

### API 使用示例

用户登录后，通过 Bearer Token 对指定帖子执行点赞操作：

```http
POST /vote/
Authorization: Bearer <access_token>
Content-Type: application/json
```

```json
{
    "post_id": 1,
    "dir": 1
}
```

其中 `post_id` 应替换为实际存在的帖子 ID。

当同一用户再次对同一帖子执行点赞操作时，预期返回 HTTP `409 Conflict`：

```json
{
    "detail": "cannot like twice"
}
```

该业务场景已纳入常规业务验证及 PostgreSQL 并发专项测试。

## 自动化测试与质量保障

项目使用 pytest、FastAPI TestClient、数据库断言及外部服务替身验证业务行为，并针对 PostgreSQL 写入冲突设计了独立的并发测试。

### 测试覆盖范围

| 测试场景 | 验证内容 | 测试技术 |
| --- | --- | --- |
| 用户注册 | 注册输入校验、邮箱处理、重复注册 | 接口测试、边界校验 |
| 帖子管理 | 非法输入、发帖与编辑保存行为 | 接口测试、数据库断言 |
| 评论管理 | 评论软删除、作者权限、公开数据隔离 | 回归测试、数据库断言 |
| Gemini 摘要 | 调用超时、异常、无效输出、本地兜底 | 测试替身、异常场景测试 |
| PostgreSQL 查询 | 零赞帖子、分类加载、搜索、筛选及分页 | 数据库集成验证 |
| 并发注册 | 重复用户名、重复邮箱、唯一约束冲突 | 参数化测试、多线程、Barrier |
| 并发点赞 | 重复写入、联合主键冲突、事务回滚 | 并发测试、数据库断言 |
| PostgreSQL 外键 | 删帖后的关联评论和点赞记录 | 数据完整性验证 |

### 测试环境划分

| 对比项 | SQLite 常规回归 | PostgreSQL 并发专项 |
| --- | --- | --- |
| 数据库 | 临时 SQLite | 独立 PostgreSQL 测试库 |
| 主要目标 | 验证原有业务规则及异常场景 | 验证真实数据库并发写入冲突 |
| 默认执行 | 是 | 否，需要显式开启 |
| 外部摘要服务 | 使用测试替身 | 关闭 Gemini |
| 已记录结果 | 41 passed, 3 skipped | 3 passed |

### PostgreSQL 并发专项设计

针对应用层查重与数据库提交之间可能发生的竞争条件，专项测试通过 ThreadPoolExecutor 并发发送两个真实业务请求，并在自定义 Session 的 `commit()` 前使用 Barrier 控制两个请求的提交时机。

```mermaid
sequenceDiagram
    participant A as 请求 A
    participant B as 请求 B
    participant S as Barrier
    participant DB as PostgreSQL

    A->>DB: 查询目标记录
    DB-->>A: 记录不存在

    B->>DB: 查询目标记录
    DB-->>B: 记录不存在

    A->>S: 到达提交前等待点
    B->>S: 到达提交前等待点

    S-->>A: 放行
    S-->>B: 放行

    A->>DB: 尝试写入并提交
    B->>DB: 尝试写入并提交

    DB-->>A: 提交成功
    DB-->>B: 唯一性约束冲突 23505

    B->>DB: 回滚失败事务

    Note over A,B: 一个请求成功，另一个返回预期冲突响应
    Note over DB: 最终只保留一条目标记录
```

上图为其中一个请求先成功提交的示意，测试不限定哪个请求必须成功。

专项测试包含以下三个参数化用例：

| 测试用例 | 预期数据库约束 | 失败请求的预期响应 |
| --- | --- | --- |
| duplicate-username | `users_name_key` | 400 — username already taken |
| duplicate-email | `users_email_key` | 400 — email already taken |
| duplicate-vote | `votes_pkey` | 409 — cannot like twice |

每项测试均验证：

- 两个请求使用不同的 PostgreSQL 后端连接。
- 确实发生预期的 SQLSTATE `23505` 约束冲突。
- 最终数据库仅保留一条目标记录。
- 一个请求成功，另一个请求返回符合业务约定的错误响应。
- 失败事务得到显式回滚，回滚后的 Session 状态符合预期。


相关代码：[PostgreSQL 并发专项测试](tests/test_write_conflicts_postgresql.py) · [测试验收记录](ROADMAP.md)

## 本地运行

以下命令以 Windows PowerShell 为例。先进入仓库根目录，并使用已激活的 Python 虚拟环境。开发验收使用 Windows 上的 Python 3.14.3。

### 1. 安装依赖

只运行应用时安装 [requirements.txt](requirements.txt)。需要运行测试时，把下方的文件名换成 [requirements-dev.txt](requirements-dev.txt)，它已经引用运行依赖。

```powershell
python --version
python -m pip install -r requirements.txt
python -m pip check
```

### 2. 配置独立开发库

准备一个已启动的 PostgreSQL 实例，在其中创建空开发库（例如 `community_dev`），并给开发角色连接和建表权限。

在仓库根目录参考 [.env.example](.env.example) 创建 `.env`。模板里的数据库示例使用 SQLite，运行 PostgreSQL 时设置以下字段。

```dotenv
DATABASE_URL="postgresql+psycopg://DB_USER:DB_PASSWORD@127.0.0.1:5432/community_dev"
JWT_SECRET_KEY="REPLACE_WITH_YOUR_LOCAL_SIGNING_KEY"
GEMINI_SUMMARY_ENABLED=false
```

替换占位符和数据库地址。连接串中密码里的 URI 特殊字符需要编码。

实际连接信息、JWT 密钥和可选的 Gemini 密钥只保存在本机。执行迁移与启动前确认当前终端的 `DATABASE_URL` 没有被其他测试流程覆盖。

相关配置：[配置字段](config.py) · [环境变量模板](.env.example) · [忽略规则](.gitignore)

### 3. 迁移后启动

应用启动时不会自动建表。先在仓库根目录对目标开发库应用迁移，确认当前版本到达 `head` 后再启动服务。

```powershell
python -m alembic -c alembic.ini upgrade head
python -m alembic -c alembic.ini current --check-heads
python -m uvicorn main:app --reload
```

启动后访问 [Swagger UI](http://127.0.0.1:8000/docs)。

可以先调用 `GET /posts/`，确认应用能查询已迁移的数据库，再走一遍注册、登录、发帖与点赞。

登录接口 `POST /auth/login` 接收表单字段 `username` 和 `password`，受保护接口使用返回的 Bearer Token。

相关代码：[应用入口](main.py) · [迁移连接](alembic/env.py) · [登录路由](routers/auth.py#L70)

## 测试与复现

先安装开发依赖。在普通 PowerShell 中进入仓库根目录，设置两套测试共用的参数。

使用正斜杠形式的仓库路径，便于 pytest 正确解析 Windows 上的 `pythonpath`。

```powershell
$repo = (Get-Location).Path.Replace('\', '/')
$pytestOptions = @(
    '--rootdir', $repo,
    '--confcutdir', $repo,
    '-o', "pythonpath=$repo",
    '-p', 'no:cacheprovider',
    '--disable-plugin-autoload'
)
```

### 1. SQLite 常规回归

```powershell
Remove-Item Env:TASK5_RUN_POSTGRES_TESTS -ErrorAction SilentlyContinue
$env:DATABASE_URL = 'sqlite://'
python -B -I -m pytest @pytestOptions "$repo/tests" -q
```

已记录结果：

```text
41 passed, 3 skipped
```

用例使用临时数据库和测试配置，摘要用例使用 Gemini 替身。

跳过的三项是需要单独启用的 PostgreSQL 用例。该结果中的 `skipped` 表示测试按预设条件未执行，不表示测试失败。

相关代码：[测试夹具](tests/conftest.py) · [回归记录](ROADMAP.md)

### 2. PostgreSQL 并发专项

专项要求使用本机 `127.0.0.1` 上已迁移到 `head` 的独立库 `community_task5_test`，驱动为 `postgresql+psycopg`。

测试结束会清理本次创建的合成数据。

建议在单独终端运行，并先设置上面的 `$repo` 和 `$pytestOptions`。下面通过隐藏输入设置完整的测试库连接地址，并开启专项。

```powershell
$testUrl = Read-Host '输入 community_task5_test 的完整 PostgreSQL 连接地址' -AsSecureString
$env:DATABASE_URL = [pscredential]::new('test-url', $testUrl).GetNetworkCredential().Password
Remove-Variable testUrl
$env:TASK5_RUN_POSTGRES_TESTS = '1'
python -B -I -m pytest @pytestOptions "$repo/tests/test_write_conflicts_postgresql.py" -v
```

已记录的三个通过用例：

```text
duplicate-username
duplicate-email
duplicate-vote
```

专项结果：`3 passed`。

它们分别验证两个并发请求中的失败请求返回 `400`、`400` 和 `409`。每项都核对真实数据库冲突、显式回滚和最终记录数。

相关代码：[专项测试](tests/test_write_conflicts_postgresql.py) · [专项验收记录](ROADMAP.md)

## 项目目录结构

以下为项目主要代码及测试文件，非完整文件清单。

```text
.
├── main.py
├── config.py
├── database.py
├── models.py
├── routers/
│   ├── auth.py
│   ├── posts.py
│   ├── comments.py
│   └── vote.py
├── alembic/
│   ├── env.py
│   └── versions/
│       └── 20261204_initial_schema.py
├── tests/
│   ├── conftest.py
│   ├── test_comments.py
│   ├── test_post_validation.py
│   ├── test_registration_validation.py
│   ├── test_summaries.py
│   ├── test_post_summary_api.py
│   └── test_write_conflicts_postgresql.py
├── alembic.ini
├── requirements.txt
├── requirements-dev.txt
├── .env.example
├── .gitignore
├── ROADMAP.md
└── README.md
```

| 文件或目录 | 职责 |
| --- | --- |
| [main.py](main.py) | FastAPI 应用入口及路由注册 |
| [config.py](config.py) | 环境变量与应用配置管理 |
| [database.py](database.py) | 数据库连接及 Session 管理 |
| [models.py](models.py) | ORM 模型、字段及数据库约束 |
| [routers/](routers/) | 用户、帖子、评论和点赞业务接口 |
| [alembic/](alembic/) | 数据库结构迁移及版本管理 |
| [tests/](tests/) | 自动化回归及 PostgreSQL 并发专项测试 |
| [requirements.txt](requirements.txt) | 应用运行依赖 |
| [requirements-dev.txt](requirements-dev.txt) | 开发与测试依赖 |
| [ROADMAP.md](ROADMAP.md) | 工程升级计划、任务状态及验收记录 |

## 验证范围与开发路线

### 已完成的工程升级

- 评论软删除与公开数据隔离。
- 运行依赖与开发依赖管理。
- Gemini 外部服务调用边界、超时及异常兜底。
- 请求输入校验及相关业务写入约束。
- PostgreSQL 数据库连接及查询兼容性改造。
- Alembic 初始迁移及数据库结构版本管理。
- 注册和点赞并发写入冲突处理。
- SQLite 常规回归与 PostgreSQL 并发专项验证。

### 后续工程方向

- Linux 运行环境。
- Docker 容器化交付。
- 最小 CI 自动化验证。

### 当前验证说明

[ROADMAP.md](ROADMAP.md) 记录已验收的 PostgreSQL 空库迁移、Psycopg 导入与 `pip check`、业务查询和两组测试的实测结果。

本文的安装清单和 Uvicorn 入口已与当前项目核对，整套命令在干净环境中的安装和独立 Uvicorn 进程启动仍待复验。

Linux、Docker 和最小 CI 的交付进度也见路线图。