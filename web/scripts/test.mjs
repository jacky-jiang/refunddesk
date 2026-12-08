import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { spawnSync } from "node:child_process";
const build = mkdtempSync(join(tmpdir(), "refunddesk-web-tests-"));
try {
  const compile = spawnSync(
    process.execPath,
    [
      "node_modules/typescript/bin/tsc",
      "--outDir",
      build,
      "--module",
      "commonjs",
      "--moduleResolution",
      "node",
      "--target",
      "ES2022",
      "--strict",
      "--skipLibCheck",
      "src/features/accounts/service.ts",
      "src/features/refunds/service.ts",
    ],
    { stdio: "inherit" },
  );
  if (compile.status !== 0) process.exitCode = compile.status || 1;
  else {
    writeFileSync(join(build, "package.json"), '{"type":"commonjs"}');
    const result = spawnSync(
      process.execPath,
      ["--test", "tests/services.test.cjs", "tests/architecture.test.cjs"],
      { stdio: "inherit", env: { ...process.env, WEB_TEST_BUILD: build } },
    );
    process.exitCode = result.status === 0 ? 0 : result.status || 1;
  }
} finally {
  rmSync(build, { recursive: true, force: true });
}
