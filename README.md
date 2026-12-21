# tells

Tells checks replies, documents and outgoing drafts for phrases I keep cutting from my own writing. It can also show which phrases recur in your Claude Code history. Python 3.9 or newer runs everything locally.

For example, a draft that starts with `Great question!` gets a rewrite request before a supported send. A claim like `Everything has been fully resolved.` gets a reminder to cite evidence. The hook leaves the decision about that claim to the writer.

## Why I built this

I started with the [claudeisms.org](https://claudeisms.org) catalogue and ran the original scanner on my saved replies. This is a historical sample from version 0.1.0. New rules change the counts, so compare models with the same scanner.

```text
$ python3 skills/tells/tells.py report --days 60
(the per-week table comes first)

model                        replies  with a tell
claude-opus-4-8                 1919   1418 (74%)
claude-opus-5-5                 1283     54 (4%)
claude-opus-5                    373    321 (86%)
claude-fable-5-1                 345     45 (13%)
claude-sonnet-5-5                103      6 (6%)
claude-fable-5                    14     12 (86%)
claude-haiku-4-5-20251001          1      0 (0%)
claude-opus-4-7                    1      1 (100%)

replies carrying each tell:
  em/en dash             1760
  intensifier            401
  load-bearing           12
  narrating rigor        9
  halves construction    7
  praising the question  6
  not-X-it's-Y reframe   3
  teaser setup           3
  generic AI filler      2
```

In my August to October 2026 history, the rate for Opus 5.5 was about one reply in 24. Asking for a second answer every time I spotted a phrase meant reading some replies twice. I left chat rewrites opt-in and moved the stricter check to the point where a draft leaves the editor.

## Measure yours

```bash
python3 skills/tells/tells.py report --days 60
```

This reads the final reply of each turn under `~/.claude/projects`. It groups results by week, model and phrase. Retention limits the history available. A match reflects a style preference and says nothing conclusive about authorship.

## What runs automatically

| Event | Default behavior |
| --- | --- |
| Session start | Gives the agent a compact writing guide. |
| New prompt | Names the previous reply's matches, if any. Reads the transcript from the end. |
| Chat reply | Leaves the reply alone. Set `TELLS_BLOCK=1` for one rewrite request on clear matches. The first reply can still be visible. |
| Document edits | Advises on new prose in Markdown, MDX, text, reStructuredText and AsciiDoc, plus recognized document and page updates. |
| Supported outgoing drafts | Requests a rewrite before the tool runs for stock praise, teasers, draft introductions, empty reassurance, filler, self-commentary and prose dashes. Other findings only prompt review. |

The preflight checks recognized Slack messages, email bodies and drafts, GitHub PRs and issue comments, and tracker comments through matching tool names and fields. It also parses literal `gh pr` and `gh issue` commands for create, edit, comment and review. It never runs those commands. A `--body-file` must be a local regular file under the command's working directory, without symlinks. Files are limited to 128 KiB and a tool call to 131,072 characters.

Hook responses name the categories without copying draft text. Missing body files, encoded mail parts and ID-only email sends can only get a reminder. Unknown tools, indirect commands, arbitrary scripts and browser clicks can pass unseen. Hook errors fail open. Review the actual draft before publishing.

## Install

**Claude Code** loads the skill and hooks from the plugin.

```bash
claude plugin marketplace add shaheershoaib/tells
claude plugin install tells@tells
```

Start a fresh session after installation. The plugin registers [these hooks](hooks/hooks.json).

**Codex** can use the same scanner. Installing only the skill gives on-demand guidance. For automatic checks, use a trusted local checkout and merge these command hooks into the existing `hooks` object in `~/.codex/hooks.json`. Replace `/path/to/tells` with the absolute checkout path. Review the commands in `/hooks` before use. Skip this step if your pipeline already routes these events to Tells.

```json
{
  "SessionStart": [{"hooks": [{"type": "command", "command": "python3 '/path/to/tells/skills/tells/tells.py' rule"}]}],
  "UserPromptSubmit": [{"hooks": [{"type": "command", "command": "python3 '/path/to/tells/skills/tells/tells.py' remind"}]}],
  "PreToolUse": [{"hooks": [{"type": "command", "command": "python3 '/path/to/tells/skills/tells/outbound.py'"}]}],
  "Stop": [{"hooks": [{"type": "command", "command": "python3 '/path/to/tells/skills/tells/tells.py' check"}]}]
}
```

Codex reminders need a local transcript with final-answer records or an adapter that supplies the previous reply. The historical report uses Claude Code transcripts.

**Other agents** can install the [writing skill](skills/tells/SKILL.md) with `npx skills add shaheershoaib/tells`. For scripts or CI, pipe a draft to the scanner.

```bash
python3 skills/tells/tells.py scan < docs/release-notes.md
```

The CLI prints matches with excerpts and exits 1 on any finding, including `[review]` suggestions. It skips common quotations, Markdown blockquotes, fenced code, inline code and numeric ranges.

## Settings

| Environment variable | Effect |
| --- | --- |
| `TELLS_OFF="dash,intensifier"` | Omits the listed [pattern IDs](skills/tells/patterns.json) from checks and guidance. |
| `TELLS_BLOCK=1` | Requests a single chat rewrite for a clear match. |
| `TELLS_OUTBOUND=warn` | Makes publication checks advisory. |

## Development

```bash
python3 -m unittest discover -s tests
python3 tests/benchmark.py --check
python3 tests/benchmark.py --baseline ../tells-0.1.0 --runs 15
```

Use a trusted checkout of the previous version as the baseline. Both versions see the same 20 flagged samples, 21 clean controls and 15 simulated tool actions. Timing runs alternate the order of the two versions and include Python startup. The reminder workload ends an 8 MiB synthetic conversation with a clean reply. The benchmark never sends messages or reads your history.

CI runs the tests, checks the candidate decisions and scans this README and the skill. Timings are informational.

## License

[Apache 2.0](LICENSE). See [NOTICE](NOTICE) for attribution.

Required Notice: Copyright Shaheer Shoaib (https://github.com/shaheershoaib)
