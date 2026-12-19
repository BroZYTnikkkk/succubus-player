# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Updates from the GitHub repository's releases, in three channels:

- stable: releases (tag v0.67.0);
- beta: pre-releases (tag v0.67.0-beta.1), and the stable ones when newer;
- dev: the rolling pre-release "dev", built by GitHub Actions from every push to main (.github/workflows/dev.yml),
  offered only in developer mode, and the beta and stable ones when newer.

The plugin never installs itself: it downloads the release's succubus_player.elyx and opens the client's own install
sheet for it (PluginsController.showInstallDialog), the one a tap on a plugin file in a chat opens, with its Update
button. The file must be signed by an author (succubus_player.elyx.sig of the release, trust.py); only dev builds are
not, and the Dev channel warns about it. The release's notes are "What's new": shown before the update, and once more after it.
"""

import hashlib
import json
import os
import re
import time
import urllib.request

from java import jclass

from . import devmode
from .common import VERSION, _ctx, _log, on_ui, run_on_work
from .i18n import tr
from .trust import OLD_RELEASES, player_text, signer

REPO = "BroZYTnikkkk/succubus-player"
RELEASES_URL = "https://api.github.com/repos/%s/releases?per_page=30" % REPO
PAGE_URL = "https://github.com/%s/releases" % REPO
ASSET = "succubus_player.elyx"
SIGNATURE = ASSET + ".sig"
DEV_TAG = "dev"
MAX_SIZE = 32 * 1024 * 1024
CHECK_EVERY = 12 * 3600  # seconds between the checks at start

STABLE, BETA, DEV = 0, 1, 2
CHANNELS = (tr("Стабильный"), tr("Бета"), "Dev")
CHANNEL_HINTS = (tr("Только выпуски."), tr("Выпуски и предварительные версии: новое раньше, но бывают ошибки."),
                 tr("Сборка каждого изменения в репозитории, для разработчиков."))

_state = {"busy": False, "offered": None}


# -- versions

def version_key(text):
    """0.67.0 < 0.67.0.dev3 (a dev build after it); 0.67.0-beta.1 < 0.67.0-beta.1.dev2 < 0.67.0-beta.2 < 0.67.0."""
    text = str(text or "").strip().lstrip("vV")
    dev = 0
    match = re.search(r"[.+-]?dev\.?(\d+)$", text)
    if match:
        dev = int(match.group(1))
        text = text[:match.start()]
    pre_rank, pre_n = 1, 0  # a release ranks above its pre-releases
    match = re.search(r"-(alpha|beta|rc)\.?(\d*)$", text)
    if match:
        pre_rank = {"alpha": -2, "beta": -1, "rc": 0}[match.group(1)]
        pre_n = int(match.group(2) or 0)
        text = text[:match.start()]
    numbers = [int(part) if part.isdigit() else 0 for part in text.split(".")[:3]]
    numbers += [0] * (3 - len(numbers))
    return tuple(numbers) + (pre_rank, pre_n, dev)


def newer(a, b):
    return version_key(a) > version_key(b)


def channel(plugin):
    stored = plugin.get_setting("update_channel", None)
    if stored is None:  # 0.66 had only a switch for pre-releases in developer mode
        stored = BETA if plugin.get_setting(devmode.PRERELEASE, False) else STABLE
    try:
        value = int(stored)
    except (TypeError, ValueError):
        value = STABLE
    if value == DEV and not devmode.is_on(plugin):
        return BETA  # developer mode switched off: the nearest channel that is still offered
    return value if value in (STABLE, BETA, DEV) else STABLE


def channels_offered(plugin):
    return (STABLE, BETA, DEV) if devmode.is_on(plugin) else (STABLE, BETA)


# -- GitHub

def _get(url, limit, accept="application/vnd.github+json"):
    request = urllib.request.Request(url, headers={"User-Agent": "SuccubusPlayer/" + VERSION, "Accept": accept})
    with urllib.request.urlopen(request, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("too large")
    return data


def release_version(release):
    """A release's plugin version: its tag (v0.67.0), or for the dev build the line "version: ..." in its notes."""
    if release.get("tag_name") == DEV_TAG:
        match = re.search(r"^version:\s*(\S+)", release.get("body") or "", re.M)
        return match.group(1) if match else None
    tag = str(release.get("tag_name") or "")
    return tag[1:] if re.match(r"^v\d", tag) else None


