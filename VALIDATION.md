# P0 验收记录

## Gemini 与界面更新（0.2.0）

更新日期：2026-12-07。

- 新会话默认 live，服务为 Gemini，模型为 `gemini-3.1-flash-lite`；`LLM_MODEL` 可修改模型名。使用原生 `generateContent` 协议，API key 通过请求头发送，不进入地址或持久化记录。
- 保留显式选择的 mock 和持续可见的 Offline demo 标记；恢复旧会话仍使用其保存的来源、服务、模型和地址。凭据按服务隔离，避免将 Gemini key 发送给旧 OpenAI 会话。
- 界面改为暖纸、深墨、陶土红与灰橄榄色；标题和故事使用衬线字体，提示作为透明底边注，减少整行色块与大圆角。样式独立保存在 `styles.css`。
- 浏览器核对新会话默认 Live model、显式切换 mock、输入正文、选择 Adapted 并提交，成功进入 Round 2。当前浏览器检查会话为 `31299136-8f36-462e-8604-b1c309897c89`，为 demo/mock 数据。
- 文字对比：深墨/暖纸约 12.86:1、灰橄榄/暖纸约 4.55:1、白色按钮文字/陶土红约 6.69:1；浏览器读取的辅助说明实际颜色为 `rgb(104,112,91)`、opacity=1。
- 更新后的完整测试日志在开发机本地 `output/validation/gemini-update/unittest.log`（不纳入公开仓库）。测试包含 Gemini 原生请求、环境模型名和地址、服务间凭据隔离、旧 OpenAI 协议兼容、被阻止或截断响应，以及原有核心流程。
- 最终完整运行：**32 项全部通过**（14 项生成器测试、7 项 AppTest、11 项存储测试）。
- 原生 Gemini 端到端 AppTest 使用替代 HTTP 响应，实际通过首条提示、换提示、Adapted 提交、下一轮作者正文上下文、SQLite 保存与三种导出；精确三次请求，导出没有假凭据。浏览器新版界面截图：[writing.jpg](docs/assets/writing.jpg)。
- **真实 Gemini 调用未验证**：当前 GEMINI_API_KEY、GOOGLE_API_KEY、LLM_API_KEY、OPENAI_API_KEY 均未配置。模拟传输测试仅核对接口与保存流程，不能视为真实服务调用成功。

下方保留初版 P0 的验收记录和实际导出证据。

## 初版 P0 验收（0.1.0）

日期：2026-12-07。环境：macOS arm64、Python 3.15.2、Streamlit 1.68.0、SQLite。测试数据均为 demo/mock 或隔离测试数据，不是用户研究结果。

## 项目检查

开始时项目工作目录为空，没有 Git 仓库、AGENTS.md、README 或可复用的应用代码。相邻目录只有需求文件；未覆盖组员已有文件。采用需求指定的新项目默认技术栈。

已阅读完整开发需求、课程作业说明和三页 pitch。课程中的论文与研究任务作为背景；本次实现范围是用户明确指定的 P0。使用方式与更换记录按最新需求分别保存。

## 自动检查

执行：

```bash
.venv/bin/python -m unittest discover -s tests -v
```

**26 项测试全部通过**：11 项 SQLite 数据完整性、9 项生成器协议与约束、6 项实际 Streamlit AppTest 交互。`output/validation/unittest.log` 保存最后一次完整运行结果。Python 编译检查及 `pip check` 通过。

