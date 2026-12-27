// npm runs scripts through cmd.exe on Windows, where VAR=value command is not valid syntax.
const { spawnSync } = require("node:child_process");
const result = spawnSync(require("electron"), ["."], {
  env: { ...process.env, FREEHAND_DESKTOP_SMOKE: "1" }, stdio: "inherit", timeout: 90000,
});
if (result.error) throw result.error;
process.exitCode = result.status ?? 1;
