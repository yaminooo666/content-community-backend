# 内容社区后端升级任务清单

本清单依据已确认的升级方案。任务 1 至 5 均已通过开发验收。已确认历史 SQLite 中的记录均为无需保留的测试数据，本次不触发任务 4.1。下一步是任务 6，完成 Linux、Docker 和最小 CI 交付。

## 状态更新规则

- **已完成**：已完成该行约定的工作，并有证据证明验收通过。更新时补充验证方式和结果，例如相关代码、Git Diff 或测试结果。
- **正在完成**：已开始准备或实施，仍有验收项未通过或未执行。在说明中列出当前已取得的证据及剩余工作。
- **未完成**：尚未开始实施，或缺少可证明该任务已开始的证据。满足依赖后再推进。
- **不触发** 表示条件性任务的触发条件经核实不成立，记录判断依据。
- 子任务完成不代表父任务通过验收。状态对应本行的验收范围。静态检查、隔离测试和真实接口或数据库测试分别记录。涉及条件性任务时，记录触发条件和决策依据。

## 已处理的原报告问题

| 原报告编号 | 任务名称 | 状态 | 依赖关系 | 验收标准与现有证据 |
| --- | --- | --- | --- | --- |
| 01 | 修复评论创建路由未定义的 User 注解 | 已完成 | 已导入的 models 模块 | 当前 Git Diff 显示参数已改为 models.User，源码静态核对通过。验收范围是原未定义名称缺陷；整应用启动未在这一项中实测。 |
| 04 | 分类创建鉴权与 PATCH 分类三态更新 | 已完成 | 现有 access 依赖、帖子所有权校验和可空分类外键 | 源码确认分类创建要求已认证用户。PATCH 省略分类保留原值、传 null 清空、传不存在的 ID 返回 404。纯分类更新不重算摘要，标题或正文实际变化时重算一次。语法检查和 10 个隔离场景通过；真实 HTTP 与数据库端到端验收未执行。 |

## 已确认的升级顺序

以下编号是升级任务编号。带小数点的编号属于对应阶段。

