# Freehand on Windows (Preview)

Freehand runs natively on Windows 10 (1809 or later) and Windows 11. It can also run in Linux under WSL2, which
behaves exactly like Linux; this page is about the native version.

Native Windows needs Freehand 0.2.0 or later. Install the [desktop app](#desktop-installation-x64), or the
[CLI and web interface](#cli-and-web-installation) from PyPI. You do not need to install both.

## What you need

- [Git for Windows](https://git-scm.com/download/win) (`winget install --id Git.Git -e`). Freehand runs commands
  in Git Bash, not WSL, so they use your Windows files and tools.
- **CLI and web only:** [uv](https://docs.astral.sh/uv/) to set up Python and Freehand.

## Desktop installation (x64)

1. Download `Freehand-Setup-VERSION.exe` and `SHA256SUMS-desktop.txt` from
   [GitHub Releases](https://github.com/microsoft/FreeHand/releases). The app includes the CLI.
2. The preview installer is unsigned. Check that this prints the hash listed for it in `SHA256SUMS-desktop.txt`:

   ```powershell
   (Get-FileHash .\Freehand-Setup-VERSION.exe).Hash.ToLower()
   ```

3. Run the installer. If SmartScreen stops it, choose **More info**, then **Run anyway**. Smart App Control and some
   managed computers block unsigned apps without that choice; use the CLI and web interface there.
4. Open **Freehand** from the Start menu, sign in and choose a project folder. The app starts its local service
   automatically; you do not need to run `freehand web`.

### Build the desktop app

To build the installer yourself, also install [uv](https://docs.astral.sh/uv/) and [Node.js](https://nodejs.org/) 22.12 or
later. In PowerShell, at the root of a Freehand checkout on Windows x64:

```powershell
uv sync --locked
cd desktop
npm ci
npm run dist
```

Run `Freehand-Beta-Setup-*.exe` from `desktop\dist`. Do not distribute it as an official installer. To try the app without
installing it, run `npm start` instead of `npm run dist`. To update a local build, pull the latest changes and build again.

## CLI and web installation

In PowerShell, install the CLI with Python 3.12, check Git Bash and sign in:

```powershell
uv tool install --python 3.12 freehand-ai
freehand doctor
freehand login
```

Change to your project folder and run `freehand` for the terminal interface or `freehand web` for the browser.

To install from a checkout instead, run `.\install.ps1` in its root.

## Troubleshooting

- **Git Bash not found:** Reopen PowerShell after installing Git for Windows. `freehand doctor` shows which shell
  Freehand found. For a custom installation, set `$env:FREEHAND_BASH = 'D:\Tools\Git\bin\bash.exe'` before launch.
  For the Start menu shortcut, set `FREEHAND_BASH` in your Windows user environment and restart the app. You can
  still read past conversations without Bash.
- **`freehand` not found in a new terminal:** After installing the CLI, run `uv tool update-shell` and reopen
  PowerShell. The desktop app uses its own bundled CLI.
- **`npm` not found:** Check that Node.js and npm are installed, then reopen PowerShell. Run `node --version`
  and `npm --version` to check that both commands are available.
- **Interactive UI in mintty:** Run `winpty freehand` or use Windows Terminal or PowerShell.

## What differs from macOS and Linux

- **Commands run in Git Bash, not in a Linux system.** `git`, `grep`, `sed`, `curl`, pipes and redirection work as
  elsewhere. Paths are written `/c/Users/you/project` (or `C:/Users/you/project`). There is no package manager, and
  `make`, `tmux` and the like are present only if you installed them. Programs such as `python`, `node` and `npm` are
  the Windows ones. `chmod` and symbolic links do little.
- **`python3` may not be Python.** Python's Windows installer provides `python` and `py`; `python3` is then a stub
  that points to the Microsoft Store and fails. The model reads that failure and uses `python`, at the price of a
  wasted command; Python from the Microsoft Store provides `python3` as well.
- **Piped input and command output use UTF-8.** A program that writes in a system code page (such as GBK) can
  display non-ASCII characters as `�`. Git Bash's own tools, Git, Node and Python with
  `PYTHONUTF8=1` write UTF-8.
- **Keep the data folder private.** Freehand normally stores sign-in data and sessions in `%USERPROFILE%\.freehand`.
  Windows uses folder permissions, not Unix `0600` modes. If you set `FREEHAND_HOME`, use a folder private to your
  account and check its Security tab before signing in. Freehand does not restrict an existing folder's access list.
- **The terminal in the web interface and the desktop app** opens PowerShell (or `%ComSpec%`); set `SHELL` to a
  program's path to open something else, Git Bash included.
- **Hooks** run in Git Bash, so a hook written for macOS or Linux works unchanged.
- **Editor integration over ACP** (`freehand acp`) is not available natively yet; use WSL2 for it.
- **Persistent MCP servers** are started for each call instead of being kept running between calls.
- **Updates:** Windows locks a running `freehand.exe`. Run `freehand update` for the PowerShell command for your
  installer, then close running sessions before upgrading. For a checkout, pull the changes and repeat
  `.\install.ps1`. Desktop offers the new installer for download when there is one; close Freehand
  before running it. If you built Desktop locally, rebuild it.

## Stopping a command

A command and everything it started are ended together when you stop a turn or when the command's time runs out,
as on macOS and Linux. A program the model deliberately left running in the background (`nohup ... &`) keeps
running after the session ends.
