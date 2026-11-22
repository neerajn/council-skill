#!/usr/bin/env python3
"""council_llm.py - model-agnostic runner for the council skill.

Sends council prompts to whatever models are available, in priority order:
local CLIs first (codex, gemini, claude), then local model servers (Ollama,
LM Studio). The host agent's own subagents are handled by the host, not by
this script. There is deliberately no API-key support: the script never reads
secrets, and the CLIs use their own logins.

Commands
  detect                 List available providers as JSON.
  run --plan -           Read a batch of prompts as JSON on stdin, run them in
                         parallel, print results as JSON.

Safety properties (keep these if you edit the file):
  - Python standard library only. No shell=True, no eval, no downloads.
  - CLIs run headless in a fresh empty temp directory, in their most
    restricted mode (no tools / read-only sandbox), without saving sessions
    where the CLI supports it, and without loading user MCP servers where it
    supports that.
  - Network: only the local model servers on 127.0.0.1. Nothing else.
  - No secrets are read. Nothing is logged or written outside the per-call
    temp directory, which is removed afterwards.
"""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

DEFAULT_PRIORITY = ["codex", "gemini", "claude", "ollama", "lmstudio"]
CLI_VENDOR = {"codex": "openai", "gemini": "google", "claude": "anthropic"}
LOCAL_SERVERS = {  # fixed loopback addresses; not configurable on purpose
    "ollama": "http://127.0.0.1:11434",
    "lmstudio": "http://127.0.0.1:1234/v1",
}
MAX_OUTPUT_CHARS = 8000
MAX_PARALLEL = 6
GEMINI_STDIN_NOTE = "Follow the instructions given on standard input."


# ---------------------------------------------------------------- config

def config_path(cli_value: str | None) -> str:
    return os.path.expanduser(cli_value or "~/.config/council/config.json")


def load_config(path: str) -> dict:
    if not os.path.isfile(path):
        return {}
    with open(path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    if not isinstance(cfg, dict):
        raise ValueError("config must be a JSON object")
    return cfg


def priority(cfg: dict) -> list[str]:
    order = cfg.get("priority") or DEFAULT_PRIORITY
    return [p for p in order if p in DEFAULT_PRIORITY]


def model_for(cfg: dict, provider: str, override: str | None) -> str | None:
    model = override or (cfg.get("models") or {}).get(provider)
    if model is not None and (not isinstance(model, str) or model.startswith("-")):
        raise RuntimeError(f"{provider}: invalid model name")
    return model


def timeout_for(cfg: dict) -> int:
    try:
        return min(max(int(cfg.get("timeout_seconds", 240)), 10), 900)
    except (TypeError, ValueError):
        return 240


# ---------------------------------------------------------------- local servers

def local_json(url: str, payload: dict | None = None, timeout: float = 120.0) -> dict:
    if not url.startswith("http://127.0.0.1:"):
        raise RuntimeError("only local model servers are allowed")
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST" if data else "GET",
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (loopback only)
        return json.loads(resp.read().decode("utf-8"))


def server_models(name: str) -> list[str] | None:
    base = LOCAL_SERVERS[name]
    try:
        if name == "lmstudio":
            return [m.get("id", "") for m in local_json(base + "/models", timeout=1.5).get("data", [])]
        return [m.get("name", "") for m in local_json(base + "/api/tags", timeout=1.5).get("models", [])]
    except (urllib.error.URLError, OSError, ValueError):
        return None


# ---------------------------------------------------------------- detect

def detect(cfg: dict) -> list[dict]:
    found = []
    for name in ("codex", "gemini", "claude"):
        path = shutil.which(name)
        found.append({"provider": name, "kind": "cli", "vendor": CLI_VENDOR[name],
                      "available": bool(path),
                      "note": "installed (login not checked)" if path else "not installed"})
    for name in LOCAL_SERVERS:
        models = server_models(name)
        found.append({"provider": name, "kind": "local-server", "vendor": "local",
                      "available": bool(models), "models": models or [],
                      "note": "running" if models else "not running or no models"})
    order = priority(cfg)
    found.sort(key=lambda p: order.index(p["provider"]) if p["provider"] in order else len(order))
    return found


# ---------------------------------------------------------------- calls

def run_cli(name: str, prompt: str, model: str | None, timeout: int) -> str:
    exe = shutil.which(name)
    if not exe:
        raise RuntimeError(f"{name} is not installed")
    with tempfile.TemporaryDirectory(prefix="council-") as work:
        out_file = os.path.join(work, "last-message.txt")
        if name == "codex":
            cmd = [exe, "exec", "-", "--sandbox", "read-only", "--skip-git-repo-check",
                   "--ephemeral", "--ignore-user-config", "--color", "never",
                   "--cd", work, "--output-last-message", out_file]
        elif name == "claude":
            cmd = [exe, "-p", "--tools", "", "--strict-mcp-config",
                   "--no-session-persistence", "--output-format", "text"]
        else:  # gemini
            cmd = [exe, "-p", GEMINI_STDIN_NOTE, "--approval-mode", "plan",
                   "--extensions", "none", "--output-format", "text"]
        if model:
            cmd += ["--model", model]
        proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True,
                              cwd=work, timeout=timeout, check=False)
        if proc.returncode != 0:
            tail = (proc.stderr or proc.stdout or "").strip().splitlines()[-3:]
            raise RuntimeError(f"{name} exited {proc.returncode}: {' | '.join(tail)[:300]}")
        if name == "codex" and os.path.isfile(out_file):
            with open(out_file, encoding="utf-8") as fh:
                return fh.read().strip()
        return proc.stdout.strip()


