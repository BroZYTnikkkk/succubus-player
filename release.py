"""Publishes the version in metainfo.yml as a GitHub release, the one the player's updater offers (sculpt/updater.py).

    python release.py            check, build, then create release v<version> with succubus_player.elyx
    python release.py --dry-run  only check and print the notes

The title starts with the release's number in order (#27 · Succubus Player 0.93.1): every stable release and beta
counts, the dev build does not. A version with a dash (0.68.0-beta.1) becomes a pre-release: the Beta channel.
The notes are its section of CHANGELOG.md. Dev builds are not made here: GitHub Actions builds every push to main (.github/workflows/dev.yml).
Needs the GitHub CLI (gh), signed in with write access to the repository, and an author's key (sign.py): the player
installs only a signed update.
"""
import hashlib
import os
import re
import subprocess
import sys

import sign

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = "BroZYTnikkkk/succubus-player"


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as f:
        return f.read()


def fail(text):
    print("release: " + text)
    sys.exit(1)


def git(*args):
    return subprocess.run(["git"] + list(args), cwd=HERE, capture_output=True, text=True).stdout.strip()


def number(version):
    """The new release's number in order: the repository's releases before it, without the dev build, plus one."""
    found = subprocess.run(["gh", "release", "list", "-R", REPO, "-L", "1000", "--json", "tagName", "-q", ".[].tagName"],
                           capture_output=True, text=True)
    if found.returncode:
        fail("gh release list failed: " + found.stderr.strip())
    tags = [tag for tag in found.stdout.split() if tag not in ("dev", "v" + version)]
    return len(tags) + 1


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")  # the notes are Russian; a Windows console is not UTF-8
    dry = "--dry-run" in sys.argv
    version = re.search(r'^version:\s*"([^"]+)"', read("metainfo.yml"), re.M).group(1)
    code = re.search(r'^VERSION = "([^"]+)"', read("sculpt/common.py"), re.M).group(1)
    if version != code:
        fail("metainfo.yml says %s, sculpt/common.py says %s" % (version, code))
    if ".dev" in version:
        fail("%s is a dev version: dev builds come from GitHub Actions" % version)
    section = re.search(r"^## %s[ \t]*\n(.*?)(?=^## |\Z)" % re.escape(version), read("CHANGELOG.md"), re.M | re.S)
    if section is None or not section.group(1).strip():
        fail("CHANGELOG.md has no section for %s" % version)
    notes = section.group(1).strip()
    prerelease = "-" in version
    title = "#%d \u00b7 Succubus Player %s" % (number(version), version)
    print("%s (%s)\n\n%s\n" % (title, "pre-release, Beta channel" if prerelease else "release", notes))
    if dry:
        return
    if not sign.can_sign("player"):
        fail("no signing key on this computer, or the player does not know it: python sign.py")
    if sign.check():
        fail("modules/index.json has modules without a signature: python modules/build_index.py")
    if git("status", "--porcelain", "--untracked-files=no"):
        fail("commit everything first: the release is made from the pushed commit")
    git("fetch", "-q")
    head = git("rev-parse", "HEAD")
    if head != git("rev-parse", "@{u}"):
        fail("push first: the release points at a commit on GitHub")
    subprocess.run([sys.executable, os.path.join(HERE, "build.py")], check=True)
    built = os.path.join(HERE, "succubus_player.elyx")
    with open(built, "rb") as f:
        text = sign.trust().player_text(version, hashlib.sha256(f.read()).hexdigest())
    with open(built + ".sig", "w", encoding="ascii") as f:
        f.write(sign.sign(text))
    command = ["gh", "release", "create", "v" + version, built, built + ".sig", "-R", REPO,
               "--target", head, "--title", title, "--notes", notes]
    if prerelease:
        command.append("--prerelease")
    subprocess.run(command, check=True)


if __name__ == "__main__":
    main()
