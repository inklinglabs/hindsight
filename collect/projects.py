#!/usr/bin/env python3

"""List every project found, with hours and sessions, so you can choose an allowlist.

This prints project names from every account, so it is for your eyes only.
Nothing is written. Run it after collect.collect.
"""
from collections import defaultdict

from .common import load_config
from .merge import active_seconds, eligible


def main():
    cfg = load_config()
    allow, deny = set(cfg["allowlist_projects"]), set(cfg["exclude_projects"])
    _, sessions, _ = eligible(cfg, private=True)
    rows = defaultdict(lambda: [0.0, 0, set()])
    for s in sessions:
        if s["project"]:
            row = rows[s["project"]]
            row[0] += active_seconds(s["_all"])
            row[1] += 1
            row[2].add(s["account"])
    if not rows:
        print("No projects found. Sources like chat exports do not record a project.")
        return
    print(f'{"hours":>6}  {"sessions":>8}  {"status":<11}  project (accounts)')
    for name, (secs, count, accounts) in sorted(rows.items(), key=lambda kv: -kv[1][0]):
        status = "excluded" if name in deny else "allowlisted" if name in allow else "-"
        print(f'{secs / 3600:6.1f}  {count:8d}  {status:<11}  {name} ({", ".join(sorted(accounts))})')


if __name__ == "__main__":
    main()
