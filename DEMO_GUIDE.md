# 周三 demo 操作指南

演示日期：2026-12-09。展示问题：**Can a hint from AI change what you write next?**

目标是展示作者与提示的多轮互动，以及可追溯的记录。采用、改编、未采用是作者对最后显示提示的自报；换提示另记。不要把现场示例解释成用户研究结果。

## 开场前

在项目目录启动：

```bash
source .venv/bin/activate
python -m streamlit run app.py
```

首次安装步骤见 [README.md](README.md)。打开 [http://127.0.0.1:8501](http://127.0.0.1:8501)。

1. 侧栏 `Demo settings` 选择 3 轮。默认顺序为 sensory → emotion → action；这是展示顺序，尚非平衡实验设计。
2. 新会话默认选择真实模式，使用 Gemini API 与 `gemini-3.1-flash-lite`。事先在本地 `.env` 配置 `GEMINI_API_KEY`，可用 `LLM_MODEL` 修改模型名，再实际预演一次生成、换提示、提交和导出。当前交付的真实调用未验证；没有凭据或网络不可用时，明确选择 `Offline demo (mock)`，不会自动切换。
3. 可打开 `Show hint category` 便于讲解。参与者平时无需看到后台模型参数。
4. 核对 mock 页面始终显示 `Offline demo`。这次原型所有会话都标记 `is_demo=true`。
5. 输入可选匿名编号，例如 `wednesday-demo`；不要使用真实姓名或邮箱。

Gemini 最小本地配置：

```dotenv
COCREATIVE_DEFAULT_SOURCE=live
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.1-flash-lite
GEMINI_API_KEY=your-local-key
```

模型名通过 `LLM_MODEL` 调整。key 留在本地，不填进网页或导出文件。若 `.env` 来自上一版，请同步更新上方的 source、provider 与 model，并移除旧 `LLM_BASE_URL` / `LLM_ENDPOINT`，或按 [.env.example](.env.example) 改为 Gemini 地址，再重启应用。原通用 `LLM_API_KEY` 若为 OpenAI 凭据，请改放 `OPENAI_API_KEY`，为 Gemini 单独使用 `GEMINI_API_KEY`。旧会话保留创建时的 provider、模型和地址；切换服务应新建会话。

恢复不同 provider 的旧会话时，需要其专用凭据。通用 `LLM_API_KEY` 仅在当前 `LLM_PROVIDER` 与恢复会话的 provider 一致时使用，避免新服务的 key 被发给旧服务。

## 建议演示流程

### 1. 开始：人写故事，AI 给短提示

点击 `Use fishing boat example`，显示：

> The fishing boat slid into a bay thick with fog.

点击 `Start writing`。指出左侧是已提交故事，右侧只是一个创作可能；提示不会自动进入正文。以下固定措辞的示例需要先明确选择 `Offline demo (mock)`；Gemini 真实模式的提示会变化。

复制或拍下侧栏 session ID，稍后可用它恢复。地址栏也保存相同 ID。

### 2. 第一轮：Adapted

mock 首条 sensory 提示为 `a cold drop of water on the neck`。作者在左侧亲自输入，例如：

> The fog brushed his neck like a cold finger, and he pulled his collar higher.

选择 `Adapted — I changed the idea before using it.`，点击 `Submit & continue`。说明选择针对当前提示，由作者判断；下一轮上下文已包含刚提交的句子。

live 的措辞会变化，现场应根据实际提示写句子；以上文本只供 mock 预演。

### 3. 第二轮：先 swap，再 Used

在 emotion 轮先输入一点草稿并选择任意使用方式，再点击 `Get another hint`。观察：

- 仍是 Round 2，类别与已提交故事未变。
- 草稿仍在；使用方式选择清空，并提示重新评价新提示。
- 换提示没有向故事添加 AI 文字。

mock 第二条 emotion 提示为 `a quiet hope of being forgiven`。调整或重写草稿，例如：

> He hoped the voice across the water had come to forgive him.

选择 `Used — I used the main idea as given.`，点击 `Submit & continue`。说明换提示记录为 swap，而最终提示记录为 used；被替换的提示不直接等同于完全没有启发。

### 4. 第三轮：Not used，作者继续自己的方向

action 轮显示提示后，作者可写：

> The captain cut the engine and listened, but the bay was completely silent.

选择 `Not used — I continued without using this hint.`，点击 `Finish story`。展示最终故事：内容只由开头和作者三次提交组成。

### 5. 展示记录和导出

展开 `Session records & export`，下载 `session.json`、`turns.csv`、`hints.csv`。

若严格按以上流程操作，应得到：

| 项目 | 预期 |
| --- | --- |
| 会话状态 | `completed` |
| 已完成轮数 | 3 |
| 提示展示数 | 4，emotion 轮有两条 |
| 最终使用方式 | sensory adapted；emotion used；action not_used |
| 换提示次数 | sensory 0；emotion 1；action 0 |
| 来源 | 与开始时所选 source 一致，`is_demo=true` |

在 hints 记录中，emotion 首条为 `replaced`，第二条为 `used`；这仍只是一轮写作。说明采用率按每轮最后显示的提示计算，分母为已完成轮数，不是展示数。界面没有完成轮次的类别显示 `N/A`。

[examples/demo-mock/](examples/demo-mock/) 是另一份专门检查“两次换提示”的固定示例：3 轮、5 次展示，第一轮两次 swap 后 adapted。它的提示数与上述现场脚本不同是预期行为。

## 失败、断网与恢复

### 生成或换提示失败

等待错误出现，再点击 `Retry`。自动重试最多一次，不会无限请求。失败不会推进回合、增加成功展示或成功 swap，也不会把错误后的结果悄悄切成 mock。

换提示失败时旧提示与草稿保留；原提示仍有效，可以继续写作提交。上一轮已提交、下一轮生成失败时，上一轮正文仍已保存，不必再次提交。

### 切换到备用 mock

1. 保留当前 live session ID；如需要，先导出未完成记录。
2. 点击侧栏 `Save & leave` 或 `Start new session`。旧会话标为 `incomplete`，数据保留。
3. 在新会话设置中明确选择 `Offline demo (mock)`，重新开始三轮演示。
4. 口头说明这是离线预设提示。不要把 mock 与 live 记录混作同一会话或研究结果。

若恢复网络，可通过原 ID 恢复旧 live 会话，仍使用原先冻结的模型和参数。

### 刷新或应用重启

保留原浏览器地址，或在 `Resume a saved session` 输入 ID，点击 `Resume session`。已提交故事、进度和有效提示从 SQLite 恢复，不会因为刷新自动重新生成。若当前轮没有提示，主动点击 `Retry`。

普通组件操作与换提示保留草稿；未提交草稿不保证跨刷新或重启恢复。直接关闭浏览器无法可靠通知服务端退出，旧会话可能仍显示 `active`；可正常恢复。要明确结束未完成演示，请使用 `Save & leave`。

## 可选的验收预演

- 开始前空白开头不能提交；一轮中空白正文或未选使用方式不能提交。
- 同轮连续换两次：应是同一轮、三条提示、`swap_count=2`；选择 Adapted 提交后是两条 replaced、一条 adapted。
- 提交后刷新、恢复，不重复追加正文或提示展示。
- `Start new session` 后，旧未完成会话仍可按 ID 恢复和导出。
- 导出 JSON 能解析；CSV 包含全部提示，并正确保留正文中的逗号、引号、中文与换行。

自动检查命令：

```bash
python -m unittest discover -s tests -v
python scripts/make_demo_export.py
```

实际测试记录见 [VALIDATION.md](VALIDATION.md)。现场介绍时只陈述已验证的流程；真实调用未验证时应直接说明。问卷、正式顺序平衡和后续研究分析尚未包含在这个 P0 demo 中。
