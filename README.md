# Co-Creative Storytelling System

一个本地运行的故事写作原型：**The AI offers a hint. You write the story.**

作者提交故事开头，AI 每轮提供一个英文短提示；作者可换提示，亲自写下正文，再选择 `Used`、`Adapted` 或 `Not used`。只有作者提交的文字会进入故事。应用使用 Python、Streamlit 和 SQLite，界面为英文。

![Writing interface](docs/assets/writing.jpg)

## 本次范围与材料

- pitch 提供核心互动方向：AI offers fragments，human writes，以及 use / adapt / skip / swap。
- 课程作业说明用于理解研究背景与最终论文要求，不视为这次要求完成论文、正式用户研究或所有课程交付物的指令。
- 本次用户请求是先检查已有项目，再按 `CoCreative_Demo_Codex_Requirements.txt` 的 P0 开发周三 demo。初次检查时，此工作目录为空，没有已有应用、README、AGENTS.md 或 Git 修改可复用；未替换组员文件。
- 研究指标按新需求使用 `final_hint_uptake_rate` 和 `turn_elapsed_seconds`。pitch 中早期的 acceptance/rejection、engagement time 用语不直接作为研究结论。

当前实现包含单页写作、三类提示、换提示与最终使用方式、持久化记录、恢复、JSON/CSV 导出和简单计数。按最新要求，真实生成默认使用 Gemini API，模型为 `gemini-3.1-flash-lite`；新会话默认选择 live，仍保留明确标记的 mock 演示模式。P1 问卷与提示历史折叠面板未实现。

## 项目结构（Folder structure）

```text
co-creative-storytelling/
├── app.py                       # Streamlit UI and interaction flow
├── config.py                    # Defaults and environment settings
├── generation.py                # Gemini requests, mock hints, validation
├── storage.py                   # SQLite, session recovery, exports, metrics
├── styles.css                   # Page colors, fonts, and layout
├── requirements.txt             # Python dependencies
├── .env.example                 # Local configuration template
├── .gitignore                   # Local files excluded from Git
├── .gitattributes                # CSV whitespace rules
├── .streamlit/
│   └── config.toml              # Streamlit theme and server settings
├── docs/
│   └── assets/
│       └── writing.jpg          # UI preview
├── examples/
│   └── demo-mock/
│       ├── session.json         # Full demo session and hint history
│       ├── turns.csv            # One row per turn
│       └── hints.csv            # One row per hint exposure
├── scripts/
│   └── make_demo_export.py      # Generate isolated mock examples
├── tests/
│   ├── test_app.py              # Streamlit interaction tests
│   ├── test_generation.py       # API protocol and hint validation tests
│   └── test_storage.py          # Persistence, exports, and metrics tests
├── README.md                    # Setup and configuration
├── DEMO_GUIDE.md                # Demo walkthrough and offline fallback
└── VALIDATION.md                # Verification results and known limits
```

本地使用的 `.env`、`.venv/`、`data/`、`output/` 和 `tmp/` 已被 Git 忽略，不随仓库同步。其中 `data/` 默认保存 SQLite 会话数据库，`output/` 可保存本地导出和验证日志。

## 安装与启动

需要 Python **3.11 或以上**。依赖固定为 `streamlit==1.68.0`；SQLite、HTTP 调用、配置读取和测试使用 Python 标准库。

克隆仓库后安装并启动：

```bash
git clone https://github.com/qi-liu-dev/co-creative-storytelling.git
cd co-creative-storytelling
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp -n .env.example .env
python -m streamlit run app.py
```

首次复制配置后，在本地 `.env` 填写 `GEMINI_API_KEY`，再启动真实模式。没有凭据时，应用会提示尚未配置；可在侧栏主动选择 `Offline demo (mock)` 运行离线演示，不会自动切换来源。

