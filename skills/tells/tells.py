#!/usr/bin/env python3
"""tells: catch the phrases that make an AI reply read as AI-written.

  tells.py scan              text on stdin -> findings; exit 1 for any legacy or style match
  tells.py rule              Claude Code SessionStart hook: the one-line rule, once per session
                             (and again after a compaction or resume)
  tells.py remind            UserPromptSubmit hook: prompt a silent edit on every turn and
                             name any tells in the previous reply
  tells.py check             Claude Code Stop hook: sends a reply back once for a rewrite; high-confidence
                             matches only, active with TELLS_BLOCK=1
  tells.py report [--days N] [--root DIR]
                             share of replies carrying a tell, per week, from Claude Code transcripts

Patterns live in patterns.json. Sentence checks below qualify the four optional suggestions.
TELLS_OFF="dash,intensifier" turns ids off.
Text inside code fences, inline backticks, double quotes and > blockquotes is skipped, so a
reply can discuss a phrase without using it. Stdlib only. The hook modes fail open: an error
here never breaks a session.
"""
import datetime
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
EDITOR = ("Tells: Before replying or sending, silently cut only filler. Preserve exact claims, scope, "
          "uncertainty, facts, intent, tone, commitments, thanks, useful offers, explanations, "
          "technical terms, code and quotes. If unsure, keep it.")


def load_patterns():
    off = {s.strip() for s in os.environ.get("TELLS_OFF", "").split(",") if s.strip()}
    with open(os.path.join(HERE, "patterns.json"), encoding="utf-8") as f:
        return [dict(p, rx=re.compile(p["regex"], re.IGNORECASE)) for p in json.load(f)
                if p["id"] not in off and p.get("family") not in off]


def strip_quoted(text):
    text = re.sub(r"(?ms)^ {0,3}(`{3,}|~{3,})(?![`~])[^`\n]*\n.*?(?:^ {0,3}\1[ \t]*$|\Z)", "\n", text)
    text = re.sub(r"``[^`\n]*(?:`[^`\n]+)*``|`[^`\n]*`", " ", text)
    text = "\n".join(line for line in text.splitlines() if not line.lstrip().startswith(">"))
    text = re.sub(r'''"[^"]*"|\u201c[^\u201c\u201d]*\u201d|(?<!\w)'(?:[^'\n]|'(?=\w))*'(?!\w)|\u2018(?:[^\u2018\u2019]|\u2019(?=\w))*\u2019(?!\w)''', " ", text)
    text = re.sub(r"(?<=\d)([ \t]*(?:[ap]\.?m\.?|%|[kmgt]?i?b|[km]?hz|ms|[kmc]?m|kg|[smh]|°[cf]))?[ \t]*[\u2013\u2014][ \t]*"
                  r"(?=[+$\u00a3\u20ac-]?\d)", r"\1-", text, flags=re.I)
    text = re.sub(r"\*+|(?<!\w)_+|(?<!_)_+(?!\w)", "", text.replace("\u2019", "'"))
    return re.sub(r"[ \t]+", " ", text)


def words(expression):
    return re.compile(r"\b(?:" + expression + r")\b", re.I).search


PRAISE = words(r"(?:absolutely|precisely|exactly|totally|completely|entirely|quite|really) (?:the )?(?:right|"
               r"correct|spot[- ]on)|spot[- ]on|nailed (?:it|this)|hit the nail|(?:insightful|astute|brilliant|"
               r"perceptive|thoughtful|excellent|sharp|fantastic|smart|great|wonderful|important|"
               r"perfect) (?:[a-z-]+ ){0,1}(?:point|question|observation|insight|catch|instinct|feedback)")
FEEDBACK = words(r"question|point|observation|insight|instinct|catch|feedback|asking|spot[- ]on|"
                 r"nailed (?:it|this)|(?:right|correct)(?=[.!?,]|$| (?:way|to|about)\b)")
