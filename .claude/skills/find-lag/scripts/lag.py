"""Finds what makes the player stutter, over adb. Standard library only.

    python lag.py state                          the phone, the client in front, whether a person is using it
    python lag.py measure [--save a.json]        late frames and the busiest threads, several runs
    python lag.py compare a.json b.json          before and after
    python lag.py trace [--seconds 5]            the slow frames and what was inside them
    python lag.py probe out.plugin [--seconds 8] writes a one-off plugin that samples the UI thread
    python lag.py probe-log                      its report, from logcat

adb: the ADB variable, else SCULPT_ANDROID_SDK, else PATH. It only reads: no taps, no installs."""

import argparse
import collections
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time

CLIENTS = ("com.exteragram.messenger", "org.telegram.messenger.web")
PROBE_ID = "succubus_lag_probe"
TICKS = 100.0  # clock ticks a second in /proc, the same on every Android


def find_adb():
    sdk = os.environ.get("SCULPT_ANDROID_SDK") or os.environ.get("ANDROID_HOME") or ""
    for path in (os.environ.get("ADB"), os.path.join(sdk, "platform-tools", "adb.exe") if sdk else None,
                 os.path.join(sdk, "platform-tools", "adb") if sdk else None, shutil.which("adb")):
        if path and os.path.exists(path):
            return path
    sys.exit("adb not found: set ADB to its path, or SCULPT_ANDROID_SDK to the Android SDK")


def shell(command, timeout=60):
    done = subprocess.run([find_adb(), "shell", command], capture_output=True, timeout=timeout)
    text = done.stdout.decode("utf-8", "replace").replace("\r\n", "\n")
    if not text and done.returncode:
        sys.exit("adb: " + done.stderr.decode("utf-8", "replace").strip())
    return text


def front():
    """The package of the window in front, or an empty string."""
    found = re.findall(r"mCurrentFocus=Window\{\S+ \S+ ([\w.]+)", shell("dumpsys window | grep mCurrentFocus"))
    return found[-1] if found else ""


def idle_seconds():
    """How long ago a person (or adb input) last touched the phone; None when it cannot be told."""
    text = shell("dumpsys power | grep mLastUserActivityTime; dumpsys gfxinfo com.android.systemui | grep Uptime:")
    touched = re.search(r"mLastUserActivityTime(?:\(excludingAttention\))?=(\d+)", text)
    now = re.search(r"Uptime: (\d+)", text)
    return (int(now.group(1)) - int(touched.group(1))) / 1000.0 if touched and now else None


def client(args):
    package = args.package or front()
    if package not in CLIENTS and not args.package:
        sys.exit("the client is not in front (%s): open the player, or pass --package" % (package or "nothing"))
    pid = shell("pidof %s" % package).split()
    if not pid:
        sys.exit("%s is not running" % package)
    return package, int(pid[0])


# -- measure

def thread_ticks(pid):
    """{tid: (name, ticks)} of every thread of the process."""
    out = {}
    for line in shell("cat /proc/%d/task/*/stat 2>/dev/null" % pid).splitlines():
        found = re.match(r"(\d+) \((.*)\) (.*)", line)
        if found:
            fields = found.group(3).split()
            out[int(found.group(1))] = (found.group(2), int(fields[11]) + int(fields[12]))
    return out


def frames(package):
    text = shell("dumpsys gfxinfo %s" % package)

    def number(pattern):
        found = re.search(pattern, text)
        return int(found.group(1)) if found else 0

    return {"frames": number(r"Total frames rendered: (\d+)"), "late": number(r"Janky frames: (\d+)"),
            "p50": number(r"\n50th percentile: (\d+)"), "p90": number(r"\n90th percentile: (\d+)"),
            "p99": number(r"\n99th percentile: (\d+)"), "slow_ui": number(r"Number Slow UI thread: (\d+)"),
            "slow_draw": number(r"Number Slow issue draw commands: (\d+)"),
            "bitmaps": number(r"Number Slow bitmap uploads: (\d+)")}


def one_run(package, pid, seconds):
    shell("dumpsys gfxinfo %s reset >/dev/null" % package)
    before, started = thread_ticks(pid), time.time()
    time.sleep(seconds)
    after, span = thread_ticks(pid), time.time() - started
    run = frames(package)
    run["late_pct"] = 100.0 * run["late"] / run["frames"] if run["frames"] else 0.0
    run["fps"] = run["frames"] / span
    cpu = collections.Counter()
    for tid, (name, ticks) in after.items():
        spent = ticks - before.get(tid, (name, 0))[1]
        if spent > 0:
            cpu["UI" if tid == pid else name] += 100.0 * spent / TICKS / span
    run["cpu"] = dict(cpu.most_common(12))
    run["cpu_all"] = sum(cpu.values())
    return run


