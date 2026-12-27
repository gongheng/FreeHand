<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-header-dark.svg?v=bold-2">
    <img src="docs/assets/readme-header-light.svg?v=bold-2" alt="Freehand：把决定权交给模型" width="640">
  </picture>
</p>

<p align="center">
  <a href="https://microsoft.github.io/FreeHand/"><img alt="Project Page" src="https://img.shields.io/badge/project_page-FreeHand-FF8A2A?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="https://arxiv.org/abs/2612.02442"><img alt="arXiv" src="https://img.shields.io/badge/arXiv-2612.02442-FF4A4A?style=for-the-badge&logo=arxiv&logoColor=white&labelColor=0B0B0C"></a>
  <a href="https://pypi.org/project/freehand-ai/"><img alt="PyPI" src="https://img.shields.io/pypi/v/freehand-ai?style=for-the-badge&logo=pypi&logoColor=white&labelColor=0B0B0C&color=0E9FD8"></a>
  <a href="pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10+-D43DD0?style=for-the-badge&logo=python&logoColor=white&labelColor=0B0B0C"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-3A78FF?style=for-the-badge&labelColor=0B0B0C"></a>
</p>

<p align="center"><a href="README.md">English</a> · <b>简体中文</b> · <a href="README.ja.md">日本語</a> · <a href="README.ko.md">한국어</a> · <a href="README.fr.md">Français</a> · <a href="README.es.md">Español</a></p>
<p align="center"><sub>本文为译文；如与英文版 README 不一致，以英文版为准。</sub></p>

# Freehand