def call(provider: str, prompt: str, cfg: dict, model_override: str | None,
         timeout: int) -> str:
    model = model_for(cfg, provider, model_override)
    if provider in CLI_VENDOR:
        return run_cli(provider, prompt, model, timeout)
    if provider == "ollama":
        if not model:
            raise RuntimeError("ollama: no model set (config models.ollama)")
        data = local_json(LOCAL_SERVERS["ollama"] + "/api/chat",
                          {"model": model, "stream": False,
                           "messages": [{"role": "user", "content": prompt}]}, timeout)
        return (data.get("message", {}).get("content") or "").strip()
    if provider == "lmstudio":
        model = model or (server_models("lmstudio") or [None])[0]
        if not model:
            raise RuntimeError("lmstudio: no model loaded")
        data = local_json(LOCAL_SERVERS["lmstudio"] + "/chat/completions",
                          {"model": model, "messages": [{"role": "user", "content": prompt}]},
                          timeout)
        return (data["choices"][0]["message"]["content"] or "").strip()
    raise RuntimeError(f"unknown provider '{provider}'")


def run_job(job: dict, cfg: dict, timeout: int) -> dict:
    tried = []
    for provider in job.get("providers") or []:
        if provider == "host":
            continue  # handled by the host agent itself
        try:
            text = call(provider, job["prompt"], cfg, job.get("model"), timeout)
            if not text:
                raise RuntimeError("empty response")
            return {"id": job["id"], "ok": True, "provider": provider,
                    "vendor": CLI_VENDOR.get(provider, "local"), "tried": tried,
                    "output": text[:MAX_OUTPUT_CHARS]}
        except (RuntimeError, subprocess.TimeoutExpired, urllib.error.URLError,
                OSError, ValueError, KeyError, IndexError) as exc:
            tried.append({"provider": provider, "error": str(exc)[:300]})
    return {"id": job["id"], "ok": False, "provider": None, "tried": tried,
            "output": "", "fallback": "host"}


def run_plan(plan_path: str, cfg: dict) -> list[dict]:
    if plan_path == "-":
        plan = json.load(sys.stdin)  # preferred: nothing touches the disk
    else:
        with open(plan_path, encoding="utf-8") as fh:
            plan = json.load(fh)
    jobs = plan["jobs"] if isinstance(plan, dict) else plan
    for job in jobs:
        if not isinstance(job.get("id"), str) or not isinstance(job.get("prompt"), str):
            raise ValueError("each job needs a string 'id' and 'prompt'")
    timeout = timeout_for(cfg)
    with concurrent.futures.ThreadPoolExecutor(max_workers=MAX_PARALLEL) as pool:
        return list(pool.map(lambda j: run_job(j, cfg, timeout), jobs))


# ---------------------------------------------------------------- main

def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--config", help="config file (default ~/.config/council/config.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("detect")
    run = sub.add_parser("run")
    run.add_argument("--plan", required=True,
                     help="'-' to read JSON from stdin (preferred), or a JSON file: "
                          "{\"jobs\": [{id, prompt, providers, model?}]}")
    args = ap.parse_args(argv)
    try:
        cfg = load_config(config_path(args.config))
        result = detect(cfg) if args.cmd == "detect" else run_plan(args.plan, cfg)
    except (OSError, ValueError, KeyError) as exc:
        print(json.dumps({"error": str(exc)}))
        return 2
    print(json.dumps(result, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
