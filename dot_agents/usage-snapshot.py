# /// script
# requires-python = ">=3.11"
# ///
"""Show each agent provider's quota windows with their reset times, to pick where delegated work goes.

Usage: uv run --no-project --script ~/.agents/usage-snapshot.py [--json] [--fresh]
       uv run --no-project --script ~/.agents/usage-snapshot.py --hook   (Claude Code PreToolUse hook)

With --hook it reads a `delegate_task` call on stdin (the T3 tool; claude.toml registers the hook), finds
the quota its `target` draws on, and answers in Claude Code's hook format: it denies the call when that
quota is `blocked`, naming the reset time, and otherwise adds the quota line to Claude's context. A
target it cannot place (another Claude login) passes with a note that its quota is unknown; a call with no
target inherits the parent's provider and passes silently.

Sources, read only (none of them spends quota):
- Claude: the Claude Code OAuth usage endpoint, with the login in ~/.claude/.credentials.json. A T3
  provider instance that logs in through its own CLAUDE_CODE_OAUTH_TOKEN is a different account and is
  not covered.
- Codex: the newest `rate_limits` event in ~/.codex/sessions or ~/.codex/archived_sessions. It is as old
  as the last Codex turn on this machine (`as_of`).
- Antigravity: `agy usage --json` (about 20 s), one row per quota group (Gemini models; Claude and GPT
  models).

The Claude endpoint answers 429 to repeated calls and `agy usage` is slow, so each source's reading is
kept in ~/.cache/agent-usage-snapshot.json and reused for 5 minutes (`--fresh` skips that). A source
that fails falls back to its last reading, shown with its `as_of` time. A window whose reset has passed
counts as empty.

Each window gets a verdict, and a provider takes its worst one (blocked > save > spend > ok):
- blocked: no quota left until the reset.
- save: under 15 % left, or the weekly window is used faster than its time passes (pace above 1.2).
- spend: a 5-hour window resets within the hour with at least 20 % left; that quota is lost if unused.
- ok: anything else.
"""
import json, shutil, subprocess, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

HOME = Path.home()
NOW = datetime.now(timezone.utc)
CACHE = HOME / ".cache" / "agent-usage-snapshot.json"
CACHE_TTL_S = 300
RANK = {"ok": 0, "spend": 1, "save": 2, "blocked": 3}


def parse_time(value):
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, timezone.utc)
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def raw(group, minutes, used, resets_at, as_of=None):
    """A reading as a source reports it: `used` in percent, times as ISO strings."""
    return {"group": group, "minutes": minutes, "used": used,
            "resets_at": parse_time(resets_at).isoformat() if resets_at is not None else None, "as_of": as_of}


def assess(provider, r):
    """Turn one reading into a window with its time left, pace and verdict, as of now."""
    used, resets_at, minutes = float(r["used"]), parse_time(r["resets_at"]), r["minutes"]
    if resets_at is not None and resets_at <= NOW:
        used, resets_at = 0.0, None  # the reading predates a reset
    left_s = (resets_at - NOW).total_seconds() if resets_at else None
    pace = None
    if left_s is not None and minutes:
        elapsed = 1 - left_s / (minutes * 60)
        if elapsed > 0.25:  # earlier the ratio is mostly noise
            pace = round(used / 100 / elapsed, 2)
    remaining = 100 - used
    if remaining <= 0:
        verdict = "blocked"
    elif remaining < 15 or (minutes >= 1440 and pace is not None and pace > 1.2):
        verdict = "save"
    elif minutes <= 300 and left_s is not None and left_s <= 3600 and remaining >= 20:
        verdict = "spend"
    else:
        verdict = "ok"
    return {"provider": provider, "group": r["group"], "window": "5h" if minutes <= 300 else "weekly",
            "used_pct": round(used, 1), "resets_at": resets_at.isoformat() if resets_at else None,
            "resets_in_min": round(left_s / 60) if left_s is not None else None,
            "pace": pace, "verdict": verdict, "as_of": r["as_of"]}