def measure(args):
    package, pid = client(args)
    runs = []
    for i in range(args.runs):
        run = one_run(package, pid, args.seconds)
        runs.append(run)
        print("run %d: %4d frames, %5.1f fps, late %5.1f%%, frame p50 %d / p90 %d / p99 %d ms, CPU %.0f%%" % (
            i + 1, run["frames"], run["fps"], run["late_pct"], run["p50"], run["p90"], run["p99"], run["cpu_all"]))
    if not any(run["frames"] for run in runs):
        print("no frames: nothing moved on the screen")
    total = {"package": package, "seconds": args.seconds, "runs": runs}
    last = runs[-1]
    print("slow in the last run: UI thread %d, draw commands %d, bitmap uploads %d" % (
        last["slow_ui"], last["slow_draw"], last["bitmaps"]))
    print("busiest threads, % of one core (middle run):")
    middle = {name: statistics.median(run["cpu"].get(name, 0.0) for run in runs) for run in runs for name in run["cpu"]}
    for name in sorted(middle, key=lambda n: -middle[n])[:8]:
        print("  %5.1f  %s" % (middle[name], name))
    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            json.dump(total, f, indent=1)
        print("saved: %s" % args.save)


def compare(args):
    sides = []
    for path in (args.before, args.after):
        with open(path, encoding="utf-8") as f:
            sides.append(json.load(f)["runs"])
    print("%-10s %22s %22s" % ("", "before", "after"))
    for key, title in (("late_pct", "late, %"), ("p50", "p50, ms"), ("p90", "p90, ms"), ("p99", "p99, ms"),
                       ("fps", "fps"), ("cpu_all", "CPU, %")):
        cells = []
        for runs in sides:
            values = [run[key] for run in runs]
            cells.append("%.1f (%.1f-%.1f)" % (statistics.median(values), min(values), max(values)))
        print("%-10s %22s %22s" % (title, cells[0], cells[1]))
    late = [[run["late_pct"] for run in runs] for runs in sides]
    if max(min(late[0]), min(late[1])) <= min(max(late[0]), max(late[1])):
        print("the ranges of late frames overlap: this is not a proven difference yet, take more runs")


# -- trace

MARK = re.compile(r"^\s*(.+)-(\d+)\s+\(\s*[\d-]+\)\s+\[\d+\]\s+\S+\s+([\d.]+): tracing_mark_write: ([BE])(?:\|(\d+)(?:\|(.*))?)?")
SWITCH = re.compile(r"\s([\d.]+): sched_switch: prev_comm=.* prev_pid=(\d+) .*==> next_comm=.* next_pid=(\d+)")


def plain(name):
    """One name for the same work on different frames."""
    return re.sub(r"0x[0-9a-f]+|\d+", "#", name).strip()[:90]


def read_trace(lines, pid):
    """({"UI"|"RenderThread": [slice]}, {tid: [(on, off)]}); a slice: name, start, end, depth, tid, own (ms alone)."""
    stacks, done, running, on_cpu = {}, {"UI": [], "RenderThread": []}, {}, collections.defaultdict(list)
    threads = {pid: "UI"}
    for line in lines:
        found = MARK.match(line)
        if found:
            task, tid, at, kind, _owner, name = found.groups()
            tid, at = int(tid), float(at) * 1000
            if tid not in threads:
                if task.strip() != "RenderThread" or kind != "B" or int(_owner or 0) != pid:
                    continue
                threads[tid] = "RenderThread"
            stack = stacks.setdefault(tid, [])
            if kind == "B":
                stack.append({"name": name or "", "start": at, "depth": len(stack), "tid": tid, "inner": 0.0})
            elif stack:
                item = stack.pop()
                item["end"] = at
                item["ms"] = at - item["start"]
                item["own"] = item["ms"] - item["inner"]
                if stack:
                    stack[-1]["inner"] += item["ms"]
                done[threads[tid]].append(item)
            continue
        found = SWITCH.search(line)
        if found:
            at, off, on = float(found.group(1)) * 1000, int(found.group(2)), int(found.group(3))
            if off in running:
                on_cpu[off].append((running.pop(off), at))
            running[on] = at
    return done, on_cpu


