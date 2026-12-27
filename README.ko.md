<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme-header-dark.svg?v=bold-2">
    <img src="docs/assets/readme-header-light.svg?v=bold-2" alt="Freehand. 모델에게 전권을!" width="640">
  </picture>
</p>

<p align="center">
  <a href="https://microsoft.github.io/FreeHand/"><img alt="Project Page" src="https://img.shields.io/badge/project_page-FreeHand-FF8A2A?style=for-the-badge&labelColor=0B0B0C"></a>
  <a href="https://arxiv.org/abs/2612.02442"><img alt="arXiv" src="https://img.shields.io/badge/arXiv-2612.02442-FF4A4A?style=for-the-badge&logo=arxiv&logoColor=white&labelColor=0B0B0C"></a>
  <a href="https://pypi.org/project/freehand-ai/"><img alt="PyPI" src="https://img.shields.io/pypi/v/freehand-ai?style=for-the-badge&logo=pypi&logoColor=white&labelColor=0B0B0C&color=0E9FD8"></a>
  <a href="pyproject.toml"><img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10+-D43DD0?style=for-the-badge&logo=python&logoColor=white&labelColor=0B0B0C"></a>
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-3A78FF?style=for-the-badge&labelColor=0B0B0C"></a>
</p>

<p align="center"><a href="README.md">English</a> · <a href="README.zh-CN.md">简体中文</a> · <a href="README.ja.md">日本語</a> · <b>한국어</b> · <a href="README.fr.md">Français</a> · <a href="README.es.md">Español</a></p>
<p align="center"><sub>이 문서는 번역본이며, 영어 README와 내용이 다를 경우 영어 버전이 우선합니다.</sub></p>

# Freehand

