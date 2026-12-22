const { test } = require("node:test");
const assert = require("node:assert/strict");
const { spawnSync } = require("node:child_process");
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { DomainProtection } = require("../domain-protection");

test("the launcher rejects unsupported actions before starting a process", async () => {
  await assert.rejects(new DomainProtection().change("Unknown"), /Invalid domain/);
});

test("Windows launcher passes a quoted helper path and validated action",
  { skip: process.platform !== "win32" }, (t) => {
    const root = fs.mkdtempSync(path.join(os.tmpdir(), "ck user's folder "));
    t.after(() => fs.rmSync(root, { recursive: true, force: true }));
    const launcher = path.join(root, "launcher.ps1");
    const helper = path.join(root, "DomainProtection.ps1");
    fs.writeFileSync(helper, "throw 'The fixture must never run'");
    const source = fs.readFileSync(path.join(__dirname, "../windows/RequestDomainChange.ps1"), "utf8");
    assert.equal(source.match(/Start-Process/g)?.length, 1);
    const mock = [
      "function Test-Launch {",
      "  param($FilePath, $Verb, $WindowStyle, [switch]$Wait, [switch]$PassThru, $ArgumentList)",
      "  if ($Verb -ne 'RunAs' -or !$Wait -or !$PassThru) { throw 'Unexpected flags' }",
      "  [Console]::WriteLine($ArgumentList)",
      "  return @{ ExitCode = 0 }",
      "}",
    ].join("\n");
    const script = source.replace("Start-Process", "Test-Launch")
      .replace("$process = Test-Launch", mock + "\n$process = Test-Launch");
    fs.writeFileSync(launcher, script);
    const run = (mode) => spawnSync("powershell.exe", [
      "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", launcher, "-Mode", mode
    ], { windowsHide: true, encoding: "utf8" });
    for (const mode of ["Enable", "Update", "Disable"]) {
      const result = run(mode);
      assert.equal(result.status, 0, result.stderr);
      const args = result.stdout.trim().match(/^.*-File "([^"]+)" -Mode (\w+)$/m);
      assert.ok(args, "Expected a single quoted helper path and mode");
      assert.equal(args[2], mode);
      assert.equal(fs.realpathSync.native(args[1]), fs.realpathSync.native(helper));
    }
    assert.notEqual(run("Unknown").status, 0);
  });
