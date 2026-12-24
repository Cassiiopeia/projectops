"""Several runs on one computer (#1552): many writers with random kills, isolation of a portfolio run, old state taken over"""
import json
import os
import random
import subprocess
import sys
import threading
from pathlib import Path

import pytest

CLI = Path(__file__).resolve().parents[2] / "plugins/projectops-extras/skills/pro-orchestra/scripts/orchestra_cli.py"
RUN_COUNT = 4
WRITERS_PER_RUN = 5
ADDS_PER_WRITER = 50          # 4 x 5 x 50 = 1,000 changes
KILL_SHARE = 0.1


def environment(home: Path, agent: str) -> dict:
    """Own home and identity: no session id of the machine leaks in"""
    env = {key: value for key, value in os.environ.items()
           if not key.startswith(("CLAUDE_CODE", "CODEX_", "PI_", "PASEO_", "ORCA_"))}
    env.update(PROJECTOPS_HOME=str(home), PASEO_AGENT_ID=agent, PYTHONIOENCODING="utf-8")
    return env


def cli(home: Path, folder: Path, agent: str, *args) -> dict:
    done = subprocess.run([sys.executable, str(CLI), *args], cwd=folder, env=environment(home, agent),
                          capture_output=True, text=True, encoding="utf-8")
    return json.loads(done.stdout)


def repository(tmp_path: Path, name: str) -> Path:
    folder = tmp_path / name
    folder.mkdir()
    subprocess.run(["git", "init", "-q", str(folder)], check=True)
    subprocess.run(["git", "-C", str(folder), "remote", "add", "origin", f"https://example.invalid/demo/{name}.git"], check=True)
    return folder


def ledger_of(home: Path, project: str, run_id: str) -> dict:
    return json.loads((home / "work/orchestra" / project / "runs" / run_id / "ledger.json").read_text(encoding="utf-8"))


