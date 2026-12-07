# 队友交接指南

适用版本：0.2.0。目标是让四个人都能运行、讲解和继续修改当前原型；下方分工是建议，尚未指定具体成员。

## 先看哪些文件

| 文件 | 用途 | 谁需要看 |
| --- | --- | --- |
| [README.md](README.md) | 安装、启动、Gemini 配置、恢复和导出 | 所有人 |
| [DEMO_GUIDE.md](DEMO_GUIDE.md) | 周三三轮演示的操作顺序与断网备用方案 | 所有人，尤其现场演示者 |
| [VALIDATION.md](VALIDATION.md) | 已验证的流程、测试结果和已知限制 | 修改代码或介绍系统的人 |
| [.env.example](.env.example) | 每台电脑需要的本地配置模板 | 配置运行环境的人 |
| [examples/demo-mock/session.json](examples/demo-mock/session.json) | 完整会话、轮次、提示历史和指标字段 | 数据与研究负责人 |
| [turns.csv](examples/demo-mock/turns.csv)、[hints.csv](examples/demo-mock/hints.csv) | 一轮一行和一次提示展示一行的区别 | 数据与研究负责人 |

README 是操作手册；本文件说明接手顺序、代码边界和协作约定。

## 每个人先完成一次本地接手

1. 按 README 克隆、创建 `.venv`、安装依赖，将 `.env.example` 复制为自己的 `.env`。
2. 启动应用，在侧栏**明确选择 Offline demo (mock)**，先完整跑通三轮。新会话默认是 live；没有 API key 时不会自动改成 mock。
3. 第一轮换两次提示后选择 Adapted，第二轮选 Used，第三轮选 Not used。核对最后得到 3 轮、5 次提示展示，第一轮为两条 replaced 和一条 adapted。
4. 下载 JSON 和两份 CSV；检查只有作者正文进入故事，换提示没有增加轮数。
5. 记下 session ID，刷新或重启后恢复，确认已提交内容和提示仍在。
6. 在仓库根目录、激活虚拟环境后执行：

```bash
python -m unittest discover -s tests -v
```

当前版本最近一次验收为 **32 项通过**，详见 VALIDATION。测试使用临时数据和替代网络响应，不要求真实 API key，也不改动应用数据库。

需要另生成一份本地示例时，可运行：

```bash
python scripts/make_demo_export.py --output output/my-demo
```

这不会操作应用数据库，结果也不会随 Git 上传。

## 第一次真实 Gemini 演示由一人负责确认

真实模式按当前已提交的故事实时生成；mock 按类别取预设提示。三类候选提示为 sensory、emotion、action，每轮 3–12 个英文词。

在演示电脑的本地 `.env` 设置：

```dotenv
COCREATIVE_DEFAULT_SOURCE=live
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.1-flash-lite
GEMINI_API_KEY=your-local-key
```

重启应用，**新建会话**，确认 Live model，至少预演一次生成、换提示、作者提交和导出。填写真实 key 的 `.env` 不进仓库；给队友的配置模板仍用 `.env.example`。各电脑分别配置本地凭据，演示电脑在上台前独立检查。

**当前真实 Gemini 调用尚未验证。** 协议和界面测试通过不代表真实账号权限、网络、额度和提示质量已经确认。失败时保留 live 会话，主动新建 mock 会话作为备用，并说明当前来源。

模型、来源、类别顺序、地址和通用参数在开始时保存。修改 `.env` 后要重启并新建会话；恢复旧会话仍使用其保存的配置。

## 代码从哪里接手

| 修改目标 | 主要入口 | 相关检查 |
| --- | --- | --- |
| 配色、字体和间距 | [styles.css](styles.css)、[.streamlit/config.toml](.streamlit/config.toml) | 浏览器查看正文、提示、选中态与禁用态；mock 标记保持可见 |
| 页面布局、按钮和进度 | [app.py](app.py) 的渲染部分 | [tests/test_app.py](tests/test_app.py) |
| 生成提示的措辞与约束 | [generation.py](generation.py)：`TYPE_RULES`、`build_messages()`、`validate_hint()` | [tests/test_generation.py](tests/test_generation.py) |
| Gemini 请求与返回解析 | `generation.py`：`_call_gemini()`、`generate_hint()` | 生成器测试，另跑真实服务预演 |
| 模型、轮数和默认顺序 | [config.py](config.py)：`Settings`、`get_settings()`、`session_config()` | 配置和六轮流程测试 |
| 保存、恢复、导出与指标 | [storage.py](storage.py)：`Storage`、`export_json()`、`export_csv()`、`metrics()` | [tests/test_storage.py](tests/test_storage.py) |
| 演示和已知限制 | `DEMO_GUIDE.md`、`VALIDATION.md` | 变更后同步实际情况 |

主流程是：`app.py` 收集操作 → `generation.py` 返回一个有效短提示 → `storage.py` 保存提示或作者提交 → 页面读取已保存状态。

