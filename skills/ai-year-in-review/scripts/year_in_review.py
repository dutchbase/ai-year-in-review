"""Create a local, aggregate AI usage summary from Claude Code and Codex logs."""

import argparse
from collections import defaultdict
from datetime import date
import json
from math import isfinite
import os
from pathlib import Path
import re
import sys
import tempfile

from local_logs import CLAUDE, CODEX, claude_requests, codex_usage, directory, project_for, scan


COUNTERS = ("input", "cache_read", "cache_write", "output")
UNKNOWN_MODEL = "Unknown model"


def longest_streak(days):
    previous, current, longest = 0, 0, 0
    for day in sorted(days):
        ordinal = day.toordinal()
        current = current + 1 if ordinal == previous + 1 else 1
        longest = max(longest, current)
        previous = ordinal
    return longest


def tokens(usages):
    totals = dict.fromkeys(COUNTERS)
    for usage in usages:
        for name, count in zip(COUNTERS, usage.tokens):
            if count is not None:
                totals[name] = (totals[name] or 0) + count
    return totals


def estimate(usages, prices, actual):
    measured = None
    priced, estimate_value, unallocated_snapshots = 0, 0, 0
    pricing_sources = set()
    for model, records in usages.items():
        for usage in records:
            unallocated_snapshots += int(usage.unallocated)
            if usage.unclassified or any(value is not None for value in usage.tokens):
                measured = (measured or 0) + sum(value or 0 for value in usage.tokens) + usage.unclassified
            effective_date = usage.at.date().isoformat()
            rates = next((rate for rate in prices["models"].get(model, [])
                          if rate["from"] <= effective_date <= rate.get("through", "9999-12-31")), None)
            if rates is None:
                continue
            raw_input, cache_read, cache_write, output = usage.tokens
            prompt_size = (raw_input or 0) + (cache_read or 0) + (cache_write or 0) + usage.unclassified
            if prompt_size > rates.get("threshold", float("inf")):
                token_rates = rates["long"]
            else:
                token_rates = rates
            fields = (("input", raw_input), ("cache_read", cache_read), ("output", output))
            if cache_write is not None and None not in usage.writes and sum(usage.writes) == cache_write:
                fields += tuple(zip(("cache_write_5m", "cache_write_1h"), usage.writes))
            for field, count in fields:
                rate = token_rates.get(field)
                if count and rate is not None:
                    priced += count
                    estimate_value += count * rate / 1_000_000
                    pricing_sources.add(prices["sources"][rates["source"]])
    return {"currency": "USD", "estimated_api_value": round(estimate_value, 9) if priced else None,
            "priced_tokens": priced, "total_tokens": measured,
            "coverage": priced / measured if measured else None, "rate_date": prices["checked"],
            "pricing_sources": sorted(pricing_sources), "exchange_rate": None, "actual_spend": actual,
            "unallocated_snapshots": unallocated_snapshots}


def billing_total(path):
    if path is None:
        return None
    try:
        with path.open(encoding="utf-8-sig") as handle:
            total = json.loads(handle.read(65_536))
            if handle.read(1):
                raise ValueError
        amount, currency = total["amount"], total["currency"]
        if (type(amount) not in (int, float) or not isfinite(amount) or amount < 0 or
                not isinstance(currency, str) or not re.fullmatch(r"[A-Z]{3}", currency)):
            raise ValueError
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        raise ValueError("Billing must be a readable JSON object with a nonnegative amount and a 3-letter currency.") from None
    return {"amount": amount, "currency": currency}


def roots_for(args):
    codex = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex").expanduser()
    claude = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude").expanduser()
    yield "Codex sessions", [codex / "sessions"], CODEX
    yield "Codex archives", [codex / "archived_sessions"], CODEX
    yield "Claude Code projects", [claude / "projects"], CLAUDE
    yield "Claude Code archives", [claude / "archived_projects", claude / "archives"], CLAUDE
    if args.project_root:
        yield "Additional project logs", args.project_root, None
    if args.log_root:
        yield "Additional log folders", args.log_root, None


def counts(sessions):
    children = sum(session.child for session in sessions)
    return {"sessions": len(sessions) - children, "subagent_sessions": children}


