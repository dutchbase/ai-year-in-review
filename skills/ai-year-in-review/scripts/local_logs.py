"""Read local JSONL rollouts without retaining transcript text."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
import gzip
import json
import ntpath
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import posixpath
import stat
import subprocess

try:
    from compression import zstd
except ImportError:
    zstd = None


CLAUDE = "Claude Code"
CODEX = "Codex"
MAX_LINE_BYTES = 16 * 1024 * 1024
LOG_SUFFIXES = (".jsonl", ".jsonl.zst", ".jsonl.gz")
READ_ERRORS = (OSError, EOFError) if zstd is None else (OSError, EOFError, zstd.ZstdError)


def mapping(value):
    return value if isinstance(value, dict) else {}


def string(value):
    return value if isinstance(value, str) and value else None


def number(value):
    return value if type(value) is int and 0 <= value < 2**63 else None


def timestamp(value):
    if not string(value) or len(value) < 19:
        return None
    try:
        return datetime.fromisoformat(value).astimezone(timezone.utc)
    except (ValueError, OverflowError, OSError):
        return None


def directory(value, *, resolve_relative=False):
    if not string(value) or "\0" in value:
        return None
    win = PureWindowsPath(value)
    if win.is_absolute():
        return PureWindowsPath(ntpath.normpath(value))
    if value.startswith("/"):
        return PurePosixPath(posixpath.normpath(value))
    if resolve_relative:
        try:
            # Keep the path spelling used in the logs, including directory aliases.
            return directory(str(Path(value).expanduser().absolute()))
        except (OSError, RuntimeError):
            return None
    return None


@dataclass(frozen=True)
class Usage:
    at: datetime
    model: str | None
    tokens: tuple
    writes: tuple = (None, None)
    unclassified: int = 0
    unallocated: bool = False


@dataclass
class Session:
    agent: str
    cwd: PurePosixPath | PureWindowsPath | None = None
    parent: tuple | None = None
    child: bool = False
    fork: tuple | None = None
    fork_cutoff: int | None = None
    started: datetime | None = None
    days: set = field(default_factory=set)
    requests: dict = field(default_factory=dict)
    snapshots: dict = field(default_factory=dict)


@dataclass
class Source:
    name: str
    directories: int = 0
    files: int = 0
    recognized_files: int = 0
    issues: int = 0

    def summary(self):
        if self.issues:
            status = "partial"
        elif self.recognized_files:
            status = "found"
        elif self.directories:
            status = "empty"
        else:
            status = "missing"
        return {"name": self.name, "status": status, "files": self.files,
                "recognized_files": self.recognized_files, "issues": self.issues}


def files_in(root, source, extras):
    try:
        mode = root.stat().st_mode
    except FileNotFoundError:
        source.issues += int(extras)
        return
    except OSError:
        source.issues += 1
        return
    source.directories += 1
    if stat.S_ISREG(mode) and root.name.lower().endswith(LOG_SUFFIXES):
        yield root
        return
    if not stat.S_ISDIR(mode):
        source.issues += 1
        return

    def unreadable(_):
        source.issues += 1

    for folder, dirs, files in os.walk(root, onerror=unreadable):
        if extras:
            dirs[:] = [name for name in dirs if name not in {".git", "node_modules", ".venv"}]
        dirs.sort()
        for name in sorted(files):
            if name.lower().endswith(LOG_SUFFIXES):
                path = Path(folder, name)
                if not path.is_symlink() and path.is_file():
                    yield path


def open_log(path):
    if path.suffix.lower() == ".gz":
        with gzip.open(path, "rb") as handle:
            yield handle
    elif path.suffix.lower() == ".zst":
        if zstd is not None:
            with zstd.open(path, "rb") as handle:
                yield handle
        else:
            with path.open("rb") as compressed, subprocess.Popen(
                    ["zstd", "-q", "-d", "-c"], stdin=compressed, stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL) as decompressor:
                yield decompressor.stdout
                if decompressor.wait() != 0:
                    raise OSError("zstd could not decode the log")
    else:
        with path.open("rb") as handle:
            yield handle


def rows(path, source):
    try:
        for handle in open_log(path):
            while (line := handle.readline(MAX_LINE_BYTES + 1)):
                if len(line) > MAX_LINE_BYTES:
                    source.issues += 1
                    while line and not line.endswith(b"\n"):
                        line = handle.readline(MAX_LINE_BYTES + 1)
                    continue
                if not line.strip():
                    continue
                try:
                    row = json.loads(line)
                    if not isinstance(row, dict):
                        raise ValueError
                    yield row
                except (ValueError, RecursionError):
                    source.issues += 1
    except READ_ERRORS:
        source.issues += 1


def claude_usage(at, message):
    counts = mapping(message.get("usage"))
    write = mapping(counts.get("cache_creation"))
    writes = tuple(number(write.get(key)) for key in (
        "ephemeral_5m_input_tokens", "ephemeral_1h_input_tokens"))
    tokens = tuple(number(counts.get(key)) for key in (
        "input_tokens", "cache_read_input_tokens", "cache_creation_input_tokens", "output_tokens"))
    if not any(value is not None for value in tokens) and not any(writes):
        return None
    if tokens[2] is None and all(value is not None for value in writes):
        tokens = (*tokens[:2], sum(writes), tokens[3])
    return Usage(at, string(message.get("model")), tokens, writes)


def merge_claude(sessions, request_aliases, path, row, at):
    session_id = string(row.get("sessionId"))
    if not session_id or row.get("type") not in ("user", "assistant", "system"):
        return False
    if not at:
        return True
    agent_id = string(row.get("agentId"))
    file_name = path.name.split(".jsonl", 1)[0]
    child_file = file_name.startswith("agent-") and ("subagents" in path.parts or row.get("isSidechain") is True)
    if child_file:
        agent_id = file_name.removeprefix("agent-")
    child = bool(agent_id and (child_file or row.get("isSidechain") is True))
    parent = (CLAUDE, session_id)
    key = (*parent, agent_id) if child else parent
    current = sessions.setdefault(key, Session(CLAUDE, child=child, parent=parent if child else None))
    current.cwd = current.cwd or directory(row.get("cwd"))
    current.days.add(at.astimezone().date())
    message = mapping(row.get("message"))
    usage = claude_usage(at, message) if row.get("type") == "assistant" else None
    if usage is None:
        return True
    request_id = string(row.get("requestId"))
    message_id = string(message.get("id"))
    identity = ("message", message_id) if message_id else ("request", request_id)
    if request_id and message_id:
        request_aliases.setdefault(message_id, ("request", request_id))
    if not message_id and not request_id:
        identity = ("usage", usage)
    previous = current.requests.get(identity)
    current.requests[identity] = combine_claude(previous, usage)
    return True


def combine_claude(previous, usage):
    if previous is None:
        return usage
    # A streamed message can be logged several times with progressively larger counters.
    return Usage(min(previous.at, usage.at), usage.model or previous.model,
                 tuple(max(v for v in pair if v is not None) if any(v is not None for v in pair)
                       else None for pair in zip(previous.tokens, usage.tokens)),
                 usage.writes if None not in usage.writes else previous.writes)


def codex_counts(value):
    return tuple(number(value.get(key)) for key in (
        "input_tokens", "cached_input_tokens", "cache_write_input_tokens", "output_tokens"))


def merge_codex(sessions, current, model, row, at):
    payload = mapping(row.get("payload"))
    kind = row.get("type")
    if kind == "session_meta" and current is None:
        identity = string(payload.get("id")) or string(payload.get("session_id"))
        if identity:
            source = payload.get("source")
            child = source == "subagent" or "subagent" in mapping(source)
            spawn = mapping(mapping(mapping(source).get("subagent")).get("thread_spawn"))
            parent = string(spawn.get("parent_thread_id")) or string(payload.get("parent_thread_id"))
            fork = string(payload.get("forked_from_id"))
            current = sessions.setdefault((CODEX, identity), Session(CODEX))
            current.child |= child
            current.parent = current.parent or ((CODEX, parent or fork) if parent or fork else None)
            current.fork = current.fork or ((CODEX, fork) if fork else None)
            if current.fork_cutoff is None:
                current.fork_cutoff = number(payload.get("forked_from_ordinal_exclusive"))
            current.cwd = current.cwd or directory(payload.get("cwd"))
            model = string(payload.get("model"))
            started = timestamp(payload.get("timestamp")) or at
            if started:
                current.started = min(current.started or started, started)
                current.days.add(started.astimezone().date())
    elif current is not None and at:
        ordinal = number(row.get("ordinal"))
        if current.fork_cutoff is not None and ordinal is not None and ordinal < current.fork_cutoff:
            return current, model
        event = payload.get("type") if kind == "event_msg" else None
        if kind == "turn_context" or event == "task_started":
            model = string(payload.get("model")) or model
            current.cwd = current.cwd or directory(payload.get("cwd"))
        if kind == "turn_context" or event in ("user_message", "agent_message", "task_started",
                                                "task_complete", "token_count"):
            current.days.add(at.astimezone().date())
        if event == "token_count":
            info = mapping(payload.get("info"))
            if info:
                total = codex_counts(mapping(info.get("total_token_usage")))
                last = codex_counts(mapping(info.get("last_token_usage")))
                key = (at, total, last)
                current.snapshots[key] = (string(payload.get("model")) or
                                          string(info.get("model")) or model or current.snapshots.get(key))
    return current, model


def codex_usage(session, ancestor):
    baseline = (None,) * 4
    inherited = set()
    if ancestor is not None and session.fork_cutoff is None:
        inherited = {(total, last) for _, total, last in ancestor.snapshots}
    for at, total, last in sorted(session.snapshots, key=lambda key: key[0]):
        observed_model = session.snapshots[at, total, last]
        if (total, last) in inherited:
            # Older forks can copy events with a new wall time and no explicit history boundary.
            baseline = total
            continue
        inherited.clear()
        if any(value is not None for value in total):
            # Equal cumulative values are frequent when only rate limits change.
            if total == baseline:
                continue
            reset = any(current < before for current, before in zip(total, baseline)
                        if current is not None and before is not None)
            starts_in_year = (session.started is not None and
                              session.started.astimezone().year == at.astimezone().year and
                              session.fork is None)
            unallocated = any(
                current is not None and current > 0 and before is None and request is None and not starts_in_year
                for current, before, request in zip(total, baseline, last)
            )
            delta = tuple(
                current - before if current is not None and before is not None and not reset
                else request if request is not None and (current is None or request <= current)
                else current if before is None and starts_in_year
                else None
                for current, before, request in zip(total, baseline, last)
            )
            baseline = tuple(current if current is not None or reset else before
                             for current, before in zip(total, baseline))
            if any(difference and difference != request for difference, request in zip(delta, last)):
                observed_model = None
        else:
            delta = last
            unallocated = False
        gross_input, cached, writes, output = delta
        fully_classified = gross_input is not None and cached is not None and cached + (writes or 0) <= gross_input
        uncached = gross_input - cached - (writes or 0) if fully_classified else None
        unknown_input = max((gross_input or 0) - (cached or 0) - (writes or 0), 0) if not fully_classified else 0
        if unallocated or any(value is not None for value in delta):
            yield Usage(at, observed_model, (uncached, cached, writes, output),
                        unclassified=unknown_input, unallocated=unallocated)


def scan(groups):
    sessions, sources, request_aliases = {}, [], {}
    seen = {}
    for name, roots, expected in groups:
        source = Source(name)
        sources.append(source)
        for root in roots:
            for path in files_in(root, source, extras=expected is None):
                source.files += 1
                if path in seen:
                    source.recognized_files += int(seen[path])
                    continue
                current, model, recognized = None, None, False
                for row in rows(path, source):
                    at = timestamp(row.get("timestamp"))
                    if expected != CLAUDE and row.get("type") in (
                            "session_meta", "turn_context", "event_msg", "response_item"):
                        current, model = merge_codex(sessions, current, model, row, at)
                        recognized |= current is not None
                    elif expected != CODEX:
                        recognized |= merge_claude(sessions, request_aliases, path, row, at)
                if recognized:
                    source.recognized_files += 1
                else:
                    source.issues += 1
                seen[path] = recognized
    return sessions, sources, request_aliases


def claude_requests(sessions, request_aliases):
    requests = {}
    for session in sessions:
        for identity, usage in session.requests.items():
            if identity[0] == "message":
                identity = request_aliases.get(identity[1], identity)
            requests[identity] = combine_claude(requests.get(identity), usage)
    return requests.values()


def project_for(cwd, roots):
    if cwd is None:
        return None
    matching = [root for root in roots if isinstance(cwd, type(root)) and cwd.is_relative_to(root)]
    if matching:
        return max(matching, key=lambda root: len(root.parts))
    native_path = PureWindowsPath if os.name == "nt" else PurePosixPath
    if isinstance(cwd, native_path):
        for path in (cwd, *cwd.parents):
            try:
                if (Path(path) / ".git").exists():
                    return path
            except OSError:
                continue
    return cwd
