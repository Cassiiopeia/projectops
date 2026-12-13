"""Print the result tables and audit every transcript of one or more bench folders.

usage: python analyze.py BENCH_DIR [BENCH_DIR ...]

The audit lists commands that would make a run unfair: calling the fixture server directly, reading the fixture
source, or using the other tool.
"""
import json
import re
import statistics
import sys
from pathlib import Path

SUSPICIOUS = {
    "fixture source": re.compile(r"fixture\.(py|html)|projectops-bench[\\/]+docs|browser-tool-benchmark"),
    "direct server call": re.compile(r"\b(curl|wget|Invoke-RestMethod|Invoke-WebRequest|urllib|requests\.(get|post))\b[^\n]*(127\.0\.0\.1|localhost)"),
    "other tool": re.compile(r"harness[\\/]+linkedin"),
}


def tool_calls(transcript: Path):
    for line in transcript.read_text(encoding="utf-8").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        content = (event.get("message") or {}).get("content")
        for block in content if isinstance(content, list) else []:
            if block.get("type") == "tool_use":
                yield block["name"], json.dumps(block.get("input"), ensure_ascii=False)


def audit(folder: Path, record: dict) -> list:
    findings = []
    for name, text in tool_calls(folder / f"{record['run']}.jsonl"):
        if record["tool"] == "launch" and name.startswith("mcp__"):
            findings.append(f"used {name}")
        if record["tool"] == "chrome" and "launch_cli" in text:
            findings.append("used launch_cli")
        findings += [f"{label}: {text[:200]}" for label, pattern in SUSPICIOUS.items() if pattern.search(text)]
    return findings


def main():
    for folder in (Path(argument) for argument in sys.argv[1:]):
        records = [json.loads(line) for line in (folder / "results.jsonl").read_text(encoding="utf-8").splitlines()]
        print(f"\n## {folder.name}\n")
        print("| run | code | passed | wall s | model s | tool calls | error results | same call twice | new tokens | cost $ | memory files before |")
        print("|---|---|---|---|---|---|---|---|---|---|---|")
        for r in records:
            print(f"| {r['run']} | {r.get('launch_code', '')} | {r['passed']} | {r['wall_s']} | {r['api_s']} | "
                  f"{r['tool_calls']} | {r['error_results']} | {r['identical_repeats']} | {r['tokens_new']} | "
                  f"{r['cost_usd']} | {len(r['memory_before'])} |")
        print("\n| tool | task | runs | passed | median wall s | min | max |")
        print("|---|---|---|---|---|---|---|")
        for tool, task in sorted({(r["tool"], r["task"]) for r in records}):
            group = [r for r in records if (r["tool"], r["task"]) == (tool, task)]
            walls = [r["wall_s"] for r in group]
            print(f"| {tool} | {task} | {len(group)} | {sum(r['passed'] for r in group)} | "
                  f"{statistics.median(walls):.1f} | {min(walls)} | {max(walls)} |")
        print("\nAudit:")
        findings = [(r["run"], found) for r in records for found in audit(folder, r)]
        for run, found in findings:
            print(f"- {run}: {found}")
        if not findings:
            print("- no run touched the fixture source, the fixture server or the other tool")


if __name__ == "__main__":
    main()
