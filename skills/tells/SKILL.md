---
name: tells
description: Use when drafting, reviewing or publishing text people will read, including chat, email, Slack, PRs and docs. Spot stock phrases and unsupported claims, scan a draft or report recurring patterns in Claude Code replies.
---

# tells

Write the answer or the draft the reader needs. Keep the author's voice, dates, amounts, commitments and uncertainty intact. If someone asks for an exact quote, preserve it.

## Review the draft

Before replying or sending, silently identify the exact words you could cut without changing the meaning. Preserve the scope of each claim, genuine thanks, useful offers, necessary explanations and the requested tone. Keep the original wording when unsure.

1. Start with the decision, observation or request. Cut praise for the question, teasers, announcements about the draft and descriptions of how carefully you checked.
2. Give the reader evidence. Replace blanket reassurance or a claim that everything works with the test, result and remaining limit. If the status is unknown, say so.
3. Keep real distinctions, units and corrections. Drop staged oppositions, half-right setups, decorative engineering metaphors, hype and intensifiers when they add no information. Name the concrete action behind vague business language if the draft supports it.
4. Read adjacent sentences together. Cut repeated conclusions, slogan rhythms and generic offers. Ask a question when the answer changes the decision.
5. Use ordinary punctuation. Keep technical terms, code, quoted language and numeric ranges intact.

For example, replace `Great catch! Everything has been fully resolved.` with `I retried the export. All 73 rows appeared in the CSV.` only when the retry and count are known. Otherwise report what remains unchecked.

## Check text

From this skill's directory, run `python3 tells.py scan < draft.txt`. The command prints excerpts. Read `[review]` suggestions in context. Opening praise, answer announcements, clusters of business jargon and vague closing offers can produce suggestions that leave the exit status at 0. Existing matches, including `[style]` punctuation, still exit 1. The scanner skips common quotes, blockquotes, inline code and fenced code. It cannot verify a claim or identify an author.

With hooks installed, clear stock phrases can stop a supported outgoing draft before publication. Revise the prose, preserve its meaning and retry only an already authorized action. Document checks and ordinary chat are advisory. If a hook cannot inspect the text, read the draft yourself.

## Measure and configure

Run `python3 tells.py report --days 60` to count Claude Code final replies with matches by week and model. The style column counts punctuation separately. Compare periods with the same version and pattern settings.

- `TELLS_OFF="dash,intensifier"` disables listed IDs from [patterns.json](patterns.json).
- `TELLS_BLOCK=1` requests at most one chat rewrite for clear matches.
- `TELLS_OUTBOUND=warn` changes pre-publication denials to reminders.

The original examples came from [claudeisms.org](https://claudeisms.org).
