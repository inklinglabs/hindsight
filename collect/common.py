#!/usr/bin/env python3

"""Shared helpers: config loading, the normalized session record, small utilities."""
import hashlib
import re
import socket
from datetime import date, datetime
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
COLLECTED = ROOT / "collected"
INPUT = ROOT / "input"

# Every adapter emits records with exactly these keys. A field an adapter
# cannot supply is None (never estimated) and is declared False in FIELDS.
RECORD_KEYS = (
    "session_id", "source", "account", "machine", "project", "project_path",
    "start", "end", "message_timestamps", "user_message_timestamps",
    "user_message_count", "tools", "models", "tokens", "pull_requests",
    "first_message_hash",
)
FIELD_NAMES = ("message_timestamps", "tools", "models", "tokens", "project", "pull_requests")


def load_config(path=None):
    path = Path(path) if path else ROOT / "config.yaml"
    if not path.exists():
        raise SystemExit(f"Missing {path}. Copy config.example.yaml to config.yaml and edit it.")
    cfg = yaml.safe_load(path.read_text()) or {}
    win = cfg.get("window") or {}
    for key in ("start", "end"):
        if isinstance(win.get(key), str):
            win[key] = date.fromisoformat(win[key])
    cfg["window"] = win
    cfg.setdefault("timezone", "America/Chicago")
    cfg.setdefault("accounts", {})
    cfg.setdefault("machines", {})
    cfg.setdefault("allowlist_projects", [])
    cfg.setdefault("project_aliases", {})
    cfg.setdefault("exclude_projects", [])
    cfg.setdefault("skip_sources", [])
    return cfg


def hostname():
    return re.sub(r"\.(lan|local|home)$", "", socket.gethostname())


def parse_ts(value):
    """ISO 8601 string to an aware datetime."""
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def first_message_hash(text):
    """Stable, content-free fingerprint of a session's first user message."""
    norm = " ".join((text or "").split())
    return hashlib.sha256(norm.encode()).hexdigest()[:16] if norm else None


def normalize_project(cwd, aliases=None):
    """Turn a working directory into (project name, home-relative path)."""
    if not cwd:
        return None, None
    path = re.sub(r"[/\\]\.claude[/\\]worktrees[/\\].*$", "", cwd.rstrip("/\\"))
    home = str(Path.home())
    shown = "~" + path[len(home):] if path.startswith(home) else path
    name = Path(path).name or shown
    for pattern, alias in (aliases or {}).items():
        if name == pattern or shown.endswith(pattern):
            return alias, shown
    return name, shown
