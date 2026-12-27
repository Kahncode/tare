// tare's ESLint run over a TypeScript or JavaScript project, with tare's own config and never the project's.
//
// node eslint_metrics.cjs <node_modules folder> <project folder> < files.json
//
// The node_modules folder holds the tools installed ahead (eslint, eslint-plugin-sonarjs, @typescript-eslint/parser):
// they load from there, not from the project. stdin is the JSON list of the files to read, relative to the project.
// stdout is one JSON object: each function's cognitive complexity (sonarjs; with its file, line and name) and
// cyclomatic complexity (ESLint's `complexity`), the `as` casts and non-null `!` assertions, and the files the parser could not read.
"use strict";

const fs = require("node:fs");
const path = require("node:path");
const { createRequire } = require("node:module");

const [modules, project] = process.argv.slice(2);
const load = createRequire(path.join(path.resolve(modules), "tare.cjs"));
const { ESLint } = load("eslint");
const sonarjs = load("eslint-plugin-sonarjs");
const parser = load("@typescript-eslint/parser");

const isConst = (node) =>
  node.typeAnnotation.type === "TSTypeReference" &&
  node.typeAnnotation.typeName.type === "Identifier" &&
  node.typeAnnotation.typeName.name === "const";

// The node a function is written as: a method's or a property's holds its name, which the function's own does not.
const written = (node) =>
  ["MethodDefinition", "Property", "PropertyDefinition"].includes(node.parent.type) && node.parent.value === node
    ? node.parent
    : node;

// A function's own name, else that of the method, property or variable it is the value of.
const nameOf = (node, source) => {
  const { parent } = node;
  let name = node.id;
  if (!name && written(node) === parent) {
    name = parent.key;
  } else if (!name && parent.type === "VariableDeclarator") {
    name = parent.id;
  } else if (!name && parent.type === "AssignmentExpression") {
    name = parent.left;
  }
  if (!name) {
    return "(anonymous)";
  }
  // an identifier's text would hold its type annotation
  return name.type === "Identifier" ? name.name : source.getText(name).replace(/\s+/g, " ");
};

// Rules that report each node they count: every function (its name as the message), every cast (`x as T`, `<T>x`;
// `as const` is no cast) and every non-null assertion.
const tare = {
  rules: {
    functions: {
      meta: { type: "suggestion", schema: [] },
      create: (context) => ({
        ":function": (node) => context.report({ loc: written(node).loc, message: nameOf(node, context.sourceCode) }),
      }),
    },
    casts: {
      meta: { type: "suggestion", schema: [] },
      create: (context) => {
        const cast = (node) => isConst(node) || context.report({ node, message: "cast" });
        return { TSAsExpression: cast, TSTypeAssertion: cast };
      },
    },
    "non-null": {
      meta: { type: "suggestion", schema: [] },
      create: (context) => ({ TSNonNullExpression: (node) => context.report({ node, message: "non-null" }) }),
    },
  },
};

const NUMBER = {
  "sonarjs/cognitive-complexity": /Complexity from (\d+) to/,
  complexity: /complexity of (\d+)/,
};

const before = (line, column, otherLine, otherColumn) =>
  line < otherLine || (line === otherLine && column <= otherColumn);

// The function a sonarjs message is about. It points at a token of it (its name, `function` or `=>`): the innermost
// function around that token, the last to start.
const functionAt = (functions, { line, column }) =>
  functions
    .filter((it) => before(it.line, it.column, line, column) && before(line, column, it.endLine, it.endColumn))
    .reduce((last, it) => (last && before(it.line, it.column, last.line, last.column) ? last : it), undefined);

async function main() {
  const files = JSON.parse(fs.readFileSync(0, "utf8"));
  const eslint = new ESLint({
    cwd: path.resolve(project),
    overrideConfigFile: true, // the project's eslint.config.* is never read
    allowInlineConfig: false, // its `eslint-disable` comments hide nothing from the count
    errorOnUnmatchedPattern: false,
    warnIgnored: false,
    overrideConfig: [
      {
        files: ["**/*.{ts,tsx,mts,cts,js,jsx,mjs,cjs}"],
        languageOptions: {
          parser,
          ecmaVersion: "latest",
          sourceType: "module",
          parserOptions: { ecmaFeatures: { jsx: true } }, // .js and .jsx; the parser decides from the extension for TS
        },
        linterOptions: { reportUnusedDisableDirectives: "off" },
        plugins: { sonarjs, tare },
        rules: {
          // a threshold of 0 reports every function with its complexity; one of 0 is reported by none
          "sonarjs/cognitive-complexity": ["error", 0],
          complexity: ["error", 0],
          "tare/functions": "error",
          "tare/casts": "error",
          "tare/non-null": "error",
        },
      },
    ],
  });
  const found = { files: 0, functions: 0, cognitive: [], cyclomatic: [], casts: 0, non_null: 0, unparsed: [] };
  const results = files.length ? await eslint.lintFiles(files) : [];
  for (const result of results) {
    found.files += 1;
    const file = path.relative(path.resolve(project), result.filePath).split(path.sep).join("/");
    const functions = result.messages.filter((message) => message.ruleId === "tare/functions");
    found.functions += functions.length;
    for (const message of result.messages) {
      if (message.fatal) {
        found.unparsed.push(file);
      } else if (message.ruleId === "tare/casts") {
        found.casts += 1;
      } else if (message.ruleId === "tare/non-null") {
        found.non_null += 1;
      } else if (message.ruleId in NUMBER) {
        const match = NUMBER[message.ruleId].exec(message.message);
        if (match && message.ruleId === "complexity") {
          found.cyclomatic.push(Number(match[1]));
        } else if (match) {
          const at = functionAt(functions, message);
          const name = at ? at.message : "(anonymous)";
          found.cognitive.push({ file, line: (at || message).line, name, value: Number(match[1]) });
        }
      }
    }
  }
  process.stdout.write(JSON.stringify(found));
}

main().catch((error) => {
  process.stderr.write(String(error && error.stack ? error.stack : error));
  process.exit(1);
});
