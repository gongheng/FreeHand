# 本地构建指南（Freehand CLI + 桌面应用）

> 本文档按 2026-12-13 在 macOS (Apple Silicon) 上实际执行并验证的流程整理，可直接照做。
> 官方完整发布流程见 `docs/releasing.md`；本文只覆盖本地构建与验证。

## 前置条件

| 依赖 | 要求 | 本机验证过的版本 |
|---|---|---|
| uv | 用于 Python 环境与 PyInstaller | — |
| Node.js | ≥ 22.12（Electron 工具链硬性要求） | v26.15.0 |
| 操作系统 | macOS（Apple Silicon/Intel）或 Linux x64 | macOS arm64 |

- **Windows 暂无构建目标**（官方文档标注 "Native Windows: coming soon"）。
- 纯构建不需要模型 API key；Chrome 仅浏览器测试需要。

## 0. 环境准备

```bash
uv sync --extra dev        # Python 依赖 + pytest/pyflakes
```

构建前快速自检（可选，AGENTS.md 的本地迭代口径）：

```bash
uv run pyflakes src tests .github/scripts   # 必须无输出
uv run pytest -q tests/test_acp.py tests/test_terminal.py   # 目标测试
```

## 1. Python 包（wheel + sdist，pip 安装用）

```bash
uv build
```

产物在仓库根 `dist/`：

- `freehand_ai-<版本>-py3-none-any.whl`
- `freehand_ai-<版本>.tar.gz`

验证安装（在隔离环境里跑一次）：

```bash
uv run --no-project --with ./dist/freehand_ai-<版本>-py3-none-any.whl freehand --version
```

## 2. 独立 CLI 可执行文件（PyInstaller，免 Python 环境）

```bash
sh desktop/scripts/bundle-cli.sh
```

- 产物：`desktop/runtime/freehand/`（`freehand` 可执行文件 + `_internal`，约 56M）。
- 脚本自动通过 `uv run --with pyinstaller` 调 PyInstaller，**无需手动安装** PyInstaller。
- 脚本末尾会用干净的 `FREEHAND_HOME` 运行 `--version` 自验，看到版本号输出即成功。

## 3. 桌面安装包（electron-builder → desktop/dist）

```bash
cd desktop
npm ci                                   # 干净安装（合并/升级依赖后必跑）
# 官方依赖检查（建议；release 工作流同款）:
python3 ../.github/scripts/npm_audit.py  # 见下方"常见问题"：npmmirror 镜像下会 404 跳过
npm run test:build-deps
npm run test:updates
# 打包。本地无 Apple 开发者证书 → 用仓库开发模式同款 ad-hoc 免公证配置:
npx electron-builder --config.mac.identity=- --config.mac.notarize=false
```

产物在 `desktop/dist/`：

| 文件 | 说明 |
|---|---|
| `Freehand-<版本>-arm64.dmg` | macOS 安装包 |
| `Freehand-<版本>-arm64-mac.zip`（+ blockmap） | ZIP 分发版 |
| `latest-mac.yml` | 更新源元数据 |
| `mac-arm64/Freehand.app` | 应用本体（内置第 2 步的 CLI） |

验证（release 工作流同款：隔离 HOME 下跑内置 CLI）：

```bash
FREEHAND_HOME="$(mktemp -d)" \
  desktop/dist/mac-arm64/Freehand.app/Contents/Resources/freehand/freehand --version
codesign -dv desktop/dist/mac-arm64/Freehand.app 2>&1 | grep -i 'signature\|identifier'
# 期望输出: 版本号一行; Signature=adhoc; Identifier=com.microsoft.freehand
```

日常开发调试不必打包：

```bash
cd desktop && npm run app    # 先 bundle:cli，再以 ad-hoc + 免公证配置启动开发壳
```

## 4. 发新版本前：四处版本号必须一致

| 位置 | 字段 |
|---|---|
| `src/freehand/__init__.py` | `__version__` |
| `src/freehand/runtime/agent.py` | `VERSION` |
| `desktop/package.json` | `version` |
| `desktop/package-lock.json` | `version`（顶部与 `""` 包条目共两处） |

不改版本号直接构建，只会得到与官方已发布同名的包（如当前 0.1.5）。`CHANGELOG.md`
由维护者在发布准备提交里更新，普通提交不要动。

## 5. 官方发布通道（对照参考）

- **PyPI**（包名 `freehand-ai`）：推送与 `__version__` 完全一致的 tag `vX.Y.Z` →
  `release.yml` 跑完整 CI → `uv build` → `uv publish`（trusted publishing，需仓库
  settings 配好 `pypi` 环境）。
- **桌面**：GitHub Actions 手动触发 "Desktop release (explicit)"，参数
  `publish`（false=只出产物 / true=传草稿 release）、`channel`（preview/stable）、
  `allow_unsigned`（仅 preview 允许无 Apple 签名）。矩阵：macOS ARM + Intel + Ubuntu，
  Linux 产物 AppImage/deb/RPM。

## 常见问题

- **`npm_audit.py` 报 404**：本地 npm 走 `registry.npmmirror.com`，该镜像未实现安全
  通告 bulk 接口。属环境限制，不是代码问题；官方 CI 用 `registry.npmjs.org` 正常。
- **electron-builder 卡在 notarize/签名**：本地没有 Apple Developer ID。加
  `--config.mac.identity=- --config.mac.notarize=false`（即上方命令），得到 ad-hoc 包。
- **ad-hoc DMG 打不开**：右键 App →「打开」绕过 Gatekeeper；ad-hoc 包无自动更新能力
  （仓库文档原文：previews are ad-hoc signed, install manually）。
- **改了 `desktop/` 之后**：按 AGENTS.md 需跑 `npm_audit.py`、`test:build-deps`、
  `test:updates`；改了 `src/freehand/runtime/` 需验证 Python 3.9 纯标准库导入。