<!-- agentopt-series-line:start -->
> 🧭 **Freehand는 AgentOpt 시리즈의 일부입니다**. 이 시리즈는 에이전트 시스템의 각 부분을 다룹니다: [SkillLens](https://microsoft.github.io/SkillLens/) · [SkillOpt](https://microsoft.github.io/SkillOpt/) · [Resource2Skill](https://microsoft.github.io/Resource2Skill/) · [EnvOpt](https://microsoft.github.io/EnvOpt/) · [EvalOpt](https://microsoft.github.io/EvalOpt/) · **Freehand**. 자세한 내용은 [AgentOpt 시리즈 페이지](https://microsoft.github.io/SkillOpt/agentopt/)를 참고하세요.
<!-- agentopt-series-line:end -->

<p align="center">
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/daily?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
  <a href="https://trendshift.io/repositories/392718?utm_source=trendshift-badge&utm_medium=badge&utm_campaign=badge-trendshift-392718" target="_blank" rel="noopener noreferrer"><img src="https://trendshift.io/api/badge/trendshift/repositories/392718/weekly?language=Python" alt="microsoft%2FFreeHand | Trendshift" width="250" height="55"/></a>
</p>

**결정을 모델에게 맡기는 에이전트 하네스입니다.**

Freehand는 프런티어 모델에게 약 200단어 분량의 실행 환경 설명과 `bash` 도구 하나를 제공하고, 자신의 컨텍스트를 직접
관리하게 합니다. 세 가지 모델 계열로 다섯 가지 벤치마크에서 Codex, Claude Code, Gemini CLI, OpenCode, Pi,
DeepSeek Harness와 비교한 결과, 실행한 모든 설정에서 가장 높은 점수와 가장 낮은 비용을 기록했으며 평균적으로 가장
빨랐습니다.

**프런티어 모델과 함께 사용하십시오.** Freehand는 결정을 모델에게 맡기므로 모델이 그 결정을 잘 내릴 수 있을 때 효과를
발휘합니다. 성능이 낮은 모델에서는 여전히 기존 하네스가 더 나은 결과를 냅니다([결과](#결과)).

[빠른 시작](#빠른-시작) · [논문](https://arxiv.org/abs/2612.02442) · [사용법](docs/usage.md) ·
[게이트웨이](docs/gateway.md) · [벤치마크](docs/benchmarks.md) · [보안](docs/security.md) · [변경 내역](CHANGELOG.md)

> 알파 버전입니다. **Freehand에는 샌드박스가 없습니다.** 모델의 명령은 사용자의 권한으로 실행되며, 실행 전에 확인을
> 요청하지도 않습니다. 신뢰할 수 없는 코드에는 컨테이너나 VM을 사용하고([방법](docs/container.md)), [보안
> 모델](docs/security.md)을 읽어 보십시오.

<p align="center">
  <img src="docs/assets/readme-header-benchmarks.png" alt="Freehand와 퍼스트파티 하네스, OpenCode, Pi, DeepSeek Harness 비교(GPT-6-astra와 Claude Opus 5.5로 다섯 가지 벤치마크 평균): 평균 점수 최고(63.2%), 작업당 평균 비용 최저($3.41), 작업당 정규화 평균 시간 최단(31.7분).">
</p>

## 소식

- **[2026.12]** 🪟 **Windows 네이티브 지원을 미리 사용해 보세요.** WSL 없이 CLI, 웹 인터페이스, x64 데스크톱 앱을 실행할 수 있습니다.
  [설치 방법](docs/windows.md)을 확인하세요.
- **[2026.12]** ⭐ Freehand에 스타를 눌러 주신 모든 분께 감사드립니다! [Stargazers 페이지](https://microsoft.github.io/FreeHand/stargazers/)에서 모두 확인할 수 있습니다.
- **[2026.12]** 📄 [Freehand 논문](https://arxiv.org/abs/2612.02442)을 공개하고 `freehand-ai`를 [PyPI](https://pypi.org/project/freehand-ai/)에 오픈소스로 출시했습니다.

## 설치

지원 플랫폼은 **macOS, Linux, Windows(미리 보기)**입니다. WSL2의 Linux에서도 실행됩니다. 데스크톱 빌드는
macOS(Apple Silicon 및 Intel), Linux x64, Windows x64를 대상으로 합니다. [desktop/README.md](desktop/README.md)를 참고하세요.

**네이티브 Windows(미리 보기):** Freehand 0.2.0 이상이 필요합니다.

- **데스크톱 앱:** [Windows x64 앱을 설치](#windows-x64)하세요. CLI를 따로 설치할 필요가 없습니다.
- **CLI 및 웹:** [Git for Windows](https://git-scm.com/download/win)와 [uv](https://docs.astral.sh/uv/)를 설치하세요.
  PowerShell에서 `uv tool install --python 3.12 freehand-ai`를 실행한 뒤 `freehand doctor`로 Git Bash를 확인하세요.
  소스에서 설치하려면 저장소 루트에서 `.\install.ps1`을 실행하세요.

업데이트 방법과 제한 사항은 [Windows 가이드](docs/windows.md)를 참고하세요.

macOS 또는 Linux에서는 다음 명령을 실행합니다.

```bash
curl -LsSf https://raw.githubusercontent.com/microsoft/FreeHand/main/install.sh | sh
```

macOS와 Linux에서는 [PyPI](https://pypi.org/project/freehand-ai/)에서 바로 설치할 수 있습니다(Python 3.10+):

```bash
pip install freehand-ai
# 또는: uv tool install freehand-ai
```

이 스크립트는 [uv](https://docs.astral.sh/uv/)가 없으면 먼저 설치한 다음, 전용 Python 3.12와 함께 Freehand를 설치합니다.
이미 uv가 있다면 `uv tool install --python 3.12 git+https://github.com/microsoft/FreeHand`로 같은 작업을 할 수 있습니다.
어느 방법으로 설치했든 `freehand update`로 업그레이드할 수 있습니다. Freehand 자체를 개발하려면 [개발](#개발)을
참조하십시오.

## 빠른 시작

### 터미널

```bash
freehand login            # Continue with ChatGPT (Plus or Pro); or an API key: freehand login openai | anthropic
cd your/project
freehand                  # interactive session in this directory
freehand -c               # continue the last session here
freehand -p "fix the failing test"   # headless: activity on stderr, the final summary on stdout
freehand web              # the same sessions in a browser window
```

모든 명령, 키, 슬래시 명령, 설정은 [docs/usage.md](docs/usage.md)와 [docs/config.md](docs/config.md)에 정리되어
있습니다.

### 데스크톱 앱(베타)

<p align="center">
  <img src="docs/assets/desktop-demo.webp" width="900" alt="Freehand 데스크톱 앱이 애니메이션 로고와 함께 열립니다. textkit 프로젝트에서 보낸 요청은 'Add a word_count function to textkit.py, with tests.'입니다. GPT-6-astra는 코드를 읽고 함수와 테스트 일곱 개를 추가해 실행한 뒤, 테스트 12개가 모두 통과했다고 보고합니다.">
  <br>
  <sub>데스크톱 앱에서 실행되는 GPT-6-astra(앱 실행 시점부터 녹화). 모델이 작업한 22초를 2배속으로 재생합니다.</sub>
</p>

데스크톱 앱은 선택 사항입니다. 파일, 변경 사항, Git, 터미널이 대화 옆에 표시되며, 세션과 설정을 터미널과 공유하므로 한쪽에서 시작한 세션을 다른 쪽에서 이어갈 수 있습니다.

로그인은 앱에서 하거나 `freehand login`으로 할 수 있습니다. 자세한 내용은 [desktop/README.md](desktop/README.md),
[docs/web-ui.md](docs/web-ui.md), [docs/workbench.md](docs/workbench.md)에 있습니다.

#### Windows x64

[Git for Windows](https://git-scm.com/download/win)를 설치한 뒤 [GitHub Releases](https://github.com/microsoft/FreeHand/releases)에서
`Freehand-Setup-*.exe`를 다운로드해 실행하고 시작 메뉴에서 **Freehand**를 여세요. 앱에는 CLI가 포함되어 있습니다.
미리 보기 설치 파일은 서명되지 않았습니다. SmartScreen이 차단하면 `SHA256SUMS-desktop.txt`로 파일을 확인한 뒤
**추가 정보**와 **실행**을 선택하세요. [소스에서 빌드](docs/windows.md#build-the-desktop-app)할 수도 있습니다.

#### macOS 및 Linux

서명되지 않은 미리 보기 설치 파일(macOS Apple Silicon `.dmg`/`.zip` 및 Linux `.AppImage`, `.deb`, `.rpm`)은
[GitHub Releases](https://github.com/microsoft/FreeHand/releases)에서 다운로드할 수 있습니다. 서명 및 공증된 macOS
빌드는 아직 배포되지 않았으므로, **Freehand.app**을 **Applications**로 옮긴 뒤 처음 실행하기 전에 터미널에서 다음 명령을 한 번 실행해 격리 속성을 해제하세요.

```bash
xattr -cr /Applications/Freehand.app
```

또는 소스에서 직접 빌드할 수도 있습니다. Node 22.12 이상과 [설치](#설치)에서 설치한
`freehand`가 필요합니다.

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand/desktop
npm install
npm run app        # builds desktop/dist/mac-arm64/Freehand.app; `npm start` runs it without building
```

## 핵심 아이디어

https://github.com/user-attachments/assets/ed6a45ba-9923-444d-b872-0a55e5368f16

‘쓰라린 교훈(The Bitter Lesson)’은 AI 시스템에 내장된 지식이 처음에는 도움이 되지만 결국 범용적인 방법에 추월당한다고
말합니다. 주류 하네스는 많은 것을 미리 내장합니다. 프롬프트는 작업에 접근하는 방식을 규정하고, 도구 모음과 타임아웃은
행동 방식을 고정하며, 임계값 기반 압축은 무엇을 기억할지 결정합니다. 이 모든 것이 모델이 작업을 보기도 전에 정해집니다.
성능이 낮은 모델에게 이러한 사전 설정은 목발이 되지만, 프런티어 모델에게는 감옥이 됩니다. Freehand는 단 하나의 원칙을
따릅니다. **모델에게 셸과 자신의 메모리, 그리고 미터기를 주고, 나머지는 모두 모델이 결정하게 합니다.**

<p align="center">
  <img src="docs/assets/harness-overview.png" width="900"
       alt="주류 하네스(Codex, Claude Code, Gemini CLI, DeepSeek Harness, OpenCode, Pi)는 모델에게 상세한 지침, 20개 이상의 사전 설정 도구, 실행 중 리마인더, 고정 임계값에서의 자동 압축을 제공합니다. Freehand는 약 200단어 분량의 실행 환경 설명과 모델이 타임아웃을 직접 정하는 bash 도구 하나만 제공하며, 모델이 자신의 기록을 직접 정리합니다.">
</p>

| 결정 | 일반적인 하네스 | Freehand |
|---|---|---|
| 작업에 접근하는 방식(전략) | 긴 시스템 프롬프트 속 규칙, 워크플로, 리마인더 | 규칙 없이 순수하게 서술적인 실행 환경 프롬프트 |
| 사용할 도구(실행) | 미리 설계된 수십 개의 도구 | `bash` 도구 하나, 작업에 필요한 것은 모델이 이 도구로 직접 만듦 |
| 명령 실행 시간(실행) | 고정된 타임아웃과 폴링 간격 | 모델이 명령마다 타임아웃을 정하고, 작업을 백그라운드로 분리해 실행할 수도 있음 |
| 컨텍스트에 남길 내용(메모리) | 고정 임계값에서의 자동 압축 | 모델이 실행 중에 자신의 컨텍스트를 직접 관리 |

자동 압축도 선택 기능으로 제공되며 기본값은 꺼짐입니다. 원한다면 **Settings → Context** 또는 `config.json`에서
켤 수 있습니다. 자세한 내용은 [docs/config.md](docs/config.md#optional-context-compaction)를 참고하세요.
구현은 [pi](https://github.com/badlogic/pi-mono)에서 가져와 수정했습니다.

작업이 시작되기 전에 모델이 보는 것은 약 0.35K 토큰과 도구 하나뿐입니다. 매 턴이 끝난 뒤에는 자신의 미터기도 보게
됩니다. 여기에는 컨텍스트 크기, 토큰 수(캐시된 비율 포함), 비용, 경과 시간이 표시됩니다.

모델이 보는 부분은 의도적으로 이만큼 작게 유지합니다. 사람이 사용하는 부분은 모든 기능을 갖추고 있습니다. 데스크톱
앱(베타), 브라우저 인터페이스(`freehand web`), 터미널 인터페이스를 제공하며, 스트리밍 Markdown, 중단, 세션 및 재개, 턴
단위 실행 취소, 모델 전환, 비용 및 컨텍스트 표시, HTML 내보내기를 지원합니다.

## 결과

11개 설정(GPT-6-astra, Claude Opus 5.5, Gemini 4 Carbon으로 실행한 다섯 가지 벤치마크) 모두에서 Freehand는 가장 높은
점수와 가장 낮은 비용을 기록했고, 작업당 평균 시간도 가장 짧았습니다. 퍼스트파티 하네스 대비 점수는 5.1포인트 높고
비용은 45% 낮았으며, OpenCode, Pi, DeepSeek Harness, 그리고 bash만 사용하는 mini-swe-agent보다도 앞섰습니다. 동일한
머신과 API 엔드포인트에서 조건을 통제해 나란히 다시 실행했을 때, 다른 하네스는 각각 17–62% 더 오래 걸렸습니다.

| 벤치마크 | 모델 | Freehand(점수 · 작업당 비용) | 퍼스트파티 하네스(점수 · 작업당 비용) |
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

하위 등급 모델에서는 순위가 뒤바뀝니다. Terminal-Bench 4에서는 GPT-6 Sol(Codex 34.9% 대 29.2%),
Claude Sonnet 5.5(Claude Code 41.6% 대 34.9%), DeepSeek V4.1 Flash(DeepSeek Harness 28.9% 대 23.8%)에서 퍼스트파티
하네스의 점수가 더 높습니다. Freehand는 프런티어 모델을 위해 만들어졌습니다. 더 작은 모델을 사용한다면 해당 모델의
퍼스트파티 하네스가 더 적합할 수 있습니다.

그 밖의 베이스라인, 어블레이션, 분석은 논문에서 확인할 수 있습니다.

### 벤치마크 실행

**벤치마크 평가에는 Freehand의 헤드리스 런타임을 사용하세요.** 대화형 버전과 동일한 에이전트 루프와 기본 시스템 프롬프트를 사용하지만,
모델에 사용자용 명령 설명을 요청하지 않습니다. 진행 상황 안내와 후속 질문 제안은 기본적으로 꺼져 있습니다.

- **Harbor 기반 벤치마크:** 내장 [Harbor 어댑터](docs/benchmarks.md#using-harbor)를 사용하세요.
- **기타 평가 프레임워크:** 작업 환경에서 [Freehand 런타임](src/freehand/runtime/)을 직접 실행하세요.
  기본 Responses API를 사용할 때는 Python 3.9 이상과 표준 라이브러리만 있으면 됩니다.
- **간단한 자동화:** `freehand -p`를 사용하면 로컬 설정을 유지하면서 비대화형으로 실행할 수 있습니다.

설치 및 설정 방법은 [벤치마크 실행](docs/benchmarks.md)을 참조하세요.

## 모델 및 공급자

| 공급자 | 로그인 방법 |
|---|---|
| OpenAI(기본값) | ChatGPT Plus 또는 Pro 요금제는 `freehand login`, API 키는 `freehand login openai` |
| Anthropic | `freehand login anthropic` 실행 후 `freehand --provider anthropic` |
| 모든 OpenAI 호환 Chat Completions API | `freehand --provider openai-chat --api-base <url> --model <id> --api-key-env <VAR>` |
| LiteLLM 같은 게이트웨이(키 하나로 GPT, Claude, Gemini 사용) | [docs/gateway.md](docs/gateway.md) |

실행 중인 세션에서 `/model`로 모델을 전환하면 공급자도 함께 전환됩니다.

## 보안

Freehand는 사용자의 권한으로 동작하는 로컬 도구입니다. 샌드박스도 승인 프롬프트도 없습니다. Freehand 주위의 경계는
사용자가 정하며, 그 안에서는 모든 결정을 모델이 내립니다.

- 명령은 사용자 본인의 계정으로 실행되며, 사용자의 파일, 네트워크, 자격 증명, 환경 변수를 그대로 사용합니다.
- 신뢰할 수 없는 코드에는 컨테이너나 VM을 사용하십시오: [docs/container.md](docs/container.md).
- 리포지토리 콘텐츠는 신뢰할 수 없는 입력입니다. `AGENTS.md`와 프로젝트 스킬은 사용자가 신뢰한 폴더에서만 로드됩니다.
- 원격 분석 데이터를 수집하지 않습니다. Freehand는 사용자가 구성한 모델 서비스 및 MCP 서버와만 통신합니다(웹 및 데스크톱
  인터페이스에서는 응답에 포함된 공개 웹 링크의 사이트 파비콘을 Google 파비콘 서비스에서 불러오기도 합니다. 자세한
  내용은 [docs/security.md](docs/security.md) 참조).

실행 취소, 로컬 파일, 브라우저 인터페이스를 포함한 전체 보안 모델은 [docs/security.md](docs/security.md)에 설명되어
있습니다. 취약성을 보고하려면 [SECURITY.md](SECURITY.md)를 참조하십시오.

## 개발

```bash
git clone https://github.com/microsoft/FreeHand.git && cd FreeHand
uv sync --extra dev
uv run pyflakes src tests
uv run pytest -q
```

코드 구조와 변경 시 지켜야 할 규칙은 [CONTRIBUTING.md](CONTRIBUTING.md)와 [AGENTS.md](AGENTS.md)에 있습니다.

<!-- agentopt-series:start -->
## 🧭 AgentOpt 시리즈

Freehand는 Microsoft Research **AgentOpt** 시리즈의 일부입니다. 각 프로젝트는 에이전트 시스템의 한 부분(스킬, 학습 환경, 평가기, 하네스)을 다룹니다. 공개 순서대로 정리했습니다.

| 프로젝트 | 내용 | 논문 | 코드 | 프로젝트 페이지 |
|---|---|---|---|---|
| SkillLens | 모델이 생성한 스킬이 언제 유용한지 경험·추출·사용 전 과정에서 분석합니다 | [arXiv](https://arxiv.org/abs/2605.23899) | [코드](https://github.com/microsoft/SkillLens) | [프로젝트 페이지](https://microsoft.github.io/SkillLens/) |
| SkillOpt | 고정된 에이전트를 위해 재사용 가능한 자연어 스킬을 학습합니다 | [arXiv](https://arxiv.org/abs/2605.23904) | [코드](https://github.com/microsoft/SkillOpt) | [프로젝트 페이지](https://microsoft.github.io/SkillOpt/) |
| Resource2Skill | 사람이 만든 튜토리얼 등의 자료를 실행 가능한 에이전트 스킬로 추출합니다 | [arXiv](https://arxiv.org/abs/2606.29538) | [코드](https://github.com/microsoft/Resource2Skill) | [프로젝트 페이지](https://microsoft.github.io/Resource2Skill/) |
| EnvOpt | 에이전트 학습에 필요한 환경을 구축합니다 | [arXiv](https://arxiv.org/abs/2611.41901) | [코드](https://github.com/microsoft/EnvOpt) | [프로젝트 페이지](https://microsoft.github.io/EnvOpt/) |
| EvalOpt | 사람의 피드백으로 개방형 과제의 평가기를 진화시킵니다 | [arXiv](https://arxiv.org/abs/2612.02431) | [코드](https://github.com/microsoft/EvalOpt) | [프로젝트 페이지](https://microsoft.github.io/EvalOpt/) |
| **Freehand** (이 저장소) | 결정을 모델에 맡기는 에이전트 하네스 | [arXiv](https://arxiv.org/abs/2612.02442) | [코드](https://github.com/microsoft/FreeHand) | [프로젝트 페이지](https://microsoft.github.io/FreeHand/) |

AgentOpt 시리즈 프로젝트는 계속 추가될 예정입니다. 자세한 내용은 [AgentOpt 시리즈 페이지](https://microsoft.github.io/SkillOpt/agentopt/)를 참고하세요.
<!-- agentopt-series:end -->

## 기여

이 프로젝트는 기여와 제안을 환영합니다. [CONTRIBUTING.md](CONTRIBUTING.md)를 참조하십시오.

## 인용

연구에 Freehand가 유용했다면 다음과 같이 인용해 주십시오.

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

## 상표

이 프로젝트에는 프로젝트, 제품 또는 서비스의 상표나 로고가 포함되어 있을 수 있습니다. Microsoft 상표 또는 로고의 공인된
사용에는 [Microsoft 상표 및 브랜드
지침](https://www.microsoft.com/legal/intellectualproperty/trademarks/usage/general)이 적용되며, 이 지침을 따라야
합니다. 이 프로젝트의 수정된 버전에서 Microsoft 상표 또는 로고를 사용할 때는 혼동을 일으키거나 Microsoft의 후원을
암시해서는 안 됩니다. 타사 상표 또는 로고의 사용에는 해당 타사의 정책이 적용됩니다.

Freehand는 OpenAI, Anthropic, Google과 제휴 관계가 없으며 이들로부터 보증을 받지도 않았습니다. ChatGPT, Codex, Claude,
Claude Code, Gemini, Gemini CLI는 각 소유자의 상표이며, 여기서는 호환성을 설명하기 위한 목적으로만 언급합니다.

## 라이선스

MIT 라이선스입니다. [LICENSE](LICENSE)를 참조하십시오.
