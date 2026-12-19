"""Who changed what, and which commit a bug came from. Needs git and a signed-in gh.

    python changes.py                          the last three days, by person
    python changes.py --since v0.93.0          from a tag, a commit or a date (2026-12-18)
    python changes.py --after Twentis          everything pushed by the others since the last push of Twentis
    python changes.py --bug 75fb82a            the commits whose lines this fix replaced
    python changes.py --lines sculpt/fab.py:40-60    who wrote these lines

Every commit is made by Claude, so the person is the one who pushed it: GitHub keeps that (repository activity)."""
import argparse
import collections
import datetime
import json
import re
import subprocess
import sys

NAMES = {"BroZYTnikkkk": "BroNik"}  # GitHub login -> the name used in the project
SKIP = re.compile(r"\.(md|dex|png|jpg|elyx|sbm|sig)$|^modules/index\.json$")


def run(*args, check=True):
    done = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if check and done.returncode:
        sys.exit("%s: %s" % (" ".join(args[:3]), done.stderr.strip()))
    return done.stdout


def git(*args, check=True):
    return run("git", *args, check=check)


def pushes():
    """[(login's name, before, after)] of main, newest first."""
    url = git("remote", "get-url", "origin").strip()
    repo = re.sub(r"^.*github\.com[:/]|\.git$", "", url)
    lines = run("gh", "api", "--paginate", "repos/%s/activity?per_page=100&ref=refs/heads/main" % repo,
                "--jq", ".[] | [.actor.login, .before, .after] | @json").splitlines()
    return [(NAMES.get(who, who), before, after) for who, before, after in map(json.loads, lines)]


def people(found):
    """{commit: who pushed it}. A commit already on main belongs to its first push."""
    parents = {}
    for line in git("log", "--all", "--format=%H %P").splitlines():
        commit, *of = line.split()
        parents[commit] = of
    known = {}
    for number, (who, before, after) in enumerate(reversed(found)):
        stack = [after]
        while stack:
            commit = stack.pop()
            if commit in parents and commit not in known:
                known[commit] = who if number or commit == after else None  # older than what GitHub remembers
                stack += parents[commit]
    return {commit: who for commit, who in known.items() if who}


def commits(span):
    out = git("log", "--no-merges", "--format=%H%x1f%ad%x1f%s%x1f%(trailers:key=Fixes,valueonly,separator=%x20)",
              "--date=format-local:%d.%m %H:%M", *span)
    return [line.split("\x1f") for line in out.splitlines()]


def label(commit, known):
    date, subject = git("log", "-1", "--format=%ad%x1f%s", "--date=format-local:%d.%m.%Y", commit).strip().split("\x1f")
    return "%s  %s  %s  %s" % (commit[:7], date, known.get(commit, "not pushed yet or before 04.12.2026"), subject)


def report(span, known, but=None):
    by = collections.OrderedDict()
    for commit, date, subject, fixes in commits(span):
        who = known.get(commit, "?")
        if but is None or who.lower() != but.lower():
            by.setdefault(who, []).append((commit, date, subject, fixes))
    if not by:
        print("no commits")
    for who, rows in by.items():
        print("\n== %s: %d" % (who, len(rows)))
        for commit, date, subject, fixes in rows:
            print("%s  %s  %s" % (commit[:7], date, subject))
            for old in fixes.split():
                full = git("rev-parse", "--verify", "-q", old + "^{commit}", check=False).strip()
                print("         fixes " + (label(full, known) if full else old))


def blame(commit, path, start, count, tally):
    out = git("blame", "-w", "-M", "--porcelain", "-L", "%d,+%d" % (start, count), commit, "--", path, check=False)
    for line in out.splitlines():
        head = re.match(r"([0-9a-f]{40}) \d+ \d+", line)
        if head:
            tally[head.group(1)][path] += 1


def show(tally, known):
    for commit, files in sorted(tally.items(), key=lambda pair: -sum(pair[1].values())):
        print(label(commit, known))
        print("         lines: " + ", ".join("%s %d" % pair for pair in files.most_common(5)))


def bug(fix, known):
    """The lines a fix replaced or removed: who had written them."""
    tally, path, added = collections.defaultdict(collections.Counter), None, []
    for line in git("show", "-U0", "-w", "--format=", "--no-renames", fix).splitlines():
        if line.startswith("--- "):
            path = None if line.endswith("/dev/null") else line[6:]
        hunk = re.match(r"@@ -(\d+)(?:,(\d+))? \+", line)
        if hunk and path and not SKIP.search(path):
            start, count = int(hunk.group(1)), int(hunk.group(2) or 1)
            if count:
                blame(fix + "^", path, start, count, tally)
            else:
                added.append("%s:%d" % (path, start))
    print("fix: " + label(git("rev-parse", fix).strip(), known) + "\n\nwhose lines it replaced (suspects, not a verdict):")
    show(tally, known)
    if added:
        print("\nonly added here, so nobody's line to blame; look around with --lines: " + ", ".join(added[:12]))


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    ask = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("since", "after", "bug", "lines"):
        ask.add_argument("--" + name)
    args = ask.parse_args()
    found = pushes()
    known = people(found)
    if args.bug:
        bug(args.bug, known)
    elif args.lines:
        path, _, span = args.lines.rpartition(":")
        start, _, end = span.partition("-")
        tally = collections.defaultdict(collections.Counter)
        blame("HEAD", path, int(start), int(end or start) - int(start) + 1, tally)
        show(tally, known)
    elif args.after:
        last = next((after for who, _, after in found if who.lower() == args.after.lower()), None)
        if last is None:
            sys.exit("no pushes by %s; there are: %s" % (args.after, ", ".join(sorted({who for who, _, _ in found}))))
        report(["%s..origin/main" % last], known, args.after)
    else:
        since = args.since or (datetime.date.today() - datetime.timedelta(days=3)).isoformat()
        dated = re.fullmatch(r"\d{4}-\d\d-\d\d", since)
        report(["--since=%s 00:00" % since, "origin/main"] if dated else ["%s..origin/main" % since], known)


if __name__ == "__main__":
    main()