def worked(spans, start, end):
    return sum(max(0.0, min(end, b) - max(start, a)) for a, b in spans if b > start and a < end)


def report_trace(lines, pid, budget):
    done, on_cpu = read_trace(lines, pid)
    for thread, root in (("UI", "Choreographer#doFrame"), ("RenderThread", "DrawFrame")):
        slices = done[thread]
        tops = []
        for s in sorted((s for s in slices if s["name"].startswith(root)), key=lambda s: (s["start"], s["depth"])):
            if not tops or s["start"] >= tops[-1]["end"]:  # the client may nest one frame's mark in another
                tops.append(s)
        slow = sorted((s for s in tops if s["ms"] > budget), key=lambda s: -s["ms"])
        print("\n%s: %d frames, %d longer than %.1f ms" % (thread, len(tops), len(slow), budget))
        for s in slow[:8]:
            busy = worked(on_cpu.get(s["tid"], ()), s["start"], s["end"])
            print("  at %.3f s: %6.1f ms, on a core %.1f ms%s" % (
                s["start"] / 1000, s["ms"], busy, "  <- mostly WAITING" if busy < s["ms"] / 2 else ""))
            inside = collections.Counter()
            for c in slices:
                if c is not s and c["tid"] == s["tid"] and c["start"] >= s["start"] and c["end"] <= s["end"]:
                    inside[plain(c["name"])] += c["own"]
            inside["(no name: Python, hooks, app code)"] += s["own"]
            for name, ms in inside.most_common(5):
                if ms >= 0.5:
                    print("      %6.1f ms  %s" % (ms, name))
        names = collections.defaultdict(list)
        for s in slices:
            names[plain(s["name"])].append(s["own"])
        print("  most time over the whole trace (own time):")
        for name, values in sorted(names.items(), key=lambda item: -sum(item[1]))[:8]:
            print("      %7.1f ms  x%-5d worst %6.1f  %s" % (sum(values), len(values), max(values), name))
    frames_ui = [s for s in done["UI"] if s["depth"] == 0]
    outside = sum(b - a for a, b in on_cpu.get(pid, ())) - sum(
        worked(on_cpu.get(pid, ()), s["start"], s["end"]) for s in frames_ui)
    print("\nUI thread on a core outside any named work (posted runnables, hooks): %.0f ms" % max(0.0, outside))


