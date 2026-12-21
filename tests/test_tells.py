import json, os, subprocess, sys, tempfile, unittest

TELLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "skills", "tells", "tells.py")
EDITOR = "Tells: Before replying or sending,"
SUGGESTIONS = [
    ("praise", "grading", "opening praise", "You made a brilliantly insightful point. The address changed."),
    ("announcement", "framing", "answer announcement", "Let me explain why this happened. The address changed."),
    ("corporate", "promotion", "corporate abstractions", "We empower strategic collaboration to drive growth."),
    ("closing", "offer", "trailing generic offer", "The address changed. Want another version?"),
]


def run(mode, stdin, *args, **env):
    p = subprocess.run([sys.executable, TELLS, mode, *args], input=stdin, capture_output=True,
                       text=True, env=dict(os.environ, **env))
    return p.returncode, p.stdout, p.stderr


def transcript(*entries):
    f = tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False)
    for e in entries:
        f.write(json.dumps(e) + "\n")
    f.close()
    return f.name


def prompt(text, ts="2026-10-05T10:00:00Z"):
    return {"type": "user", "timestamp": ts, "message": {"content": text}}


def reply(text, ts="2026-10-05T10:01:00Z", model="model-a"):
    return {"type": "assistant", "timestamp": ts,
            "message": {"model": model, "content": [{"type": "text", "text": text}]}}


