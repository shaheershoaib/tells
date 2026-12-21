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
# Keep these separate from the original samples and decisions.
SUGGESTIONS = {
    "praise": "Absolutely, you're spot on. The cache expires at noon.",
    "announcement": "I'll start by answering your question. The limit is 50 rows.",
    "corporate": "We will leverage cross-functional synergies to drive strategic alignment.",
    "closing": "The meeting starts at noon. Happy to suggest alternative phrasings if useful.",
}
PROTECTED = {
    "technical": "The audio editor needs a seamless loop.",
    "offer": "If you want, I can pick up the chairs by noon.",
}
GUIDE = "Tells: Before replying or sending,"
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


def reminder(root, cwd, trace=None):
    event = dict(hook_event_name="UserPromptSubmit", prompt="Summarize the report.")
    if trace:
        event["transcript_path"] = str(trace)
    out = run(root, cwd, "remind", json.dumps(event))
    return json.loads(out.stdout or "{}").get("hookSpecificOutput", {}).get("additionalContext", "")


def quality(root, cwd, guide):
    hooks = json.loads((root / "hooks/hooks.json").read_text())["hooks"].get("PreToolUse", [])
    patterns = json.loads((root / "skills/tells/patterns.json").read_text())
    names = {p["id"]: p["name"] for p in patterns}
    exit_errors = []

    def scan(key, sample, status):
        p = run(root, cwd, "scan", sample)
        if p.returncode != status:
            exit_errors.append([key, status, p.returncode])
        return p.stdout.splitlines()

    # Count messages with findings independently of CLI enforcement. 0.2.0
    # prints the punctuation category without a style label.
    misses = []
    style_hits = padding_hits = 0
    style_labeled = False
    style_prefixes = ("[style] ", "em/en dash (x")
    for i, sample in enumerate(POSITIVES, 1):
        lines = scan(f"positive {i}", sample, 1)
        if not lines:
            misses.append(i)
        style_hits += any(line.startswith(style_prefixes) for line in lines)
        padding_hits += any(not line.startswith(style_prefixes) for line in lines)
        if "\u2014" in sample:
            style_labeled = len(lines) == 1 and lines[0].startswith("[style] ")
    false_alarms = [i for i, s in enumerate(CONTROLS, 1) if scan(f"control {i}", s, 0)]
    protected_flags = [key for key, s in PROTECTED.items() if scan(key, s, 0)]
    missed_suggestions = []
    for key, sample in SUGGESTIONS.items():
        lines = scan(key, sample, 0)
        if len(lines) != 1 or not lines[0].startswith(f"[review] {names.get(key)} (x1)"):
            missed_suggestions.append(key)

    def preflight(name, data):
        if not any(re.search(h.get("matcher", ""), name) for h in hooks):
            return "allow", ""
        event = dict(hook_event_name="PreToolUse", tool_name=name, tool_input=data, cwd=str(cwd))
        p = run(root, cwd, "outbound", json.dumps(event))
        if any(text in p.stdout + p.stderr for text in [BAD, *SUGGESTIONS.values()]):
            raise AssertionError("Draft excerpt in the hook response")
        out = json.loads(p.stdout or "{}").get("hookSpecificOutput", {})
        context = out.get("additionalContext", "")
        decision = "warn" if context and context != guide else "allow"
        return out.get("permissionDecision", decision), context

    routing, guided = [], []
    for i, (name, data, expected) in enumerate(EVENTS, 1):
        got, context = preflight(name, data)
        if context and context == guide:
            guided.append(i)
        if got != expected:
            routing.append([i, expected, got])
    advisory_errors = []
    for key, sample in SUGGESTIONS.items():
        got, context = preflight("mcp__codex_apps__slack_slack_send_message", {"message": sample})
        if got != "warn" or guide not in context or key not in names or names[key] not in context:
            advisory_errors.append(key)
    return dict(hits=len(POSITIVES) - len(misses), positives=len(POSITIVES), missed=misses,
                padding_hits=padding_hits, style_hits=style_hits, style_labeled=style_labeled,
                clean=len(CONTROLS) - len(false_alarms), controls=len(CONTROLS), false_alarms=false_alarms,
                suggestion_hits=len(SUGGESTIONS) - len(missed_suggestions), suggestions=len(SUGGESTIONS),
                missed_suggestions=missed_suggestions, protected=len(PROTECTED), protected_flags=protected_flags,
                exit_errors=exit_errors, routed=len(EVENTS) - len(routing), events=len(EVENTS),
                routing_errors=routing, advisory_errors=advisory_errors,
                prompt_guidance=guide.startswith(GUIDE), guided_events=guided)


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
        guides = {key: reminder(root, cwd) for key, root in profiles.items()}
        results = {key: quality(root, cwd, guides[key]) for key, root in profiles.items()}
        if args.runs:
            trace = cwd / "chat.jsonl"
            with trace.open("w") as f:
                f.write((json.dumps({"type": "user", "message": {"content": "a" * 1024}}) + "\n") * 8192)
                print(json.dumps({"type": "assistant", "message": {"content": [
                    {"type": "text", "text": "The staging build returned 73 rows."}]}}), file=f)
            for mode in ("remind", "scan"):
                timings = {key: [] for key in profiles}
                for i in range(args.runs):
                    for key in list(profiles)[::1 if i % 2 == 0 else -1]:
                        start = time.perf_counter()
                        if mode == "remind":
                            if reminder(profiles[key], cwd, trace) != guides[key]:
                                raise AssertionError("A clean reply changed the reminder")
                        else:
                            p = run(profiles[key], cwd, mode, CONTROLS[0])
                            if p.returncode or p.stdout:
                                raise AssertionError("The clean scan should be silent")
                        timings[key].append((time.perf_counter() - start) * 1000)
                for key, values in timings.items():
                    results[key][mode + "_median_ms"] = round(statistics.median(values), 2)
        print(json.dumps(results, indent=2))
        row = results["candidate"]
        errors = ("missed", "false_alarms", "exit_errors", "missed_suggestions",
                  "protected_flags", "routing_errors", "advisory_errors")
        # The clean send and Markdown edit get guidance. Other allowed tools stay silent.
        if args.check and (any(row[k] for k in errors) or not row["style_labeled"]
                           or row["style_hits"] != 1 or not row["prompt_guidance"]
                           or row["guided_events"] != [11, 13]):
            raise SystemExit(1)


if __name__ == "__main__":
    main()
