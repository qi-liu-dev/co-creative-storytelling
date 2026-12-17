# 用 Streamlit 和 Neon 运行写作研究

保留原来的单页面和 3+1 问卷。参与者打开链接即可写作，无需注册。建议先用 mock 跑通数据库，再切换到 live。

## 1. 准备账号

| 服务 | 需要做什么 |
|---|---|
| [GitHub](https://github.com/qi-liu-dev/co-creative-storytelling) | 使用能管理这个仓库的现有账号。 |
| [Neon](https://console.neon.tech/) | 创建一个专用于本课程的 PostgreSQL 项目。负责数据的组员可以通过 SQL Editor 导出记录。 |
| [Streamlit Community Cloud](https://share.streamlit.io/) | 登录并[连接 GitHub](https://docs.streamlit.io/deploy/streamlit-community-cloud/get-started/connect-your-github-account)，用于部署应用。 |
| [Google AI Studio](https://aistudio.google.com/apikey) | 正式生成提示需要 Gemini API key，可以沿用项目已配置的密钥。 |

## 2. 创建数据库

1. 在 Neon 选择 **Create project**，例如 `co-creative-study`。可选靠近参与者的欧洲区域。
2. 打开项目，点击 **Connect**。选择要使用的分支、数据库及可创建 schema 和表的角色，复制完整的 PostgreSQL 连接字符串。保留 `sslmode=require` 和其他连接参数。可以使用 Neon 默认的 pooled 地址。[连接说明](https://neon.com/docs/connect/connect-from-any-app)
3. 把这串地址当作密码保管。应用首次在研究模式启动时会在该数据库的 `story_study` schema 下自动创建四张研究数据表和一张请求计数表。无需手动执行建表 SQL，也不会上传本地 SQLite 中的旧故事。

## 3. 部署研究预览

在 Streamlit Community Cloud 选择 **Create app**，从 GitHub 部署。按照[官方部署步骤](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy)填写下列选项。

| 选项 | 值 |
|---|---|
| Repository | `qi-liu-dev/co-creative-storytelling` |
| Branch | `codex/study-postgres`。合入主分支后，也可以从包含这些文件的 `main` 部署。 |
| Main file path | `app.py` |
| Advanced settings → Python version | 3.13 |

在 **Advanced settings → Secrets** 粘贴以下 TOML，将 `DATABASE_URL` 替换为完整地址。所有键放在顶层，**不要加分组标题**。本地 `.env` 不会随 GitHub 部署。[Secrets 设置](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/secrets-management)

```toml
COCREATIVE_MODE = "study"
COCREATIVE_DEFAULT_SOURCE = "mock"
DATABASE_URL = "postgresql://ROLE:PASSWORD@HOST/DB?sslmode=require"
LLM_PROVIDER = "gemini"
LLM_MODEL = "gemini-3.5-flash-lite"
```

点击 **Deploy**。等首页显示 **Mock preview · Preset hints · Test data · 6 rounds**。如果看到了 Demo settings 或历史记录入口，说明当前是本地演示模式，请先检查分支和 Secrets。研究模式缺少数据库配置或连接失败时会停止，不会悄悄把数据写到本地。

## 4. 先验收，再开放

1. 输入一段虚构的故事开头，直接点击 **Start writing**。试一次换提示并完成六轮。前五轮应显示下一轮，最后一轮才显示问卷。
2. 验证三道评分必填，最后的开放反馈可以留空。提交后应看到保存成功提示。用无痕窗口打开同一链接，应看到空白开头，无法查看前一人的故事。
3. 在 Neon 的 **SQL Editor** 运行以下查询。刚完成的 mock 会话应显示 `is_demo=1`、`completed_rounds=6`、`hints_shown=7`（如换了一次）和 `answered=true`。

```sql
SELECT s.participant_code, s.is_demo, s.generation_source, s.status,
       (SELECT count(*) FROM story_study.turns t
        WHERE t.session_id=s.session_id AND t.status='completed') AS completed_rounds,
       (SELECT count(*) FROM story_study.hints h
        WHERE h.session_id=s.session_id) AS hints_shown,
       q.submitted_at IS NOT NULL AS answered
FROM story_study.sessions s
LEFT JOIN story_study.questionnaires q USING (session_id)
ORDER BY s.started_at DESC LIMIT 10;
```

4. 在 **App settings → Secrets** 中把原来的 `COCREATIVE_DEFAULT_SOURCE = "mock"` **改为** `COCREATIVE_DEFAULT_SOURCE = "live"`，再加上下面的配置。保留原来的数据库地址和其他键。填写小组实际的联系人和保存期限，这两行会向参与者展示，系统不会自动到期删除数据。

```toml
GEMINI_API_KEY = "REPLACE_WITH_YOUR_KEY"
COCREATIVE_STUDY_CONTACT = "REPLACE_WITH_TEAM_CONTACT"
COCREATIVE_STUDY_RETENTION = "REPLACE_WITH_RETENTION_PERIOD"
```

5. 保存设置，必要时重启应用。打开新标签页确认看到 **Live model · Writing study · 6 rounds**。真实模式会把已提交的故事上下文发给 Gemini 生成提示。正式分享前做一次 live 测试，记下测试编号并在分析中排除。正式数据从这一步开始记录为 `is_demo=0`。采集期间保持模型、提示顺序和代码版本一致。

### 查看请求用量

全站每天最多发出 500 次请求，按阿姆斯特丹当地时间零点重置。任意连续 60 秒内最多 30 次。同一故事的请求至少间隔 2 秒，过快时页面会短暂等待并重新检查额度。达到全站上限时，页面会提示稍后重试。没有访问码，也没有单独的换提示次数上限。

首次生成、换提示、进入下一轮和重试都共用额度。每次调用前预留一次，调用失败仍计数。Mock 和被拦截的请求不计数。轮次耗时包含等待，模型耗时字段 `request_latency_seconds` 排除了限流等待。这些限制只覆盖此应用，无法限制其他应用使用同一 API 密钥产生的费用。

重启后继续使用同一 Neon 数据库即可保留计数，无需新增 Secrets。首次升级会按展示时间补计当天和最近一分钟已保存的 live 提示，旧版未记录的失败请求无法补计。计数表只存会话 ID 和请求时间，下一次放行时清理过期记录，不影响故事和问卷，也不加入研究导出。

在 Neon 的 **SQL Editor** 运行以下只读查询即可查看当前用量。

```sql
SELECT count(*) FILTER (
         WHERE requested_at >= extract(epoch FROM date_trunc('day', now(), 'Europe/Amsterdam'))
       ) AS requests_today,
       count(*) FILTER (
         WHERE requested_at > extract(epoch FROM now()) - 60
       ) AS requests_last_60s
FROM story_study.hint_api_requests;
```

## 5. 下载研究数据

**在小组电脑上一次导出。** 首次按 [README](README.md) 安装项目依赖。在项目根目录的本地 `.env` 加入下面一行，替换为部署所用的同一 Neon 项目、分支和数据库的完整连接地址。建议使用有 `story_study` schema 的 USAGE 权限和四张表 SELECT 权限的只读角色。若本机已设置指向同一数据库的 `DATABASE_URL`，则可以省略这一步。专用的导出地址优先。

```dotenv
STUDY_EXPORT_DATABASE_URL="postgresql://ROLE:PASSWORD@HOST/DB?sslmode=require"
```

在 Mac 的 Finder 里双击项目根目录下的 [Export-Study.command](Export-Study.command)，或在已激活虚拟环境的终端运行下面的命令。无需启动本地网站或 Docker，不要将连接地址、问卷或故事上传到 GitHub。

```sh
python scripts/export_study.py
```

每次运行都会从同一个只读快照生成带时间戳的 `exports/study-live-…/` 文件夹及同名 ZIP。先打开 `stories-and-answers.txt` 看完成数、问卷数以及每篇故事对应的评分和反馈。需要同时导出 Mock 测试数据时运行 `python scripts/export_study.py --include-mock`，结果保存在 `exports/study-all-…/` 及同名 ZIP 中。两种导出都保留未完成的故事。只统计已提交的问卷，空白开放题和整份未提交的问卷会分开显示。

**也可使用 Neon 后台。** 进入同一项目、分支和数据库的 **SQL Editor**。从 [scripts/export_study.sql](scripts/export_study.sql) 一次复制一条查询，运行后点击结果区右下角的下载按钮，选择 CSV。[Neon 导出说明](https://neon.com/docs/get-started/query-with-neon-sql-editor)

| CSV | 每行代表什么 |
|---|---|
| `sessions.csv` | 一个故事，含随机编号、开始时间、完成状态、模型和最终正文 |
| `turns.csv` | 一轮写作，含正文、自报使用方式、换提示次数和经过时间 |
| `hints.csv` | 一次提示展示，含被替换的提示 |
| `questionnaires.csv` | 一份已提交的问卷，含 inspiration、agency、ownership 和可选反馈 |

用 `session_id` 关联四张表，用 `session_id + turn_id` 关联轮次和提示。默认只包含 live 研究记录，包括组员自己用 live 试写的故事。只分析完整体验时，选取会话中 `status='completed'` 且 `questionnaire_submitted_at` 非空的记录。每轮耗时包括等待和离开页面的时间。CSV 保留原始文字，导入电子表格时将正文、提示和反馈列按文本读取。

每次开始都会生成新编号，不能据此辨认真人或排除同一个人重复参与。为隔离研究记录，刷新或关闭标签页后无法凭 ID 恢复。已提交内容会留在数据库里，未提交的草稿不会写入数据库。请提醒参与者不要填写真实姓名或个人信息。

## 本地开发

- 日常开发保留 `COCREATIVE_MODE=demo`，按 [README](README.md) 启动，使用本机 SQLite。研究模式在项目虚拟环境中重新运行 `python -m pip install -r requirements.txt` 后可用。
- 在本地预览云端配置时，可把同样的顶层键放进 `.streamlit/secrets.toml`，或者在 `.env` 中使用相同的键。请勿提交这两个文件。环境变量优先于 `.env`。
- 默认执行 `python -m unittest discover -s tests`。如需一起运行 PostgreSQL 集成测试，把 `COCREATIVE_TEST_DATABASE_URL` 设为一个专供测试的本机 PostgreSQL 地址，再运行同一命令。测试会写入模拟记录，只接受回环地址，不能使用正式库。
