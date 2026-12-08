const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");
const root = path.resolve("src");
function files(dir) {
  return fs
    .readdirSync(dir, { withFileTypes: true })
    .flatMap((e) =>
      e.isDirectory()
        ? files(path.join(dir, e.name))
        : [path.join(dir, e.name)],
    );
}
test("依赖只能向下，跨 feature 仅访问公开入口，组件不直接请求 API", () => {
  const violations = [];
  const rank = { app: 3, pages: 2, features: 1, shared: 0, styles: 0 };
  for (const file of files(root).filter((f) => /\.tsx?$/.test(f))) {
    const rel = path.relative(root, file).split(path.sep);
    const source = ts.createSourceFile(
      file,
      fs.readFileSync(file, "utf8"),
      ts.ScriptTarget.Latest,
      true,
    );
    function inspect(node) {
      if (
        (ts.isImportDeclaration(node) || ts.isExportDeclaration(node)) &&
        node.moduleSpecifier
      ) {
        const spec = node.moduleSpecifier.text;
        if (spec.startsWith(".")) {
          const target = path
            .relative(root, path.resolve(path.dirname(file), spec))
            .split(path.sep);
          if (rank[target[0]] > rank[rel[0]])
            violations.push(`${file}: upward import ${spec}`);
          if (
            target[0] === "features" &&
            (rel[0] !== "features" || rel[1] !== target[1]) &&
            target.length > 2 &&
            target[2] !== "index"
          )
            violations.push(`${file}: private feature import ${spec}`);
          if (file.endsWith(".tsx") && spec.includes("/api/")) {
            const bindings = node.importClause?.namedBindings;
            if (
              !bindings ||
              !ts.isNamedImports(bindings) ||
              bindings.elements.some((e) => e.name.text !== "ApiError")
            )
              violations.push(`${file}: UI imports transport`);
          }
        }
      }
      if (
        file.endsWith(".tsx") &&
        ts.isCallExpression(node) &&
        ["fetch", "api"].includes(node.expression.getText(source))
      )
        violations.push(`${file}: UI calls transport`);
      ts.forEachChild(node, inspect);
    }
    inspect(source);
  }
  assert.deepEqual(violations, []);
});