class Scan(unittest.TestCase):
    def test_suggestions_are_optional_and_never_fail_a_scan_or_stop(self):
        for rule, family, name, text in SUGGESTIONS:
            with self.subTest(rule=rule):
                code, out, err = run("scan", text)
                self.assertEqual((code, err), (0, ""))
                self.assertIn("[review] " + name + " (x1)", out)
                self.assertEqual(run("check", json.dumps({"last_assistant_message": text}),
                                     TELLS_BLOCK="1"), (0, "", ""))
                for disabled in (rule, family):
                    self.assertEqual(run("scan", text, TELLS_OFF=disabled), (0, "", ""))
                self.assertEqual(run("scan", '"' + text + '"'), (0, "", ""))

    def test_strongest_hit_wins(self):
        for text in ("You're absolutely right. It failed.", "Let's unpack this. It failed.",
                     "The address changed. Let me know if you'd like another version."):
            code, out, _ = run("scan", text)
            self.assertEqual((code, len(out.splitlines())), (1, 1), out)
        text = "Great question! Want another version?"
        code, out, _ = run("scan", text)
        self.assertEqual(code, 1)
        self.assertIn("praising the question", out)
        self.assertIn("[review] trailing generic offer", out)
        self.assertEqual(run("check", json.dumps({"last_assistant_message": text}), TELLS_BLOCK="1")[0], 2)

    def test_dash_is_style(self):
        code, out, err = run("scan", "A \u2014 B")
        self.assertEqual((code, err), (1, ""))
        self.assertIn("[style] em/en dash", out)

    def test_concrete_language_is_not_an_editorial_offer_or_preamble(self):
        for text in ("The script stopped. Should I also delete the backup?",
                     "Found a duplicate. Should I delete the extra row?",
                     "I saved the PDF. Want me to delete another draft?",
                     "The old plan is still active. Should I delete another draft?",
                     "The build passed. Should I publish the new version?",
                     "I packed the van. Want another chair?",
                     "We'll address this in the next release. The patch is in review.",
                     "They built that bridge at exactly the right angle. It fits.",
                     "That bridge is exactly the right angle. It fits.",
                     "I'll provide your access code shortly. Watch your inbox.",
                     "You measured exactly the right distance. The boards fit.",
                     "Your clock is exactly right. Mine is fast.",
                     "Your estimate is absolutely correct. I paid the bill.",
                     "I'll answer your call when I land. My flight is boarding.",
                     "Let me answer the door. Give me a minute.",
                     "Enable dynamic alignment in the editor settings."):
            with self.subTest(text=text):
                self.assertEqual(run("scan", text), (0, "", ""))

    def test_context_boundaries(self):
        for text in ("A seamless loop requires matching audio frames.",
                     "The seamless steel pipe has a 4 mm wall.",
                     "The images tile seamlessly along the vertical axis.",
                     "If you'd like, I can pick up the chairs on my way home.",
                     "If you want, I can send the invoice today.",
                     "If you want, I can bring the projector at 3 pm.",
                     "The new address is correct. Let me explain why this happened.",
                     "You made an insightful point about the report. I corrected it.",
                     "The team delivered a strategic plan. We enable collaboration.",
                     "Want another version? The form is online.",
                     "A. Want another version by noon?",
                     "Let me explain why this happened. " + "a" * 131072):
            self.assertEqual(run("scan", text), (0, "", ""), text[:80])
        for text in ("A seamless integration.", "A seamless user experience.", "We integrate seamlessly.",
                     "Our service seamlessly connects your teams.",
                     "The portal enables customers to seamlessly update their profile."):
            self.assertEqual(run("scan", text)[0], 1)

    def test_code_and_quotes_do_not_hide_later_prose(self):
        for prefix in ("```a code span```\n", "\u201cquoted text\u201d\n"):
            code, out, _ = run("scan", prefix + "Great question!")
            self.assertEqual(code, 1)
            self.assertIn("praising the question (x1)", out)

    def test_protected_prose(self):
        for text in (
            "The load-bearing wall supports the second floor.",
            "The wall is load-bearing. The beam is load bearing.",
            "Use UTC, not local time. The window is 09:00\u201311:00 or 2 \u2013 4 pm.",
            "That was a great catch by the goalkeeper.",
            "Great catch by the goalkeeper!",
            "Good catch on the missing decimal. I corrected the total.",
            "Nice work, @ann. Your script found both duplicate rows.",
            "Good catch, Jo! The label now reads USD.",
            "The timeout will prevent double submissions.",
            "A great question starts with what you already know.",
            "Run the REST Assured tests.", "Run REST Assured. Rerun CI.",
            "The memory budget is 4 GB\u20138 GB. Latency was 10 ms\u201320 ms.",
            "The range is $5\u2013$20, 1%\u20132% or -5\u2013-1.",
            "Here is the version: 1.2.3.", 'Here is the response: {"value": 1}',
            "We work 9am\u20135pm.", "She wrote 'I'm happy to help.'",
            "\u2018I\u2019m happy to help.\u2019",
            "The sediment layer is 5 cm deep. The pivot is the fulcrum of the lever.",
            "This isn't a string. It's an integer.",
            "We need red, blue, and green. The summary lists the three dates.",
            "- Red.\n- Blue.\n- Green.",
            "Run tests. Check logs. Deploy.",
            "At the end of the day shift, leave the key with reception.",
            "The heartbeat of the worker is monitored hourly.",
            "Would you like me to delete the old backup?",
            'She wrote "' + "detail " * 80 + 'Great catch. Great question!"',
            "\u201c" + "word " * 60 + "Great question!\u201d",
            "Use '' or 'Great catch.' as the sample.",
            "~~~text\nGreat question!\n~~~\n> Great catch!",
            "Source: ``a ` Great question!``",
        ):
            with self.subTest(text=text):
                self.assertEqual(run("scan", text), (0, "", ""))

    def test_contextual_findings_only_prompt_review(self):
        for text in (
            "This should be all set now.", "Everything has been fully resolved.",
            "This should be resolved now.", "All fixed.",
            "It\u2019s not about speed. It\u2019s about trust.",
            "Not a product. A movement.",
            "The real issue is trust, not speed.", "Clarity, not complexity.",
            "Fast. Simple. Powerful.", "No fluff. No noise. Just results.",
            "A seamless, game-changing experience.",
            "If you want, I can also turn this into a checklist.",
            "Let me know if you'd like a shorter draft.",
            "I can also make this shorter if you'd like.",
            "The real surprise? Two of the checks failed.",
            "I went above and beyond to review the request.",
            "This guarantees you will never see a retry.",
            "A testament to your unwavering commitment.",
            "The culprit? A refresh token.",
            "I'd be happy to walk you through it.",
            "This is the heartbeat of our brand journey.",
            "Without a doubt, this will save hours.", "Why does this matter?",
            "We're not just deploying a service. We're redefining success.",
            "Work smarter. Ship faster. Do more.",
            "One workspace. One plan. One future.", "I can guarantee you won't have any trouble.",
            "The retry will definitely resolve the error.", "I just wanted to take a moment to thank you.",
            "This endpoint listens on port 80. Does that make sense?",
            "Say goodbye to lost invoices and hello to faster billing.",
            "The decision is the fulcrum of the project.",
            "Would you like me to proceed?", "Would you like me to elaborate?", "Let me know if you need anything else.",
            "Here\u2019s why this matters.", "In summary, it all comes down to trust.",
            "The report now lists all invoices. The report now lists all invoices.",
        ):
            with self.subTest(text=text):
                code, out, _ = run("scan", text)
                self.assertEqual(code, 1)
                self.assertIn("[review]", out)
                self.assertEqual(run("check", json.dumps({"last_assistant_message": text}),
                                     TELLS_BLOCK="1"), (0, "", ""))

    def test_catalogue_entries_are_caught(self):
        for bad in ("Half right, and the half that's wrong is the interesting half.",
                    "Here\u2019s where it gets interesting.",
                    "Here's the part that nobody tells you.",
                    "Rather than guess, I'm verifying the facts before I revise.",
                    "The document is not a spec, it's a sediment layer.",
                    "That confirmation is load-bearing.",
                    "Done \u2014 it is live."):
            self.assertEqual(run("scan", bad)[0], 1, bad)

    def test_plain_text_passes(self):
        self.assertEqual(run("scan", "Fixed. The total now matches the ledger (412.50).")[0], 0)

    def test_quoted_text_is_exempt(self):
        for ok in ("```\na \u2014 b\n```", "The phrase `load-bearing` is banned.",
                   "> Here is where it gets interesting", 'It lists "load-bearing" as a tic.'):
            self.assertEqual(run("scan", ok)[0], 0, ok)

    def test_a_quote_wrapped_across_lines_is_still_quoted(self):
        self.assertEqual(run("scan", 'avoid "Here\'s where it gets\n   interesting", "Here\'s the part nobody tells you".')[0], 0)

    def test_ordinary_use_of_half(self):
        self.assertEqual(run("scan", "API is only half of it, the other half is URL generation.")[0], 0)

    def test_tells_off_disables_an_id(self):
        self.assertEqual(run("scan", "a \u2014 b", TELLS_OFF="dash")[0], 0)


