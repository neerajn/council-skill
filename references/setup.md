# Council setup (read only for `/council setup` or "add a model")

Guide the user one provider at a time. Rules:
- **The user runs installs and logins themselves.** Give the exact command; don't run installers on their behalf unless they explicitly ask.
- **Never ask for, accept or store an API key.** The council deliberately has no API-key providers; cloud models come only through CLIs that hold their own logins. If the user pastes a key into the chat, tell them to revoke it and make a new one.
- **Ask before writing the config file**, show the exact JSON first, and only write to the path they agree to (default `~/.config/council/config.json`).
- After each step, run `python3 "<skill folder>/scripts/council_llm.py" detect` and show the one line for that provider.

## 1. See what's there
Run `detect`. Summarise in one line per provider: available / not installed / not running. Ask which ones they want to add. Local CLIs come first by default.

## 2. Providers

| Provider | Install (user runs) | Log in / start | Notes |
|---|---|---|---|
| `codex` (OpenAI) | `npm install -g @openai/codex` | `codex login` | Uses their ChatGPT or OpenAI login. The runner uses `codex exec` with a read-only sandbox, no saved session, and no user config or MCP servers. |
| `gemini` (Google) | `npm install -g @google/gemini-cli` | run `gemini` once and sign in | The runner uses headless `-p` mode with read-only "plan" approval and no extensions. Gemini CLI may keep its own local session history. |
| `claude` (Anthropic) | `npm install -g @anthropic-ai/claude-code` | `claude` once to sign in | The runner uses `-p` with no tools, no MCP servers and no saved session. Skipped automatically when the host is Claude Code. |
| `ollama` (local) | installer from ollama.com | `ollama pull <model>` | Free and private; set `models.ollama` to the model name. |
| `lmstudio` (local) | LM Studio app | load a model, start the local server on port 1234 | The first loaded model is used unless `models.lmstudio` is set. |

Privacy note to give once: cloud providers (codex, gemini, claude) receive the de-identified brief; local servers keep it on the machine.

## 3. Config file (optional; everything works without one)
```json
{
  "priority": ["codex", "gemini", "claude", "ollama", "lmstudio"],
  "timeout_seconds": 240,
  "models": { "codex": null, "gemini": null, "claude": null, "ollama": "llama3.1:8b", "lmstudio": null },
  "seats": { "outsider": "ollama", "devils-advocate": "codex", "judge": "host" }
}
```
- `priority`: order to try providers. Leave it out to use the default (local CLIs first).
- `models`: `null` means the CLI's own default model.
- `seats`: optional per-seat overrides; `"host"` means the host's own subagents.

## 4. Check
Run `detect` again, then suggest a cheap test: `/council --quick` on a harmless question.
