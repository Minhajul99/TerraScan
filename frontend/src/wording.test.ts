/**
 * Buildings and land are never called destroyed or damaged (spec §15.5). The API has the same
 * test. This reads every text of the app, whether or not another test shows it.
 */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import ts from "typescript";

const FORBIDDEN = /destroy|damaged|destruction/i;
const SOURCE = join(process.cwd(), "src");

function textsOf(path: string): string[] {
  const file = ts.createSourceFile(
    path,
    readFileSync(path, "utf8"),
    ts.ScriptTarget.Latest,
    false,
    path.endsWith("x") ? ts.ScriptKind.TSX : ts.ScriptKind.TS,
  );
  const texts: string[] = [];
  const visit = (node: ts.Node) => {
    if (ts.isStringLiteralLike(node) || ts.isJsxText(node) || ts.isTemplateLiteralToken(node)) {
      texts.push(node.text);
    }
    ts.forEachChild(node, visit);
  };
  visit(file);
  return texts;
}

test("no text of the app has a forbidden word", () => {
  const paths = readdirSync(SOURCE, { recursive: true, encoding: "utf8" }).filter(
    (path) => /\.tsx?$/.test(path) && !path.includes(".test."),
  );
  expect(paths.length).toBeGreaterThan(20);
  expect(readFileSync(join(process.cwd(), "privacy.html"), "utf8")).not.toMatch(FORBIDDEN);
  const wrong = paths.flatMap((path) =>
    textsOf(join(SOURCE, path))
      .filter((text) => FORBIDDEN.test(text))
      .map((text) => `${path}: ${text.trim()}`),
  );
  expect(wrong).toEqual([]);
});
