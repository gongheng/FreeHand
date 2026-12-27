// Build on each target OS/architecture. Never copy a developer's home, settings or credentials into the bundle.
// A Node script rather than a shell one: Windows has no sh outside Git Bash.
const { execFileSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const root = path.join(__dirname, "..", "..");
const run = (command, args, env = {}) => execFileSync(command, args,
  { cwd: root, stdio: "inherit", env: { ...process.env, ...env } });

run("uv", ["run", "--with", "pyinstaller", "pyinstaller", "--noconfirm", "--clean", "--onedir", "--name", "freehand",
  "--distpath", "desktop/runtime", "--workpath", "desktop/.pyinstaller", "--specpath", "desktop/.pyinstaller",
  "--collect-all", "freehand", "--collect-all", "anthropic", "--collect-all", "prompt_toolkit",
  "--collect-all", "rich", "--hidden-import", "freehand.terminal_child", "--hidden-import", "freehand.__main__",
  "desktop/bundle_entry.py"]);

// The bundle must start on its own, and with a home of its own: never the builder's settings.
const home = fs.mkdtempSync(path.join(os.tmpdir(), "freehand-bundle-"));
try {
  const name = process.platform === "win32" ? "freehand.exe" : "freehand";
  run(path.join(root, "desktop", "runtime", "freehand", name), ["--version"], { FREEHAND_HOME: home });
  if (process.platform === "linux") {
    run("uv", ["run", "python", "tests/check_linux_bundle.py", "desktop/runtime/freehand/freehand"]);
  }
} finally {
  fs.rmSync(home, { recursive: true, force: true });
}