# Minutes of process spawning: run by the stress job of PROJECT-TEMPLATE-CI, not on every push
@pytest.mark.skipif(not os.environ.get("ORCHESTRA_STRESS"), reason="set ORCHESTRA_STRESS=1")
def test_parallel_writers_with_random_kills_lose_and_mix_nothing(tmp_path):
    home, folder = tmp_path / "home", repository(tmp_path, "stress")
    runs = [cli(home, folder, f"lead{number}", "init", "--new", "--agent-id", f"lead{number}", "--goal", f"run {number}") for number in range(RUN_COUNT)]
    acknowledged = [set() for _ in runs]

    def write(index: int, writer: int) -> None:
        dice = random.Random(index * 100 + writer)
        for count in range(ADDS_PER_WRITER):
            title = f"r{index}-w{writer}-{count}"
            process = subprocess.Popen(
                [sys.executable, str(CLI), "add", "--run", runs[index]["name"], "--title", title, "--kind", "implement",
                 "--scope", title], cwd=folder, env=environment(home, f"lead{index}"),
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
            if dice.random() < KILL_SHARE:
                try:
                    process.wait(timeout=dice.uniform(0.02, 0.4))
                except subprocess.TimeoutExpired:
                    process.kill()
            output, _ = process.communicate()
            if process.returncode == 0 and json.loads(output)["ok"]:
                acknowledged[index].add(title)

    writers = [threading.Thread(target=write, args=(index, writer))
               for index in range(RUN_COUNT) for writer in range(WRITERS_PER_RUN)]
    for thread in writers:
        thread.start()
    for thread in writers:
        thread.join()
    for index, run in enumerate(runs):
        tasks = ledger_of(home, "demo-stress", run["run_id"])["tasks"]   # a damaged file fails here
        titles = [task["title"] for task in tasks]
        assert acknowledged[index] <= set(titles), "an acknowledged change is gone"
        assert all(title.startswith(f"r{index}-") for title in titles), "a task of another run"
        assert len({task["id"] for task in tasks}) == len(tasks), "a task id used twice"
        print(f"run {index}: acked={len(acknowledged[index])} stored={len(tasks)}")


def test_two_project_leads_and_a_portfolio_lead_stay_apart(tmp_path):
    home, first, second = tmp_path / "home", repository(tmp_path, "a"), repository(tmp_path, "b")
    leads = {
        "a1": (first, cli(home, first, "a1", "init", "--agent-id", "a1", "--goal", "lead one")),
        "b1": (second, cli(home, second, "b1", "init", "--agent-id", "b1", "--goal", "lead two")),
        "pf": (first, cli(home, first, "pf", "init", "--agent-id", "pf", "--portfolio", f"{first},{second}", "--goal", "everything")),
    }
    assert leads["pf"][1]["name"] == "all-projects"
    for agent, (folder, run) in leads.items():
        cli(home, folder, agent, "add", "--run", run["name"], "--title", f"job of {agent}", "--kind", "implement", "--scope", agent)
    folder, run = leads["a1"]
    sent = cli(home, folder, "worker", "send", "--run", run["name"], "--from", "worker", "--to", "lead", "--kind", "question",
        "--task", "t1", "--text", "question of lead one")
    assert sent["ok"], sent
    cli(home, second, "b1", "stop", "--all", "--run", leads["b1"][1]["name"])
    for agent, (folder, run) in leads.items():
        status = cli(home, folder, agent, "status", "--all", "--run", run["name"])
        assert [task["title"] for task in status["tasks"]] == [f"job of {agent}"]
        messages = (home / "work/orchestra" / f"demo-{folder.name}" / "runs" / run["run_id"] / "messages.json")
        text = messages.read_text(encoding="utf-8") if messages.is_file() else ""
        assert ("t1" in text) == (agent == "a1"), "a message in a run it was not sent to"
    # another lead cannot write into a run it does not lead
    assert cli(home, first, "a1", "add", "--run", "all-projects", "--title", "intruder", "--kind", "implement",
               "--scope", "x")["code"] == "not_lead"
    rows = cli(home, first, "pf", "status", "--run", "all-projects")["projects"]
    assert {row["project"]: row["open_runs"] for row in rows} == {"demo-a": ["a"], "demo-b": ["b"]}


def test_state_of_an_earlier_version_is_taken_over_without_loss(tmp_path):
    home, folder = tmp_path / "home", repository(tmp_path, "old")
    run_folder = home / "work/orchestra/demo-old/runs/20261201-000000-aaaa"
    run_folder.mkdir(parents=True)
    # The shape 4.141.0 wrote: no name or open in run.json; current.json points at the run
    tasks = [{"id": f"t{number}", "title": f"old task {number}", "kind": "implement", "scope": [f"s{number}"],
              "depends_on": [], "status": status, "owner_role": None, "agent_id": None, "runtime": None, "profile": None,
              "model": None, "lease_until": None, "attempts": 0, "result": {"summary": None, "paths": [], "failures": []},
              "resume": {"transcript": None, "worktree": None, "diff_ref": None, "checkpoint": None}, "route_reason": None,
              "dispatched_at": None, "metrics": {"started": None, "ended": None}}
             for number, status in enumerate(("todo", "verified", "failed"), start=1)]
    (run_folder / "run.json").write_text(json.dumps({"run_id": run_folder.name, "project": "demo-old", "goal": "old goal",
                                                     "created_at": "2026-12-01T00:00:00+00:00"}), encoding="utf-8")
    (run_folder / "ledger.json").write_text(json.dumps({"tasks": tasks}), encoding="utf-8")
    (run_folder.parents[1] / "current.json").write_text(json.dumps({"run_id": run_folder.name}), encoding="utf-8")
    taken = cli(home, folder, "new-lead", "lead", "take")
    assert taken["ok"], taken
    status = cli(home, folder, "new-lead", "status", "--all")
    assert status["goal"] == "old goal"
    assert [(task["id"], task["title"], task["status"]) for task in status["tasks"]] == \
        [(task["id"], task["title"], task["status"]) for task in tasks]


def test_gc_removes_a_listed_folder_that_holds_a_read_only_file(tmp_path):
    """git objects under runs/<id>/files/ are read-only; Windows refuses to delete them as they are"""
    home = tmp_path / "home"
    run = home / "work/orchestra/demo/runs/r1"
    (run / "files").mkdir(parents=True)
    (run / "run.json").write_text(json.dumps({"run_id": "r1", "closed_at": "2000-01-01T00:00:00+00:00"}), encoding="utf-8")
    locked = run / "files/object"
    locked.write_text("x", encoding="utf-8")
    locked.chmod(0o444)

    dry = cli(home, tmp_path, "lead", "gc")
    done = cli(home, tmp_path, "lead", "gc", "--apply", "--yes", "--list", dry["full_list"])

    assert done["skipped"] == [] and not (run / "files").exists()
