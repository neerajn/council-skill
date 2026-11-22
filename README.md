# council-skill

An agent skill that convenes a council of AI advisers to argue any decision and return one verdict. It's LLM-agnostic: it runs inside any agent that reads skills (Claude Code, Codex, Gemini CLI and others), and spreads its seats across whatever models you have, starting with local CLIs that use their own logins, so no API keys are needed.

## Install

**Claude Code** (skills in `~/.claude/skills/`, subagents in `~/.claude/agents/`):

```sh
mkdir -p ~/.claude/skills ~/.claude/agents
# run from inside your clone of this repo
ln -s "$PWD" ~/.claude/skills/council
ln -s "$PWD/agents/council-seat.md" ~/.claude/agents/council-seat.md
```

Start a new session, run `/agents` and check `council-seat` is listed. It's the read-only agent that host-side seats run as: Claude Code itself limits it to reading and searching, so a seat can't run commands or change files even if a web page tells it to.

**Other agents:** put (or link) this folder in that agent's skills directory, e.g. `~/.codex/skills/council` for Codex. Host-side seats then use that agent's own subagents.

**Requirements:** `python3` (standard library only) for the model runner. Without a shell, every seat runs on the host's own model.

## Models

`scripts/council_llm.py detect` finds what's available. Default priority:

| Priority | Provider | Needs |
|---|---|---|
| 1 | `codex` CLI (OpenAI) | `codex login` |
| 2 | `gemini` CLI (Google) | sign in on first run |
| 3 | `claude` CLI (Anthropic) | sign in; skipped when the host is Claude Code |
| 4 | Ollama (local) | a pulled model |
| 5 | LM Studio (local) | a loaded model + local server |
| always | the host's own subagents | nothing |

Seats are spread round-robin across vendors. The devil's advocate goes to a different vendor from the host where possible, since a different model attacking the consensus is the strongest check. Failed calls fall back down the list, ending at the host. Run `/council setup` and the agent walks you through adding providers; `references/setup.md` has the details and an example config.

How the runner keeps external CLIs contained:
- `codex exec` with a read-only sandbox, `--ephemeral` and `--ignore-user-config` (no MCP servers)
- `claude -p --tools ""` with `--strict-mcp-config` and `--no-session-persistence`
- `gemini -p` with `--approval-mode plan` and `--extensions none`

Every call starts in a fresh empty temp directory that's deleted afterwards. The runner's only network traffic is to the local model servers on 127.0.0.1, and it never reads API keys or other secrets: the CLIs use their own logins. API-key providers are deliberately not supported.

## Privacy

No personal information is shared, leaked or searched:
- The brief is **de-identified** before any model sees it: names become roles, employers and places become descriptions, amounts become ranges.
- You see that brief and the vendor line-up before the first call, and cloud providers need your OK (`--yes` skips the question, never the de-identification).
- Web searches stay generic, and no transcripts or logs are written.
- Seats never see your files, only the brief.

## Use

```
/council Should I move the order service to event sourcing or keep CRUD + outbox?
/council --quick Which conference talk topic should I submit?
/council --plus second-order Accept the job offer now or wait for the next hiring round?
/council --blind Buy a used car outright or lease a new one?
/council --host-only Rewrite the onboarding flow or patch it?
/council setup
```

## The council

Five core seats on every question, each a different way of reasoning:

| Seat | Method | Tension |
|---|---|---|
| first-principles | decomposition + reframing | vs pragmatist: rethink vs ship |
| pragmatist (Executor) | critical path + outside view | vs first-principles |
| risk-officer (Contrarian) | pre-mortem + ruin analysis | vs expansionist: downside vs upside |
| expansionist | analogy from other fields + upside | vs risk-officer |
| outsider | naive questioning, zero context | keeps everyone honest |

One specialist seat: `economist` by default, `tech-architect` for system design, `stakeholder` for people decisions. Optional: `second-order`, `reframer`, `inverter`, or a wildcard persona written for the topic. Always on: `devils-advocate` (attacks the emerging answer) and `judge` (scores first, then decides).

## How a run goes

| Step | Who | Calls | Cap |
|---|---|---|---|
| Pre-flight | host | 0 | refuses trivial questions; irreversible decisions force the full run |
| Context, brief, routing | host | 0 | reads 1–3 files, de-identifies, picks models, asks your OK |
| Drafts | 6 seats, parallel | 6 | 150 words each |
| Convergence check | host | 0 | agreement skips cross-exam |
| Cross-exam | 6 seats, parallel, one round | 6 | 90 words each, with ranking |
| Devil's advocate | a different vendor if possible | 1 | 150 words |
| Verdict | fresh judge | 1 | 350 words |

14 calls when the seats disagree, 8 when they agree in round 1, 5 with `--quick`.

## What it borrows, and from where

- **The five core thinking styles and their tensions**, the peer-review question "what did all of them miss?", reading a few context files before framing, and "where they agreed independently = strongest signal": aiwithremy/claude-skills-llm-council.
- **Real model diversity, anonymised A–F labels, a strict ranking line and average peer rank**: Karpathy's llm-council.
- **Calling other vendors' CLIs through their own logins, and graceful degradation when one fails**: gcpdev/llm-council-skill (with corrected CLI flags).
- **Blind pick before the reveal** (`--blind`): Odysseus's Compare mode, which hides model names until you vote.
- **Method diversity over persona diversity, the devil's advocate against the converged answer, the anti-deference guardrail, scoring before deciding**: ngmeyer's council-review.
- **Blind first round, "where I may be wrong", a failure mode per seat, lazy-loading only the selected seat files, a single-agent fallback that says so**: tsenart/council-skill.
- **"Hedged answers get attacked first", reporting empty seats rather than faking them**: claude-council.
- **The judge never debates, irreversible decisions force the full run, split verdicts instead of fake confidence, minority view with a sign that would prove it right, don't convene for trivial questions**: dreamcontext's council.

Deliberately left out: persistent multi-round sessions, live scoreboards, 7–20 persona panels and HTML reports. They cost tokens without adding new ideas.

## Tuning

- More out-of-the-box: raise the originality weighting in `seats/judge.md`, `--plus reframer`, or add more vendors.
- Cheaper: `--quick`, put `outsider` and other seats on a local model, or use lighter host tiers.
- Longer answers: raise the word caps. Raise the cross-exam cap last; that's where waffle creeps in.