def in_channel(release, chosen):
    if release.get("draft"):
        return False
    tag = release.get("tag_name")
    if tag == DEV_TAG:
        return chosen == DEV
    if not release.get("prerelease"):
        return True
    return chosen in (BETA, DEV)


def best(releases, chosen):
    """The newest release of the channel that has the plugin's file, as {version, notes, url, size, digest, page}."""
    found = None
    for release in releases:
        if not in_channel(release, chosen):
            continue
        version = release_version(release)
        asset = next((a for a in release.get("assets") or () if a.get("name") == ASSET), None)
        if version is None or asset is None:
            continue
        if found is None or newer(version, found["version"]):
            found = entry_of(release, asset, version)
    return found


def entry_of(release, asset, version):
    signature = next((a for a in release.get("assets") or () if a.get("name") == SIGNATURE), None)
    return {"version": version, "notes": notes_of(release), "url": asset.get("browser_download_url"),
            "signature_url": signature and signature.get("browser_download_url"),
            "size": int(asset.get("size") or 0), "digest": str(asset.get("digest") or ""),
            "page": release.get("html_url") or PAGE_URL, "dev": release.get("tag_name") == DEV_TAG,
            "beta": bool(release.get("prerelease")) and release.get("tag_name") != DEV_TAG,
            "date": str(release.get("published_at") or "")[:10]}


def all_versions(releases, with_dev):
    """Every release that has the plugin's file, newest first: the archive (Settings -> Updates -> All versions)."""
    found = []
    for release in releases:
        if release.get("draft") or (release.get("tag_name") == DEV_TAG and not with_dev):
            continue
        version = release_version(release)
        asset = next((a for a in release.get("assets") or () if a.get("name") == ASSET), None)
        if version is not None and asset is not None:
            found.append(entry_of(release, asset, version))
    found.sort(key=lambda item: version_key(item["version"]), reverse=True)
    return found


def fetch_all(plugin):
    """On a background thread: all_versions of the repository; dev builds only in developer mode."""
    releases = json.loads(_get(RELEASES_URL, 4 * 1024 * 1024).decode("utf-8"))
    return all_versions(releases, devmode.is_on(plugin))


def notes_of(release):
    """The release's notes as plain text: no Markdown marks, bullets as dots, the dev build's service lines out."""
    lines = []
    for line in (release.get("body") or "").replace("\r\n", "\n").split("\n"):
        if re.match(r"^(version|commit):", line):
            continue
        if lines and lines[-1] and re.match(r"^\s+\S", line) and not re.match(r"^\s*[-*]\s", line):
            lines[-1] += " " + line.strip().replace("**", "").replace("`", "")  # a bullet wrapped in CHANGELOG.md: one paragraph, the screen wraps it
            continue
        line = re.sub(r"^#+\s*", "", line)
        line = re.sub(r"^\s*[-*]\s+", "• ", line)
        line = line.replace("**", "").replace("`", "")
        lines.append(line.rstrip())
    return "\n".join(lines).strip()


def fetch(plugin):
    """On a background thread: the newest update of the chosen channel, or None when this one is the newest."""
    releases = json.loads(_get(RELEASES_URL, 4 * 1024 * 1024).decode("utf-8"))
    found = best(releases, channel(plugin))
    plugin.set_setting("update_checked_at", int(time.time()))
    if found is None or not newer(found["version"], VERSION):
        found = None
    from . import notices
    notices.player_found(plugin, found and found["version"])  # the count over Settings
    return found


def check_signature(update, sha256):
    """Raises unless an author signed this very file as this version. The releases from before the signatures are
    known by their sha256; a dev build has none: it comes only to who turned the Dev channel on."""
    version = update["version"]
    if update["dev"]:
        _log("update %s: a dev build, not signed" % version)
        return
    if OLD_RELEASES.get(version) == sha256:
        return
    signature = None
    if update.get("signature_url"):
        signature = _get(update["signature_url"], 4096, accept="application/octet-stream").decode("ascii").strip()
    name = signer(player_text(version, sha256), signature, "player")
    if name is None:
        raise ValueError(tr("нет подписи авторов плеера, такой файл плеер не ставит"))
    _log("update %s: signed by %s" % (version, name))


