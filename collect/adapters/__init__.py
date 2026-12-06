#!/usr/bin/env python3

"""Adapter registry. Adding a new AI tool means adding one module here."""
from . import claude_chat, claude_code, gemini, gemini_cli

ADAPTERS = {a.SOURCE: a for a in (claude_code, claude_chat, gemini, gemini_cli)}