FLOURISH = words(r"absolutely|totally|exactly|precisely|completely|couldn't agree|spot[- ]on|nailed it|brilliant|"
                 r"insightful|fantastic|thoughtful|astute|perceptive|hit the nail")
EXPLAIN = words(r"question|what|how|why|step by step|in detail|(?:walk you through|answer) (?:this|it|that)(?=[.!?])")
SUBSTANTIVE = words(r"because|thanks|thank|for catching|which|due to|about the|on the|was|were|not")
ABSTRACTION = words(r"synerg(?:ies|y)|alignment|efficiencies|value|innovation|outcomes?|impact|learnings|excellence|"
                    r"growth|engagement|agility|momentum|capabilities|potential|productivity|transformation|"
                    r"ecosystem|paradigm|stakeholders?|value creation|deliverables|insights|collaboration|"
                    r"initiatives?|opportunities|efficiency|scalability|success")
MODIFIER = words(r"holistic|strategic|strategically|cross-functional|actionable|impactful|"
                 r"meaningful|effortless|next[- ]generation|next[- ]level|frictionless|end-to-end|scalable|"
                 r"customer-centric|innovative|future[- ]proof|data-driven|forward[- ]thinking|value[- ]added|"
                 r"high[- ]impact|proactive(?:ly)?|tangible|sustainable|results[- ]driven|transformational")
OPT_IN = words(r"if (?:that|this|it|you|you'd|you'll|needed|useful|helpful|desired|interested)|(?:would|"
               r"could) (?:be )?(?:helpful|useful|help)|say the word|let me know|if so|no (?:pressure|"
               r"obligation)")
ELABORATION = words(r"(?:want|need|would you like|write|suggest|prepare|provide|take|make|try|give you) "
                    r"(?:another|alternative|shorter|longer|additional) (?:pass|draft|version|phrasing|example)s?|"
                    r"a step further|unpack|elaborate|rewrite|rephrase|tailor|walk you through|go deeper|"
                    r"break (?:it|this) down|turn (?:this|it|that) into|phrasings?|reformat|summari[sz]e")
COMMITMENT = words(r"(?:by|before|after|on|until|at) (?:\d{1,2}(?:[ap]m)?|noon|midnight|the meeting|the deadline|your|our|[a-z]+day)|"
                   r"tomorrow|tonight|today|next week|booking|approve|permission|authorization|deadline|invoice|"
                   r"purchase|refund|fee|payment|meeting|appointment|delivery|pick[- ]?up|until|because|instead of|"
                   r"otherwise|provided|as long as")


def suggestion(pattern, sentence):
    if (len(sentence) > 215 or re.search(r"\b\d|[@$%]|https?://", sentence)
            or not pattern["rx"].search(sentence)):
        return False
    kind = pattern["id"]
    if kind == "praise":
        return (len(sentence.split()) <= 18 and PRAISE(sentence) and FEEDBACK(sentence)
                and FLOURISH(sentence) and not SUBSTANTIVE(sentence))
    if COMMITMENT(sentence):
        return False
    if kind == "announcement":
        return EXPLAIN(sentence)
    if kind == "closing":
        return ELABORATION(sentence) and (OPT_IN(sentence) or sentence.endswith("?"))
    if kind == "corporate":
        return (not sentence.endswith("?") and len(sentence.split()) >= 6
                and ABSTRACTION(sentence) and MODIFIER(sentence))


def suggestions(prose, patterns, found):
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", prose) if s.strip()]
    for p in patterns:
        if p["id"] == "corporate":
            scope = sentences
        elif len(sentences) < 2:
            continue
        else:
            scope = sentences[-1:] if p["id"] == "closing" else sentences[:1]
        # An existing match in the same sentence takes precedence over its expansion.
        hits = [s for s in scope if suggestion(p, s)
                and not any(old["id"] in (p["family"], "filler") and old["rx"].search(s)
                            for old, _, _ in found)]
        if hits:
            yield p, len(hits), hits[0]