def trace(args):
    if args.file:
        with open(args.file, encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
        head = re.match(r"# lag.py pid=(\d+) budget=([\d.]+)", lines[0]) if lines else None
        if head is None:
            sys.exit("%s was not saved by lag.py trace --save" % args.file)
        report_trace(lines, int(head.group(1)), args.budget or float(head.group(2)))
    else:
        package, pid = client(args)
        rate = re.search(r"renderFrameRate ([\d.]+)", shell("dumpsys display"))
        budget = args.budget or 1000.0 / (float(rate.group(1)) if rate else 60.0)
        print("recording %d s of %s..." % (args.seconds, package))
        text = shell("atrace -t %d -b 32768 gfx view sched -a %s 2>/dev/null" % (args.seconds, package),
                     timeout=args.seconds + 90)
        if args.save:
            with open(args.save, "w", encoding="utf-8") as f:
                f.write("# lag.py pid=%d budget=%.2f\n" % (pid, budget) + text)
        report_trace(text.splitlines(), pid, budget)


# -- probe

PROBE = '''__id__ = "%(id)s"
__name__ = "Succubus lag probe"
__description__ = "One-off: samples the UI thread, then writes to logcat. Remove after use."
__author__ = "Succubus"
__version__ = "1.0.%(stamp)d"
__min_version__ = "11.12.0"

import collections
import sys
import threading
import time
import traceback

from android_utils import log, run_on_ui_thread
from base_plugin import BasePlugin
from java import jclass

DELAY, SECONDS, STEP = %(delay)r, %(seconds)r, 0.004


def owner(path):
    """The plugin a Python file belongs to."""
    parts = path.replace("\\\\", "/").split("/")
    if "plugins" in parts:
        rest = [p for p in parts[parts.index("plugins") + 1:] if p != "ElyxPlugins"]
        if rest:
            return rest[0]
    return parts[-1]


class Probe(BasePlugin):
    def on_plugin_load(self):
        self.alive = True
        self.ui = None
        run_on_ui_thread(self.mark)
        threading.Thread(target=self.guarded, name="lag-probe", daemon=True).start()

    def on_plugin_unload(self):
        self.alive = False

    def mark(self):
        self.ui = threading.get_ident()

    def guarded(self):
        try:
            self.sample()
        except Exception:
            for line in traceback.format_exc().splitlines():
                log("LAGPROBE error " + line)
        log("LAGPROBE done")

    def sample(self):
        time.sleep(DELAY)
        thread = jclass("android.os.Looper").getMainLooper().getThread()
        join = jclass("java.util.Arrays").toString
        java, python, leaf, owners = (collections.Counter() for _ in range(4))
        total = idle = in_python = 0
        end = time.monotonic() + SECONDS
        while self.alive and time.monotonic() < end:
            total += 1
            frame = sys._current_frames().get(self.ui)
            if frame is not None:
                in_python += 1
                leaf["%%s:%%d %%s" %% (frame.f_code.co_filename.split("/")[-1], frame.f_lineno, frame.f_code.co_name)] += 1
                seen, who = set(), None
                while frame is not None:
                    code = frame.f_code
                    seen.add("%%s %%s" %% (code.co_filename.split("/")[-1], code.co_name))
                    if "plugins" in code.co_filename:
                        who = owner(code.co_filename)  # the outermost one wins
                    frame = frame.f_back
                python.update(seen)
                owners[who or "?"] += 1
            else:
                stack = [s.split("(")[0].strip() for s in str(join(thread.getStackTrace())).strip("[]").split(", ")]
                if not stack[0] or "nativePollOnce" in stack[0]:
                    idle += 1
                else:
                    java[" < ".join(".".join(s.split(".")[-2:]) for s in stack[:4])] += 1
            time.sleep(STEP)
        log("LAGPROBE samples %%d: idle %%d, python %%d, java %%d" %% (total, idle, in_python, total - idle - in_python))
        for title, counter, count in (("plugin", owners, 10), ("python", python, 25), ("line", leaf, 15),
                                      ("java", java, 20)):
            for name, n in counter.most_common(count):
                log("LAGPROBE %%s %%d %%s" %% (title, n, name[:300]))
'''


def probe(args):
    source = PROBE % {"id": PROBE_ID, "stamp": int(time.time()), "delay": args.delay, "seconds": args.seconds}
    compile(source, args.out, "exec")
    with open(args.out, "w", encoding="utf-8", newline="\n") as f:
        f.write(source)
    print("%s: install it, start the action within %g s, then probe-log, then REMOVE the plugin %s"
          % (args.out, args.delay, PROBE_ID))


def probe_log(_args):
    lines = [line.split("LAGPROBE ", 1)[1] for line in shell("logcat -d | grep -a LAGPROBE").splitlines()
             if "LAGPROBE " in line]
    starts = [i for i, line in enumerate(lines) if line.startswith("samples")]
    print("\n".join(lines[starts[-1] if starts else 0:]) or "nothing in logcat yet")


def state(_args):
    package, idle = front(), idle_seconds()
    print("in front: %s%s" % (package or "nothing", "" if package in CLIENTS else " (not a client)"))
    for name in CLIENTS:
        print("%s: %s" % (name, "pid " + shell("pidof %s" % name).strip() if shell("pidof %s" % name).strip()
                          else "not running"))
    if idle is not None:
        print("last touch: %.0f s ago%s" % (idle, "  <- a person is using the phone, do not tap" if idle < 60 else ""))


def main():
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("state").set_defaults(run=state)
    p = commands.add_parser("measure")
    p.add_argument("--seconds", type=float, default=8)
    p.add_argument("--runs", type=int, default=3)
    p.add_argument("--package")
    p.add_argument("--save")
    p.set_defaults(run=measure)
    p = commands.add_parser("compare")
    p.add_argument("before")
    p.add_argument("after")
    p.set_defaults(run=compare)
    p = commands.add_parser("trace")
    p.add_argument("--seconds", type=int, default=5)
    p.add_argument("--budget", type=float, help="ms a frame may take; by default from the screen's rate")
    p.add_argument("--package")
    p.add_argument("--save", help="keep the raw trace")
    p.add_argument("--file", help="read a kept trace instead of recording")
    p.set_defaults(run=trace)
    p = commands.add_parser("probe")
    p.add_argument("out")
    p.add_argument("--seconds", type=float, default=8)
    p.add_argument("--delay", type=float, default=3)
    p.set_defaults(run=probe)
    commands.add_parser("probe-log").set_defaults(run=probe_log)
    args = parser.parse_args()
    args.run(args)


if __name__ == "__main__":
    main()