def session_report(args, prices, actual):
    sessions, sources, request_aliases = scan(roots_for(args))
    project_roots = [directory(str(root), resolve_relative=True) for root in args.project_root]
    scope = [directory(root, resolve_relative=True) for root in args.only_project]
    if None in scope:
        raise ValueError("could not resolve a selected project directory")
    roots = [root for root in (*scope, *project_roots) if root is not None]
    active = defaultdict(list)
    projects = defaultdict(list)
    days = set()
    for session in sessions.values():
        session_days = {day for day in session.days if day.year == args.year}
        if not session_days:
            continue
        cwd = session.cwd
        parent = sessions.get(session.parent)
        if cwd is None and parent is not None:
            cwd = parent.cwd
        project = project_for(cwd, roots)
        if scope and not any(root is not None and cwd is not None and isinstance(cwd, type(root))
                             and cwd.is_relative_to(root) for root in scope):
            continue
        days.update(session_days)
        active[session.agent].append(session)
        if project is not None:
            projects[project].append(session)

    merged_models = defaultdict(list)
    agents = []
    for agent in (CLAUDE, CODEX):
        agent_sessions = active[agent]
        if agent == CLAUDE:
            usages = claude_requests(agent_sessions, request_aliases)
        else:
            usages = (usage for session in agent_sessions
                      for usage in codex_usage(session, sessions.get(session.fork)))
        models = defaultdict(list)
        for usage in usages:
            if usage.at.astimezone().year != args.year:
                continue
            name = prices["aliases"].get(usage.model, usage.model)
            if name not in prices["models"]:
                name = UNKNOWN_MODEL
            models[name].append(usage)
            merged_models[name].append(usage)
        agents.append({"name": agent, **counts(agent_sessions),
                       "tokens": tokens(record for records in models.values() for record in records),
                       "models": [{"name": model, "tokens": tokens(records)}
                                  for model, records in sorted(models.items())]})

    project_rows = []
    ordering = sorted(projects, key=lambda project: (-len(projects[project]), str(project)))
    for index, project in enumerate(ordering, 1):
        name = f"Project {index}"
        if args.include_project_names and project.name:
            name = "".join(character for character in project.name if character.isprintable())[:100] or name
        project_rows.append({"name": name, **counts(projects[project])})
    period = {"start": min(days).isoformat() if days else None, "end": max(days).isoformat() if days else None}
    totals = {**counts([session for sessions_by_agent in active.values() for session in sessions_by_agent]),
              "projects": len(projects), "active_days": len(days), "longest_streak": longest_streak(days),
              "tokens": tokens(record for records in merged_models.values() for record in records)}
    return {"schema_version": 1, "year": args.year, "period": period, "totals": totals, "agents": agents,
            "projects": project_rows, "sources": [source.summary() for source in sources],
            "cost": estimate(merged_models, prices, actual)}


def save_report(report, path):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(report, handle, ensure_ascii=False, indent=2, allow_nan=False)
            handle.write("\n")
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    collect = commands.add_parser("collect", help="write an aggregate JSON summary")
    collect.add_argument("--year", type=int, default=date.today().year, help="calendar year in the local time zone")
    collect.add_argument("--output", type=Path, default=Path("summary.json"), help="destination .json file")
    collect.add_argument("--project-root", type=Path, action="append", default=[], help="search this project directory for JSONL logs and group its subdirectories")
    collect.add_argument("--log-root", type=Path, action="append", default=[], help="search this additional JSONL file or directory")
    collect.add_argument("--only-project", action="append", default=[], help="limit results to these project directories and their subdirectories")
    collect.add_argument("--include-project-names", action="store_true", help="include project folder names")
    collect.add_argument("--billing", type=Path, help="optional JSON with total amount and currency for the same scope")
    args = parser.parse_args()
    if not 1 <= args.year <= 9999:
        collect.error("year must be between 1 and 9999")
    if args.output.suffix.lower() != ".json":
        collect.error("output must be a .json file")
    try:
        if args.billing is not None and args.output.expanduser().resolve() == args.billing.expanduser().resolve():
            collect.error("output and billing must be different files")
        actual = billing_total(args.billing)
        prices = json.loads(Path(__file__).with_name("prices.json").read_text(encoding="utf-8"))
        save_report(session_report(args, prices, actual), args.output.expanduser())
    except ValueError as error:
        collect.error(str(error))
    except OSError:
        collect.error("could not read rates or write the summary file")
    return 0


if __name__ == "__main__":
    sys.exit(main())