def claude():
    creds = HOME / ".claude" / ".credentials.json"
    token = json.loads(creds.read_text(encoding="utf-8"))["claudeAiOauth"]["accessToken"]
    req = urllib.request.Request(
        "https://api.anthropic.com/api/oauth/usage",
        headers={"Authorization": f"Bearer {token}", "anthropic-beta": "oauth-2025-04-20", "User-Agent": "claude-code"},
    )
    data = json.loads(urllib.request.urlopen(req, timeout=10).read())
    return [raw("~/.claude login", minutes, w["utilization"], w.get("resets_at"))
            for key, minutes in (("five_hour", 300), ("seven_day", 10080)) if (w := data.get(key))]


def tail_lines(path, size=4 << 20):
    with open(path, "rb") as f:
        f.seek(0, 2)
        f.seek(max(0, f.tell() - size))
        return f.read().decode("utf-8", "replace").splitlines()


def codex():
    roots = [HOME / ".codex" / "sessions", HOME / ".codex" / "archived_sessions"]
    files = sorted((p for r in roots if r.is_dir() for p in r.rglob("rollout-*.jsonl")),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files[:20]:
        for line in reversed(tail_lines(path)):
            if '"rate_limits"' not in line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            limits = (event.get("payload") or {}).get("rate_limits")
            if limits:
                group = limits.get("plan_type") or "codex"
                return [raw(group, w.get("window_minutes") or 0, w["used_percent"], w.get("resets_at"), event.get("timestamp"))
                        for key in ("primary", "secondary") if (w := limits.get(key))]
    raise RuntimeError("no rate_limits event in the Codex session logs")


def antigravity():
    agy = shutil.which("agy")
    if not agy:
        raise RuntimeError("agy not on PATH")
    out = subprocess.run([agy, "usage", "--json"], stdin=subprocess.DEVNULL, capture_output=True,
                         text=True, timeout=90, check=True).stdout
    return [raw(group["name"], 300 if b["window"] == "5h" else 10080, (1 - float(b["remaining_fraction"])) * 100, b.get("reset_time"))
            for group in json.loads(out)["command"]["data"]["groups"] for b in group["buckets"]]


SOURCES = {"claude": claude, "codex": codex, "antigravity": antigravity}


def read_all(fresh):
    try:
        cache = json.loads(CACHE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        cache = {}

    def read(name):
        hit = cache.get(name)
        if hit and not fresh and (NOW - parse_time(hit["fetched_at"])).total_seconds() < CACHE_TTL_S:
            return name, hit, None
        try:
            return name, {"fetched_at": NOW.isoformat(), "rows": SOURCES[name]()}, None
        except Exception as e:  # one provider's failure leaves the others readable
            err = f"{type(e).__name__}: {e}"
            if hit:  # fall back to the last good reading, dated
                for r in hit["rows"]:
                    r["as_of"] = r["as_of"] or hit["fetched_at"]
            return name, hit, err

    with ThreadPoolExecutor(len(SOURCES)) as pool:
        results = list(pool.map(read, SOURCES))
    rows, errors = [], {}
    for name, hit, err in results:
        if err:
            errors[name] = err
        if hit:
            cache[name] = hit
            rows += [assess(name, r) for r in hit["rows"]]
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    CACHE.write_text(json.dumps(cache, indent=1), encoding="utf-8")
    return rows, errors


# (providerInstanceId or driverKind, model prefix) -> (provider, group) in the snapshot; the first match wins
TARGETS = [
    ("codex", "", "codex", None),
    ("antigravity", "gemini", "antigravity", "Gemini Models"),
    ("antigravity", "", "antigravity", "Claude and GPT models"),
    ("claudeAgent", "", "claude", "~/.claude login"),
]


def describe(r):
    resets = f", resets {local(r['resets_at']):%m-%d %H:%M}" if r["resets_at"] else ""
    as_of = f", as of {local(r['as_of']):%m-%d %H:%M}" if r["as_of"] else ""
    return f"{r['window']} {r['used_pct']:.0f}% used{resets}{as_of} ({r['verdict']})"


def hook():
    call = json.load(sys.stdin)
    target = (call.get("tool_input") or {}).get("target") or {}
    instance = target.get("providerInstanceId") or target.get("driverKind") or ""
    if not instance:
        return  # the child inherits the parent's provider: nothing to compare
    model = target.get("model") or ""
    match = next(((p, g) for inst, prefix, p, g in TARGETS if instance == inst and model.startswith(prefix)), None)
    if match is None:
        note = f"usage-snapshot: no quota reading for target {instance or '(inherited)'}; treat its quota as unknown."
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))
        return
    provider, group = match
    rows, errors = read_all(False)
    mine = [r for r in rows if r["provider"] == provider and (group is None or r["group"] == group)]
    if not mine:
        why = errors.get(provider, "no reading")
        note = f"usage-snapshot: {provider} quota unknown ({why}); treat it as unknown, not free."
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))
        return
    worst = max((r["verdict"] for r in mine), key=RANK.get)
    label = f"{provider} / {mine[0]['group']}"
    others = sorted({f"{r['provider']} / {r['group']}" for r in rows if r["verdict"] == "spend"} - {label})
    lines = [f"usage-snapshot {label}: {worst}. " + "; ".join(describe(r) for r in mine) + "."]
    if others:
        lines.append("Quota that resets within the hour, lost unused: " + ", ".join(others) + ".")
    if worst == "blocked":
        lines.append("Delegate to another provider, or wait for the reset if it comes within 30 minutes.")
        out = {"hookEventName": "PreToolUse", "permissionDecision": "deny", "permissionDecisionReason": " ".join(lines)}
    else:
        if worst == "save":
            lines.append("Little quota left for its window: give it a short task or pick another provider.")
        out = {"hookEventName": "PreToolUse", "additionalContext": " ".join(lines)}
    print(json.dumps({"hookSpecificOutput": out}))