class Rule(unittest.TestCase):
    def test_only_advisories_enabled(self):
        disabled = "dash,teaser,grading,rigor,filler,draft,reassurance"
        msg = json.loads(run("rule", "{}", TELLS_OFF=disabled)[1])["hookSpecificOutput"]["additionalContext"]
        self.assertNotIn("avoid .", msg)
        self.assertIn("Review", msg)

    def test_guidance_is_compact(self):
        for source in ("startup", "compact", "resume"):
            msg = json.loads(run("rule", json.dumps({"source": source}))[1])["hookSpecificOutput"]["additionalContext"]
            self.assertLess(len(msg), 640)
            self.assertTrue(msg.startswith(EDITOR))
            self.assertIn("Review figurative load-bearing", msg)

    def test_session_start_gets_the_rule_without_disabled_ids(self):
        out = json.loads(run("rule", "{}", TELLS_OFF="intensifier")[1])["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "SessionStart")
        self.assertIn("avoid em and en dashes", out["additionalContext"])
        self.assertNotIn("intensifiers", out["additionalContext"])


class Remind(unittest.TestCase):
    def test_short_reply_does_not_load_the_whole_transcript(self):
        import runpy
        import tracemalloc

        last_reply = runpy.run_path(TELLS)["last_reply"]
        with tempfile.NamedTemporaryFile("wb") as f:
            f.write((json.dumps(prompt("x" * 4096)) + "\n").encode() * 1024)
            f.write(json.dumps(reply("Great catch!")).encode())
            f.flush()
            tracemalloc.start()
            try:
                self.assertEqual(last_reply(f.name), "Great catch!")
                self.assertLess(tracemalloc.get_traced_memory()[1], 1024 * 1024)
            finally:
                tracemalloc.stop()

    def test_reply_spans_chunks_and_skips_trailing_non_replies(self):
        path = transcript(reply("Old."), reply("Great catch! " + "\u00f1" * 70000),
                          dict(reply("Sidechain."), isSidechain=True),
                          {"type": "assistant", "message": {"content": [{"type": "tool_use"}]}})
        self.addCleanup(os.unlink, path)
        with open(path, "ab") as f:
            f.write(b"null\n{partial")
        _, out, _ = run("remind", json.dumps({"transcript_path": path}))
        self.assertIn("praising the question x1", out)
        self.assertNotIn("Great catch!", out)

    def test_native_codex_final_answer_only(self):
        def event(phase, msg):
            return {"type": "event_msg", "payload": {"type": "agent_message", "phase": phase, "message": msg}}
        for final, expected in (("Great catch!", True), ("A retry succeeded.", False)):
            path = transcript(event("final_answer", final), event("commentary", "Great question!"))
            self.addCleanup(os.unlink, path)
            code, out, _ = run("remind", json.dumps({"transcript_path": path}))
            self.assertEqual((code, "previous reply" in out), (0, expected))
            self.assertIn(EDITOR, out)

    def test_native_codex_response_item(self):
        path = transcript({"type": "response_item", "payload": {"type": "message", "role": "assistant",
                           "phase": "final_answer", "content": [{"type": "output_text", "text": "Great catch!"}]}})
        self.addCleanup(os.unlink, path)
        _, out, _ = run("remind", json.dumps({"transcript_path": path}))
        self.assertIn("praising the question", out)

    def test_names_the_last_replys_tells(self):
        path = transcript(prompt("hi"), reply("Great question \u2014 this is load-bearing."))
        code, out, _ = run("remind", json.dumps({"transcript_path": path}))
        ctx = json.loads(out)["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(code, 0)
        self.assertIn("your previous reply used em/en dash x1", ctx)
        self.assertIn("load-bearing x1", ctx)

    def test_first_and_clean_turns(self):
        path = transcript(prompt("hi"), reply("Fixed. PRIVATE_TEST_MARKER"))
        self.addCleanup(os.unlink, path)
        for payload in ({}, {"transcript_path": path}, {"transcript_path": path + ".missing"}):
            code, out, err = run("remind", json.dumps(payload))
            self.assertEqual((code, err), (0, ""))
            hook = json.loads(out)["hookSpecificOutput"]
            self.assertEqual(hook["hookEventName"], "UserPromptSubmit")
            msg = hook["additionalContext"]
            self.assertTrue(msg.startswith(EDITOR))
            self.assertLess(len(msg), 300)
            for term in ("silently", "exact claims", "scope", "facts", "uncertainty", "technical", "offers", "tone", "code", "quotes"):
                self.assertIn(term, msg)
            self.assertNotIn("previous reply", msg)
            self.assertNotIn("PRIVATE_TEST_MARKER", msg)

    def test_unreadable_reply_does_not_suppress_the_editor(self):
        path = transcript({"type": "response_item", "payload": {
            "type": "message", "role": "assistant", "phase": "final_answer", "content": [None]}})
        self.addCleanup(os.unlink, path)
        self.assertEqual(run("remind", json.dumps({"transcript_path": path})), run("remind", "{}"))

    def test_fails_open(self):
        for malformed in ("not json", "[]", "null"):
            self.assertEqual(run("remind", malformed), (0, "", ""))


class Check(unittest.TestCase):
    def test_only_confident_findings_are_returned_without_draft_text(self):
        for start in ("**Great** catch.", "You nailed it!", "Great question!", "Great job!",
                      "I hope this email finds you well.", "We\u2019re working hard to resolve this.",
                      "Here's a polished, professional version you can send to your team:",
                      "I've meticulously checked every item.",
                      "Here's the Slack message:", "What we found might surprise you.",
                      "That's a really insightful question.", "Here's where things get interesting.",
                      "Here\u2019s a polished version you can send:",
                      "Rest assured, our team is actively working on it."):
            with self.subTest(start=start):
                msg = start + " Sent to customer-Z. Everything has been fully resolved."
                code, _, err = run("check", json.dumps({"last_assistant_message": msg}), TELLS_BLOCK="1")
                self.assertEqual(code, 2)
                self.assertNotIn("customer-Z", err)
                self.assertNotIn("certainty", err)

    def test_off_unless_tells_block_is_set(self):
        self.assertEqual(run("check", json.dumps({"last_assistant_message": "a \u2014 b"}))[0], 0)

    def test_blocks_once_when_on(self):
        payload = {"last_assistant_message": "a \u2014 b \u2014 c"}
        code, _, err = run("check", json.dumps(payload), TELLS_BLOCK="1")
        self.assertEqual(code, 2)
        self.assertIn("em/en dash (x2)", err)
        payload["stop_hook_active"] = True
        self.assertEqual(run("check", json.dumps(payload), TELLS_BLOCK="1")[0], 0)


class Report(unittest.TestCase):
    def test_dash_is_not_counted_as_padding(self):
        with tempfile.TemporaryDirectory() as root:
            os.makedirs(os.path.join(root, "proj"))
            with open(os.path.join(root, "proj", "s.jsonl"), "w") as f:
                f.write(json.dumps(reply("Only \u2014 punctuation.")) + "\n")
            code, out, err = run("report", "", "--root", root, "--days", "36500")
        self.assertEqual((code, err), (0, ""))
        self.assertRegex(out, r"model-a +1 +0 \(0%\) +1 \(100%\)")
        self.assertIn("style", out)

    def test_counts_only_the_reply_the_person_read(self):
        root = tempfile.mkdtemp()
        os.makedirs(os.path.join(root, "proj"))
        entries = [prompt("a"), reply("checking \u2014 one sec"), reply("Done."),
                   prompt("b"), reply("Great question.", model="model-b"),
                   prompt("c"), reply("canned", model="<synthetic>")]
        with open(os.path.join(root, "proj", "s.jsonl"), "w") as f:
            f.writelines(json.dumps(e) + "\n" for e in entries)
        code, out, _ = run("report", "", "--root", root, "--days", "36500")
        self.assertEqual(code, 0)
        self.assertRegex(out, r"2026-W41 +2 +1 \(50%\)")
        self.assertRegex(out, r"model-a +1 +0 \(0%\)")
        self.assertRegex(out, r"model-b +1 +1 \(100%\)")
        self.assertNotIn("synthetic", out)
        self.assertIn("praising the question", out)
        self.assertNotIn("em/en dash", out)


if __name__ == "__main__":
    unittest.main()