| 需求验收场景 | 结果与证据 |
| --- | --- |
| 1. 开头与提示上下文 | 通过；提示请求包含已提交故事，mock 返回有效短语；真实服务未验证 |
| 2. used / adapted / not_used | 通过；三类自报选择正确持久化 |
| 3. 连续换两次 | 通过；同一轮、同类别、同 story_before，三条曝光、swap_count=2 |
| 4. 换提示后 adapted | 通过；前两条 replaced、最后 adapted，只计一轮 |
| 5. 空正文或未选择 | 通过；按钮禁用且存储层拒绝无效提交 |
| 6. 重复事件与恢复 | 通过；并发事务、旧提示 CAS、每轮提交幂等，刷新不调用模型或重复正文 |
| 7. 下一轮实际故事 | 通过；作者提交加入上下文；旧提示独立标注为未必发生的建议 |
| 8. 生成失败与 Retry | 通过注入网络/解析/截断响应故障；失败不写曝光，不增加 swap，保留旧提示和草稿；下一轮失败不撤销提交 |
| 9. 完成、新会话与未完成导出 | 通过；按计划结束，新会话保留旧记录，未完成 usage 为空 |
| 10. 重启恢复 | 通过新 Storage 实例、全新 AppTest 和实际进程重启后浏览器恢复 |
| 11. JSON / CSV | 通过；JSON 解析、CSV 读取、中文、引号、逗号、换行往返及数量核对 |
| 12. 指标分母 | 通过；同类型 used/adapted/not_used 三轮 uptake=2/3，两次 swap 的均值=2/3；无完成轮次为 null / N/A |
| 13. mock 与凭据 | 通过；Offline demo 标记、source/provider/model/is_demo 持久化；导出及数据库不保存 API key |
| 14. 真实生成、换提示与提交 | **真实调用未验证**；没有检测到 LLM_API_KEY / OPENAI_API_KEY，未向真实模型发送请求 |

另已通过六轮自定义顺序的完整交互（action → sensory → emotion 重复，每类两轮），以及实际无凭据 live 启动/Retry 错误路径。切换提示类别显示、点击三个导出按钮及页面重渲染均保留当前草稿和使用选择，且不额外调用生成器。

HTTP 请求体与 JSON 解析使用替代传输验证，不能代替真实服务兼容性或模型质量验证。测试中的失败与替代响应不标成 live 成功数据。

## 浏览器实际操作

在本机 `http://127.0.0.1:8501` 启动应用，手动完成：

1. fishing boat 示例开始；首轮输入草稿并选择使用方式。
2. 连续换两次提示；观察草稿保留、使用选择清空，仍为 Round 1。
3. 依次提交 adapted、used、not_used，完成三轮；正文仅由作者输入追加。
4. 实际点击下载三个文件，并用 Python 重新解析和核对。
5. 停止并重启 Streamlit 进程，刷新原会话 URL，恢复 completed 故事与导出入口。

会话 ID：`30f5e7a2-ab7a-4777-aff5-cbbca351ddb9`。下载结果为 3 轮、5 次展示；首轮 2 次 swap，outcome 为 replaced / replaced / adapted；其余两轮为 used / not_used。

实际下载副本在开发机本地 `output/validation/`，包含 `session.json`、`turns.csv`、`hints.csv`；初版截图同样保留于该本地目录。运行日志、导出记录和数据库不纳入公开仓库，公开示例使用下方的 demo/mock 文件。

另提供 [examples/demo-mock/](examples/demo-mock/) 的独立示例，可通过 `python scripts/make_demo_export.py` 重建，不操作应用数据库。

## 已知限制与 demo 前待办

- 真实模型：在本地 `.env` 设置有效凭据及有权限的模型，重启应用，明确选择 Live model，预演生成、换提示、提交和导出。真实提示的语义质量、分类边界和兼容性尚需小组人工确认。
- 主动点击 `Save & leave` 或 `Start new session` 会标记 incomplete。直接关闭浏览器或强制结束进程无法可靠通知应用，因此旧记录可能仍为 active；数据不丢失，可按 ID 恢复。这一点尚未实现自动退出检测。
- 未提交草稿不保证跨刷新或重启恢复，属于需求明确排除的必做范围。
- P1 问卷、界面内提示历史折叠面板未实现；完整提示历史已经保存并可导出。
- 当前所有会话均标记 demo，固定 3/6 轮顺序用于展示；正式研究的顺序平衡、分类、参与者安排、评价与分析不在本次实现范围。
