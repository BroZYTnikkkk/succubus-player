# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Rows of what a service returned; they came with Mornye's search (Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""Rows of service results: the search and the album, playlist and author screens of the module mornye_search, the tag
editor's metadata search and the song card. The searching and downloading itself lives in that module."""

import json
import re

from java import dynamic_proxy, jclass

from .i18n import plural, tr
from .common import SEARCH_HISTORY, _dp, _log, advanced
from android_utils import run_on_ui_thread
from .ext_ui import ExtScreen
from .library_ui import TextChanged, card_plate, chip_colors, field_radius, field_roles, shaped
from . import popularity

URL = re.compile(r"^https?://", re.I)
SPLIT = re.compile(r",|&|;| feat\.| ft\.", re.I)
KINDS = {"album": tr("Альбом"), "playlist": tr("Плейлист"), "artist": tr("Исполнитель")}


class EditorAction(dynamic_proxy(jclass("android.widget.TextView$OnEditorActionListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onEditorAction(self, view, action_id, event):
        if self.action is not None:
            self.action()
        return True


def _key(title, artist):
    def clean(text):
        return re.sub(r"[\W_]+", "", str(text or "").casefold())
    return clean(artist) + "|" + clean(title)


def kind_of(item):
    kind = str(item.get("item_type") or "track").lower()
    return "track" if kind == "song" else kind


def filter_kind(filter_id):
    """The kind of result a service's filter asks for: "albums" and "album" alike; None when it is something else."""
    word = str(filter_id or "").lower()
    for kind, names in (("track", ("track", "song", "music")), ("album", ("album",)), ("artist", ("artist",)), ("playlist", ("playlist",))):
        if any(name in word for name in names):
            return kind
    return None


def mark_local(music, items):
    """Results the library already has (same author and title) get the path of the song on the phone."""
    local = {}
    # right after Telegram starts the library has not been read yet: its saved list stands in
    for track in music.tracks or music._load("library.json", []):
        local.setdefault(_key(track["title"], SPLIT.split(track["artist"])[0].strip()), track["path"])
        local[_key(track["title"], track["artist"])] = track["path"]
    for item in items or []:
        if isinstance(item, dict) and kind_of(item) == "track":
            first = SPLIT.split(item.get("artists") or "")[0].strip()
            path = local.get(_key(item.get("name"), item.get("artists"))) or local.get(_key(item.get("name"), first))
            if path:
                item["local_path"] = path
    return items


def seconds_of(item):
    try:
        ms = int(item.get("duration_ms") or 0)
        seconds = ms // 1000 if ms else int(item.get("duration") or 0)
    except (TypeError, ValueError):
        seconds = 0
    return "%d:%02d" % (seconds // 60, seconds % 60) if seconds else ""


def tracks_label(count):
    return "%d %s" % (count, plural(count, tr("песня"), tr("песни"), tr("песен")))


QUALITY_NAMES = {"LOSSLESS": ("FLAC Lossless", tr("16 бит, до 44,1 кГц")),
                 "HI_RES": (tr("FLAC высокого разрешения"), tr("24 бит, до 96 кГц")),
                 "HI_RES_LOSSLESS": (tr("FLAC Max высокого разрешения"), tr("24 бит, до 192 кГц"))}
HEALTH_COLORS = {"online": 0xFF24D47A, "offline": 0xFFFF5A66}  # anything else: amber
HEALTH_AMBER = 0xFFFFC247
LIVE_SEARCH_MS = 700  # a pause in typing this long searches what is typed
POPULAR_ARTISTS = 6  # rows of one answer whose popularity is asked of Last.fm or Deezer
POPULAR_TRACKS = 20
SUGGESTIONS = 6
SECTIONS = (("artist", tr("Исполнители")), ("album", tr("Альбомы")), ("playlist", tr("Плейлисты")), ("track", tr("Песни")))
# the library's own icons (library_ui: all songs, albums, authors, playlists), so search and library match
FILTER_ICONS = {"track": "su_all_songs", "song": "su_all_songs", "music": "su_all_songs", "album": "su_disc",
                "artist": "msg_contacts", "playlist": "su_playlists", "video": "msg_video"}


def signed(color):
    """An ARGB color as Java's int: Python's 0xFF... is past its range."""
    return color - (1 << 32) if color >= (1 << 31) else color


class FocusChanged(dynamic_proxy(jclass("android.view.View$OnFocusChangeListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onFocusChange(self, view, focused):
        if self.action is not None:
            self.action(bool(focused))


class RemoteRows(ExtScreen):
    """Shared by the search and the album, playlist and author screens: rows of what a service returned."""

    popular_waiting = None

    def popular(self, kind, item, apply):
        """apply(found) on the UI thread once the popularity is known: the extension's own at once, else looked up
        later (fetch_popular) for the first rows of each kind."""
        found = popularity.from_item(item)
        if found:
            apply(found)
            return
        if self.popular_waiting is None:
            self.popular_waiting = []
        self.popular_waiting.append((kind, str(item.get("name") or ""), str(item.get("artists") or ""), apply))

    def fetch_popular(self):
        waiting, self.popular_waiting = self.popular_waiting or [], []
        plugin = self.owner.plugin
        if not waiting or not (plugin.get_setting("popularity_spotify", True) or plugin.get_setting("popularity_deezer", True)
                               or plugin.get_setting("lastfm_key", "")):
            return
        artists = [w for w in waiting if w[0] == "artist"][:POPULAR_ARTISTS]
        tracks = [w for w in waiting if w[0] == "track"][:POPULAR_TRACKS]

        def task(manager):
            out = []
            for kind, name, artist, apply in artists + tracks:
                if not self.alive:
                    break
                found = popularity.lookup(plugin, kind, name, artist)
                if found:
                    out.append((apply, found))
            return out

        def done(results):
            for apply, found in results:
                self.guarded(apply, found)

        self.run(task, done, lambda text: None)

    def popular_view(self, found):
        """A label with listeners, fans or plays; or five bars for a share of the top."""
        text = popularity.describe(found)
        if text:
            label = self.label(12, "textSecondary")
            label.setText(text)
            label.setSingleLine(True)
            return label
        count = popularity.bars(found.get("share") or 0.0)
        if not count:
            return None
        owner = self.owner
        Bitmap = jclass("android.graphics.Bitmap")
        width, height = _dp(22), _dp(12)
        bitmap = Bitmap.createBitmap(width, height, jclass("android.graphics.Bitmap$Config").ARGB_8888)
        canvas = jclass("android.graphics.Canvas")(bitmap)
        paint = jclass("android.graphics.Paint")(1)
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        step = width / 5.0
        for index in range(5):
            color = owner.color("accent") if index < count else ColorUtils.setAlphaComponent(owner.color("textSecondary"), 70)
            color = int(color) & 0xFFFFFFFF
            paint.setARGB(color >> 24, (color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF)
            top = height * (0.6 - 0.15 * index)
            rect = jclass("android.graphics.RectF")(float(index * step + _dp(1)), float(max(0.0, top)), float((index + 1) * step - _dp(1)), float(height))
            canvas.drawRoundRect(rect, float(_dp(1)), float(_dp(1)), paint)
        view = jclass("android.widget.ImageView")(owner.context)
        view.setImageBitmap(bitmap)
        view.setContentDescription(tr("Популярность: %d из 5") % count)
        return view

    def remote_image(self, item, round_image=False, size=48):
        owner = self.owner
        radius = _dp(size // 2) if round_image else int(shaped(_dp(self.look.row_radius)))
        image = jclass("org.telegram.ui.Components.BackupImageView")(owner.context)
        image.setRoundRadius(radius)
        image.setBackground(owner.rounded(owner.color("surfaceContainer"), radius))
        url = item.get("cover_url") or item.get("images") or ""
        if isinstance(url, list):
            url = url[0] if url else ""
        if isinstance(url, dict):
            url = url.get("url") or ""
        if url:
            image.setImage(str(url), "96_96", None)
        return image

    def card(self, container, title=None, action=None):
        """A section: its name (with an arrow when it opens more of its kind), then its rows on a rounded plate."""
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        if title:
            head = self.heavy_label(self.look.card_head_sp, "text", self.look.preview_heavy)
            head.setText(title)
            place = Params(-1, -2)
            place.setMargins(_dp(20), _dp(20), _dp(20), _dp(8))
            if action is not None:
                owner = self.owner
                line = jclass("android.widget.LinearLayout")(owner.context)
                line.setOrientation(0)
                line.setGravity(16)
                line.addView(head, Params(-2, -2))
                arrow = jclass("android.widget.ImageView")(owner.context)
                owner.set_icon(arrow, ("msg_arrowright", "arrow_more"))
                self.tint_icon(arrow, "textSecondary")
                at = owner.params(18, 18)
                at.setMarginStart(_dp(4))
                line.addView(arrow, at)
                line.setBackground(owner.selector(_dp(12)))
                line.setContentDescription(tr("%s, показать все") % title)
                self.click(line, action)
                place.setMargins(_dp(14), _dp(14), _dp(14), _dp(2))
                line.setPadding(_dp(6), _dp(6), _dp(6), _dp(6))
                container.addView(line, place)
            else:
                container.addView(head, place)
        plate = jclass("android.widget.LinearLayout")(self.owner.context)
        plate.setOrientation(1)
        plate.setPadding(0, _dp(4), 0, _dp(4))
        if self.look.divider:
            # rows divided by hairlines lie on the page itself, edge to edge
            place = Params(-1, -2)
        else:
            plate.setBackground(card_plate(self.owner, _dp(self.look.card_radius), self.look))
            place = Params(-1, -2)
            place.setMargins(_dp(12), 0, _dp(12), 0)
        container.addView(plate, place)
        return plate

    def item_rows(self, container, items):
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = kind_of(item)
            if kind == "track":
                self.track_row(container, item)
                continue
            details = KINDS.get(kind, kind) + (" · %s" % item["artists"] if item.get("artists") and kind != "artist" else "")
            _, _, second = self.item_row(container, item.get("name") or "", details,
                                         lambda i=item, k=kind: self.owner.open_remote(k, i.get("provider_id"), i.get("id"), i),
                                         image=self.remote_image(item, kind == "artist"))
            if kind == "artist" and second is not None:
                def apply(found, view=second, base=details):
                    words = popularity.describe(found)
                    if words:
                        view.setText("%s · %s" % (base, words))
                self.popular("artist", item, apply)

    def badge(self, text, role, outline=False):
        owner = self.owner
        view = self.label(11, role, True)
        view.setText(text)
        view.setPadding(_dp(6), _dp(1), _dp(6), _dp(1))
        if outline:
            frame = jclass("android.graphics.drawable.GradientDrawable")()
            frame.setCornerRadius(float(_dp(4)))
            frame.setStroke(_dp(1), owner.color(role))
            view.setBackground(frame)
        else:
            tint = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("accent"), 40)
            view.setBackground(owner.rounded(tint, _dp(4)))
        return view

    def track_row(self, container, item, second=None, number=None):
        """Cover (or the number on an album), title, author (or what `second` says) with badges; a tap
        downloads it, or plays it if it is here; ⋯ for the rest."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        LinearLayout = jclass("android.widget.LinearLayout")
        local = bool(item.get("local_path"))
        row = LinearLayout(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(12), _dp(8), _dp(4), _dp(8))
        row.setMinimumHeight(_dp(64))
        if number is not None:
            place_number = self.label(16, "textSecondary")
            place_number.setText(str(number))
            place_number.setGravity(17)
            row.addView(place_number, owner.params(36, 48))
        else:
            row.addView(self.remote_image(item), owner.params(48, 48))
        column = LinearLayout(owner.context)
        column.setOrientation(1)
        name = self.label(16, "text")
        name.setText(item.get("name") or "")
        column.addView(name)
        line = LinearLayout(owner.context)
        line.setOrientation(0)
        line.setGravity(16)
        artist = self.label(13, "textSecondary")
        artist.setText(second if second is not None else (item.get("artists") or ""))
        line.addView(artist, Params(-2, -2, 0.0))
        if item.get("explicit") is True or str(item.get("explicit")).lower() in ("1", "true"):
            at = Params(-2, -2)
            at.setMarginStart(_dp(6))
            line.addView(self.badge("E", "textSecondary", True), at)
        if item.get("audio_quality") and advanced(owner.plugin):
            at = Params(-2, -2)
            at.setMarginStart(_dp(6))
            line.addView(self.badge(str(item["audio_quality"]), "accent"), at)
        if local:
            folder = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(folder, ("msg_folders", "msg2_folder"))
            self.tint_icon(folder, "accent")
            folder.setContentDescription(tr("Уже есть на телефоне"))
            at = owner.params(16, 16)
            at.setMarginStart(_dp(6))
            line.addView(folder, at)
        column.addView(line)
        if True:  # in albums and playlists too, not only in the search
            def apply(found, line=line):
                view = self.popular_view(found)
                if view is not None:
                    at = Params(-2, -2)
                    at.setMarginStart(_dp(8))
                    line.addView(view, at)
            self.popular("track", item, apply)
        place = Params(0, -2, 1.0)
        place.setMarginStart(_dp(14))
        row.addView(column, place)
        if local:
            row.addView(self.icon_button(("msg_played", "player_play"), tr("Слушать с телефона"), self.play_local, item), owner.params(40, 40))
        row.addView(self.icon_button(("ic_ab_other", "msg_more"), tr("Ещё: %s") % (item.get("name") or ""), self.track_menu, item, row), owner.params(40, 40))
        row.setBackground(owner.selector(0))
        self.click(row, self.track_pressed, item)
        self.long_click(row, lambda view: self.track_menu(item, view))
        row.setContentDescription("%s, %s%s" % (item.get("name") or "", item.get("artists") or "", tr(", уже есть на телефоне") if local else ""))
        container.addView(row, Params(-1, -2))

    def track_pressed(self, item):
        if item.get("local_path"):
            self.play_local(item)
        elif getattr(getattr(self.owner.plugin, "extensions", None), "listen", None) is not None:
            self.listen(item)
        elif self.owner.plugin.get_setting("download_direct", False):
            self.download([item], False)
        else:
            self.pick_service(item)

    def listen(self, item):
        """The song plays without going to the library (mornye_search's listen): fetched into the cache, then
        played; a newer tap wins."""
        extensions = self.owner.plugin.extensions
        name = item.get("name") or tr("песню")
        token = object()
        self.owner.listen_token = token
        self.say(tr("Загружаю «%s» послушать…") % name)

        def done(result):
            if getattr(self.owner, "listen_token", None) is not token:
                return  # another song was tapped since
            if not result.get("success"):
                if result.get("error_type") == "verification_required" and result.get("service")                         and getattr(extensions, "verify_service", None) is not None:
                    self.ask_check(item, result["service"])
                elif result.get("error_type") != "cancelled":
                    self.say(tr("Не получилось загрузить «%s». %s") % (name, result.get("error") or ""))
                return
            track = {"path": result["file_path"], "title": item.get("name") or result.get("title") or "",
                     "artist": item.get("artists") or result.get("artist") or "", "album": item.get("album_name") or "",
                     "duration": int(item.get("duration_ms") or 0) // 1000}
            self.owner.play([track], 0, name)

        self.run(lambda manager: extensions.listen(dict(item)), done)

    def ask_check(self, item, service, then=None):
        """Every download service wants its session check first: the check, then the song again."""
        from .sheets import confirm
        extensions = self.owner.plugin.extensions
        manager = getattr(extensions, "manager", None)
        label = getattr(manager.manifest(service) if manager is not None else None, "display_name", None) or service
        confirm(self.owner.context, tr("Нужна проверка"),
                tr("«%s» просит пройти проверку, прежде чем отдать песню. Страница сервиса откроется здесь же.") % label,
                tr("Пройти проверку"), lambda: extensions.verify_service(service, self.say, then or (lambda: self.listen(item))),
                owner=self.owner, icons=("msg_permissions", "msg_secret"))

    def play_local(self, item):
        track = self.owner.data.by_path.get(item["local_path"])
        if track is not None:
            self.owner.play([track], 0, item.get("name") or "")
        else:
            self.say(tr("Песня ещё не в медиатеке: открой «Медиатеку», чтобы она нашлась."))

    def send_local(self, item):
        from .send_chat import send_files_to_chat
        send_files_to_chat(self.owner.plugin, [item["local_path"]], say=self.say)

    def track_menu(self, item, anchor):
        owner = self.owner
        menu = owner.make_menu(anchor, False)
        later = owner.player.start_menu()
        icon = owner.resource
        if item.get("local_path"):
            menu.add(icon("msg_played"), tr("Слушать с телефона"), later(lambda: (menu.dismiss(), self.play_local(item))))
            # DESIGN: icon and menu placement for "Отправить в чат…" on an already-downloaded search result
            menu.add(icon("msg_forward") or icon("msg_share"), tr("Отправить в чат…"),
                     later(lambda: (menu.dismiss(), self.send_local(item))))
        if not item.get("local_path") and getattr(getattr(owner.plugin, "extensions", None), "listen", None) is not None:
            menu.add(icon("msg_played"), tr("Слушать без сохранения"), later(lambda: (menu.dismiss(), self.listen(item))))
        menu.add(icon("msg_download"), tr("Скачать из…"), later(lambda: (menu.dismiss(), self.pick_service(item))))
        menu.add(icon("msg_download"), tr("Скачать основным сервисом"), later(lambda: (menu.dismiss(), self.download([item], False))))
        menu.add(icon("msg_played"), tr("Скачать и слушать"), later(lambda: (menu.dismiss(), self.download([item], True))))
        if not item.get("local_path") and getattr(getattr(owner.plugin, "extensions", None), "fetch_for_chat", None) is not None:
            menu.add(icon("msg_forward") or icon("msg_share"), tr("Скачать в чат…"),
                     later(lambda: (menu.dismiss(), self.download_to_chat(item))))
        if item.get("album_id"):
            menu.add(icon("msg_media"), tr("Открыть альбом"), later(lambda: (menu.dismiss(), owner.open_remote(
                "album", item.get("provider_id"), item["album_id"], {"name": item.get("album_name"), "cover_url": item.get("cover_url")}))))
        if item.get("artist_id"):
            menu.add(icon("msg_contacts"), tr("Открыть исполнителя"), later(lambda: (menu.dismiss(), owner.open_remote(
                "artist", item.get("provider_id"), item["artist_id"], {"name": item.get("artists")}))))
        owner.player.show_menu(menu)

    def pick_service(self, item):
        """The module mornye_search's "Download from" sheet."""
        modules = getattr(self.owner.plugin, "modules", None)
        sheet = modules.get("download_sheet") if modules is not None else None
        if sheet is None:
            self.say(tr("Скачивание — в модуле «Mornye: поиск и загрузки»: Настройки → Модули."))
            return
        sheet(self, item).show()

    def download_to_chat(self, item):
        """A song straight into a chat, not onto the phone (BroNik 2026-12-11: to keep songs in one's own chat or send
        one to a friend): fetched into the cache while the player stays open (a service's check needs it), then the
        client's chat picker; the library never sees the file."""
        extensions = self.owner.plugin.extensions
        name = item.get("name") or tr("песню")
        self.say(tr("Скачиваю «%s» для чата…") % name)

        def done(result):
            _log("to chat: %s, %s" % (name, {k: result.get(k) for k in ("success", "error_type", "error", "service")}))
            if not result.get("success") or not result.get("file_path"):
                if result.get("error_type") == "verification_required" and result.get("service") \
                        and getattr(extensions, "verify_service", None) is not None:
                    self.ask_check(item, result["service"], lambda: self.download_to_chat(item))
                elif result.get("error_type") != "cancelled":
                    self.say(tr("Не получилось загрузить «%s». %s") % (name, result.get("error") or ""))
                return
            from .send_chat import pick_chats, send_files
            plugin = self.owner.plugin
            path = result["file_path"]
            pick_chats(plugin, lambda choice: send_files(plugin, choice, [path]), say=self.say)

        self.run(lambda manager: extensions.fetch_for_chat(dict(item)), done)

    def download(self, items, play, service=None, quality=None):
        tracks = [i for i in items if isinstance(i, dict) and kind_of(i) == "track"]
        if not tracks:
            return
        extensions = getattr(self.owner.plugin, "extensions", None)
        if extensions is None:
            self.say(tr("Скачивание — в модуле «Mornye: поиск и загрузки»: Настройки → Модули."))
            return

        def task(manager):
            queue = extensions.downloads()
            for track in tracks:
                item = queue.add(track, service, quality)
                item["play"] = bool(play) and len(tracks) == 1
            return len(tracks)

        def done(count):
            if count == 1:
                self.say(tr("Скачиваю «%s». Ход загрузки — в «Загрузках».") % (tracks[0].get("name") or tr("песню")))
            else:
                self.say(tr("В очереди на скачивание: %s") % tracks_label(count))

        self.run(task, done)


BEST_ORDER = ("HI_RES_LOSSLESS", "HI_RES", "LOSSLESS")
SIMPLE_QUALITIES = (("LOSSLESS", tr("Лучшее")), ("HIGH", tr("Экономное, меньше места")))


def simple_qualities(options):
    """A service's qualities in two plain words: the best it has, and the lightest that still sounds good."""
    lossless = [q for q in options if q.get("kind") == "lossless"]
    lossy = [q for q in options if q.get("kind") == "lossy"]
    best = None
    for wanted in BEST_ORDER:
        best = next((q for q in lossless if str(q.get("id") or "").upper() == wanted), None)
        if best is not None:
            break
    best = best or (lossless[0] if lossless else (options[0] if options else None))
    result = []
    if best is not None:
        result.append({"id": best.get("id"), "simple": True, "label": tr("Лучшее качество"),
                       "description": tr("Самый чистый звук. Файл больше: обычно 20–40 МБ на песню.")})
    economy = next((q for q in lossy if q is not best), None)
    if economy is not None:
        result.append({"id": economy.get("id"), "simple": True, "label": tr("Экономное"),
                       "description": tr("Меньше места: обычно 5–10 МБ на песню. На слух почти не отличить.")})
    return result


class OnClick(dynamic_proxy(jclass("android.view.View$OnClickListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onClick(self, view):
        if self.action is not None:
            self.action()


class SheetClosed(dynamic_proxy(jclass("android.content.DialogInterface$OnDismissListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onDismiss(self, dialog):
        action, self.action = self.action, None
        if action is not None:
            action()