打开终端显示的本地地址，通常是 [http://127.0.0.1:8501](http://127.0.0.1:8501)。配置默认只监听本机。终端按 `Ctrl+C` 停止，再用相同命令启动即可继续读取原数据。

已经创建好 `.venv` 后，在仓库根目录运行：

```bash
source .venv/bin/activate
python -m streamlit run app.py
```

## 配置

默认值集中在 [config.py](config.py)，示例在 [.env.example](.env.example)。应用读取项目根目录的 `.env`；已存在的环境变量优先。此处使用简单的 `NAME=value` 读取器，不执行 shell、不展开变量，也无需 `python-dotenv`。修改 `.env` 后停止并重启应用，使新配置生效。

| 字段 | 默认值 | 用途 |
| --- | --- | --- |
| `COCREATIVE_DEFAULT_SOURCE` | `live` | 开始前侧栏默认选择，支持 `mock` / `live` |
| `COCREATIVE_DATA_DIR` | 项目下 `data/`；示例写为 `./data` | SQLite 数据目录；相对路径按启动目录解析 |
| `COCREATIVE_HINT_ORDER` | `sensory,emotion,action` | 三类各出现一次的顺序，可重新排序 |
| `COCREATIVE_MAX_OPENING_CHARS` | `1000` | 故事开头字符上限 |
| `COCREATIVE_MAX_TEXT_CHARS` | `1000` | 每轮新增正文字符上限 |
| `LLM_PROVIDER` | `gemini` | 真实调用协议，支持 `gemini` 或 `openai` |
| `LLM_MODEL` | `gemini-3.1-flash-lite` | 新会话使用的模型名，可换为账号有权限的模型 |
| `LLM_BASE_URL` | `https://generativelanguage.googleapis.com/v1beta` | Gemini 自动追加 `/models/<model>:generateContent`；OpenAI 的默认值为 `https://api.openai.com/v1`，追加 `/chat/completions` |
| `LLM_ENDPOINT` | 未设置 | 完整地址覆盖，可用 `{model}` 模板；创建配置时解析，不允许地址内包含凭据、查询参数或 fragment |
| `GEMINI_API_KEY` | 空 | Gemini 首选凭据，仅从运行环境或本地 `.env` 读取 |
| `GOOGLE_API_KEY` | 未设置 | Gemini 的第二优先凭据变量 |
| `LLM_API_KEY` | 未设置 | 仅当前 `LLM_PROVIDER` 与会话 provider 一致时使用的通用备用凭据变量 |
| `OPENAI_API_KEY` | 未设置 | OpenAI 会话的首选凭据变量，不用于 Gemini |
| `OPENAI_BASE_URL` | 未设置 | 仅 OpenAI 在未设置 `LLM_BASE_URL` 时使用的备用 base URL |
| `LLM_TEMPERATURE` | `0.8` | 各类提示使用相同参数，允许 `0`–`2` |
| `LLM_MAX_COMPLETION_TOKENS` | `120` | 通用输出 token 上限，允许 `1`–`4096`；Gemini 请求映射为 `maxOutputTokens` |
| `LLM_TIMEOUT_SECONDS` | `20` | 每次请求超时秒数，允许大于 `0` 且不超过 `120` |

轮数在开始前选择 `3` 或 `6`。默认 3 轮按 sensory → emotion → action；6 轮重复一次。类别顺序、模型、来源、通用参数和文本限制在会话创建时保存并锁定。恢复旧会话使用其原配置；修改配置只影响新会话。API key 不存入会话，恢复 live 会话仍需当前环境提供有效凭据。

这些类别是 demo 候选分类。固定顺序用于展示，**不能当作已经完成顺序平衡的正式实验**。若要支持其他轮数或更复杂的实验安排，需另行修改配置与研究方案。

## Offline demo 与 live

### 离线演示

侧栏选择 `Offline demo (mock)`，点击 `Use fishing boat example`，再点击 `Start writing`。mock 不需要 API key，页面始终显示 `Offline demo`。预设提示按类别取用，本轮不会重复；每类每轮有 12 条，耗尽后保留当前提示，作者仍可继续写作提交。

所有会话目前均为 `is_demo=true`。mock 的 `generation_source=mock`、`provider=mock`、`model=offline-hints-v1`；示例导出也有同样标记。

### 真实模型

在本地 `.env` 填写 `GEMINI_API_KEY`，重启应用，再确认侧栏选择 `Live model`。默认配置为：

```dotenv
COCREATIVE_DEFAULT_SOURCE=live
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.1-flash-lite
GEMINI_API_KEY=your-local-key
```

模型名称由 `LLM_MODEL` 控制。默认使用 Gemini 原生 REST `generateContent` 接口，请求包含 `systemInstruction`、`contents` 和 `generationConfig`，要求 JSON 输出。API key 通过 `x-goog-api-key` 请求头发送，不拼进 URL。Gemini 凭据按 `GEMINI_API_KEY` → `GOOGLE_API_KEY` → `LLM_API_KEY` 取首个非空值。接口与模型参考 Google 官方的 [Gemini 3.1 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.1-flash-lite) 和 [generateContent](https://aistudio.google.com/api-reference/generate-content/generate-content) 文档。

已有上一版 `.env` 时，文件不会被安装命令覆盖。请将 `LLM_PROVIDER`、`LLM_MODEL` 和 `COCREATIVE_DEFAULT_SOURCE` 改为上方值，并删除或更新旧 OpenAI `LLM_BASE_URL` / `LLM_ENDPOINT`。如果原 `LLM_API_KEY` 是 OpenAI 凭据，可将其改放 `OPENAI_API_KEY`，为 Gemini 单独填写 `GEMINI_API_KEY`，以免通用备用变量指向错误服务。

旧 OpenAI 会话仍按已保存的 provider、模型和 endpoint 恢复，使用 `OPENAI_API_KEY`，不会误用 Gemini 专用凭据。通用 `LLM_API_KEY` 只有在当前 `LLM_PROVIDER` 与该会话 provider 一致时才作为备用；当前默认是 Gemini，因此恢复旧 OpenAI 会话应提供独立的 `OPENAI_API_KEY`。需要显式创建 OpenAI 会话时，设置 `LLM_PROVIDER=openai`、对应 `LLM_MODEL`，并移除或修改指向 Gemini 的 `LLM_BASE_URL` / `LLM_ENDPOINT`。此路径使用 Chat Completions JSON mode；其他服务的协议兼容性需单独验证。

凭据不要发进聊天，也不要提交进版本管理。`.gitignore` 已排除 `.env`、本地数据与虚拟环境；导出只保留允许的公开配置，不包含 API key。

每次生成请求只使用开头与已提交正文作为故事；本轮旧提示单独标注为未必发生的建议，用于避免重复。返回结果检查类别、非空、英文短语长度（3–12 词）和本轮重复；不合格或可重试的请求失败最多再尝试一次，然后显示错误与 `Retry`。类别边界、语义相容性及短语质量仍需人工试运行检查。

**当前交付未使用真实 API 凭据，真实调用未验证。** live 失败不会自动切换 mock。需备用演示时，保留原 session ID，主动结束或离开当前会话，再新建并明确选择 mock。

## 界面配色与字体

界面采用纸本文学刊物的色调，正文为主要阅读区域，提示以细竖线和留白作为辅助。配色与组件样式在 [styles.css](styles.css)，可直接修改顶部 `:root` 中的 `--paper`、`--page`、`--ink`、`--terracotta`、`--olive`、`--line` 色值。Streamlit 原生控件主题在 [.streamlit/config.toml](.streamlit/config.toml)，换整体配色时同步修改。修改后刷新页面；主题配置如未生效，重启应用。

| 颜色 | 色值 | 用途 |
| --- | --- | --- |
| 暖纸色 | `#F4F0E7` | 页面大面积背景 |
| 深墨色 | `#292923` | 正文与标题 |
| 陶土红 | `#8D4937` | 主要操作、提示辅助线与少量强调 |
| 灰橄榄色 | `#68705B` | 次要信息与状态文字 |
| 浅纸边线 | `#D8D2C6` | 分隔线与输入框边线 |
| 亮纸色 | `#FFFCF5` | 正文纸面与输入区域 |

调整时优先保留纸色与墨色的对比，强调色只用于主要按钮和少量标记；标题与故事采用衬线字体，操作说明采用清晰的无衬线字体。减少大块彩色提示框、厚阴影、渐变和过多圆角，可以让页面更接近写作工具。mock 来源仍有持续可见的 `Offline demo` 标记。

## 写作、保存与恢复

1. 输入开头（建议 1–3 句，空白不能开始），可选填匿名 participant code。
2. 左侧查看已提交故事、输入下一段文字（建议 1–2 句）；右侧查看当前提示。
3. `Get another hint` 保持同一轮、同一类别和故事上下文；旧提示记为 `replaced`。成功换提示后保留草稿，清空使用方式选择；生成失败时保留原提示、草稿和记录。
4. 选择 `Used`、`Adapted` 或 `Not used`。它们指最后显示的提示，由作者自报，不依赖字面匹配。
5. 点击 `Submit & continue`，最后一轮点击 `Finish story`。必须有有效提示、非空正文与使用选择。提交事务以 session + turn 防止重复追加；下一轮提示失败不会撤销已提交正文。

数据保存在 `COCREATIVE_DATA_DIR/stories.sqlite3`，普通重启不会清空。请保留整个数据目录，并在迁移电脑时先停止应用再复制目录。

侧栏显示 session ID，地址栏也包含 `?session=<id>`。刷新或重启后可以打开原地址，或在 `Resume a saved session` 中输入 ID 并点击 `Resume session`。恢复已保存的故事、进度和当前有效提示不会重新调用模型；若当前轮尚无提示，主动点击 `Retry`。

`Save & leave` 和 `Start new session` 会把尚未完成的旧会话标为 `incomplete`，保留全部已写入记录；恢复后可继续，状态重新变为 `active`。完成会话保留 `completed`。直接关闭浏览器或进程无法可靠触发服务端退出事件，因此旧记录可能仍为 `active`，但仍可按 ID 恢复。未提交草稿只在当前页面交互状态中保留，不保证跨刷新或重启恢复；主动离开会清空编辑框。

## 数据与导出

展开 `Session records & export`，完成或未完成会话都可下载：

| 文件 | 记录单位与内容 |
| --- | --- |
| `session.json` | 完整会话、冻结配置、最终或当前故事、嵌套轮次与全部提示、简单指标 |
| `turns.csv` | 每轮一行：类型、最终提示 ID、作者正文、最终使用方式、swap 次数、前后故事、时间等 |
| `hints.csv` | 每次成功展示一行：文本、来源、展示顺序、时间、最终 outcome，包含全部 replaced 提示 |

JSON 为 UTF-8；CSV 使用标准转义和 UTF-8，支持逗号、引号、换行和中文。时间戳统一为 ISO 8601 UTC。未提交轮次的 `usage_label` 留空，不伪装成 `not_used`。失败请求不计为成功展示或成功换提示。

按类别显示已完成轮数、used/adapted/not_used 次数、swap 总数，以及：

- `final_hint_uptake_rate = (used + adapted) / completed_turns`
- `adaptation_rate = adapted / completed_turns`
- `nonuse_rate = not_used / completed_turns`
- `mean_swaps_per_turn = swaps / completed_turns`

没有完成轮次时界面显示 `N/A`，JSON 中为 `null`。分母是已完成轮次，不是提示展示次数；`replaced` 不等于 `not_used`。用采用率时应同时查看换提示次数。`turn_elapsed_seconds` 包含思考、等待和离开页面的时间，不能直接解释为投入程度。自报使用方式也不能自动证明更有创造力、满意度更高或控制感更强。

每次导出包含来源与 `is_demo`，正式分析前应明确排除演示和 mock 数据。这个原型不产出研究结论。

## 复现检查与示例

```bash
python -m unittest discover -s tests -v
python scripts/make_demo_export.py
```

前者运行持久化、生成校验和 Streamlit AppTest 核心流程检查；后者通过实际存储与 mock 生成模块创建 [examples/demo-mock/](examples/demo-mock/) 中的 `session.json`、`turns.csv`、`hints.csv`，不改动应用数据库。示例是 3 轮、5 次提示展示，第一轮换两次后选 Adapted，之后 Used、Not used，全部为 demo/mock。

实际验收结果与尚未验证项目见 [VALIDATION.md](VALIDATION.md)。现场顺序及断网备用方案见 [DEMO_GUIDE.md](DEMO_GUIDE.md)。

## 主要文件与限制

| 文件 | 职责 |
| --- | --- |
| [app.py](app.py) | 单页界面、交互状态、生成与提交协调 |
| [styles.css](styles.css) | 纸本配色、字体和界面组件样式 |
| [config.py](config.py) | demo 默认值、环境配置、冻结会话配置 |
| [generation.py](generation.py) | live/mock 生成、提示约束、有限重试 |
| [storage.py](storage.py) | SQLite 事务、记录恢复、导出与指标 |
| [tests/](tests/) | 必要的数据完整性及核心交互检查 |

这是本地单机 demo，没有账号、云部署、富文本编辑器、自动续写、创造力评分、自适应 surprise、随机对照或多模型比较。P1 问卷与提示历史折叠查看尚未做；历史仍完整保存在数据库与导出中。正式研究前仍需小组确认类别、轮数、顺序平衡、参与者安排、换提示规则、评价方式与问卷方案。
