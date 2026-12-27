<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-header-dark.svg?v=bold-2">
    <img src="docs/assets/readme-header-light.svg?v=bold-2" alt="Freehand。モデルに自由な裁量を！" width="640">
  </picture>
</p>

<p align="center">
  <a href="https://microsoft.github.io/FreeHand/"><img alt="Project Page" src="https://img.shields.io/badge/project_page-FreeHand-FF8A2A?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="https://arxiv.org/abs/2612.02442"><img alt="arXiv" src="https://img.shields.io/badge/arXiv-2612.02442-FF4A4A?style=for-the-badge&logo=arxiv&logoColor=white&labelColor=0B0B0C"></a>
  <a href="https://pypi.org/project/freehand-ai/"><img alt="PyPI" src="https://img.shields.io/pypi/v/freehand-ai?style=for-the-badge&logo=pypi&logoColor=white&labelColor=0B0B0C&color=0E9FD8"></a>
  <a href="pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10+-D43DD0?style=for-the-badge&logo=python&logoColor=white&labelColor=0B0B0C"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-3A78FF?style=for-the-badge&labelColor=0B0B0C"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <b>日本語</b> · <a href="README.ko.md">한국어</a> · <a href="README.fr.md">Français</a> · <a href="README.es.md">Español</a></p>
<p align="center"><sub>これは翻訳版であり、英語版の README と内容が異なる場合は英語版が優先されます。</sub></p>

# Freehand

