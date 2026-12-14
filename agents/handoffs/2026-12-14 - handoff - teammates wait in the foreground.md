# Handoff: teammates wait in the foreground (tier Direct)

Ships the backlog's "No wait left unarmed in a session" (Debt), entered by lot 4c's closing block on 2026-11-28. Tier
Direct, one block, the operator's decision of 2026-12-14 after a Discuss in the session: a hook in the project's
settings rather than a dev package ("un paquet est overkill [...] c'est un petit fix"). The block's base is `main` at
`48864a7f`.

## Current state

- **`.claude/settings.json` refuses a teammate a background task**: a `PreToolUse` hook on `Bash|Monitor`, one `jq`
  line, exits 2 when the call carries an `agent_id` and asks `run_in_background: true` or is a Monitor. Every agent
  the lead spawns carries one (its name in `agent_type`), the lead's own calls none, so the lead keeps its background
  CI watch. The refusal's text tells the teammate to run the command in the foreground.
- **The same file sets `BASH_DEFAULT_TIMEOUT_MS` and `BASH_MAX_TIMEOUT_MS` to 30 min**: Claude Code moves a foreground
  command whose timeout expires to the background, which no hook sees; a foreground command now runs 30 min first,
  in every Claude Code session on the repository, the operator's included.
- **`agents/workflow.md` (Act) states the rule**, with its accepted limit: a teammate's command past 30 min still
  moves to the background.

## Why

- **Nothing wakes an idle teammate when its background task ends; a message does.** Two probes on Claude Code 2.1.346
  (2026-12-14): a teammate whose 40 s background command, or whose Monitor, had ended was still idle 2 min later. Lot
  4c's block 120 (2.1.332): its two task notifications were queued at 10:25 and 10:28 and delivered with the lead's
  message at 17:23.
- **Five unwoken waits in the agent transcripts**, 2026-11-28 to 2026-12-08, each after a background command or a
  Monitor the teammate started itself: 418, 23, 6, 4 and 3 min.
- **The hook alone would move the trap**: a teammate's long command then runs in the foreground, and the default
  120 s timeout moves it to the background, 24 times in 255 agent transcripts so far. Hence the 30 min.
- Reported to Anthropic with `/feedback` on 2026-12-14.

## Evidence

- The hook's command over seven inputs: exit 2 for a teammate's background Bash and a teammate's Monitor, exit 0 for
  the lead's background Bash and Monitor, a teammate's foreground Bash with and without `run_in_background: false`,
  and input that is not JSON.
- A teammate probe after the change: its background Bash and its Monitor refused (`PreToolUse:Bash hook error: [command
  hook 3]: Refused to a teammate: ...`, the same for `PreToolUse:Monitor`), and a 150 s foreground command without a
  timeout returned its output after 2 min 31 s, where an agent of the same session had a command moved at 120 s at
  11:17 UTC, before the change.

## Pitfalls learned

- **Claude Code reloads a settings file's hooks and `env` live**, and an `env` variable once loaded stays in its
  process when the file drops it: a control run without the variables, in the session that loaded them, proves
  nothing (`echo $BASH_DEFAULT_TIMEOUT_MS` in the session's shell shows it).
- **A command starting with `sleep` is never moved to the background on timeout** (Claude Code's tools reference): it
  stops instead, so a probe of the move runs `python3 -c "import time; time.sleep(...)"`.
- **`CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1` stops the move on timeout**, but it removes `run_in_background` from the
  lead too.
- **The agent teams page's "a teammate's `run_in_background: true` request also fails"** is about a teammate spawning
  a subagent, not a Bash command.
- **Without `jq` the hook lets every call through**: its `&&` skips the refusal.

## Not validated

- A fresh session's reading of the two timeouts: measured only in the session that loaded them live.

## Next step

The operator reads and merges the pull request. Should Claude Code come to wake an idle teammate on its task's end,
the hook and the two timeouts can go.