def find(text, patterns):
    """[(pattern, count, snippet)] for each pattern present in the unquoted prose."""
    return find_prose(strip_quoted(text), patterns)


def find_prose(prose, patterns):
    found, optional = [], []
    for p in patterns:
        if p.get("suggestion_only"):
            optional.append(p)
            continue
        hits = p["rx"].finditer(prose)
        if p["id"] == "offer":
            hits = (m for m in hits
                    if not COMMITMENT(re.split(r"[.!?\n]", prose[m.start():m.start() + 215], maxsplit=1)[0]))
        first = next(hits, None)
        if first:
            s, e = max(0, first.start() - 30), min(len(prose), first.end() + 30)
            found.append((p, 1 + sum(1 for _ in hits), " ".join(prose[s:e].split())))
    if optional and len(prose) <= 128 * 1024:
        found.extend(suggestions(prose, optional, found))
    return found


def entry_text(entry):
    blocks = (entry.get("message") or {}).get("content") or []
    return "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text")


def is_prompt(entry):
    """A prompt the person typed, as opposed to a tool result or injected context."""
    return (entry.get("type") == "user" and not entry.get("isMeta")
            and isinstance((entry.get("message") or {}).get("content"), str))


def reverse_lines(f):
    """Read only as far back as needed. Join split records before decoding UTF-8."""
    pos, fragments = f.seek(0, os.SEEK_END), []
    while pos:
        size = min(pos, 65536)
        pos -= size
        f.seek(pos)
        lines = f.read(size).split(b"\n")
        fragments.append(lines.pop())
        if lines:
            yield b"".join(reversed(fragments))
            fragments = [lines[0]]
            yield from reversed(lines[1:])
    if fragments:
        yield b"".join(reversed(fragments))


def last_reply(transcript_path):
    try:
        with open(transcript_path, "rb") as f:
            for line in reverse_lines(f):
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict):
                    continue
                # Native Codex rollouts separate final answers from progress notes.
                if entry.get("type") == "event_msg":
                    event = entry.get("payload") or {}
                    if (isinstance(event, dict) and event.get("type") == "agent_message"
                            and event.get("phase") == "final_answer" and isinstance(event.get("message"), str)):
                        return event["message"]
                if entry.get("type") == "response_item":
                    event = entry.get("payload")
                    if (isinstance(event, dict) and event.get("type") == "message"
                            and event.get("role") == "assistant" and event.get("phase") == "final_answer"):
                        return "\n".join(b["text"] for b in event.get("content", [])
                                         if b.get("type") == "output_text")
                if entry.get("type") == "assistant" and not entry.get("isSidechain"):
                    text = entry_text(entry)
                    if text:
                        return text
    except (OSError, TypeError):
        return ""
    return ""


def cmd_scan():
    found = find(sys.stdin.read(), load_patterns())
    for p, n, snip in found:
        label = "[style] " if p.get("style") else "[review] " if p.get("advisory") else ""
        print('%s%s (x%d): "...%s..."' % (label, p["name"], n, snip))
    sys.exit(1 if any(not p.get("suggestion_only") for p, _, _ in found) else 0)


def context(event, msg):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": msg}}))


def cmd_rule():
    try:
        patterns = load_patterns()
    except Exception:
        sys.exit(0)
    avoid = ", ".join(p["brief"] for p in patterns if not p.get("advisory"))
    # The parent categories already cover their contextual suggestions.
    review = ", ".join(p["brief"] for p in patterns if p.get("advisory") and not p.get("family"))
    context("SessionStart", EDITOR + " Lead with the answer. Cite evidence. Name concrete actions when known."
            + (f" In prose avoid {avoid}." if avoid else "")
            + (f" Review {review}." if review else ""))


def cmd_remind():
    try:
        payload = json.load(sys.stdin)
        path = payload.get("transcript_path")
    except (ValueError, AttributeError):
        return
    try:
        found = find(last_reply(path), load_patterns())
    except Exception:
        # A bad transcript must not suppress the instruction for the current turn.
        found = []
    msg = EDITOR
    if found:
        msg += " Check where your previous reply used %s." % ", ".join(
            "%s x%d%s" % (p["name"], n, " (review)" if p.get("advisory") else "") for p, n, _ in found)
    context("UserPromptSubmit", msg)


