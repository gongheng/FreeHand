// Exercise the builder's actual consumers: dependency overrides must preserve the packaging APIs.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");
const root = path.resolve(__dirname, "..", "desktop");
const desktopRequire = createRequire(path.join(root, "package.json"));
const builderRequire = createRequire(desktopRequire.resolve("app-builder-lib"));
const universalRequire = createRequire(builderRequire.resolve("@electron/universal"));
const { FileMatcher } = builderRequire("./fileMatcher");
const config = desktopRequire("./package.json");

// plist 5 is ESM, but all three macOS packaging tools still load it with require().
const signingRequire = createRequire(builderRequire.resolve("@electron/osx-sign"));
const entitlements = fs.readFileSync(path.join(root, config.build.mac.entitlements), "utf8");
for (const load of [builderRequire, universalRequire, signingRequire]) {
  const plist = load("plist");
  const parsed = plist.parse(entitlements);
  assert.equal(parsed["com.apple.security.cs.allow-jit"], true);
  assert.deepEqual(plist.parse(plist.build(parsed)), parsed);
}

const files = new FileMatcher(root, "/unused-output", (value) => value, config.build.files).createFilter();
const stat = { isDirectory: () => false };
for (const name of config.build.files) {
  assert.equal(files(path.join(root, name), stat), true, `Missing packaged file: ${name}`);
}
for (const name of [".env", "README.md", "package-lock.json", "node_modules/electron/index.js"]) {
  assert.equal(files(path.join(root, name), stat), false, `Unexpected packaged file: ${name}`);
}
const resources = new FileMatcher(root, "/unused-output", (value) => value,
  ["**/*", "!**/*.tmp"]).createFilter();
assert.equal(resources(path.join(root, "runtime/.hidden/data.json"), stat), true);
assert.equal(resources(path.join(root, "runtime/with spaces/freehand"), stat), true);
assert.equal(resources(path.join(root, "runtime/ignored.tmp"), stat), false);
for (const load of [builderRequire, universalRequire]) {
  const { minimatch, Minimatch } = load("minimatch");
  assert.equal(minimatch("Frameworks/example.node", "*.node", { matchBase: true }), true);
  assert.equal(minimatch("Frameworks/example.dylib", "*.node", { matchBase: true }), false);
  assert.equal(new Minimatch("**/*", { dot: true }).match("nested/.hidden"), true);
}
const spawn = desktopRequire("cross-spawn");
const child = spawn.sync(process.execPath, ["-e", "process.stdout.write(process.argv[1])", "literal a & b"],
  { encoding: "utf8" });
assert.equal(child.status, 0, child.stderr);
assert.equal(child.stdout, "literal a & b");
async function validateLinuxPackageMetadata() {
  const { AppInfo } = builderRequire("./appInfo");
  const FpmTarget = builderRequire("./targets/FpmTarget").default;
  const { validateConfiguration } = builderRequire("./util/config/config");
  await validateConfiguration(config.build);
  const info = { metadata: config, config: config.build };
  for (const name of ["deb", "rpm"]) {
    assert.ok(config.build.linux.target.includes(name));
    const target = Object.create(FpmTarget.prototype);
    target.packager = { info, appInfo: new AppInfo(info) };
    target.options = { ...config.build.linux, ...config.build[name] };
    // Exercise the FPM metadata gate before downloading or building either installer format.
    assert.deepEqual(await target.checkOptions(), {
      name: config.name,
      maintainer: config.author,
      vendor: config.author,
      url: "https://github.com/microsoft/FreeHand",
    });
  }
}
validateLinuxPackageMetadata().then(() => {
  console.log("Desktop build dependency contracts passed.");
}).catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