def download(update):
    """On a background thread: the release's file in the cache, its size, SHA-256 and the author's signature checked."""
    data = _get(update["url"], MAX_SIZE, accept="application/octet-stream")
    if update["size"] and len(data) != update["size"]:
        raise ValueError(tr("файл скачался не целиком"))
    digest = update["digest"]
    if digest.startswith("sha256:") and hashlib.sha256(data).hexdigest() != digest[7:].lower():
        raise ValueError(tr("контрольная сумма не совпала"))
    check_signature(update, hashlib.sha256(data).hexdigest())
    folder = os.path.join(str(_ctx().getCacheDir().getAbsolutePath()), "succubus_update")
    os.makedirs(folder, exist_ok=True)
    for name in os.listdir(folder):
        try:
            os.remove(os.path.join(folder, name))
        except OSError:
            pass
    path = os.path.join(folder, "succubus_player-%s.elyx" % re.sub(r"[^0-9A-Za-z.\-]", "_", update["version"]))
    with open(path, "wb") as out:
        out.write(data)
    return path


# -- what the user sees

def _fragment():
    return jclass("org.telegram.ui.LaunchActivity").getLastFragment()


def _context():
    fragment = _fragment()
    activity = fragment.getParentActivity() if fragment is not None else None
    return activity if activity is not None else jclass("org.telegram.ui.LaunchActivity").instance


def _bulletins(plugin):
    """Where a message is seen: the player's own bottom edge while it is open (a message of the screen under it
    would be hidden by the sheet), else the screen at the top."""
    player = getattr(plugin, "player", None) if plugin is not None else None
    sheet = getattr(player, "sheet", None)
    if sheet is not None and sheet.isShowing():
        return plugin.sheet_method("bulletins").invoke(sheet)
    return jclass("org.telegram.ui.Components.BulletinFactory").of(_fragment())


def say(plugin, text, button=None, action=None):
    """A message at the bottom of the screen; with a button when there is something to do."""
    try:
        context = _ctx()
        animation = context.getResources().getIdentifier("info", "raw",
                                                         context.getPackageName())
        factory = _bulletins(plugin)
        if action is not None:
            from .library_ui import Run
            factory.createSimpleBulletin(animation, text, button, Run(action)).setDuration(6000).show()
        else:
            factory.createSimpleBulletin(animation, text).show()
    except Exception as e:
        _log("update bulletin: %s" % e)
        from ui.bulletin import BulletinHelper
        BulletinHelper.show_info(text)


def check(plugin, manual=False):
    """Asks GitHub; a found update is offered (a dialog when asked for, a message with a button at start)."""
    if _state["busy"]:
        return
    _state["busy"] = True
    if manual:
        say(plugin, tr("Проверяю обновления…"))

    def job():
        try:
            update = fetch(plugin)
            error = None
        except Exception as e:
            update, error = None, e
        _state["busy"] = False

        def show():
            if error is not None:
                if manual:
                    say(plugin, tr("Не удалось проверить обновления: %s") % error)
                else:
                    _log("update check: %s" % error)
            elif update is None:
                if manual:
                    say(plugin, tr("У вас последняя версия: %s (%s).") % (VERSION, CHANNELS[channel(plugin)]))
            elif manual:
                offer(plugin, update)
            elif skipped(plugin, update["version"]):
                _log("update %s skipped by the user" % update["version"])
            elif _state["offered"] != update["version"]:
                _state["offered"] = update["version"]
                say(plugin, tr("Доступно обновление плеера: %s") % update["version"], tr("Подробнее"),
                    lambda: offer(plugin, update))
        on_ui(show)

    run_on_work(job)


def check_at_start(plugin):
    if not plugin.get_setting("update_auto", True):
        return
    try:
        last = int(plugin.get_setting("update_checked_at", 0))
    except (TypeError, ValueError):
        last = 0
    if time.time() - last >= CHECK_EVERY:
        check(plugin)


