import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "skills/tells/outbound.py"
SPEC = importlib.util.spec_from_file_location("outbound", HOOK)
outbound = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(outbound)
BAD = "Great question! PRIVATE_TEST_MARKER"
SLACK = "mcp__codex_apps__slack_slack_send_message"


class PreTool(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, TELLS_OFF="", TELLS_OUTBOUND="")
        env.start()
        self.addCleanup(env.stop)

    def check(self, tool, data, expected="deny", cwd=None):
        result = outbound.pretool({"tool_name": tool, "tool_input": data, "cwd": cwd})
        if expected is None:
            self.assertIsNone(result, tool)
            return
        self.assertTrue(result, (tool, data))
        self.assertNotIn("PRIVATE_TEST_MARKER", json.dumps(result))
        out = result["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PreToolUse")
        self.assertEqual(out.get("permissionDecision"), "deny" if expected == "deny" else None)
        note = out["permissionDecisionReason" if expected == "deny" else "additionalContext"]
        self.assertTrue(note.startswith("Tells: Before replying or sending,"))
        if expected == "deny":
            self.assertIn("Revise before sending.", note)
        if expected == "clean":
            self.assertNotIn("Review ", note)
            self.assertNotIn("could not be checked", note)
        return note

    def test_clean_authored_text_gets_the_prompt_instruction(self):
        prompt = subprocess.run([sys.executable, str(HOOK.with_name("tells.py")), "remind"],
                                input="{}", capture_output=True, text=True, check=True)
        instruction = json.loads(prompt.stdout)["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(self.check(SLACK, {"message": "Fixed. PRIVATE_TEST_MARKER"}, "clean"), instruction)
        self.assertEqual(self.check("Bash", {"command": "gh pr comment 5 -b 'Updated.'"}, "clean"), instruction)
        self.assertEqual(self.check("Write", {"file_path": "README.md", "content": "Fixed."}, "clean"), instruction)
        self.assertIn("could not be checked", self.check("mcp__codex_apps__gmail_send_draft",
                                                         {"draft_id": BAD}, "warn"))
        self.assertIn("Review praising the question", self.check(SLACK, {"message": BAD}))
        self.assertIn("could not be checked", self.check(SLACK, {"message": [" " * outbound.LIMIT, BAD]}, "warn"))

    def test_publish(self):
        for tool, data in [
            (SLACK, {"message": BAD}),
            ("mcp__plugin_slack_slack__slack_send_message", {"text": BAD}),
            ("mcp__codex_apps__slack_slack_edit_message", {"message": {"blocks": [{"text": {"text": BAD}}]}}),
            ("mcp__codex_apps__gmail_send_email", {"payload": {"parts": [{"body": {"content": BAD}}]}}),
            ("mcp__codex_apps__gmail_create_draft", {"payload": {"body": {"content": BAD}}}),
            ("mcp__github__create_pull_request", {"body": BAD}),
            ("mcp__codex_apps__github_add_comment_to_issue", {"comment": BAD}),
            ("mcp__codex_apps__github_add_review_to_pr", {"file_comments": [{"body": BAD}]}),
            ("mcp__notion__notion-create-comment", {"markdown": BAD}),
            ("mcp__codex_apps__notion_notion_create_comment", {"rich_text": [{"text": {"content": BAD}}]}),
            ("mcp__codex_apps__google_drive_bulk_update_file_comments", {"replies": [{"content": BAD}]}),
        ]:
            with self.subTest(tool=tool):
                self.check(tool, data)

    def test_gmail_replies_preserve_the_thread_subject(self):
        for action in ("send_email", "create_draft", "update_draft"):
            tool = "mcp__codex_apps__gmail_" + action
            message = {"subject": "Invoice \u2014 December", "payload": {"body": {"content": "Total corrected."}}}
            self.check(tool, message)
            message.update(reply_message_id="parent")
            self.check(tool, message, "clean")
            self.check(tool, {"parameters": message}, "clean")
            message["payload"]["body"]["content"] = BAD
            self.check(tool, {"parameters": message})

    def test_inline_formatting_keeps_the_sentence_together(self):
        def rich(*parts):
            return {"rich_text": [{"text": {"content": x}} for x in parts]}
        tool = "mcp__notion__notion-create-comment"
        self.check(tool, rich("Great ", "question!"))
        self.check(tool, rich("The ", "great question", " came up yesterday."), "clean")
        self.check(tool, {"rich_text": [{"annotations": {"code": True}, "text": {"content": BAD}}]}, None)

    def test_authored_mail_and_page_edits(self):
        def mail(body):
            return {"payload": {"mime_type": "text/html", "body": {"content": body}}}
        tool = "mcp__codex_apps__gmail_send_email"
        self.check(tool, mail("<p>Great <b>question!</b></p>"))
        self.check(tool, mail("<p>See the invoice.</p><blockquote>" + BAD + "</blockquote>"), "clean")
        self.check(tool, mail("<code>" + BAD + "</code>"), None)
        tool = "mcp__codex_apps__chatgpt_space_edit_page"
        self.check(tool, {"operations": [{"op": "insert_markdown", "markdown": BAD}]}, "warn")
        self.check(tool, {"operations": [{"replacements": [{"old": BAD, "new": "Fixed."}]}]}, "clean")
        self.check(tool, {"operations": [{"replacements": [{"new": BAD}]}]}, "warn")

    def test_guidance(self):
        self.check("Write", {"file_path": "README.md", "content": BAD}, "warn")
        self.check("Edit", {"file_path": "draft.txt", "new_string": BAD}, "warn")
        self.check("MultiEdit", {"file_path": "draft.md", "edits": [{"new_string": BAD}]}, "warn")
        self.check("mcp__codex_apps__google_drive_batch_update_document",
                   {"requests": [{"insertText": {"text": BAD}}]}, "warn")
        self.check("mcp__codex_apps__notion_notion_update_page",
                   {"content_updates": [{"new_str": BAD}]}, "warn")
        self.check("mcp__codex_apps__gmail_send_draft", {"draft_id": BAD}, "warn")
        self.check(SLACK, {"message": "Everything has been fully resolved."}, "warn")
        with patch.dict(os.environ, TELLS_OUTBOUND="warn"):
            self.check(SLACK, {"message": BAD}, "warn")
        with patch.dict(os.environ, TELLS_OFF="grading"):
            self.check(SLACK, {"message": BAD}, "clean")

    def test_suggestions_never_deny(self):
        for text in ("You made a brilliantly insightful point. The address changed.",
                     "Let me explain why this happened. The address changed.",
                     "We empower strategic collaboration to drive growth.",
                     "The address changed. Want another version?"):
            self.assertIn("Review ", self.check(SLACK, {"message": text}, "warn"))
        self.check(SLACK, {"message": BAD + ". Want another version?"})

    def test_no_draft_no_scan(self):
        with patch.object(outbound.importlib.util, "spec_from_file_location") as load:
            self.check("mcp__slack__search_messages", {"message": BAD}, None)
            self.check("mcp__unknown__send_message", {"message": BAD}, None)
            self.check("mcp__github__create_project", {"title": BAD}, None)
            self.check("mcp__codex_apps__gmail_send_email", {"payload": {"parts": [
                {"content_disposition": "attachment", "body": {"content": BAD}}]}}, None)
            self.check("Write", {"file_path": "test.py", "content": BAD}, None)
            self.check("Edit", {"file_path": "notes.md", "old_string": BAD}, None)
            self.check("Bash", {"command": "cat <<'EOF'\ngh pr create -b 'Great question!'\nEOF"}, None)
            self.check("Bash", {"command": "echo \"gh pr comment -b 'Great question!'\""}, None)
            self.check("Bash", {"command": "gh pr checks 123"}, None)
            self.check("Bash", {"command": "cat <<'EOF' > draft.md\ngh pr create -b 'Great question!'\nEOF"}, None)
            load.assert_not_called()
        self.check(SLACK, {"message": "Fixed.", "channel_id": BAD}, "clean")
        for data in ("bad data", {}, {"message": ""}, {"message": "   "}, {"message": "\x60Great question!\x60"}):
            self.check(SLACK, data, None)
        self.check(SLACK, {"message": "> " + BAD}, None)

    def test_raw_codex_tools(self):
        self.check("functions.exec_command", {"cmd": "gh pr create --body 'Great question!'"})
        patch = "*** Begin Patch\n*** Update File: test.md\n-Great question!\n+Fixed.\n*** End Patch"
        self.check("apply_patch", {"input": patch}, "clean")
        self.check("functions.apply_patch", patch.replace("Fixed.", BAD), "warn")
        self.check("apply_patch", {"patch": patch.replace("Fixed.", BAD).replace(".md", ".py")}, None)

    def test_shell(self):
        for command in (
            "gh pr create --body 'Great question!\nDetails.'",
            "gh pr edit 3 --body='Great question!'",
            "gh pr create --body '# Overview\nGreat question!'",
            "gh pr create --body-file - <<'BODY' | cat\nGreat question!\nBODY",
            "echo ok # note\ngh pr create -b 'Great question!'",
            "cd repo && gh issue comment 3 -b 'Great question!'",
            "gh pr comment 3 -F - <<'END'\nGreat question! It's ready.\nEND",
            'gh pr create --body "$(cat <<\'EOF\'\nGreat question!\nEOF\n)"',
        ):
            with self.subTest(command=command):
                self.check("Bash", {"command": command})

    def test_body_file(self):
        with tempfile.TemporaryDirectory() as cwd:
            path = Path(cwd) / "body.md"
            path.write_text(BAD)
            self.check("Bash", {"command": "gh pr create --body-file body.md"}, cwd=cwd)
            (path.parent / "link").symlink_to(path)
            with tempfile.TemporaryDirectory() as other:
                self.check("Bash", {"command": "gh pr create -F " + str(path)}, "warn", other)
            (path.parent / "big").write_bytes(BAD.encode() + b"x" * 1024 ** 2)
            os.mkfifo(path.parent / "pipe")
            for name in ("pipe", "link", "big", "missing", "$FILE", "-"):
                self.check("Bash", {"command": "gh pr comment 1 -F " + name}, "warn", cwd)

    def test_installed_hook(self):
        hook = json.loads((ROOT / "hooks/hooks.json").read_text())["hooks"]["PreToolUse"][0]
        self.assertIn("outbound.py", hook["hooks"][0]["command"])
        self.assertRegex(SLACK, hook["matcher"])
        self.assertNotRegex("Read", hook["matcher"])
        event = json.dumps({"tool_name": SLACK, "tool_input": {"message": BAD}})
        for payload in (event, "broken JSON", "null"):
            p = subprocess.run([sys.executable, str(HOOK)], input=payload, capture_output=True, text=True)
            self.assertEqual((p.returncode, p.stderr), (0, ""))
            self.assertNotIn("PRIVATE_TEST_MARKER", p.stdout)
            self.assertEqual(bool(p.stdout), payload == event)