def local(iso):
    return parse_time(iso).astimezone()


def main():
    if "--hook" in sys.argv:
        try:
            hook()
        except Exception as e:  # a broken reading never blocks a delegation
            note = f"usage-snapshot hook failed ({type(e).__name__}: {e}); quota unknown."
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "additionalContext": note}}))
        return
    rows, errors = read_all("--fresh" in sys.argv)
    if "--json" in sys.argv:
        print(json.dumps({"now": NOW.isoformat(), "windows": rows, "errors": errors}, indent=1))
        return
    print(f"{'provider':<12} {'group':<22} {'window':<7} {'used':>5}  {'resets':<20} {'pace':>5}  verdict")
    verdicts = {}
    for r in rows:
        key = (r["provider"], r["group"])
        verdicts[key] = max(verdicts.get(key, "ok"), r["verdict"], key=RANK.get)
        resets = "-"
        if r["resets_at"]:
            mins = r["resets_in_min"]
            left = f"{mins // 60}h{mins % 60:02d}m" if mins < 1440 else f"{mins // 1440}d"
            resets = f"{local(r['resets_at']):%m-%d %H:%M} ({left})"
        pace = "-" if r["pace"] is None else f"{r['pace']:.2f}"
        as_of = f"  as of {local(r['as_of']):%m-%d %H:%M}" if r["as_of"] else ""
        print(f"{r['provider']:<12} {r['group'][:22]:<22} {r['window']:<7} {r['used_pct']:>4.0f}%  {resets:<20} {pace:>5}  {r['verdict']}{as_of}")
    print()
    for (provider, group), v in verdicts.items():
        print(f"{provider} / {group}: {v}")
    for name, err in errors.items():
        print(f"{name}: {'last reading shown' if any(r['provider'] == name for r in rows) else 'unknown'} ({err})")


if __name__ == "__main__":
    main()