def skipped(plugin, version):
    """The user chose "Skip this version" for it, or for a newer one: the check at start says nothing."""
    mark = str(plugin.get_setting("update_skipped", "") or "")
    return bool(mark) and not newer(version, mark)


def offer(plugin, update):
    """The sheet with the notes: Update, Later, Skip this version."""
    from .update_sheet import UpdateSheet
    kind = tr("dev-сборка") if update["dev"] else (tr("бета") if "-" in update["version"] else "")

    def skip():
        plugin.set_setting("update_skipped", update["version"])
        say(plugin, tr("Версия %s пропущена. Проверить вручную: Настройки → Обновления.") % update["version"])

    UpdateSheet(_context(), update["version"], update["notes"], current=VERSION, kind=kind, size=update["size"],
                on_update=lambda: install(plugin, update), on_skip=skip, plugin=plugin).show()


FIRST_UPDATER = "0.67.0"  # the first version that updates itself (Settings -> Updates)


def offer_version(plugin, item, context=None, owner=None):
    """A version picked in the archive: its notes, then install it; an older one is a rollback, asked once more."""
    from .update_sheet import UpdateSheet
    version = item["version"]
    kind = tr("dev-сборка") if item["dev"] else (tr("бета") if item["beta"] else "")
    if newer(version, VERSION):
        mode, action = "newer", lambda: install(plugin, item)
    elif version == VERSION:
        mode, action = "reinstall", lambda: install(plugin, item)
    else:
        mode, action = "rollback", lambda: confirm_rollback(plugin, item, context, owner)
    UpdateSheet(_context(), version, item["notes"], current=VERSION, kind=kind, size=item["size"],
                on_update=action, mode=mode, plugin=plugin).show()


def confirm_rollback(plugin, item, context=None, owner=None):
    from .sheets import confirm
    version = item["version"]
    text = tr("Плеер скачает версию %s и откроет окно установки клиента поверх %s. Медиатека, плейлисты и "
              "настройки останутся. Модули, которым нужна версия новее, не запустятся, пока не обновишься.\n\n"
              "При запуске плеер не будет предлагать версии до %s включительно; обновиться можно в любой момент: "
              "Настройки → Обновления.") % (version, VERSION, VERSION)
    if newer(FIRST_UPDATER, version):
        text += "\n\n" + tr("В версии %s ещё нет обновлений из плеера: вернуться на новую можно будет только файлом "
                             "с GitHub.") % version
    confirm(context or _context(), tr("Откатиться на %s?") % version, text, tr("Откатиться"),
            lambda: install(plugin, item, rollback=True), owner=owner, icons=("msg_retry", "msg_download"),
            long_text=True)


def install(plugin, update, rollback=False):
    """Downloads the file, then opens the client's install sheet for it; the notes wait for the new version."""
    say(plugin, tr("Скачиваю %s…") % update["version"])

    def job():
        try:
            path = download(update)
        except Exception as e:
            text = tr("Не удалось скачать обновление: %s") % e  # e is gone once the except block ends
            on_ui(lambda: say(plugin, text))
            return
        plugin.set_setting("update_notes", json.dumps({"version": update["version"], "notes": update["notes"]}))
        if rollback:  # the start check would offer the version just left at once: it waits for a newer one
            plugin.set_setting("update_skipped", VERSION)

        def show():
            try:
                controller = jclass("com.exteragram.messenger.plugins.PluginsController").getInstance()
                controller.showInstallDialog(_fragment(), path)
            except Exception as e:
                plugin.report("update install", e)
        on_ui(show)

    run_on_work(job)


def whats_new(plugin):
    """Once after an update through the player: the notes of the version that now runs."""
    raw = plugin.get_setting("update_notes", "")
    if not raw:
        return
    try:
        saved = json.loads(raw)
    except ValueError:
        saved = {}
    if saved.get("version") != VERSION:
        if saved.get("version") and not newer(saved.get("version"), VERSION):
            plugin.set_setting("update_notes", "")  # an older offer, passed by
        return
    plugin.set_setting("update_notes", "")

    def show():
        from .update_sheet import UpdateSheet
        UpdateSheet(_context(), VERSION, saved.get("notes"), plugin=plugin).show()
    on_ui(show)
