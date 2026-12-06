#!/usr/bin/env python3

"""Adapter registry. Adding a new AI tool means adding one module here."""
from . import claude_code, gemini

ADAPTERS = {a.SOURCE: a for a in (claude_code, gemini)}