<!-- agentopt-series-line:start -->
> 🧭 **Freehand 属于 AgentOpt 系列**，覆盖智能体系统的各个部分：[SkillLens](https://microsoft.github.io/SkillLens/) · [SkillOpt](https://microsoft.github.io/SkillOpt/) · [Resource2Skill](https://microsoft.github.io/Resource2Skill/) · [EnvOpt](https://microsoft.github.io/EnvOpt/) · [EvalOpt](https://microsoft.github.io/EvalOpt/) · **Freehand**。详见 [AgentOpt 系列主页](https://microsoft.github.io/SkillOpt/agentopt/)。
<!-- agentopt-series-line:end -->

<p align="center">
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/daily?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/weekly?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
</p>

**一个把决定权交给模型的智能体运行框架（agent harness）。**

Freehand 只给前沿模型三样东西：一段约 200 词的运行环境说明、一个 `bash` 工具，并让它自己管理上下文。我们在
5 个基准、3 个模型家族上把它与 Codex、Claude Code、Gemini CLI、OpenCode、Pi 和 DeepSeek Harness 做了对比，在全部设置中
Freehand 得分最高、成本最低，平均耗时也最短。

**请搭配前沿模型使用。** Freehand 把决定权交给模型，只有模型能做好这些决定时才划算：在弱模型上，传统的 Harness 依然
更好（见[结果](#结果)）。

[快速开始](#快速开始) · [论文](https://arxiv.org/abs/2612.02442) · [使用说明](docs/usage.md) · [网关](docs/gateway.md) ·
[基准测试](docs/benchmarks.md) · [安全](docs/security.md) · [更新日志](CHANGELOG.md)

> Alpha 阶段。**Freehand 没有沙箱：** 模型执行的命令拥有你的全部权限，执行前不会询问。运行不可信代码时请使用容器或虚拟机
> （[方法](docs/container.md)），并阅读[安全模型](docs/security.md)。

<p align="center">
  <img src="docs/assets/readme-header-benchmarks.png" alt="Freehand 与第一方框架、OpenCode、Pi、DeepSeek Harness 的对比，在 GPT-6-astra 和 Claude Opus 5.5 上对五个基准取平均：平均得分最高（63.2%）、单任务平均成本最低（3.41 美元）、单任务归一化平均耗时最短（31.7 分钟）。">
</p>

## 动态

- **[2026.12]** 🪟 **Freehand 原生 Windows 支持现已开放预览。** 无需 WSL，即可使用命令行、网页版和 x64 桌面版。
  [查看安装指南](docs/windows.md)。
- **[2026.12]** ⭐ 感谢每一位为 Freehand 点亮 star 的朋友！可在 [Stargazers 页面](https://microsoft.github.io/FreeHand/stargazers/)查看所有人。
- **[2026.12]** 📄 发布 [Freehand 论文](https://arxiv.org/abs/2612.02442)，并在 [PyPI](https://pypi.org/project/freehand-ai/) 开源 `freehand-ai`。

## 安装

支持平台：**macOS、Linux 和 Windows（预览版）**（也可在 WSL2 的 Linux 环境中运行）。桌面构建面向 macOS（Apple Silicon 和
Intel）、Linux（x64）及 Windows（x64），构建说明见 [desktop/README.md](desktop/README.md)。

在 macOS 或 Linux 上安装：

```bash
curl -LsSf https://raw.githubusercontent.com/microsoft/FreeHand/main/install.sh | sh
```

macOS 和 Linux 用户也可以直接从 [PyPI](https://pypi.org/project/freehand-ai/) 安装（需 Python 3.10+）：

```bash
pip install freehand-ai
# 或：uv tool install freehand-ai
```

**原生 Windows（预览版）：** 需要 Freehand 0.2.0 或更高版本。

- **桌面版：** [安装 Windows x64 版](#windows-x64)，无需单独安装命令行工具。
- **命令行和网页版：** 安装 [Git for Windows](https://git-scm.com/download/win) 和 [uv](https://docs.astral.sh/uv/)，
  在 PowerShell 中运行 `uv tool install --python 3.12 freehand-ai`，再用 `freehand doctor` 检查 Git Bash。
  如需从源码安装，请在仓库根目录运行 `.\install.ps1`。

更新方式与使用限制见 [Windows 指南](docs/windows.md)。

在 macOS 和 Linux 上，脚本会在缺少 [uv](https://docs.astral.sh/uv/) 时先安装它，再安装 Freehand 及其自带的 Python 3.12。已经装了 uv 的话，等价命令是
`uv tool install --python 3.12 git+https://github.com/microsoft/FreeHand`。
通过 uv tool 安装的版本可用 `freehand update` 升级。
如果要参与开发，见[开发](#开发)。

## 快速开始

### 终端

```bash
freehand login            # 用 ChatGPT（Plus 或 Pro）登录；或使用 API key：freehand login openai | anthropic
cd your/project
freehand                  # 在当前目录开启交互会话
freehand -c               # 继续这里的上一次会话
freehand -p "fix the failing test"   # 无界面运行：过程输出到 stderr，最终总结输出到 stdout
freehand web              # 在浏览器中打开同样的会话
```

全部命令、快捷键、斜杠命令和设置见 [docs/usage.md](docs/usage.md) 和 [docs/config.md](docs/config.md)（英文）。

### 桌面应用（Beta）

<p align="center">
  <img src="docs/assets/desktop-demo.webp" width="900" alt="Freehand 桌面应用启动时播放 logo 动画，随后在 textkit 项目中输入“Add a word_count function to textkit.py, with tests.”，GPT-6-astra 阅读代码，添加函数和七个测试并运行，最后报告 12 个测试全部通过。">
  <br>
  <sub>桌面应用中的 GPT-6-astra，从启动开始录制，模型工作的 22 秒以 2 倍速播放。</sub>
</p>

桌面应用是可选的：文件、改动、Git 和终端都在对话旁边，并且与终端版共用同一套会话和设置，在一边开始的会话可以在另一边继续。

在应用里登录，或使用 `freehand login`。更多说明见 [desktop/README.md](desktop/README.md)、
[docs/web-ui.md](docs/web-ui.md) 和 [docs/workbench.md](docs/workbench.md)（英文）。

#### Windows x64

先安装 [Git for Windows](https://git-scm.com/download/win)，再从 [GitHub Releases](https://github.com/microsoft/FreeHand/releases)
下载并运行 `Freehand-Setup-*.exe`，然后从开始菜单打开 **Freehand**。应用已包含命令行工具。预览版安装包未签名：如果被 SmartScreen
拦截，请先用 `SHA256SUMS-desktop.txt` 核对文件，再选择**更多信息**和**仍要运行**。
也可以[从源码构建](docs/windows.md#build-the-desktop-app)。

#### macOS 和 Linux

[GitHub Releases](https://github.com/microsoft/FreeHand/releases) 已提供未签名预览版安装包（macOS Apple Silicon
`.dmg`/`.zip` 及 Linux `.AppImage`、`.deb` 与 `.rpm`）。由于正式的 Apple 签名公证安装包暂未发布，macOS 用户下载后请先将
**Freehand.app** 拖入 **Applications**，首次打开前在终端执行一次以下命令解除隔离属性：

```bash
xattr -cr /Applications/Freehand.app
```

也可以从源码构建（需要 Node 22.12 及以上，以及按[安装](#安装)装好的 `freehand`）：

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand/desktop
npm install
npm run app        # 构建 desktop/dist/mac-arm64/Freehand.app；用 `npm start` 可以不构建直接运行
```

## 理念

https://github.com/user-attachments/assets/ed6a45ba-9923-444d-b872-0a55e5368f16

“苦涩的教训”（The Bitter Lesson）指出：人为写进 AI 系统的知识起初有用，最终会被通用方法超越。主流运行框架替模型做了大量
决定：提示词规定如何着手任务，工具集和超时规定如何行动，阈值压缩决定记住什么，而这些都在模型看到任务之前就定好了。对较弱
的模型，这些预设是“拐杖”；对前沿模型，它们变成了“牢笼”。Freehand 只遵循一条原则：**给模型一个 shell、它自己的记忆和
一块计量表，其余一切由它自己决定。**

<p align="center">
  <img src="docs/assets/harness-overview.png" width="900"
       alt="主流框架（Codex、Claude Code、Gemini CLI、DeepSeek Harness、OpenCode、Pi）给模型详细的指令、20 多个预设工具、运行时提醒，以及在固定阈值触发的自动压缩。Freehand 只给模型一段约 200 词的运行环境说明和一个由模型自行设定超时的 bash 工具，由模型自己裁剪历史。">
</p>

| 决定 | 常见框架 | Freehand |
|---|---|---|
| 怎样着手任务（策略） | 长系统提示词里的规则、工作流和提醒 | 纯描述性的运行说明，不立规则 |
| 用什么工具（执行） | 几十个预设工具 | 一个 `bash` 工具，模型按任务需要自己构造 |
| 命令执行多久（执行） | 固定的超时和轮询间隔 | 模型为每条命令设定超时，也可以把任务放到后台 |
| 上下文里留什么（记忆） | 到达固定阈值自动压缩 | 模型在运行时动态管理自己的上下文 |

自动压缩仍作为可选功能保留，默认关闭。如果你更喜欢它，可以在 **Settings → Context** 或 `config.json` 中打开，
详见 [docs/config.md](docs/config.md#optional-context-compaction)。
自动压缩关闭时，仍有一个兜底：只有上下文即将超出模型窗口时才压缩一次，避免小模型在这里中断。
其实现改写自 [pi](https://github.com/badlogic/pi-mono)。

任务开始前，模型看到的只有约 0.35K 个 token 和一个工具。每一轮结束后，模型还能看到自己的用量：上下文大小、token 数
（含缓存命中部分）、费用和已用时间。

面向模型的部分刻意保持这么小；面向人的部分则很完整：桌面应用（Beta）、浏览器界面（`freehand web`）和终端界面，支持流式
Markdown、随时中断、会话与恢复、逐轮撤销、切换模型、费用和上下文显示以及导出 HTML。

## 结果

在 11 项设置中（五个基准，模型为 GPT-6-astra、Claude Opus 5.5 和 Gemini 4 Carbon），Freehand 每一项都取得了最高得分和
最低成本，单任务平均耗时也最短。相较第一方框架，平均提分 5.1 个百分点、降本 45%，并全面超越 OpenCode、Pi、DeepSeek
Harness 以及同样只用 bash 的 mini-swe-agent。在同一批机器、同一 API 端点上的受控并行重跑中，其他框架的耗时都多出
17–62%。

| 基准 | 模型 | Freehand（得分 · 单任务成本） | 第一方框架（得分 · 单任务成本） |
|---|---|---|---|
| Terminal-Bench 4 | GPT-6-astra | **57.1%** · **$3.34** | Codex 54.6% · $6.13 |
| | Claude Opus 5.5 | **61.9%** · **$3.38** | Claude Code 54.9% · $4.91 |
| | Gemini 4 Carbon | **57.1%** · **$8.76** | Gemini CLI 49.5% · $13.72 |
| Terminal-Bench Science | GPT-6-astra | **63.8%** · **$8.54** | Codex 58.1% · $12.99 |
| | Claude Opus 5.5 | **55.2%** · **$8.16** | Claude Code 54.3% · $12.86 |
| Agents' Last Exam | GPT-6-astra | **67.5%** · **$2.06** | Codex 63.6% · $4.64 |
| | Claude Opus 5.5 | **66.5%** · **$1.20** | Claude Code 62.2% · $2.29 |
| OSWorld 2.1 | GPT-6-astra | **76.2%** · **$4.51** | Codex 68.3% · $15.33 |
| | Claude Opus 5.5 | **80.1%** · **$2.09** | Claude Code 74.9% · $4.47 |
| AutomationBench | GPT-6-astra | **49.5%** · **$0.61** | Codex 44.8% · $0.89 |
| | Claude Opus 5.5 | **54.4%** · **$0.19** | Claude Code 47.9% · $0.27 |

换成较弱的模型，结果就反过来了。在 Terminal-Bench 4 上，第一方框架在 GPT-6 Sol（Codex 34.9% 对 29.2%）、Claude Sonnet 5.5
（Claude Code 41.6% 对 34.9%）和 DeepSeek V4.1 Flash（DeepSeek Harness 28.9% 对 23.8%）上得分都更高。Freehand 面向前沿
模型；用较小的模型时，该模型的第一方框架可能更合适。

其他基线、消融实验和分析见论文。

### 运行基准测试

**进行基准评测时，请使用 Freehand 的无交互运行时（Headless Runtime）。** 它与交互式产品共用相同的 Agent Loop 和基础系统提示词，
但不要求模型生成面向用户的命令描述。交互式进度汇报和下一句建议默认关闭。

- **基于 Harbor 的基准测试：** 使用内置的 [Harbor 适配器](docs/benchmarks.md#using-harbor)。
- **其他评测框架：** 在任务环境中直接运行 [Freehand Runtime](src/freehand/runtime/)。使用默认的 Responses API 时，
  仅需 Python 3.9+ 和标准库。
- **简单自动化：** 使用 `freehand -p` 进行非交互式执行，同时保留本地配置。

安装和配置方法见[基准测试文档](docs/benchmarks.md)。

## 模型与服务商

| 服务商 | 登录方式 |
|---|---|
| OpenAI（默认） | `freehand login` 使用 ChatGPT Plus 或 Pro 订阅，或 `freehand login openai` 使用 API key |
| Anthropic | `freehand login anthropic`，然后 `freehand --provider anthropic` |
| 任意兼容 OpenAI Chat Completions 的接口 | `freehand --provider openai-chat --api-base <url> --model <id> --api-key-env <VAR>` |
| LiteLLM 等网关，用一个 key 访问 GPT、Claude 和 Gemini | [docs/gateway.md](docs/gateway.md) |

在运行中的会话里用 `/model` 切换模型，服务商会随之切换。

## 安全

Freehand 是一个以你的权限运行的本地工具。它没有沙箱，也没有确认提示：边界由你在 Freehand 外面划定，边界之内一切由模型决定。

- 命令以你的身份运行，能访问你的文件、网络、凭据和环境变量。
- 运行不可信代码时，请使用容器或虚拟机：[docs/container.md](docs/container.md)。
- 仓库内容属于不可信输入。`AGENTS.md` 和项目技能只在你信任过的文件夹中加载。
- 没有遥测。Freehand 只与你配置的模型服务和 MCP 服务器通信（在 Web 与桌面界面中，回复里的公网链接会向 Google
  favicon 服务拉取站点小图标；详见 [docs/security.md](docs/security.md)）。

完整的安全模型（包括撤销、本地文件和浏览器界面）见 [docs/security.md](docs/security.md)。报告漏洞请见 [SECURITY.md](SECURITY.md)。

## 开发

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand
uv sync --extra dev
uv run pyflakes src tests
uv run pytest -q
```

代码结构和提交规范见 [CONTRIBUTING.md](CONTRIBUTING.md) 和 [AGENTS.md](AGENTS.md)。

<!-- agentopt-series:start -->
## 🧭 AgentOpt 系列

Freehand 属于微软研究院的 **AgentOpt** 系列。每个项目处理智能体系统的一个部分：技能、训练环境、评估器，或运行框架。按发布时间排列。

| 项目 | 做什么 | 论文 | 代码 | 项目主页 |
|---|---|---|---|---|
| SkillLens | 研究模型生成的技能为何有用：从经验、提炼到使用 | [arXiv](https://arxiv.org/abs/2605.23899) | [代码](https://github.com/microsoft/SkillLens) | [项目主页](https://microsoft.github.io/SkillLens/) |
| SkillOpt | 为冻结的智能体训练可复用的自然语言技能 | [arXiv](https://arxiv.org/abs/2605.23904) | [代码](https://github.com/microsoft/SkillOpt) | [项目主页](https://microsoft.github.io/SkillOpt/) |
| Resource2Skill | 把人类创作的教程等资源提炼成可执行的智能体技能 | [arXiv](https://arxiv.org/abs/2606.29538) | [代码](https://github.com/microsoft/Resource2Skill) | [项目主页](https://microsoft.github.io/Resource2Skill/) |
| EnvOpt | 构建智能体训练所需的环境 | [arXiv](https://arxiv.org/abs/2611.41901) | [代码](https://github.com/microsoft/EnvOpt) | [项目主页](https://microsoft.github.io/EnvOpt/) |
| EvalOpt | 基于人类反馈，为开放式任务进化评估器 | [arXiv](https://arxiv.org/abs/2612.02431) | [代码](https://github.com/microsoft/EvalOpt) | [项目主页](https://microsoft.github.io/EvalOpt/) |
| **Freehand**（本仓库） | 把决定权交给模型的智能体运行框架 | [arXiv](https://arxiv.org/abs/2612.02442) | [代码](https://github.com/microsoft/FreeHand) | [项目主页](https://microsoft.github.io/FreeHand/) |

更多 AgentOpt 项目即将推出。系列主页：[AgentOpt](https://microsoft.github.io/SkillOpt/agentopt/)。
<!-- agentopt-series:end -->

## 参与贡献

欢迎贡献代码和提出建议，见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 引用

如果 Freehand 对你的研究有帮助，请引用：

```bibtex
@article{zeng2026freehand,
  title  = {Freehand: The Bitter Lesson Comes to Agent Harnesses},
  author = {Zeng, Zezi and Zhao, Yuke and Tian, Muzhao and Yang, Yifan and Dai, Qi and Liu, Bei and Qiu, Kai
            and Luo, Zhaoxin and Li, Ji and Fu, Rao and Castro, Carlos and Fu, Shengyu and Zhuang, Bohan
            and Zhu, Jihua and Luo, Chong},
  journal = {arXiv preprint arXiv:2612.02442},
  year   = {2026}
}
```

## 商标

商标声明以[英文版](README.md#trademarks)为准。Freehand 与 OpenAI、Anthropic、Google 无关联，也未获其背书；文中提及
ChatGPT、Codex、Claude、Claude Code、Gemini 和 Gemini CLI 仅用于说明兼容性。

## 许可证

MIT，见 [LICENSE](LICENSE)。