| 任务编号 | 任务名称 | 状态 | 依赖关系 | 验收标准与现有证据 |
| --- | --- | --- | --- | --- |
| 1 | 修复评论软删除并建立首组 API 回归测试 | 已完成 | 原报告 01；子任务 1.1、1.2、1.3 已完成 | 作者删除后公开列表隐藏评论及原文，测试库保留软删除记录；非作者不能删除。旧实现为 1 failed、3 passed，修复后用户在 VS Code 报告 4 passed，Codex 独立复跑同一组用例也为 4 passed。验收详情见 1.3。 |
| 1.1 | 补齐并验证 pytest 工具链 | 已完成 | 现有 Python 3.14 环境和 FastAPI / HTTPX | 原 venv 新增 pytest 及其四个必要依赖，原有 45 个包没有版本变化或移除。pip check 通过，pytest 能启动，临时 TestClient 用例结果为 1 passed。Codex 使用可访问的 3.14.6 加载原 venv 中的包完成验证；原 3.14.3 启动器在 VS Code 终端此前可用，安装后未在该终端复验。 |
| 1.2 | 固定生产与开发直接依赖清单 | 已完成 | 1.1、源码用途和原 venv 安装元数据 | requirements.txt 保留并固定原有 10 个生产直接依赖；requirements-dev.txt 引用生产清单并仅增加 pytest 和 httpx。两份清单的 12 个版本已逐一核对。干净环境安装的验收归入 6。 |
| 1.3 | 实施软删除过滤和首组评论测试 | 已完成 | 1.1、1.2 | [评论查询](routers/comments.py#L53) 按帖子和 is_deleted=False 过滤。[评论 API 测试](tests/test_comments.py) 验证匿名列表不再含被删评论及原文、正常评论顺序保持、独立会话可查到标记为已删除的记录，以及非作者 403、帖子不存在 404、重复删除 400。旧代码返回 [30, 20, 10]，在期望 [30, 10] 的断言失败；修复后 2026-11-29 复跑为 4 passed。使用临时 SQLite 和只挂载评论路由的测试应用，未连接原数据库或调用 Gemini。 |
| 2 | 收紧 Gemini 摘要调用边界 | 已完成 | 1；可与 3 对调 | [配置](config.py#L5) 默认关闭摘要，密钥可选，HTTP 超时可配置。[摘要与写入逻辑](routers/posts.py#L25) 按需创建并关闭客户端，空白、超长或调用异常时使用本地兜底，发帖仅提交一次，只改分类保留摘要。旧实现基线为 9 failed、5 passed。2026-11-29 使用 Gemini 替身和临时 SQLite，在两种执行顺序下均为 18 passed，含任务 2 的 14 项和评论回归的 4 项。真实 Gemini 时延和数据库提交故障未实测。公开部署前仍需明确允许向外部服务发送的帖子范围；本次未调用真实 Gemini。 |
| 3 | 对齐输入校验和写入契约 | 已完成 | 1、原报告 04；可与 2 对调 | [帖子测试](tests/test_post_validation.py) 验证创建和编辑的空白校验与文本清理，以及发帖省略分类、传 null、传有效或不存在的分类 ID 时的行为。[注册测试](tests/test_registration_validation.py) 验证邮箱格式、120 字符上限以及旧邮箱的 ASCII 域名大小写查重。无效请求返回约定的 400、404 或字段级 422，且不写库；无效帖子也不触发摘要。原基线为 8 failed、9 passed。2026-12-03，旧邮箱修复的 6 项独立复跑全通过，任务 3 合计 23 项，全套回归 41 passed。使用临时 SQLite 和 Gemini 替身；原 venv 安装邮箱依赖后 pip check 通过。 |
| 4 | 建立 Alembic 迁移并打通 PostgreSQL 空库 | 已完成 | 1、3；用 2 的摘要隔离或现有替身完成集成测试 | 同步引擎连接、独立 Alembic 初始迁移和启动验收均已通过。已复现并修复 PostgreSQL 帖子点赞聚合问题，验证注册、发帖、评论、点赞、删帖级联、零票与多票查询及筛选分页，并记录 SQLite 外键行为差异。具体证据见下列三步。 |
| 4 第一步 | 配置数据库引擎并验证连接 | 已完成 | 任务 4 的依赖、独立 PostgreSQL 空库及临时 SQLite | 核对用户在普通 VS Code 终端的实测输出。两次探测均使用 ai-venv-task4 的 Python 3.14.3 和项目的 SessionLocal。PostgreSQL 驱动为 postgresql+psycopg，实际库名为 community_task4_test。SQLite 驱动为 sqlite+pysqlite。两次 SELECT 1 均返回 1，探测前后表列表均为 []，退出码均为 0。用户报告新环境的 Psycopg 导入、binary 实现、pip check 和现有回归通过。Codex 核对了源码、Git Diff 和新环境依赖元数据，连接实测以用户终端输出为依据。 |
| 4 第二步 | 建立并验收独立的 Alembic 初始迁移 | 已完成 | 4 第一步、Alembic 1.20.1、独立 PostgreSQL 空库 | 用户在普通 VS Code 终端使用 ai-venv-task4 报告初始迁移、版本核对和表结构检查均通过。community_task4_test 从空库建立五张业务表和 alembic_version，初始版本为 20261204_initial_schema，关键约束与索引检查通过。移除应用自动建表后，临时 SQLite 导入 main 时保持空库，已迁移的 PostgreSQL 库经真实评论查询返回预期的帖子不存在 404。修正 Windows 测试命令的导入路径后，用户报告现有回归断言全部通过。Codex 复核源码、Git Diff 和测试覆盖，运行结果来自用户终端。 |
| 4 第三步 | 修复 PostgreSQL 点赞聚合并完成业务验收 | 已完成 | 4 第一步、4 第二步；通过任务 2 的摘要开关隔离外部调用 | 用户提供的完整终端日志显示，独立库 community_task4_business_test 迁移到 20261204_initial_schema。修复前，详情 /posts/2 与列表 /posts/ 均复现 PostgreSQL 分组错误 42803。修复后，PostgreSQL 和临时 SQLite 均通过零票与两票、分类、搜索、作者筛选和分页总数检查。PostgreSQL 真实路由通过注册、登录、发帖、评论、点赞和删帖，独立会话确认删帖后剩余评论与点赞均为 0。SQLite 实测 PRAGMA foreign_keys 为 0，删帖后保留 1 条评论和 2 条点赞，记录为两种数据库的实际差异。现有回归为 41 passed、113 warnings。Codex 对照源码、Git Diff、脚本断言与终端输出完成复核。专项脚本只删除用于级联验证的帖子，未安排统一清理测试库或其余合成数据。 |
| 4.1 | 有需保留的 SQLite 历史数据时演练迁移和回退 | 不触发 | 4，且存在应保留的历史 SQLite 数据 | 用户提供的只读统计显示，旧库 test.db 含 3 个用户、1 个分类、3 篇帖子、2 条评论、0 条点赞，脚本报告无其他业务表，退出码为 0。用户确认这些记录均为无需迁移的测试数据。本次沿用任务 4 的 PostgreSQL 空库及初始迁移验收结果。若以后确认存在需保留的数据，再在备份副本检查孤儿关联、空值、超长字段和邮箱规范化冲突，按依赖顺序导入、校准序列、核对行数和关联，并演练切换与回退。 |
| 5 | 处理注册与点赞的并发写入冲突 | 已完成 | 4 的 PostgreSQL 空库和已生效约束 | 两个独立会话并发写入时，数据库保持唯一性；冲突返回约定业务响应，事务正确回滚，测试核对最终记录数。已逐项核对源码、Git Diff 和断言。用户提供的 PostgreSQL 专项三项均为 `PASSED`，常规回归为 `41 passed, 3 skipped`。详见下方任务 5 的验收证据。 |
| 6 | 完成 Linux、Docker 和最小 CI 交付 | 未完成 | 1、1.2、4、5；涉及历史数据正式切换时依赖 4.1 | 分别验证干净环境的生产安装和开发安装，开发环境可执行 pip check 和回归测试。在 Linux 用 Docker 验证数据库就绪、一次性迁移、API 启动、重启持久化和健康检查；CI 可运行回归。按实际结构更新 README，已跟踪的 pyc 如需清理单独处理。 |

## 延后处理的事项

| 任务编号 | 任务名称 | 状态 | 依赖关系 | 验收标准 |
| --- | --- | --- | --- | --- |
| 7.1 | 评估并按需拆分摘要任务 | 未完成 | 2、4；需要摘要延迟或交付需求作为依据 | 如引入 worker，帖子和待处理任务在同一事务保存，模型失败时仍可发布，重试有上限，旧任务无法覆盖新版摘要。 |
| 7.2 | 按需引入 Redis 登录限流或热点缓存 | 未完成 | 限流依赖已明确的入口拓扑和限流需求；缓存依赖查询优化后的测量结果 | 限流验证计数与过期逻辑，以及 Redis 不可用时的处理；缓存验证收益和失效规则。PostgreSQL 保存业务数据。 |
| 7.3 | 按需优化分页、搜索与索引 | 未完成 | 4；有数据量、SQL 次数或执行计划证据 | 根据实际问题决定评论或我的帖子分页、深分页策略、搜索与索引，验证查询行为及实际性能变化。 |
| 7.4 | 按需迁移 JWT 主体或密码哈希算法 | 未完成 | 有改名、账号名复用或哈希升级需求；先核对兼容策略 | JWT 迁移明确旧令牌过渡；哈希升级保持已有 bcrypt 账号可登录，并验证渐进重哈希。 |

## 各任务的修改内容、方法与影响范围

已实施项记录实际改动及影响。待办项记录已确认的计划，每项实施后按实际改动与验收结果更新。

### 已完成的改动

| 编号 | 修改内容 | 修改方法 | 影响范围 |
| --- | --- | --- | --- |
| 原报告 01 | 修复评论创建路由的用户类型注解 | 使用已导入的 models 模块，将未定义的 User 改为 models.User。 | [评论创建路由](routers/comments.py#L17) 的导入和 FastAPI 参数解析。 |
| 原报告 04 | 为分类创建加登录校验，支持帖子的分类三态更新 | 分类创建复用 Depends(access)。PATCH 用 model_fields_set 区分省略、null 和具体 ID；非空 ID 先查分类。仅标题或正文实际变化时重算摘要。 | [分类创建](routers/posts.py#L100)、[帖子编辑](routers/posts.py#L160)及调用方。匿名创建会被拒绝，显式 null 会清空分类。 |
| 1 | 修复评论软删除的公开可见性，建立首组 API 回归 | 将状态过滤放进查询；用 pytest、FastAPI TestClient 和独立临时 SQLite 验证 HTTP 与持久化结果。具体实现和工具链见 1.1 至 1.3。 | 评论公开列表、删除行为及本地自动化测试流程。 |
| 1.1 | 补齐 pytest 与所需的四个安装包 | 向原 venv 新增 pytest、iniconfig、packaging、pluggy、Pygments，保留原有包版本，再执行 pip check 和 TestClient 冒烟测试。 | 原虚拟环境的测试工具链。 |
| 1.2 | 固定生产直接依赖并建立开发清单 | [requirements.txt](requirements.txt) 固定当时已有的 10 个生产包；[requirements-dev.txt](requirements-dev.txt) 引用它，并增加 pytest 与 httpx。 | 生产和开发安装流程。任务 3 后由生产清单启用 Pydantic 的邮箱可选依赖，开发清单沿用引用关系。 |
| 1.3 | 在公开列表隐藏软删除评论，新增评论测试 | 在帖子 ID 条件上叠加 is_deleted=False；用相同断言先复现旧列表泄露，再验证过滤、存储标记、排序、权限与错误响应。 | [评论列表](routers/comments.py#L43) 和 [API 测试](tests/test_comments.py)。数据库保留原评论和软删除标记。 |
| 2 | 隔离 Gemini 摘要调用，统一失败处理和帖子提交 | 摘要默认关闭，密钥可选，超时可配置。客户端按需创建，并在 with 块中调用。空白、超长或异常结果使用最多 80 字符的本地预览；发帖一次提交。使用 Gemini 替身验证调用和兜底。 | [摘要配置](config.py#L5)、[摘要及帖子写入](routers/posts.py#L25)、[摘要测试](tests/test_summaries.py)和[帖子 API 测试](tests/test_post_summary_api.py)。公开部署的外部数据发送范围仍需确认。 |
| 3 | 对齐发帖及编辑输入规则，补齐注册邮箱校验和旧数据查重 | POST 和 PATCH 统一处理首尾空白，拒绝空白字段；POST 仅在提交非空分类 ID 时查分类。注册模型用 EmailStr 和 120 字符上限，生产清单启用 pydantic[email]。邮箱先精确查重，再兼容匹配旧记录中大小写不同的 ASCII 域名；保留 @ 前的大小写，命中时在哈希和写库前返回 400。 | [发帖和编辑](routers/posts.py)、[注册](routers/auth.py#L24)、[请求模型](schemas.py#L6)、[运行依赖](requirements.txt#L4)、[帖子校验测试](tests/test_post_validation.py)和[注册校验测试](tests/test_registration_validation.py)。登录仍按用户名查询；此次兼容查询不迁移旧邮箱，也不处理并发冲突。 |
| 4 第一步 | 按数据库类型配置同步引擎，新增 PostgreSQL 驱动 | [database.py](database.py#L8) 用 make_url() 和 get_backend_name() 识别数据库类型，仅向 SQLite 传入 check_same_thread=False。两种数据库均使用现有 SessionLocal 和 get_db()。[requirements.txt](requirements.txt#L11) 新增 psycopg[binary]==3.3.9，[开发依赖清单](requirements-dev.txt#L1) 通过引用继承。 | 影响注册、帖子、评论、点赞和认证等功能取得数据库连接的方式，以及运行和开发环境的依赖安装。验收使用独立空库和临时 SQLite，范围为连接层。 |
| 4 第二步 | 新增 Alembic 迁移配置和初始版本，从应用入口移除自动建表 | [运行依赖](requirements.txt#L12) 新增 alembic==1.20.1。[alembic.ini](alembic.ini#L8) 定位迁移目录和项目模块，[env.py](alembic/env.py#L5) 复用项目引擎和模型元数据。新增[迁移模板](alembic/script.py.mako)及[说明](alembic/README)。[初始版本](alembic/versions/20261204_initial_schema.py#L12) 创建五张业务表及其约束和索引。[main.py](main.py#L1) 移除 create_all 及其专用导入。 | 影响部署时的数据库初始化和应用启动顺序。独立测试库新增业务表及版本记录，应用在迁移后启动。验收覆盖迁移、启动和现有回归。 |
| 4 第三步 | 修复帖子详情和列表的点赞聚合 | [共用查询](routers/posts.py#L119) 将计票限制在按 post_id 分组的点赞子查询中，外层左连接票数并用 COALESCE 补零，分类在外层加载。[详情](routers/posts.py#L143)和[列表](routers/posts.py#L236)复用该查询。 | 影响两个帖子读取接口的 SQL 和点赞数。搜索、作者筛选、分页总数和响应结构沿用现有实现。专项验收在独立 PostgreSQL 和临时 SQLite 上运行。 |
| 5 | 处理注册和新增点赞的 PostgreSQL 唯一约束冲突，并添加并发专项测试 | [database.py](database.py#L34) 新增 `unique_constraint_name()`，读取 PostgreSQL `23505` 的约束名。[注册](routers/auth.py#L50) 和[新增点赞](routers/vote.py#L37) 捕获提交时的 `IntegrityError` 后先回滚。`users_name_key` 返回 `400 username already taken`，`users_email_key` 返回 `400 email already taken`，`votes_pkey` 返回 `409 cannot like twice`。其他完整性错误继续向上抛出。[专项测试](tests/test_write_conflicts_postgresql.py#L20) 覆盖这三种并发请求。 | 影响 `POST /auth/register` 和 `POST /vote/` 的新增点赞分支。沿用任务 4 的数据库约束和现有依赖。专项测试单独启用，检查不同的 PostgreSQL 连接、实际约束错误、响应与回滚状态，并通过独立会话确认最终恰好一条记录。测试在 `community_task5_test` 运行，关闭 Gemini，结束时按本次测试生成的用户清理数据。 |

#### 任务 5 的测试命令与验收证据

使用普通 VS Code PowerShell 和任务 4 的虚拟环境。专项运行前将 `DATABASE_URL` 设为本机独立 PostgreSQL 测试库 `community_task5_test` 的 `postgresql+psycopg` 连接。常规回归关闭专项开关并将 `DATABASE_URL` 切换到临时 SQLite。从回归切回专项时须同时恢复 PostgreSQL 连接并打开专项开关。

```powershell
$task5Repo = 'C:/Users/Lenovo/Desktop/ai'
$task5Python = 'C:\Users\Lenovo\Desktop\ai-venv-task4\Scripts\python.exe'
$task5PytestOptions = @(
    '--rootdir', $task5Repo,
    '--confcutdir', $task5Repo,
    '-o', "pythonpath=$task5Repo",
    '-p', 'no:cacheprovider',
    '--disable-plugin-autoload'
)

$env:TASK5_RUN_POSTGRES_TESTS = '1'
& $task5Python -B -I -m pytest @task5PytestOptions `
    "$task5Repo/tests/test_write_conflicts_postgresql.py" -v
"pytest exit code: $LASTEXITCODE"

Remove-Item Env:TASK5_RUN_POSTGRES_TESTS -ErrorAction SilentlyContinue
$env:DATABASE_URL = 'sqlite://'
& $task5Python -B -I -m pytest @task5PytestOptions "$task5Repo/tests" -q
"pytest exit code: $LASTEXITCODE"
```

- PostgreSQL 修复后实测。用户提供的普通 VS Code 终端输出中，`duplicate-username`、`duplicate-email`、`duplicate-vote` 三项均为 `PASSED`。对照[库名与约束检查](tests/test_write_conflicts_postgresql.py#L50)、[并发控制与回滚记录](tests/test_write_conflicts_postgresql.py#L77)和[最终断言](tests/test_write_conflicts_postgresql.py#L159)，每项均验证了两个独立 PostgreSQL 连接、实际 `23505` 和约束名、一个成功响应和一个约定的冲突响应、失败会话显式回滚、最终恰好一条记录。
- 复现证据范围。用户报告旧代码的专项执行符合预期，旧版具体失败位置未见终端原文。另一次复跑因 `DATABASE_URL` 仍为 SQLite，三项在驱动检查处失败，没有进入并发写入。修复后的验收以切回 PostgreSQL 后的三项 `PASSED` 为依据。
- 常规回归。用户提供终端结果 `41 passed, 3 skipped`。三项跳过源于专项开关已关闭，属于本次常规回归的预期行为。
- Git 检查。原先 `auth.py`、`vote.py` 和 `database.py` 的空白问题已清理。复核 `git diff --check HEAD -- database.py routers/auth.py routers/vote.py alembic/versions/20261204_initial_schema.py` 返回 `0`。新测试文件内容已单独核对，目前仍为未跟踪文件。

### 待实施的改动

以下各项尚未实施。影响范围为当前计划，实施前按实际方案核对。

| 编号 | 计划修改内容 | 计划修改方法 | 预计影响范围 |
| --- | --- | --- | --- |
| 6 | 提供 Linux、Docker 和最小 CI 交付 | 在干净环境检查两份依赖清单，通过容器验证数据库就绪、单独迁移、API 启动、重启和健康检查，让 CI 运行回归测试。 | 构建与部署配置、数据库初始化和持久化、CI 及运行说明。 |
| 7.1 | 证据支持时拆分摘要任务 | 将帖子和待处理任务放入同一事务，由 worker 执行，限制重试并校验内容版本。 | 发帖和编辑的摘要时序、任务状态和 worker 部署。 |
| 7.2 | 按需引入 Redis 登录限流或热点缓存 | 先确认限流需求或实测缓存收益，再定义计数过期、缓存失效与 Redis 故障时的行为。 | 登录入口或选定的读接口、部署配置及相关测试。 |
| 7.3 | 按实测问题优化分页、搜索或索引 | 用数据量、SQL 次数和执行计划定位瓶颈，再验证所选查询或索引的收益。 | 评论、我的帖子或公共列表查询，按实际选择涉及分页契约或索引迁移。 |
| 7.4 | 触发业务需求时调整 JWT 主体或哈希算法 | 先明确旧令牌过渡及已有密码哈希兼容方案，再验证新旧账号登录和渐进重哈希。 | JWT 签发及校验、注册与登录、既有令牌和账号兼容。 |
