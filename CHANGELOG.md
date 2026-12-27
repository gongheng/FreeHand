# Changelog

All notable changes to Freehand are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.2.0] - 2026-12-26

### Added
- Run the terminal, headless mode and web interface natively on Windows, without WSL (Preview). Commands run in Git
  Bash. Preview releases include an unsigned x64 desktop installer. See the [Windows guide](docs/windows.md)
  (#930, #1076).
- The model can ask up to three questions in the terminal, browser and desktop app and keep working on independent
  steps while you reply. Headless, benchmark and ACP runs are unchanged (#971).
- Pick a model of another saved connection inside a running conversation, in the browser's model picker and with
  the terminal's `/model`, instead of changing the default connection and starting over. The conversation moves
  to that connection's endpoint and credential; the default for new conversations is unchanged (#234, #1038).
- The terminal's `/model` has a list for each saved connection, as the browser's picker does: ←/→ or Tab move
  between connections, and typing searches all of them at once. In a session that has not started yet, picking
  another connection's model starts the conversation on that connection (#689, #1038). It also shows standard input,
  cache read, cache write and output prices per million tokens when known (#1061).
- Sign in to remote MCP servers with `freehand mcp login NAME`. Freehand renews the sign-in when supported
  (#374, #1058).
- Use native Persistent reasoning for `gpt-6.3-astra` on the OpenAI Responses API with an API key: pick
  **Persistent** in the reasoning picker, or use `/effort persistent` or `--effort persistent` (#555, #933).
- Skills in `~/.agents/skills/` are found by the default profile. Your skills in `~/.freehand/skills/` take precedence,
  and a custom `FREEHAND_HOME` stays isolated (#578, #1015).
- Include other folders in a project's `@` file completion with `/add-dir` and `/remove-dir` (#968).
- Complete multiple skills with `/` while composing a terminal message, without sending it early (#772).
- Browse and search all conversations, sessions and projects from the sidebar (#931). Mark a conversation as unread;
  Activity counts running conversations and those that need review separately (#868).
- Prices, context windows and output limits of models newer than your release arrive on their own: the model
  catalog is read in the background once a day when Freehand starts, as `freehand models --sync` does on request.
  Set `model_catalog_url` to `null` to turn both off (#1039).
- The terminal says when a newer release is on PyPI and names `freehand update`. It asks in the background, at most once a
  day, and installs nothing. Set `update_check` to `false` or `FREEHAND_NO_UPDATE_CHECK=1` to turn it off (#762, #877).
- `freehand -p --json` reports startup errors with an `error_code` and ends interrupted tasks with a result (#1059).
- Show the output of a personal status command above the terminal footer, with optional idle refresh (#739).
- An `on_session_end` hook runs when the terminal leaves a session (#544, #875).
- Choose which project instruction files are read when a folder has no `AGENTS.md` with `instruction_fallbacks` (#770).

### Changed
- Desktop Find now searches your messages and final replies by default. Choose **Include agent work** to
  search intermediate updates, commands and output too (#1037).
- **Revert this file** in Changes says whether the file will be replaced, deleted or restored, and offers to put your
  version back afterwards (#969, #984).
- The browser's model picker shows one connection at a time and no longer lists recent models (#833). With one saved
  connection, the model button and the model list no longer repeat its name.
- Text-only replies finish without waiting for file checkpoints (#835).
- An effort picked during a turn is shown next to the current one until the turn ends (#994).
- Sent messages are bubbles on the right, sized to their text (#995). Text sizes and rounded corners across the web and
  desktop interface follow one scale, and headings in a reply grow with the font size you choose (#1060).
- A conversation exported as a web page now looks as it does in the app: each turn's work folds into one line,
  steps are named by what they were for, code is coloured, and the totals take one line instead of seven boxes. Links
  to files on your computer are kept as their words only (#1060).
- The Git panel's views are underlined tabs, an untracked file is marked **U**, and the commit message and its button
  share a row; the button stands out once something is staged. Settings controls share one height and corner, the
  first page of a new install says what to do, and the Files panel shows coloured file icons (#1060).

### Security
- `freehand models` no longer sends an Anthropic key from the environment to another address (#912, #913).
- Discarding a changed symbolic link in the Git panel restores the link instead of overwriting its target (#932).
- Desktop packaging uses a patched plist 5 release (#937).

### Fixed
- When the service rejects an edited transcript, new and queued messages, attachments and completed tool results are
  kept instead of being dropped with the edit (#470, #966). A second edit before the next save no longer repeats or
  drops items (#1026, #1034).
- Queued messages use the model, connection and effort you picked during the turn (#996, #997).
- A command repeated by the Responses stream runs only once (#533, #570). Replayed history keeps message phases and
  leaves out reasoning the service has removed (#400, #957, #237).
- Recover from rejected images and stale reasoning after context compaction without repeatedly paying for
  the same summary (#904, #1041).
- GitHub Copilot no longer repeats a hidden summary, and its cost, on every turn of a long conversation (#924).
- Drafts, attachments and unsent follow-ups stay with their conversation after a failed turn, a reload, a switch or
  an edit in another tab (#851, #852, #901, #903, #915, #920).
- `/undo` and a rewind no longer delete a folder, or a file left out of checkpoints, that you put where the agent had
  removed a file. They stop and ask you to move it away first (#1025, #1033). Rewind no longer restores files from a
  missing checkpoint, and a crash no longer loses the list of checkpoints (#300, #488).
- A session cannot be deleted while its checkpoint is still being saved (#885).
- Prepare the first file snapshot in the background when opening a trusted project. Undo still uses
  the files as they are when you send the message (#998, #1040).
- Limit the first command's wait for a background file snapshot to two seconds, five on Windows. If it times
  out, the command proceeds and Freehand warns that file changes from that turn cannot be undone (#998, #1040,
  #1056).
- Exports and conversation history leave out rewound messages and keep images with their own message
  (#259, #985, #1005).
- `freehand --resume ID --fork -p` works on a copy instead of the original session (#221, #665). Resuming with
  `--model` keeps your saved effort if the model is unchanged, and uses the new model's context window if it is not
  (#972, #975, #938).
- The first message is sent even if `config.json` becomes unreadable during a session (#942, #943).
- Persistent MCP servers are no longer started twice while busy, which lost their state (#987, #988).
- The terminal no longer freezes when you jump between messages during output, or slows down on large pastes and
  searches with many matches (#1024, #1036, #1012, #955).
- The terminal no longer exits without a word on a first start when the terminal is slow to report its background
  colour; the folder trust prompt and the `--resume` picker follow a light or dark terminal (#643, #990).
- Stopping a `!` command on macOS or Linux no longer hangs when a child ignores termination and keeps the
  command’s output pipe open after its shell exits (#1051).
- Connecting to a host with several addresses shares one timeout (#822, #854). Requests rejected as `invalid_prompt`
  in a stream are not retried (#819, #825).
- A synced price is the model maker's own, not that of whichever reseller the catalog lists last, and includes
  the higher rate of long requests where the maker has one (#1039).
- Signing in to GitHub Copilot in the desktop app on macOS and Linux uses the Copilot SDK of your installed
  `freehand` command when both are the same version, and says what to install or update otherwise. Sign-in errors
  show on the settings page instead of behind it (#565, #571).
- Linux Desktop uses system libraries for Bash commands and the integrated terminal (#599, #1045), and its bundled CLI
  can start on Debian 12 (#1042).
- A conversation opened in the middle of a reply shows the reply from its start (#841, #856). Find works across
  formatted text and searches again when you switch conversations (#845, #846, #848, #853).
- Web and desktop timeline jumps now reach the selected message even when images load during the scroll (#871).
- Closing a CSV preview no longer slows down the page (#922, #923). The page keeps your place when a reply finishes
  (#858), and selecting text in a table no longer jumps to the next column by accident (#967).
- Work done before a message you send mid-turn folds above that message (#1057). Clearing a draft brings back the
  suggested next question (#1046).
- Grey text in the web and desktop interface is readable on every background, in both themes. The message box lines up
  with the conversation above it, and on a phone its model and branch are no longer cut short. In Chinese, the message
  box's hint and the sidebar's "now" are translated (#1060).
- The terminal shows a link whose text is its own address once, not twice (#1060).

## [0.1.6] - 2026-12-19

### Added
- Select AI/ML API from the connection picker or sign in with `freehand login aimlapi` (#253). The model picker
  and composer now show the saved connection behind each model (#618).
- Attach up to eight images of up to 20 MB each. Freehand resizes large images locally without changing the
  original. Terminal resizing uses Pillow 13 on Python 3.11+; on Python 3.10, use a smaller image or attach it
  in the browser (#620, #799). The desktop preview can copy or save an image (#619).

### Changed
- Web and desktop keep the sidebar compact. Browse and search all conversations, sessions in a project or
  projects in place, then go back without losing your spot or interrupting the open chat.
- During long commands, Freehand can refresh an Anthropic prompt cache every 240 seconds by default. These are
  paid requests. Set `cache_keepalive_s` to `0` to disable them (#715).
- Web and desktop open long conversations faster, group attachments above each message and show activity even
  when Conversations is collapsed. Shift+Enter keeps the caret in view in long drafts (#780, #680, #702, #703).
- Copilot sessions report the active prompt window and imported context size (#679).
- Harbor uses model-specific prices rather than a fixed rate and reports unknown cost instead of zero (#794).
  Headless and Harbor runs omit the Bash `description` argument; interactive runs keep it (#795). See the
  [benchmark guide](docs/benchmarks.md) for running with and without Harbor (#796).

### Security
- **Breaking:** A custom `api_base` no longer inherits `OPENAI_API_KEY` or `ANTHROPIC_API_KEY`. Name the intended
  key explicitly with `--api-key-env` or `api_key_env` (#498). Freehand trims surrounding whitespace and reports
  invalid selected keys by setting name, not value (#677).
- Configure the final API URL for custom gateways. Model and authentication requests no longer follow HTTP redirects
  automatically (#803).
- HTTP MCP connections no longer follow redirects (#588). Git panel reads avoid repository-configured hooks and
  filters, pushes target the confirmed branch, and branch and remote names starting with `-` are refused. Local
  helpers avoid importing project code; cleanup and undo stay inside their managed folders (#563, #743).
- Desktop builds and updates use a patched semver 7 release (#716).

### Fixed
- Missing session counters no longer cause headless restarts to replace a conversation or reuse old command
  output names (#676). Stopping a turn saves it under the session lock, and `freehand sessions rm` refuses to
  delete a busy session and its trace (#497, #797).
- A session with `max_cost_usd` stops before the next request if past spending is unknown, including between
  parts of a summary. A zero budget stops before the first request (#675).
- After compaction, Anthropic continuations omit thinking tied to the replaced history. If the service rejects
  the compacted history as invalid, Freehand restores the original conversation and stops instead of repeatedly
  paying for the same summary (#774).
- Local image references are saved with the session for replay. Missing or incomplete images no longer block
  subsequent requests (#678, #793). Chat Completions requests stay valid after transcript edits (#239).
- A stream carrying only keep-alives is cut and retried after four idle timeouts (#483). Headless hooks and
  command expansion use the configured session working directory (#199).
- Undo no longer rewrites unrelated files when a filename contains wildcard characters (#559).

## [0.1.5] - 2026-12-09

### Changed
- Context compaction has a last-resort fallback: while automatic summaries are off, Freehand summarizes once only
  when the context would no longer fit the model's window (or the service reports an overflow), instead of ending
  the turn as *context full*. Models that manage their own context never reach it.

### Security
- The terminal interface removes terminal control sequences from model replies, reasoning, commands and command
  output before showing them (#420). Written raw, a file printed by `cat`, a web page the model read or the reply
  itself could clear the screen, draw over the interface or set the clipboard.
- `~/.freehand` (or `FREEHAND_HOME`) is private to your account (#412). It is created with mode 0700, and a
  directory an earlier version left open to other local accounts is tightened the first time Freehand uses it.
  Sessions and logs under it are plain text and were readable by other accounts on a shared machine.

### Fixed
- Copying a selection with the mouse in the terminal keeps the text as it was written: lines wrapped to fit the
  terminal's width are joined again, and your own messages are copied without the indent beside them. The
  selection now includes the character the drag ends on, and the highlight covers only the text that is copied
  (#217).
- Persistent MCP servers report socket timeouts and invalid proxy replies as single-line errors instead of Python
  tracebacks, apply caller timeouts on daemon requests, and no longer wait out the timeout on calls after a
  server closes standard output (#182).
- Undoing a turn that renamed a file only in case (`Foo.txt` to `foo.txt`) keeps the file when the project is on
  a drive that ignores case and the snapshots are not, as in WSL on `/mnt/c` (#425). Both names used to be
  removed; the content now stays, under the new name.
- A leftover `index.lock` in a session's snapshot store no longer turns `/undo` off for the rest of the session
  (#439). The lock is cleared, and undo comes back when a later checkpoint succeeds after a one-off failure.
- A persistent MCP server that crashed is started again on the next call, instead of staying unusable for as long
  as calls kept it active (#153).
- `send_reasoning` set in `~/.freehand/config.json` reaches new sessions (#392). The setting was dropped when a
  session was created, so earlier reasoning was resent only for the hosts and models Freehand knows.

## [0.1.4] - 2026-12-08

### Added
- `freehand acp` runs Freehand inside an editor or another client that speaks the Agent Client Protocol v1 (#67).
  It streams replies and tool output, cancels a running turn, loads earlier sessions, and gives each session the
  MCP servers its client supplies. It uses the same sign-in, settings and sessions as the terminal and browser
  interfaces; see `docs/acp.md`.
- The browser's image preview steps through the images shown together: the images of one reply, the attachments
  of one message, or the images waiting in the composer. Use the arrows at the sides or the Left and Right keys;
  a counter shows the position. While an image is zoomed past the window the arrow keys still pan it.
- On a touch screen, swiping left or right in the image preview steps to the next or previous image. A zoomed
  image still pans under one finger.

### Security
- `freehand web` no longer keeps its token in a cookie (#286). Cookies are shared by every port of a host, so any
  other server on `127.0.0.1` (a dev server, Jupyter) received the token and could use it to run commands as you.
  The page now keeps the token in its own storage and sends it in a header; images, PDF previews and the event
  stream use a short-lived, read-only ticket instead.
- `freehand doctor` shows `***` in place of the user name and password of a proxy address (#271). It printed
  `HTTPS_PROXY` and the other proxy variables as they were set, so the credentials ended up in output that is
  often pasted into an issue.

### Fixed
- In the desktop app, a session with MCP servers is told a command that reaches them. The command it was given
  ended in `-m freehand`, which the app's own program refuses (#315).
- `freehand models`, `freehand models --sync` and signing in work behind gateways that refuse urllib's default
  `User-Agent` (#364): those requests, and the reasoning check of `freehand check`, now identify themselves as
  Freehand the way model requests already did. Before, the model list could fail with HTTP 403 (Cloudflare error
  1010) on an endpoint that chatted fine.
- The desktop app quits when its window is closed after a notice card has been shown (#317). The hidden notice
  window used to keep the app running with nothing on screen, so starting Freehand again did nothing until the
  leftover process was ended by hand.
- Math in the browser interface covers much more of what models write (#376). Short formulas such as `$f(x)$`,
  `$O(n)$`, `$-x$` and `$0$` are set as math; `|` and `\|` inside table math no longer split the cell or turn a
  norm into an absolute value; display math works inside list items, before punctuation and as a bare
  `\begin{equation}`. `\left|` is no longer drawn as a double bar, `\\[6pt]`, `\sqrt[a[0]]{x}`, `\mathbb{1}`
  and `$...$` inside `\text{}` no longer print stray source, and `aligned` right-aligns its left column. Newly set:
  `\lvert`/`\lVert`, `f'^2`, `\tag`, `\not`, `\boxed`, `\xrightarrow`, `\cfrac`, `dcases`, `multline`,
  `eqnarray`, `array` rules, a wide `\widehat`/`\overline`/`\overrightarrow` and the common arrows and relations
  that were missing.
- A session on an Anthropic-compatible endpoint (DeepSeek and others) no longer fails with HTTP 400 on every
  request after the model runs several commands in one step. The results of parallel tool calls now go out in
  one message, and a session already stuck this way continues once you upgrade (#298).
- A second Freehand process on a session another process is running leaves the session files untouched instead of
  writing an empty transcript; a failed start no longer saves state it never loaded (#287).
- Undo and rewind no longer overwrite changes you made after the agent's turn. They take back only the lines the
  agent changed and keep yours, also when you edited a file between two of the turns being rewound (#197). Where you
  changed the same lines, nothing is restored until you choose **Revert anyway**, and **Put them back** (the next
  `/undo` in the terminal) restores your version afterwards. The terminal now records each turn's end as the browser
  does, so it gets the same protection.
- The Linux desktop app (AppImage) finds the system CA file on distributions that keep it outside `/usr/lib/ssl`,
  such as Arch-based Omarchy, so ChatGPT sign-in no longer fails with `CERTIFICATE_VERIFY_FAILED`. Certificate
  checks stay on, and `SSL_CERT_FILE` or `SSL_CERT_DIR` still take precedence (#277).
- `freehand login copilot`, `/login` and the browser's GitHub Copilot sign-in could never finish: GitHub accepted the
  device code and Freehand then reported a keychain problem. Freehand runs the Copilot runtime with its system
  keychain turned off, so sign-in now asks first whether the GitHub sign-in may be kept in a file under
  `$FREEHAND_HOME/copilot-sdk` (`--allow-plaintext` answers in advance), and the documentation no longer says the
  keychain is used. A device code that expires before it is authorized is now reported as such (#344).
- The browser interface previews, opens and downloads files a reply mentions when they are in another registered
  worktree of the session's repository (#227).
- A skill whose `SKILL.md` sets `disable-model-invocation: true` is no longer listed to the model; it remains a
  slash command (#190).
- A context overflow that a server reports as HTTP 500 or as an error inside the stream (Apple's `fm serve`, for
  one) ends the turn once as a full context instead of being retried (#205).
- `mistral-medium-3.5` at Mistral's API accepts the reasoning efforts the service supports, `none` and `high`, and
  refuses the others before a session starts (#266).
- DeepSeek v4 models hosted by Mistral no longer fail on a `thinking` field that Mistral rejects; they use
  Mistral's `reasoning_effort` (#267).

## [0.1.3] - 2026-12-06

### Added
- ChatGPT plan limits appear in Settings → Usage and on the sidebar's service label when the Codex CLI is installed
  and signed in. Limits come from the account signed in to Codex; installing that CLI from Settings requires
  confirmation. Usage opens on the service in use and distinguishes plan-covered usage from money spent (#166).
- On the new-session page the model picker groups the other connections' models under their connection
  names; picking one makes that connection the default and uses the model for the new conversation, as Settings'
  "Make default" does. Existing conversations keep their own connection's picker. In the browser's model pickers,
  typing a model's full ID now highlights that model instead of the first match (#46).
- A connection can keep its own model list: in Settings → Models, tick the models to offer (discovered names plus
  ones typed by hand) and save. The composer's picker and the terminal's `/model` then offer exactly that list
  without asking the service; removing it goes back to live discovery (#93).
- Amazon Bedrock is a service preset: `freehand login bedrock` reaches Claude and `freehand login bedrock-openai`
  reaches Bedrock's OpenAI-compatible models (such as gpt-oss) with one Bedrock API key, in the region asked for at
  sign-in (`--region`, or `AWS_REGION`). The browser's Models settings ask for the region too.
- Azure is a service preset: `freehand login azure` reaches Azure OpenAI (Responses) and `freehand login
  azure-claude` reaches Claude in Microsoft Foundry, each with an API key, the resource's name (`--resource`) and
  the deployment the model is called by (`--deployment`), also asked for in the browser's Models settings.
- Google Vertex AI is a service preset: `freehand login vertex` reaches Gemini and `freehand login vertex-claude`
  reaches Claude in the project named (`--project`, or `GOOGLE_CLOUD_PROJECT`), signed with the Google Cloud sign-in
  (`gcloud auth application-default login`) instead of a key. It needs the optional `freehand-ai[vertex]`.

### Changed
- Reasoning effort offers only the levels a model takes at its service, as the models.dev catalog lists them:
  three for Kimi K3 or GLM-5.3, Off and On for a model that can only turn thinking on or off, none for one whose
  effort is fixed. Models it does not list keep every level. A model that does not take the effort set gets the
  nearest level, and Freehand says so. Off (`--effort none`) turns thinking off where the model allows it.
- Go anywhere (⌘K) shows, under a session's title, the line of the conversation a search found, with the words
  marked, so sessions with similar titles can be told apart.
- The sidebar's search marks the words found in a session's matching line and keeps them in view in a long line,
  instead of leaving them behind the ellipsis.

### Fixed
- Session listings and forks accept wrapped and bare-list transcripts. Malformed transcript entries, non-string
  text parts and context-only messages no longer crash untitled-session fallback titles or hide other sessions (#192).
- Session metadata, messages and titles are saved atomically. Moving a session to Trash holds its lock throughout
  the move; garbage collection keeps traces for restorable Trash entries and respects retention for snapshots whose
  project folders are missing, including temporarily unmounted drives (#165).
- Undo stays available when a project contains a nested Git repository with no commit yet, without removing the
  protection against overwriting nested repositories during a restore (#168).
- Chat Completions sends tool results as strings without rewriting the transcript, avoiding HTTP 422 rejections
  from gateways that require string tool content (#99).
- MiniMax M4 receives supported reasoning efforts on its direct Chat Completions endpoints, without sending
  unsupported Off/None settings or changing gateway routing (#181).
- MiniMax-M3.1-Flash gets the reasoning effort chosen instead of always thinking at the service's default (max).
- GLM-5.4 and GLM-5.2 (Z.ai, Zhipu) get the reasoning effort chosen, as GLM-5.3 already did, instead of always
  thinking at the service's default.
- The browser's @ file suggestions list and find files with non-ASCII, quote or backslash characters by their real
  names instead of Git's escaped form.
- The browser's model picker keeps Recent and Favorites per connection: a model picked or starred on one
  connection no longer shows as recent or starred on another that lists the same model ID. Lists kept before
  still show on every connection until that connection's own list changes. Where the new-session picker lists
  other connections too, the default connection's models are named for it like every other group, and each group
  puts that connection's favorites, then its recent models, first.
- WebSocket HTTP proxy tunnels bracket IPv6 destination addresses correctly in CONNECT requests.
- MCP ignores non-object JSON diagnostics on standard output while continuing to read valid protocol replies.
- MCP tool discovery reports cyclic or incomplete pagination instead of returning duplicate or truncated tool lists.
- Persistent MCP servers use the short socket path when a Unicode home directory exceeds the Unix byte limit.
- Markdown exports close interrupted command blocks so later messages and usage totals remain readable.
- Malformed session or runtime metadata no longer prevents other saved conversations from being listed.
- Integrated terminals release both PTY descriptors if terminal setup fails before the shell starts.
- MCP reports a transport error when a server closes standard output while its process remains alive.
- Browser pull request links preserve branch names containing URL-special characters such as `#` and `%`.
- Saving a session image preserves existing attachments when earlier image files have been removed.
- Git file completion preserves filenames containing quotes, backslashes, tabs, and newlines.
- MCP HTTP calls return completed results and errors without waiting for an event stream to close.
- Headless runs (`freehand -p`, also with `-c` and `--resume`) expand slash commands that are messages
  (your own, the project's in a trusted folder, skills, `/init`, `/review`) as the terminal and web interfaces
  do, instead of sending the model the literal `/name` (#120).
- A hook that starts a background process is no longer treated as timed out: such a `pre_bash` hook no longer refuses
  the command, and other hooks no longer hold up the session for their timeout (#151).

## [0.1.2] - 2026-12-04

### Added
- HTML files render in an isolated local preview with relative assets and a source toggle. File menus offer explicit
  browser/editor actions by type, plus download, copy path, and Finder reveal on macOS.
- Experimental GitHub Copilot sign-in and model support through the optional official SDK, with device-code login
  in the terminal and browser, while Freehand retains its tool loop and editable transcript (#36).
- Custom connections pre-fill model limits from an offline, bundled models.dev catalog when choosing or typing a
  model ID. Automatic limits are saved per model; manual overrides stay intact. `freehand models --sync` also
  refreshes output limits and capabilities (#47).
- Linux x86_64 RPM desktop packages for installation with dnf on Fedora, built and published alongside AppImage and deb.
- Optional Responses processing tiers in Settings → Models, with connection defaults and per-model overrides;
  explicitly selected tiers are forwarded unchanged, while an unset tier leaves requests unchanged (#32).

### Upgrade notes
- Desktop users on 0.1.0 or 0.1.1 must install 0.1.2 manually once. Updating the standalone CLI does not update
  the desktop application or its bundled CLI. Unsigned macOS previews require manual installation.

### Fixed
- Fresh installations keep the Anthropic SDK on the supported 1.x line so API-key authentication retains
  the `x-api-key` header required by compatible endpoints.
- Chat Completions normalizes malformed and alternate image blocks on send without rewriting the transcript;
  unusable images become text notes, and explicit 422 content-schema rejections can restore a pending edit (#70).
- OpenAI-compatible Chat and Responses HTTP requests identify themselves as `freehand/<version>` instead of
  Python urllib, avoiding User-Agent-based rejections by gateways such as Cloudflare (#85).
- Undo and file restores check the full restore plan before touching files, refusing to remove or overwrite nested
  Git repositories and keeping checkpoints. Terminal and browser messages explain the blocked path, rewind previews
  disable unsafe file restores, and unrelated files can still be restored individually (#59).
- Web and desktop branch pickers show every local branch in a scrollable, searchable list, including older branches
  such as `main`, for both switching branches and choosing a new worktree base.
- Model discovery in the CLI and terminal/web pickers uses safe error messages instead of raw service responses;
  CLI discovery requests use a short timeout, while a ChatGPT sign-in refresh keeps its normal one so that a slow
  refresh is not cut short by the model-list timeout (#43, #97).
- Terminal image attachments in WSL accept Windows drive and UNC paths from drag-and-drop or pasted text,
  preserving literal backslashes and using `wslpath` for mount translation.
- Saving a new connection or changing its endpoint or credentials checks its model list in the background,
  with a short timeout, safe error details and a retryable inline result; failed checks never undo the save (#44).
- Restore the previous transcript without retrying when a gateway rejects an edit for mismatched tool calls and
  results inside a successful HTTP response.
- Anthropic sessions convert path-based image blocks to API-ready images on send, including inside tool results;
  unreadable or unsupported files become text notes without rewriting the transcript. Image recovery also handles 422.
- `max_turns` applies per run or user message instead of across the whole session, so long-running headless sessions
  can keep resuming without exhausting a lifetime limit. Session turn numbers and usage totals stay cumulative (#37).
- Web and desktop model pickers filter recent and favorite models by the conversation's connection. Switching
  connections clears stale model lists and unsent model picks without changing existing conversations' endpoints.
- The macOS desktop app uses the system CA file by default, so OpenRouter model lists and ChatGPT sign-in no longer
  require a Homebrew certificate file (#69).
- The READMEs list the deb and rpm Linux installers next to the AppImage, matching what releases publish.
- Desktop updates explicitly discover preview/stable releases, retain postponed downloads, and validate macOS updates
  before stopping the local service. Unsigned Mac previews offer the matching official installer instead.
- Desktop publishing joins all native builds into one verified release draft with both Mac architectures in the update
  manifest, Linux AppImage/deb/RPM entries and desktop checksums, without overwriting existing releases.
- After a desktop update, a busy older background service is replaced automatically once idle, preserving drafts
  and the selected conversation instead of silently continuing to run the old build (#45).
- Make `freehand gc` clean up sessions by time spent in Trash. Legacy entries use their modification time (#116).
- Copilot's Auto model and models without reasoning-effort support no longer fail when a reasoning level is set.
- Copilot streaming now marks completed output items, so the live connectivity check recognizes successful turns.
- Copilot tool turns no longer intermittently fail in the terminal after a successful response when the SDK's
  one-turn limit notification arrives before Freehand finishes handing off the tools (#86).

### Documentation
- Credit pi-mono (MIT, Earendil Inc.) for the context compaction that `src/freehand/runtime/compaction.py` adapts from
  it, in `THIRD_PARTY_NOTICES.md` and the file header.
- The READMEs now say that automatic compaction is optional and off by default, and how to turn it on.

## [0.1.1] - 2026-12-03

### Added
- README translations in Japanese, Korean, French and Spanish, next to the existing Simplified Chinese one. The English
  README remains the reference.
- PyPI package `freehand-ai` installation instructions and badge in the READMEs.

### Changed
- Fake API servers used by offline tests close promptly instead of waiting for the default half-second server poll.
- CI separates cross-platform core tests from sharded browser tests, gives documentation-only changes a quick path,
  reports one required result, and avoids rerunning the full suite during desktop packaging.

### Fixed
- Linux deb packaging supplies the required project homepage and maintainer metadata.
- Updating the background server tolerates an incomplete HTTP response from the exiting older process.
- Office attachments (`.docx`, `.xlsx`, `.pptx`) are no longer mistaken for text files; the desktop app sends their
  local file references. Failed or unsupported attachments stay visible and must be removed or reattached before
  sending.
- macOS CI preserves Chrome's application bundle and verifies renderer startup before running browser tests.
- CI routes imported and renamed browser fixtures to jobs with Chrome and math fonts, and diagnoses stalled tests.
- Terminal `/theme auto` follows appearance notifications where supported, and running it again rechecks the background.
  Theme changes repaint the conversation without losing the input draft or scroll position.
- Web settings now apply notification preference updates as soon as saving completes, even if Settings is closed before
  the request finishes.

## [0.1.0] - 2026-12-01

The first public release.

### Added
- An agent harness that leaves the decisions to the model: a runtime description of about 200 words, one `bash` tool
  whose timeout the model sets, and a transcript (`transcript.json`) the model edits to manage its own context. The
  model sees its context size, tokens, cost and elapsed time after every turn.
- Providers: ChatGPT sign-in (Plus or Pro), OpenAI, Anthropic, and OpenAI-compatible services and gateways, with
  presets for OpenRouter, Gemini, DeepSeek, Kimi, Qwen, Z.ai, MiniMax, xAI, Groq and Mistral; `freehand check` tests
  any of them.
- A terminal interface: streaming Markdown, interrupt and steering, sessions and resume, per-turn undo, model
  switching, cost and context display, and HTML export.
- Headless runs (`freehand -p`) with activity on stderr and the final summary on stdout.
- `freehand web`: the same sessions in a browser, with a workbench for files, changes, Git, worktrees, a terminal,
  bundled model brand icons, streamed reply images, and a web preview.
- A beta desktop app (Electron, identifier `com.microsoft.freehand`) around the browser interface, built from source
  (macOS Apple Silicon/Intel and Linux x64; Node 22.12 or later; native Windows coming soon).
- Skills, your own slash commands, `freehand mcp` for MCP servers reached from bash, and a `pre_bash` hook that can
  refuse a command.
- Folder trust: `AGENTS.md`, `CLAUDE.md` and project skills are loaded only in a folder you have trusted.
- Progress updates (on by default in interactive sessions, off in headless runs), optional fixed-threshold context
  compaction and optional next-question suggestions (off by default).
- Installation from GitHub source via `install.sh` and `freehand update` while PyPI publication is pending.
- English and Simplified Chinese READMEs (`README.md`, `README.zh-CN.md`) and third-party license notices
  (`THIRD_PARTY_NOTICES.md`).

### Security
- Freehand has no sandbox and no approval prompt: commands run with your permissions. See the
  [security model](docs/security.md), and [docs/container.md](docs/container.md) to run it in a container.
- Shared macOS/Linux tests, browser tests, Python 3.9 runtime checks, install checks, pinned workflow actions and
  desktop dependency audits gate PyPI and desktop releases.
