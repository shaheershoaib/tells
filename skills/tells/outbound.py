#!/usr/bin/env python3
"""PreToolUse writing check. Never run a command or return draft text."""
import importlib.util
import json
import os
import re
import stat
import sys

LIMIT = 128 * 1024
PROSE = (".md", ".mdx", ".markdown", ".txt", ".rst", ".adoc")
SERVICE = re.compile(r"(?:^|_)(slack|gmail|email|github|notion|linear|jira|google_drive|"
                     r"google_docs|chatgpt_space|outlook|teams|social)_")
PUBLISH = re.compile(r"(?:^|_)(?:send|post|draft|create|update|edit|reply|add|manage|publish)_"
                     r".*(?:message|email|mail|comments?|issue|review|pull_request|pr|post|draft)(?:_|$)")
DOCUMENT = re.compile(r"(?:create|update|edit|append|insert|write|replace)_(?:pages?|document|text|blocks?)$")
# Descend only into authored fields. Never scan ids, recipients, searches, old
# text, quoted selections, attachments or the serialized tool call.
FIELDS = set("""
    parameters message text markdown_text markdown body subject title content
    description comment comments review file_comments replies resolutions reply_content
    rich_text blocks elements fields payload parts new_str content_updates pages
    requests insertText replaceAllText replaceText operations replacements new block_units
""".split())


def mail_text(html):
    """Read visible authored text only. Never fetch links or load mail resources."""
    from html.parser import HTMLParser

    class Reader(HTMLParser):
        skip = 0

        def handle_starttag(self, tag, attrs):
            if tag in ("blockquote", "code", "pre", "script", "style", "head"):
                self.skip += 1
            elif tag in ("p", "br", "div", "li"):
                chunks.append("\n")

        def handle_endtag(self, tag):
            if tag in ("blockquote", "code", "pre", "script", "style", "head"):
                self.skip = max(0, self.skip - 1)

        def handle_data(self, data):
            if not self.skip:
                chunks.append(data)

    chunks = []
    parser = Reader()
    parser.feed(html)
    parser.close()
    return "".join(chunks)