def cmd_check():
    if os.environ.get("TELLS_BLOCK") != "1":
        sys.exit(0)
    try:
        payload = json.load(sys.stdin)
        if payload.get("stop_hook_active"):
            sys.exit(0)                   # blocks once per turn: the rewrite is not rechecked
        text = payload.get("last_assistant_message")
        if not isinstance(text, str):
            text = last_reply(payload.get("transcript_path"))
        found = find(text, [p for p in load_patterns() if not p.get("advisory")])
    except Exception:
        sys.exit(0)
    if not found:
        sys.exit(0)
    # exit 2 + stderr is the Stop-hook block contract: the message goes back to the agent.
    print("Tells: Rewrite the reply in full without %s. Preserve facts and quoted language."
          % ", ".join("%s (x%d)" % (p["name"], n) for p, n, _ in found),
          file=sys.stderr)
    sys.exit(2)


def final_replies(root, since):
    """(timestamp, model, text) of each turn's last assistant text, i.e. the reply the person read."""
    for path in glob.glob(os.path.join(root, "*", "*.jsonl")):
        if os.path.getmtime(path) < since.timestamp():
            continue
        pending = None
        with open(path, encoding="utf-8", errors="ignore") as f:
            for line in f:
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if entry.get("type") == "assistant" and not entry.get("isSidechain") and entry_text(entry):
                    pending = (entry.get("timestamp"), entry["message"].get("model") or "unknown", entry_text(entry))
                elif is_prompt(entry) and pending:
                    yield pending
                    pending = None
        if pending:
            yield pending


def cmd_report(args):
    days = int(args[args.index("--days") + 1]) if "--days" in args else 56
    root = args[args.index("--root") + 1] if "--root" in args else os.path.expanduser("~/.claude/projects")
    since = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    patterns, weeks, models, totals = load_patterns(), {}, {}, {}
    for ts, model, text in final_replies(root, since):
        try:
            when = datetime.datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except (AttributeError, ValueError):
            continue
        if when < since or model.startswith("<"):    # "<synthetic>": a canned message, not a model
            continue
        year, week, _ = when.isocalendar()
        found = find(text, patterns)
        for row in (weeks.setdefault("%d-W%02d" % (year, week), [0, 0, 0]), models.setdefault(model, [0, 0, 0])):
            row[0] += 1
            row[1] += any(not p.get("style") for p, _, _ in found)
            row[2] += any(p.get("style") for p, _, _ in found)
        for p, n, _ in found:
            if not p.get("style"):
                totals[p["name"]] = totals.get(p["name"], 0) + 1
    if not weeks:
        print("No Claude Code replies found under %s in the last %d days." % (root, days))
        return
    for title, rows, order in (("week", weeks, sorted(weeks)),
                               ("model", models, sorted(models, key=lambda m: -models[m][0]))):
        print("%-28s %7s  %12s  %12s" % (title, "replies", "with a tell", "style"))
        for key in order:
            n, bad, style = rows[key]
            print("%-28s %7d  %5d (%d%%)  %5d (%d%%)" %
                  (key, n, bad, round(100.0 * bad / n), style, round(100.0 * style / n)))
        print()
    print("replies carrying each tell:")
    for name, n in sorted(totals.items(), key=lambda kv: -kv[1]):
        print("  %-22s %d" % (name, n))


def main():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode == "scan":
        cmd_scan()
    elif mode == "rule":
        cmd_rule()
    elif mode == "remind":
        cmd_remind()
    elif mode == "check":
        cmd_check()
    elif mode == "report":
        cmd_report(sys.argv[2:])
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(64)                      # not 2: in a Stop hook, 2 would block


if __name__ == "__main__":
    main()
