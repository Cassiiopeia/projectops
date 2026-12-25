// Checks that what the installed workflows call is really in the installed scripts: the file, the command,
// the options, and the names one script imports from another. Text only, no script is run.
import { join } from "node:path";
import { existsSync, readFileSync, readdirSync } from "node:fs";

const SCRIPTS_DIR = ".github/scripts";
const WORKFLOWS_DIR = ".github/workflows";
// `.github/scripts/x.py` or `$SCRIPTS_DIR/x.py`, then the arguments up to the end of the command
const SCRIPT_CALL = /(?:\.github\/scripts|SCRIPTS_DIR\}?)\/([\w/]+\.(?:py|sh))["']?([^|;&><)`\n]*)/g;
const LOCAL_IMPORT = /^[ \t]*from[ \t]+([\w.]+)[ \t]+import[ \t]+(\([^)]*\)|[^\n]+)/gm;

const read = (path) => readFileSync(path, "utf8").replace(/\r\n/g, "\n");

// Script file a `from x import` refers to, next to the importer or at the scripts root
function moduleFile(scriptsRoot, importer, moduleName) {
  const relative = `${moduleName.replace(/\./g, "/")}.py`;
  const beside = join(importer.split("/").slice(0, -1).join("/"), relative);
  return [beside, relative].find((candidate) => existsSync(join(scriptsRoot, candidate))) || null;
}

// A script and every local script it loads: { texts, missingNames: [{ script, detail }] }
function loadScript(scriptsRoot, script) {
  const texts = [];
  const missingNames = [];
  const queue = [script];
  // A .sh shim hands its arguments to the .py of the same name
  if (script.endsWith(".sh") && existsSync(join(scriptsRoot, script.replace(/\.sh$/, ".py")))) queue.push(script.replace(/\.sh$/, ".py"));
  const seen = new Set();
  while (queue.length) {
    const current = queue.shift();
    if (seen.has(current)) continue;
    seen.add(current);
    const text = read(join(scriptsRoot, current));
    texts.push(text);
    if (!current.endsWith(".py")) continue;
    for (const [, moduleName, names] of text.matchAll(LOCAL_IMPORT)) {
      const source = moduleFile(scriptsRoot, current, moduleName);
      if (!source) continue;
      queue.push(source);
      const sourceText = read(join(scriptsRoot, source));
      for (const entry of names.replace(/#[^\n]*/g, "").replace(/[()]/g, "").split(",")) {
        const name = entry.trim().split(/\s+/)[0];
        if (!/^\w+$/.test(name)) continue;
        const isDefined = new RegExp(`^\\s*(?:def|class)\\s+${name}\\b|^${name}\\s*[:=,]|import[^\\n]*\\b${name}\\b|^\\s+${name},?$`, "m").test(sourceText);
        if (!isDefined) missingNames.push({ script: current, detail: `${name} (from ${source})` });
      }
    }
  }
  return { texts, missingNames };
}

const hasLiteral = (texts, value) => texts.some((text) => text.includes(`"${value}"`) || text.includes(`'${value}'`));

// Check after an install, recorded in the run log
export function reportScriptCalls(targetRoot, trace = null) {
  const problems = checkScriptCalls(targetRoot);
  trace?.event("verify", "script-calls", "", { problems: problems.length });
  for (const problem of problems) trace?.event("verify", "script-call", problem.workflow, problem);
  return problems;
}

/**
 * Installed workflows vs installed scripts > [{ workflow, line, script, kind, detail }]
 * kind: missing-script, unknown-command, unknown-option, missing-name
 */
export function checkScriptCalls(targetRoot = ".") {
  const workflowsDir = join(targetRoot, WORKFLOWS_DIR);
  const scriptsRoot = join(targetRoot, SCRIPTS_DIR);
  if (!existsSync(workflowsDir)) return [];
  const problems = new Map(); // one entry per workflow, script and detail
  const scripts = new Map();
  for (const workflow of readdirSync(workflowsDir).filter((name) => /\.ya?ml$/.test(name)).sort()) {
    // Backslash continuations joined, line numbers kept; comment lines are not calls
    const lines = read(join(workflowsDir, workflow)).split("\n");
    for (let index = 0; index < lines.length; index++) {
      const line = index + 1;
      let command = lines[index];
      if (/^\s*#/.test(command)) continue;
      while (command.endsWith("\\") && index + 1 < lines.length) command = `${command.slice(0, -1)} ${lines[++index].trim()}`;
      for (const [, script, tail] of command.matchAll(SCRIPT_CALL)) {
        const report = (kind, detail, file = script) => problems.set(`${workflow}|${file}|${detail}`, { workflow, line, script: file, kind, detail });
        // Only a run is checked: a path in a list or a test (`[ -f ... ]`) is not
        const isRun = /(python3?|bash|sh)\s+(-\S+\s+)*["']?[^\s"']*$|(^|run:|&&|\$\()\s*["']?(\.\/)?$/.test(command.slice(0, command.indexOf(script)).replace(/["']?(?:\.github\/scripts|\$\{?\w*SCRIPTS_DIR\}?)\/$/, ""));
        if (!existsSync(join(scriptsRoot, script))) {
          if (isRun) report("missing-script", script);
          continue;
        }
        if (!isRun) continue;
        if (!scripts.has(script)) scripts.set(script, loadScript(scriptsRoot, script));
        const { texts, missingNames } = scripts.get(script);
        for (const missing of missingNames) report("missing-name", missing.detail, missing.script);
        const argumentsText = tail.replace(/\s#.*$/, "").replace(/(["'])(?:(?!\1).)*\1/g, " VALUE ");
        const words = argumentsText.trim().split(/\s+/).filter(Boolean);
        const hasSubcommands = texts.some((text) => text.includes(".add_parser("));
        if (hasSubcommands && /^[a-z][a-z0-9_-]*$/.test(words[0] || "") && !hasLiteral(texts, words[0])) report("unknown-command", words[0]);
        for (const word of words) {
          const option = word.match(/^--[a-z][\w-]*/)?.[0];
          if (option && option !== "--help" && !hasLiteral(texts, option)) report("unknown-option", option);
        }
      }
    }
  }
  return [...problems.values()];
}