没有提示时为 `awaiting_hint`，有效提示保存后为 `writing`，作者提交后本轮为 `completed`。有下一轮就创建新的 `awaiting_hint`；达到计划轮数后会话变为 `completed`。

## 四个人如何分工

| 工作面 | 建议负责范围 | 可验收交付 |
| --- | --- | --- |
| UI 与视觉 | `styles.css`、主题配置；需要改 `app.py` 渲染区时先协调 | 页面截图和浏览器核心操作检查 |
| Gemini 与提示设计 | `generation.py`、`config.py`、生成器测试 | 一次实际 live 预演及提示分类人工检查 |
| 保存、导出与研究数据 | `storage.py`、存储测试、导出字段核对 | 能解释一轮与一次曝光的区别，核对指标分母和示例 |
| 集成与演示 | `app.py` 状态流程、AppTest、说明文档、PR 合并和演示电脑 | 所有测试通过，主流程和备用流程均可演示 |

可以由你负责集成，另外三人分别接 UI、Gemini、数据。这个划分不意味着每人只能改一类文件；重点是同一时间约定谁主改 `app.py`，减少冲突。

## 修改时要保留的规则

- AI 文本只作为提示。只有作者提交的文字能追加到故事；未提交草稿不进入下一轮上下文。
- 换提示保持同一轮、同一类别和同一已提交故事。成功后保留草稿、清空使用选择；失败保留旧提示和选择，不增加成功曝光或 swap。
- Used / Adapted / Not used 评价最后显示的提示。replaced 单独记为换提示，不能直接当成 not_used。
- 提交保持 `session_id + turn_id` 幂等；下一轮生成失败不撤销上一轮已保存正文。
- 类别采用率的分母是该类别的已完成轮数，空分母是 N/A；elapsed time 包括等待和离开时间，不能直接称为投入程度。
- 新增类别不能只改 `.env`。当前配置只允许重排三类；加类别需同步 `config.py` 的类别/校验/轮数、`generation.py` 的规则与 mock 池、`storage.py` 的类别指标，以及测试。
- 修改提示模板时更新 `config.PROMPT_VERSION` 并新建会话。当前没有历史提示模板加载机制，不要一边改模板一边继续同一研究会话。
- 当前 SQLite 没有数据库迁移工具。修改表结构时，要设计旧数据兼容或迁移，保留原始记录。
- 代码里的 comment 使用简单英语。

## Git 协作方式

建议采用个人分支 → Pull Request → 一名队友 review → 合并 main。下面以 UI 修改为例，在仓库根目录操作：

```bash
git switch main
git pull --ff-only origin main
git switch -c ui/hint-layout
```

改完后，按变更运行相关检查；涉及提示、提交、保存或恢复时运行完整测试。提交时明确列出本次文件，例如：

```bash
git add app.py styles.css tests/test_app.py
git commit -m "Refine hint layout"
git push -u origin ui/hint-layout
```

然后在 GitHub 创建 PR，写清修改内容、验证方式和截图或示例。分支名按各自任务修改，不要多人共用同一个功能分支。模型、数据字段或交互规则改变时，同步相关说明文档。

## 代码和数据怎么交接

仓库同步代码、文档和明确标为 demo/mock 的示例。`.env`、`.venv/`、`data/`、`output/` 和运行数据库都在 `.gitignore` 中。

因此，每台电脑的 SQLite 数据独立；**Git pull 不会带来另一台电脑的会话，单独拿到 session ID 也不能在另一份空数据库里恢复。** 讨论记录时，可通过组内私密渠道共享匿名 JSON/CSV；要连同可恢复进度一起迁移，应先停止应用，再复制数据目录到目标电脑，并设置对应的 `COCREATIVE_DATA_DIR`。

正式用户记录留在约定的私密数据位置，不放进当前 public repo。当前所有会话均为 `is_demo=true`，固定顺序与三类定义也是 demo 默认值；正式研究前需由小组确认设计并验证相应配置。

## 接下来最需要小组确认的事

1. 谁负责第一次真实 Gemini 预演，谁带演示电脑与离线备用。
2. 三类提示是否采用当前定义，周三使用三轮还是六轮；这不代表正式研究已完成顺序平衡。
3. P1 问卷、界面内提示历史是否要在后续增加，以及正式研究数据如何区分和保存。
4. 已知限制：直接关闭浏览器时旧会话可能仍为 active；主动 Save & leave 会标为 incomplete。已提交内容可恢复，未提交草稿不保证跨刷新恢复。

## 可以发到组里的交接消息

> 代码已放在 https://github.com/qi-liu-dev/co-creative-storytelling 。先看 HANDOFF.md，再按 README 各自在本地跑一次 mock 三轮和测试。DEMO_GUIDE.md 是周三的演示脚本，VALIDATION.md 记录已通过项和限制。真实 Gemini 还需要一位同学配置本地 key 后预演；我们再确定 UI、Gemini、数据、集成各自的负责人。每人从自己的分支开 PR；本地 .env 和数据库不进 Git。