<!-- agentopt-series-line:start -->
> 🧭 **Freehand は AgentOpt シリーズの一つです**。シリーズはエージェントシステムの各部分を扱います：[SkillLens](https://microsoft.github.io/SkillLens/) · [SkillOpt](https://microsoft.github.io/SkillOpt/) · [Resource2Skill](https://microsoft.github.io/Resource2Skill/) · [EnvOpt](https://microsoft.github.io/EnvOpt/) · [EvalOpt](https://microsoft.github.io/EvalOpt/) · **Freehand**。詳しくは [AgentOpt シリーズのページ](https://microsoft.github.io/SkillOpt/agentopt/) をご覧ください。
<!-- agentopt-series-line:end -->

<p align="center">
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/daily?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/weekly?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
</p>

**判断をモデルに委ねるエージェントハーネスです。**

Freehand は、フロンティアモデルに約 200 語の実行環境の説明と
`bash` ツール一つを与え、自身のコンテキストの管理も任せます。三つのモデルファミリーと五つのベンチマークを用いて
Codex、Claude Code、Gemini CLI、OpenCode、Pi、DeepSeek Harness と比較したところ、実施したすべての設定でスコアが最も高く、コストが最も低く、平均でも最も高速でした。

**フロンティアモデルと組み合わせて使用してください**。Freehand は判断をモデルに委ねるため、モデルがその判断を適切に下せる場合に効果を発揮します。性能の低いモデルでは、従来のハーネスのほうが依然として優れています（[結果](#結果)）。

[クイックスタート](#クイックスタート) · [論文](https://arxiv.org/abs/2612.02442) · [使い方](docs/usage.md) ·
[ゲートウェイ](docs/gateway.md) · [ベンチマーク](docs/benchmarks.md) · [セキュリティ](docs/security.md) ·
[変更履歴](CHANGELOG.md)

> アルファ版です。**Freehand にはサンドボックスがありません**。モデルのコマンドはユーザーの権限で実行され、事前に確認を求めることもありません。信頼できないコードにはコンテナーまたは
> VM を使用し（[方法](docs/container.md)）、[セキュリティモデル](docs/security.md)をお読みください。

<p align="center">
  <img src="docs/assets/readme-header-benchmarks.png" alt="Freehand とファーストパーティのハーネス、OpenCode、Pi、DeepSeek Harness の比較（GPT-6-astra と Claude Opus 5.5 による五つのベンチマークの平均）：平均スコアは最高（63.2%）、タスクあたりの平均コストは最低（$3.41）、タスクあたりの正規化平均時間は最短（31.7 分）。">
</p>

## ニュース

- **[2026.12]** 🪟 **Windows ネイティブ対応のプレビューを開始しました。** WSL なしで CLI、ウェブ版、デスクトップ版（x64）を利用できます。
  [インストール手順](docs/windows.md)をご覧ください。
- **[2026.12]** ⭐ Freehand にスターを付けてくださった皆さん、ありがとうございます！[Stargazers ページ](https://microsoft.github.io/FreeHand/stargazers/)で全員をご覧いただけます。
- **[2026.12]** 📄 [Freehand の論文](https://arxiv.org/abs/2612.02442) を公開し、`freehand-ai` を [PyPI](https://pypi.org/project/freehand-ai/) でオープンソース化しました。

## インストール

対応プラットフォームは **macOS、Linux、Windows（プレビュー版）** です。WSL2 上の Linux でも動作します。
デスクトップ版は macOS（Apple Silicon と Intel）、Linux x64、Windows x64 向けです。
詳しくは [desktop/README.md](desktop/README.md) を参照してください。

**ネイティブ Windows（プレビュー版）:** Freehand 0.2.0 以降が必要です。

- **デスクトップ版：** [Windows x64 版をインストール](#windows-x64)します。CLI を別途インストールする必要はありません。
- **CLI とウェブ版：** [Git for Windows](https://git-scm.com/download/win) と [uv](https://docs.astral.sh/uv/) をインストールし、
  PowerShell で `uv tool install --python 3.12 freehand-ai` を実行します。次に `freehand doctor` で Git Bash を確認してください。
  ソースからインストールする場合は、リポジトリのルートで `.\install.ps1` を実行します。

更新方法と制限事項については [Windows ガイド](docs/windows.md) を参照してください。

macOS または Linux の場合：

```bash
curl -LsSf https://raw.githubusercontent.com/microsoft/FreeHand/main/install.sh | sh
```

macOS と Linux では [PyPI](https://pypi.org/project/freehand-ai/) から直接インストール（Python 3.10+）：

```bash
pip install freehand-ai
# または: uv tool install freehand-ai
```

このスクリプトは、[uv](https://docs.astral.sh/uv/) がなければ先にインストールし、続いて専用の Python 3.12 とともに
Freehand をインストールします。uv がすでにある場合は、`uv tool install --python 3.12 git+https://github.com/microsoft/FreeHand` で同じことができます。どちらの方法でも
`freehand update` でアップグレードできます。Freehand 自体の開発については、[開発](#開発)を参照してください。

## クイックスタート

### ターミナル

```bash
freehand login            # Continue with ChatGPT (Plus or Pro); or an API key: freehand login openai | anthropic
cd your/project
freehand                  # interactive session in this directory
freehand -c               # continue the last session here
freehand -p "fix the failing test"   # headless: activity on stderr, the final summary on stdout
freehand web              # the same sessions in a browser window
```

すべてのコマンド、キー操作、スラッシュコマンド、設定については、[docs/usage.md](docs/usage.md) と
[docs/config.md](docs/config.md) を参照してください。

### デスクトップアプリ（ベータ版）

<p align="center">
  <img src="docs/assets/desktop-demo.webp" width="900" alt="Freehand デスクトップアプリがアニメーションロゴとともに起動します。textkit プロジェクトでのリクエストは「Add a word_count function to textkit.py, with tests.」です。GPT-6-astra はコードを読み、関数と七つのテストを追加して実行し、12 件のテストがすべて成功したと報告します。">
  <br>
  <sub>デスクトップアプリで動作する GPT-6-astra（起動時から収録）。モデルによる 22 秒間の作業を 2 倍速で再生しています。</sub>
</p>

デスクトップアプリは必須ではありません。ファイル、変更内容、Git、ターミナルが会話の横に並び、セッションと設定はターミナル版と共有されるため、一方で始めたセッションをもう一方で続けられます。

サインインはアプリから行うか、`freehand login` を使用します。詳しくは
[desktop/README.md](desktop/README.md)、[docs/web-ui.md](docs/web-ui.md)、
[docs/workbench.md](docs/workbench.md) を参照してください。

#### Windows x64

[Git for Windows](https://git-scm.com/download/win) をインストールしてから、[GitHub Releases](https://github.com/microsoft/FreeHand/releases) の
`Freehand-Setup-*.exe` をダウンロードして実行し、スタートメニューから **Freehand** を開きます。CLI も含まれています。
プレビュー版のインストーラーは未署名です。SmartScreen にブロックされた場合は、`SHA256SUMS-desktop.txt` でファイルを確認してから
**詳細情報**、**実行** の順に選択してください。[ソースからビルド](docs/windows.md#build-the-desktop-app)することもできます。

#### macOS と Linux

未署名のプレビュー版インストーラー（macOS Apple Silicon 向け `.dmg`/`.zip` および Linux 向け `.AppImage`、`.deb`、`.rpm`）は
[GitHub Releases](https://github.com/microsoft/FreeHand/releases) からダウンロードできます。署名・公証済みの macOS
ビルドはまだ公開していないため、**Freehand.app** を **Applications** にドラッグした後、初回起動前にターミナルで一度だけ次を実行して検疫属性を解除してください：

```bash
xattr -cr /Applications/Freehand.app
```

ソースからビルドすることもできます（Node 22.12 以降と、[インストール](#インストール)の手順で導入した
`freehand` が必要です）。

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand/desktop
npm install
npm run app        # builds desktop/dist/mac-arm64/Freehand.app; `npm start` runs it without building
```

## 考え方

https://github.com/user-attachments/assets/ed6a45ba-9923-444d-b872-0a55e5368f16

「苦い教訓」（The Bitter Lesson）によれば、AI システムに組み込まれた知識は最初こそ役に立つものの、いずれ汎用的な手法に追い越されます。主流のハーネスは、多くのことをあらかじめ組み込んでいます。プロンプトがタスクへの取り組み方を指示し、ツール群とタイムアウトが行動の仕方を固定し、しきい値に基づく圧縮が何を記憶するかを決めます。しかも、これらはすべてモデルがタスクを目にする前に決まっています。性能の低いモデルにとって、こうした事前設定は杖になりますが、フロンティアモデルにとっては檻になります。Freehand が従うルールはただ一つ、**モデルにシェルと自分自身の記憶、そしてメーターを与え、それ以外はすべてモデルに決めさせること**です。

<p align="center">
  <img src="docs/assets/harness-overview.png" width="900"
       alt="主流のハーネス（Codex、Claude Code、Gemini CLI、DeepSeek Harness、OpenCode、Pi）は、モデルに詳細な指示、20 以上のプリセットツール、実行時のリマインダー、固定しきい値での自動圧縮を与えます。Freehand が与えるのは約 200 語の実行環境の説明と、タイムアウトをモデルが設定する bash ツール一つだけで、履歴はモデル自身が刈り込みます。">
</p>

| 判断 | 一般的なハーネス | Freehand |
|---|---|---|
| タスクへの取り組み方（戦略） | 長いシステムプロンプトに書かれたルール、ワークフロー、リマインダー | ルールを含まず、実行環境を記述するだけのプロンプト |
| 使うツール（実行） | あらかじめ設計された数十個のツール | `bash` ツール一つ（タスクに必要なものはモデルがそこから組み立てる） |
| コマンドの実行時間（実行） | 固定のタイムアウトとポーリング間隔 | モデルがコマンドごとにタイムアウトを設定（ジョブのデタッチ実行も可能） |
| コンテキストに残すもの（記憶） | 固定しきい値での自動圧縮 | モデルが実行時に自身のコンテキストを管理 |

自動圧縮もオプションとして用意されており、既定ではオフです。使いたい場合は **Settings → Context** または
`config.json` で有効にできます。詳しくは [docs/config.md](docs/config.md#optional-context-compaction) をご覧ください。
実装は [pi](https://github.com/badlogic/pi-mono) を基にしています。

タスクの開始前にモデルが目にするのは、約
0.35K トークンとツール一つだけです。さらに各ターンの後には、自身のメーターも表示されます。内容は、コンテキストサイズ、トークン数（キャッシュされた分を含む）、コスト、経過時間です。

モデル向けの部分は、意図的にこれだけ小さく保っています。一方、人間向けの部分は充実しています。デスクトップアプリ（ベータ版）、ブラウザーインターフェイス（`freehand web`）、ターミナルインターフェイスを備え、Markdown のストリーミング表示、中断、セッションと再開、ターン単位の取り消し、モデルの切り替え、コストとコンテキストの表示、HTML エクスポートに対応しています。

## 結果

11 の設定（五つのベンチマークを
GPT-6-astra、Claude Opus 5.5、Gemini 4 Carbon で実行）のすべてで、Freehand は最も高いスコアと最も低いコストを記録し、タスクあたりの平均時間も最短でした。ファーストパーティのハーネスと比べると、スコアは
5.1 ポイント高く、コストは 45% 低く、さらに OpenCode、Pi、DeepSeek Harness、そして bash だけを使う
mini-swe-agent も上回りました。同じマシンと
API エンドポイントを使い、条件をそろえて並べて再実行したところ、ほかのハーネスはいずれも 17–62% 長くかかりました。

| ベンチマーク | モデル | Freehand（スコア · タスクあたりのコスト） | ファーストパーティのハーネス（スコア · タスクあたりのコスト） |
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

下位のモデルでは順位が逆転します。Terminal-Bench 4 では、GPT-6 Sol（Codex 34.9% 対
29.2%）、Claude Sonnet 5.5（Claude Code 41.6% 対 34.9%）、DeepSeek V4.1 Flash（DeepSeek Harness 28.9% 対
23.8%）のいずれでも、ファーストパーティのハーネスのほうがスコアが高くなりました。Freehand はフロンティアモデル向けに作られています。より小さなモデルを使う場合は、そのモデルのファーストパーティのハーネスのほうが適している可能性があります。

その他のベースライン、アブレーション、分析は論文に掲載しています。

### ベンチマークの実行

**ベンチマークには Freehand のヘッドレスランタイムを使用してください。** 対話版と同じエージェントループと基本システムプロンプトを使いますが、
ユーザー向けのコマンド説明をモデルに求めません。進捗報告と次の質問の提案はデフォルトで無効です。

- **Harbor ベースのベンチマーク：** 組み込みの [Harbor アダプター](docs/benchmarks.md#using-harbor)を使用します。
- **その他の評価フレームワーク：** タスク環境内で [Freehand ランタイム](src/freehand/runtime/)を直接実行します。
  デフォルトの Responses API を使う場合、Python 3.9 以降とその標準ライブラリだけで動作します。
- **簡単な自動化：** `freehand -p` を使うと、ローカル設定をそのまま使って非対話形式で実行できます。

セットアップと設定については、[ベンチマークの実行](docs/benchmarks.md)を参照してください。

## モデルとプロバイダー

| プロバイダー | サインイン方法 |
|---|---|
| OpenAI（既定） | ChatGPT Plus または Pro プランなら `freehand login`、API キーなら `freehand login openai` |
| Anthropic | `freehand login anthropic` の後、`freehand --provider anthropic` |
| OpenAI 互換の任意の Chat Completions API | `freehand --provider openai-chat --api-base <url> --model <id> --api-key-env <VAR>` |
| LiteLLM などのゲートウェイ（GPT、Claude、Gemini を一つのキーで利用） | [docs/gateway.md](docs/gateway.md) |

実行中のセッションでは `/model` でモデルを切り替えられ、プロバイダーもそれに合わせて切り替わります。

## セキュリティ

Freehand は、ユーザーの権限で動作するローカルツールです。サンドボックスも承認プロンプトもありません。Freehand の周囲に境界を引くのはユーザーであり、その内側ではすべての判断をモデルが行います。

- コマンドはユーザー自身として実行され、ユーザーのファイル、ネットワーク、資格情報、環境変数をそのまま使用します。
- 信頼できないコードには、コンテナーまたは VM を使用してください（[docs/container.md](docs/container.md)）。
- リポジトリの内容は信頼できない入力です。`AGENTS.md` とプロジェクトのスキルは、信頼済みのフォルダーでのみ読み込まれます。
- テレメトリはありません。Freehand が通信するのは、ユーザーが設定したモデルサービスと
  MCP サーバーだけです（Web とデスクトップのインターフェイスでは、応答に含まれる公開
  Web リンクについて、サイトのファビコンを Google のファビコンサービスから読み込みます。詳しくは
  [docs/security.md](docs/security.md) を参照してください）。

取り消し、ローカルファイル、ブラウザーインターフェイスを含むセキュリティモデルの全体は、[docs/security.md](docs/security.md) に記載しています。脆弱性を報告する場合は、[SECURITY.md](SECURITY.md) を参照してください。

## 開発

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand
uv sync --extra dev
uv run pyflakes src tests
uv run pytest -q
```

コードの構成と変更時のルールは、[CONTRIBUTING.md](CONTRIBUTING.md) と [AGENTS.md](AGENTS.md) に記載しています。

<!-- agentopt-series:start -->
## 🧭 AgentOpt シリーズ

Freehand は Microsoft Research の **AgentOpt** シリーズの一つです。各プロジェクトはエージェントシステムの一部分（スキル、学習環境、評価器、ハーネス）を扱います。公開順に並べています。

| プロジェクト | 内容 | 論文 | コード | プロジェクトページ |
|---|---|---|---|---|
| SkillLens | モデルが生成したスキルが役立つ条件を、経験・抽出・利用の全段階で調べる | [arXiv](https://arxiv.org/abs/2605.23899) | [コード](https://github.com/microsoft/SkillLens) | [プロジェクトページ](https://microsoft.github.io/SkillLens/) |
| SkillOpt | 凍結したエージェントのために、再利用できる自然言語スキルを学習する | [arXiv](https://arxiv.org/abs/2605.23904) | [コード](https://github.com/microsoft/SkillOpt) | [プロジェクトページ](https://microsoft.github.io/SkillOpt/) |
| Resource2Skill | 人が作ったチュートリアルなどのリソースから、実行可能なエージェントスキルを抽出する | [arXiv](https://arxiv.org/abs/2606.29538) | [コード](https://github.com/microsoft/Resource2Skill) | [プロジェクトページ](https://microsoft.github.io/Resource2Skill/) |
| EnvOpt | エージェントの学習に必要な環境を構築する | [arXiv](https://arxiv.org/abs/2611.41901) | [コード](https://github.com/microsoft/EnvOpt) | [プロジェクトページ](https://microsoft.github.io/EnvOpt/) |
| EvalOpt | 人のフィードバックから、自由回答タスクの評価器を進化させる | [arXiv](https://arxiv.org/abs/2612.02431) | [コード](https://github.com/microsoft/EvalOpt) | [プロジェクトページ](https://microsoft.github.io/EvalOpt/) |
| **Freehand**（このリポジトリ） | 判断をモデルに委ねるエージェントハーネス | [arXiv](https://arxiv.org/abs/2612.02442) | [コード](https://github.com/microsoft/FreeHand) | [プロジェクトページ](https://microsoft.github.io/FreeHand/) |

AgentOpt シリーズのプロジェクトは今後も追加予定です。詳しくは [AgentOpt シリーズのページ](https://microsoft.github.io/SkillOpt/agentopt/) をご覧ください。
<!-- agentopt-series:end -->

## コントリビューション

このプロジェクトは、コントリビューションや提案を歓迎します。[CONTRIBUTING.md](CONTRIBUTING.md) を参照してください。

## 引用

研究で Freehand が役に立った場合は、以下を引用してください。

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

## 商標

このプロジェクトには、プロジェクト、製品、またはサービスの商標やロゴが含まれている場合があります。Microsoft の商標またはロゴを正規に使用する場合は、[Microsoft の商標およびブランドに関するガイドライン](https://www.microsoft.com/legal/intellectualproperty/trademarks/usage/general)が適用され、これに従う必要があります。このプロジェクトの改変版で
Microsoft の商標またはロゴを使用する場合は、混乱を招いたり、Microsoft による後援を暗示したりしてはなりません。第三者の商標またはロゴの使用には、当該第三者のポリシーが適用されます。

Freehand は
OpenAI、Anthropic、Google のいずれとも提携しておらず、これらの企業による承認も受けていません。ChatGPT、Codex、Claude、Claude Code、Gemini、Gemini CLI は各所有者の商標であり、ここでは互換性を説明する目的でのみ記載しています。

## ライセンス

MIT ライセンスです。[LICENSE](LICENSE) を参照してください。
