#!/usr/bin/env python3

"""Stage 1a: run every adapter and write normalized, content-free records.

Run this on each Mac. Output goes to collected/<account>-<machine>/<source>.jsonl.
Copy the collected/ folders from your other machines next to this one, then
run collect.merge. No model calls, no network.
"""
import argparse
import json
from datetime import datetime, timezone

from .adapters import ADAPTERS
from .common import COLLECTED, INPUT, RECORD_KEYS, hostname, load_config


def write(label, adapter, ctx):
    out = COLLECTED / label / f"{adapter.SOURCE}.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with open(out, "w") as handle:
        meta = {"source": adapter.SOURCE, "account": ctx["account"], "machine": ctx["machine"],
                "fields": adapter.FIELDS, "collected_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        handle.write(json.dumps({"_meta": meta}) + "\n")
        for record in adapter.collect(ctx):
            assert set(record) == set(RECORD_KEYS), f"{adapter.SOURCE} emitted the wrong keys"
            handle.write(json.dumps(record) + "\n")
            count += 1
    print(f"{adapter.SOURCE}: {count} sessions -> {out.relative_to(COLLECTED.parent)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--machine", help="machine nickname (default: looked up in config.yaml by hostname)")
    parser.add_argument("--account", help="account nickname for this machine's local tools")
    args = parser.parse_args()
    cfg = load_config()

    host = hostname()
    entry = cfg["machines"].get(host, {})
    machine = args.machine or entry.get("name")
    account = args.account or entry.get("account")
    if not machine or not account:
        raise SystemExit(
            f'This machine ("{host}") is not in config.yaml. Add it under machines:\n'
            f"  {host}: {{name: <nickname>, account: <account>}}\n"
            "or pass --machine and --account."
        )
    if account not in cfg["accounts"]:
        raise SystemExit(f'Account "{account}" is not listed under accounts: in config.yaml.')

    skip = set(cfg["skip_sources"])
    for adapter in ADAPTERS.values():
        if adapter.KIND == "local" and adapter.SOURCE not in skip:
            write(f"{account}-{machine}", adapter, {"account": account, "machine": machine, "config": cfg})

    # Exports dropped in input/<account>/<source>/
    by_folder = {name: a for a in ADAPTERS.values() if a.KIND == "export" for name in a.INPUT_NAMES}
    if INPUT.exists():
        for folder in sorted(p for p in INPUT.glob("*/*") if p.is_dir()):
            acct, adapter = folder.parent.name, by_folder.get(folder.name)
            if adapter is None:
                print(f"skipped input/{acct}/{folder.name}: no export adapter for this source yet")
            elif acct not in cfg["accounts"]:
                print(f"skipped input/{acct}/{folder.name}: account not in config.yaml")
            elif adapter.SOURCE not in skip:
                write(f"{acct}-export", adapter, {"account": acct, "machine": "export", "path": folder, "config": cfg})


if __name__ == "__main__":
    main()