def prose(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for child in value:
            yield from prose(child)
    elif isinstance(value, dict):
        if (value.get("content_disposition") == "attachment" or value.get("filename")
                or value.get("type") in ("code", "rich_text_preformatted")
                or (value.get("annotations") or {}).get("code")):
            return
        for key, child in value.items():
            if key == "subject" and value.get("reply_message_id"):
                # Gmail requires the parent's subject to keep the reply in its thread.
                continue
            if key == "body" and (value.get("mime_type") or "").lower().startswith("text/html"):
                for html in prose(child):
                    yield mail_text(html) if html is not None and len(html) <= LIMIT else None
            elif key == "rich_text" and isinstance(child, list):
                # Inline formatting often splits a sentence across adjacent runs.
                pieces = []
                for run in child:
                    if isinstance(run, dict) and (run.get("annotations") or {}).get("code"):
                        pieces.append(" ")
                    else:
                        pieces.extend(part for part in prose(run) if part)
                yield "".join(pieces)
            elif key in FIELDS:
                yield from prose(child)
            elif key == "base64_url_content" and child:
                yield None  # An encoded MIME part cannot be reviewed as plain prose.


def body_file(path, cwd):
    """Read a literal body file once. Reject symlinks and special files even on a race."""
    if not path or path == "-" or any(c in path for c in "$`~*?"):
        return None
    try:
        base = os.path.realpath(cwd or os.getcwd())
        path = os.path.abspath(os.path.join(base, path))
        if os.path.commonpath((base, path)) != base or os.path.realpath(path) != path:
            return None
        info = os.lstat(path)
        if not stat.S_ISREG(info.st_mode) or info.st_size > LIMIT:
            return None
        fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
        with os.fdopen(fd, "rb") as stream:
            if not os.path.samestat(info, os.fstat(fd)):
                return None
            data = stream.read(LIMIT + 1)
            if len(data) <= LIMIT and b"\0" not in data:
                return data.decode("utf-8")
    except (OSError, ValueError):
        return None


def cli(command, cwd):
    """Only inspect literal gh publication arguments at command boundaries."""
    if "gh" not in command or not re.search(r"\bgh\s", command):
        return
    if len(command) > LIMIT:
        yield None
        return
    import io
    import shlex

    class Lines(io.StringIO):
        # shlex discards the newline after a shell comment. Preserve the
        # command boundary while keeping quoted Markdown headings intact.
        def readline(self, *args):
            line = super().readline(*args)
            if line.endswith("\n"):
                self.seek(self.tell() - 1)
            return line
    # Substitute heredoc data before tokenizing. In particular a Python test
    # fixture containing a gh command in a heredoc is never itself a command.
    bodies = {}

    def capture(match):
        key = "__tells_%d__" % len(bodies)
        bodies[key] = match[3]
        return "<<" + key + match[2] + match[4]

    command = re.sub(r"""<<-?\s*['"]?(\w+)['"]?([^\n]*)\n(.*?)^\t*\1(\)?)(?=\s|$)""",
                     capture, command.replace("\\\n", " "), flags=re.M | re.S)
    lexer = shlex.shlex(Lines(command), posix=True, punctuation_chars=";&|\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    args = []
    for token in list(lexer) + [";"]:
        if token.strip(";&|\n") or not token:
            args.append(token)
            continue
        words, args = args, []
        if len(words) == 2 and words[0] == "cd":
            cwd = os.path.join(cwd or os.getcwd(), words[1])
        if not words or os.path.basename(words[0]) != "gh":
            continue
        words = words[1:]
        if words and words[0] in ("-R", "--repo"):
            words = words[2:]
        if (len(words) < 2 or words[0] not in ("issue", "pr")
                or words[1] not in ("create", "edit", "comment", "review")):
            continue
        options = iter(words[2:])
        for opt in options:
            name, eq, value = opt.partition("=")
            if name not in ("--body", "-b", "--body-file", "-F", "--title", "-t"):
                continue
            if not eq:
                value = next(options, "")
            if name in ("--body-file", "-F"):
                if value == "-":
                    yield next((bodies[w[2:]] for w in words if w.startswith("<<") and w[2:] in bodies), None)
                else:
                    yield body_file(value, cwd)
            elif value.startswith("$(cat <<") and value.endswith(")"):
                yield bodies.get(value[8:-1].strip())
            else:
                yield value if not value.startswith(("$", "`")) else None


def drafts(tool, data, cwd):
    # Codex can deliver raw tools or a host adapter's normalized events.
    tool = tool.removeprefix("functions.")
    if tool == "apply_patch":
        patch = data if isinstance(data, str) else data.get("input", data.get("patch", ""))
        added = None
        for line in patch.splitlines():
            if line.startswith("*** "):
                if added:
                    yield False, "\n".join(added)
                writing = line.startswith(("*** Add File: ", "*** Update File: ", "*** Move to: "))
                added = [] if writing and line.lower().endswith(PROSE) else None
            elif added is not None and line.startswith("+"):
                added.append(line[1:])
        if added:
            yield False, "\n".join(added)
        return
    if tool in ("exec_command", "shell_command"):
        cwd = os.path.join(cwd or os.getcwd(), data.get("workdir") or ".")
        tool, data = "Bash", {"command": data.get("cmd") or data.get("command", "")}
    if tool in ("Write", "Edit", "MultiEdit"):
        if data.get("file_path", "").lower().endswith(PROSE):
            for edit in data.get("edits", [data]):
                yield False, edit.get("new_string", edit.get("content", ""))
    elif tool == "Bash":
        for text in cli(data.get("command", ""), cwd):
            yield True, text
    else:
        name = tool.lower().replace("-", "_").replace(".", "_")
        if not SERVICE.search(name) or not isinstance(data, dict):
            return
        publish = bool(PUBLISH.search(name))
        if not publish and not DOCUMENT.search(name):
            return
        if name.endswith("send_draft") and data.get("draft_id"):
            yield True, None
        else:
            for text in prose(data):
                yield publish, text


def pretool(payload):
    """A missing body merits a review reminder, never a speculative denial."""
    try:
        patterns = None
        names = {}
        deny = unchecked = authored = False
        remaining = LIMIT
        for publish, text in drafts(payload["tool_name"], payload["tool_input"], payload.get("cwd")):
            if text == "":
                continue
            if patterns is None:
                spec = importlib.util.spec_from_file_location("tells", os.path.join(os.path.dirname(__file__), "tells.py"))
                scanner = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(scanner)
                patterns = scanner.load_patterns()
            if text is None:
                unchecked = True
                continue
            remaining -= len(text)
            if remaining < 0:
                unchecked = True
                break
            body = scanner.strip_quoted(text)
            if not body.strip():
                continue
            authored = True
            for pattern, _, _ in scanner.find_prose(body, patterns):
                names[pattern["name"]] = True
                deny |= publish and not pattern.get("advisory", False)
        if not authored and not unchecked:
            return None
        output = {"hookEventName": "PreToolUse"}
        notes = [scanner.EDITOR]
        if names:
            notes.append("Review " + ", ".join(names) + ".")
        if unchecked:
            notes.append("Some text could not be checked. Review the draft before sending.")
        note = " ".join(notes)
        if deny and os.environ.get("TELLS_OUTBOUND") != "warn":
            output.update(permissionDecision="deny", permissionDecisionReason=note + " Revise before sending.")
        else:
            output["additionalContext"] = note
        return {"hookSpecificOutput": output}
    except Exception:
        return None  # Fail open, without disclosing arguments through an exception.


if __name__ == "__main__":
    try:
        decision = pretool(json.load(sys.stdin))
        if decision:
            print(json.dumps(decision))
    except Exception:
        pass
