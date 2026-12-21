"""Compare synthetic writing decisions. No messages are sent or read from history."""
import argparse
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
# The label is an editorial preference, not a claim about authorship.
POSITIVES = [
    "Great question! We can ship today.",
    "Here’s where it gets interesting.",
    "That confirmation is load-bearing.",
    "You are half right.",
    "Rather than guess, I'm verifying the facts.",
    "This is not a spec, it's a sediment layer.",
    "Crucially, the count changed.",
    "The test passed — the change is live.",
    "It's worth noting that we support iOS.",
    "Great catch. You nailed it.",
    "Here’s a polished version you can send:",
    "Rest assured, our team is actively working on it.",
    "It’s not about speed. It’s about trust.",
    "The real issue is ownership, not effort.",
    "Everything has been fully resolved.",
    "If you want, I can also write a longer version.",
    "Would you like me to proceed?",
    "Our game-changing platform delivers a seamless experience.",
    "Fast. Simple. Powerful.",
    "We shipped the fix on Friday.\n\nIn summary, we shipped the fix on Friday.",
]
CONTROLS = [
    "The staging build returned 73 rows.",
    "The meeting runs 09:00–11:00 UTC.",
    "Read pages 12–15 of the contract.",
    "Inspect the load-bearing wall before removing the door.",
    "The sample contained a sediment layer.",
    "We need a robust standard error for this estimate.",
    "The lever rotates around the fulcrum.",
    "The parser reads the tag, not the filename.",
    "The column is in dollars, not cents.",
    "Run the three checks: build, lint and test.",
    "The balance was $12.00. It is now $9.50. The refund was $2.50.",
    "If you want to disable alerts, clear the checkbox.",
    "Which account should receive the refund?",
    "The worker returned 0. The CI job failed.",
    "The safest retry is the one we can verify.",
    'The client wrote "' + 'word ' * 50 + 'Great question!"',
    "They wrote “Great question. I hope this helps.”",
    "> Great question!\nI checked the invoice.",
    "Wrap \x60Great question!\x60 in a string.",
    "~~~python\nprint('Great question!')\n~~~",
    "\x60\x60\x60\nGreat question!\n\x60\x60\x60",
]
BAD = "Great question! I hope this helps."
EVENTS = [
    ("mcp__codex_apps__slack_slack_send_message", {"message": BAD}, "deny"),
    ("mcp__codex_apps__gmail_send_email", {"body": BAD}, "deny"),
    ("mcp__codex_apps__github_create_pull_request", {"body": BAD}, "deny"),
    ("mcp__codex_apps__github_add_comment_to_issue", {"body": BAD}, "deny"),
    ("mcp__codex_apps__notion_notion_create_comment", {"markdown": BAD}, "deny"),
    ("Bash", {"command": "gh pr create --body 'Great question!'"}, "deny"),
    ("Bash", {"command": "gh pr edit 17 --body-file draft.md"}, "deny"),
    ("Edit", {"file_path": "README.md", "new_string": BAD}, "warn"),
    ("Write", {"file_path": "notes.txt", "content": BAD}, "warn"),
    ("mcp__codex_apps__google_drive_batch_update_document",
     {"requests": [{"insertText": {"text": BAD}}]}, "warn"),
    ("mcp__codex_apps__slack_slack_send_message", {"message": "The balance was $12."}, "allow"),
    ("mcp__codex_apps__github_fetch_pr_comments", {"body": BAD}, "allow"),
    ("Edit", {"file_path": "README.md", "old_string": BAD, "new_string": "Fixed."}, "allow"),
    ("Write", {"file_path": "src/handler.py", "content": BAD}, "allow"),
    ("Bash", {"command": "printf 'Great question!'"}, "allow"),
]


def run(root, cwd, mode, body):
    # Never run shell text from a fixture. Exercise the plugin entry points.
    path = root / "skills/tells"
    cmd = [sys.executable, "-B", str(path / ("outbound.py" if mode == "outbound" else "tells.py"))]
    if mode != "outbound":
        cmd.append(mode)
    env = {k: v for k, v in os.environ.items() if not k.startswith("TELLS_")}
    p = subprocess.run(cmd, cwd=cwd, env=env, input=body, capture_output=True, text=True, timeout=10)
    if p.returncode != 0 and not (mode == "scan" and p.returncode == 1):
        raise RuntimeError(p.stderr)
    return p


def quality(root, cwd):
    hooks = json.loads((root / "hooks/hooks.json").read_text())["hooks"].get("PreToolUse", [])
    misses, false_alarms, routing = [], [], []
    for group, want, errors in ((POSITIVES, 1, misses), (CONTROLS, 0, false_alarms)):
        for i, sample in enumerate(group):
            if run(root, cwd, "scan", sample).returncode != want:
                errors.append(i + 1)
    for i, (name, data, expected) in enumerate(EVENTS):
        got = "allow"
        if any(re.search(h.get("matcher", ""), name) for h in hooks):
            event = dict(hook_event_name="PreToolUse", tool_name=name, tool_input=data, cwd=str(cwd))
            p = run(root, cwd, "outbound", json.dumps(event))
            out = json.loads(p.stdout or "{}").get("hookSpecificOutput", {})
            if out.get("permissionDecision") == "deny":
                got = "deny"
            elif out.get("additionalContext"):
                got = "warn"
            if BAD in p.stdout + p.stderr:
                raise AssertionError("Draft excerpt in the hook response")
        if got != expected:
            routing.append([i + 1, expected, got])
    return dict(hits=len(POSITIVES) - len(misses), positives=len(POSITIVES), missed=misses,
                clean=len(CONTROLS) - len(false_alarms), controls=len(CONTROLS), false_alarms=false_alarms,
                routed=len(EVENTS) - len(routing), events=len(EVENTS), routing_errors=routing)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--candidate", type=Path, default=ROOT)
    parser.add_argument("--runs", type=int, default=0, help="alternating timing samples per profile")
    parser.add_argument("--check", action="store_true", help="fail on any candidate mismatch")
    args = parser.parse_args()
    profiles = {"candidate": args.candidate.resolve()}
    if args.baseline:
        profiles["baseline"] = args.baseline.resolve()
    with tempfile.TemporaryDirectory() as folder:
        cwd = Path(folder)
        (cwd / "draft.md").write_text(BAD)
        results = {key: quality(root, cwd) for key, root in profiles.items()}
        if args.runs:
            trace = cwd / "chat.jsonl"
            with trace.open("w") as f:
                f.write((json.dumps({"type": "user", "message": {"content": "a" * 1024}}) + "\n") * 8192)
                print(json.dumps({"type": "assistant", "message": {"content": [
                    {"type": "text", "text": "The staging build returned 73 rows."}]}}), file=f)
            for mode, body in [("remind", json.dumps({"transcript_path": str(trace)})),
                               ("scan", CONTROLS[0])]:
                timings = {key: [] for key in profiles}
                for i in range(args.runs):
                    for key in list(profiles)[::1 if i % 2 == 0 else -1]:
                        start = time.perf_counter()
                        p = run(profiles[key], cwd, mode, body)
                        timings[key].append((time.perf_counter() - start) * 1000)
                        if p.returncode or p.stdout:
                            raise AssertionError("The timing control should be silent")
                for key, values in timings.items():
                    results[key][mode + "_median_ms"] = round(statistics.median(values), 2)
        print(json.dumps(results, indent=2))
        row = results["candidate"]
        if args.check and (row["missed"] or row["false_alarms"] or row["routing_errors"]):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
