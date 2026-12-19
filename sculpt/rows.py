# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Rows of what a service returned; they came with Mornye's search (Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""Rows of service results: the search and the album, playlist and author screens of the module mornye_search, the tag
editor's metadata search and the song card. The searching and downloading itself lives in that module."""

import json
import re

from java import dynamic_proxy, jarray, jclass, jfloat
from java.lang import Boolean as JBoolean, Integer as JInteger

from . import m3e
from .i18n import plural, tr
from .common import SEARCH_HISTORY, _dp, _log, advanced, sculpt_method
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

    def _is_m3e(self):
        return getattr(self.look, "key", None) == "m3e"

    def _m3e_metrics(self):
        c = m3e.cfg(self.owner.plugin)
        compact = bool(c["m3e_compact_rows"])
        flat = int(c["m3e_list_style"]) == m3e.LIST_FLAT
        return compact, flat, (60 if compact else 72), (44 if compact else 52), (10 if compact else 12)

    @staticmethod
    def _m3e_apply_row_bg(row, top_dp, bot_dp, surface_mid, primary_c, flat):
        if flat:
            m3e.apply_segmented_bg(row, 0, 1, 0, outer_dp=12, inner_dp=12)
            return
        attach = sculpt_method("sculpt.M3eControls", "attachRowMorph")
        if attach is not None:
            try:
                attach.invoke(
                    None, row,
                    JInteger(int(top_dp)), JInteger(int(bot_dp)), JInteger(16), JInteger(20),
                    JInteger(int(surface_mid)), JInteger(int(primary_c)), JBoolean(False),
                )
                return
            except Exception:
                pass
        top_px = float(_dp(top_dp))
        bot_px = float(_dp(bot_dp))
        radii = jarray(jfloat)([top_px, top_px, top_px, top_px, bot_px, bot_px, bot_px, bot_px])
        GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
        bg = GradientDrawable()
        bg.setShape(0)
        bg.setStroke(0, 0)
        bg.setColor(signed(int(surface_mid) & 0xFFFFFFFF))
        bg.setCornerRadii(radii)
        row.setBackground(bg)

    def _m3e_prepare_row(self, container, row, place, pal, flat, already_added=False):
        """Styles an M3E segmented/flat row and updates its immediate predecessor's bottom corner in-place
        (pure drawable mutation, zero LayoutParams churn or parent requestLayout spam)."""
        m3e.apply_java(self.owner.plugin)
        groups = getattr(self, "_m3e_groups", None)
        if groups is None:
            groups = self._m3e_groups = {}
        tracked = getattr(self, "_m3e_rows", None)
        if tracked is None:
            tracked = self._m3e_rows = []
        cid = container.hashCode()
        prev = groups.get(cid)
        child_count = int(container.getChildCount())
        check_idx = child_count - 2 if already_added else child_count - 1
        contiguous = False
        if prev is not None and check_idx >= 0:
            try:
                contiguous = container.getChildAt(check_idx) == prev[0]
            except Exception:
                contiguous = False
        if not contiguous:
            prev = None

        in_card = str(container.getTag() or "") == "m3e_seg_group"
        side_m = 0 if in_card else _dp(16)
        top_m = 0 if prev is None else _dp(4 if flat else 2)
        if already_added:
            lp = row.getLayoutParams()
            if lp is not None and (int(lp.topMargin) != top_m or int(lp.leftMargin) != side_m
                                   or int(lp.rightMargin) != side_m or int(lp.bottomMargin) != 0):
                lp.topMargin = top_m
                lp.bottomMargin = 0
                lp.leftMargin = side_m
                lp.rightMargin = side_m
                row.setLayoutParams(lp)
        else:
            place.topMargin = top_m
            place.bottomMargin = 0
            place.leftMargin = side_m
            place.rightMargin = side_m

        surface_mid = int(pal["surface_mid"])
        primary_c = int(pal["primary_container"])
        if flat:
            self._m3e_apply_row_bg(row, 12, 12, surface_mid, primary_c, True)
            groups[cid] = (row, 1 if prev is None else prev[1] + 1, None)
            tracked.append([row, 12, 12, True])
        elif prev is None:
            self._m3e_apply_row_bg(row, 20, 20, surface_mid, primary_c, False)
            rec = [row, 20, 20, False]
            groups[cid] = (row, 1, rec)
            tracked.append(rec)
        else:
            prev_row, prev_count, prev_rec = prev
            prev_top = 20 if prev_count == 1 else 4
            self._m3e_apply_row_bg(prev_row, prev_top, 4, surface_mid, primary_c, False)
            if prev_rec is not None:
                prev_rec[1] = prev_top
                prev_rec[2] = 4
            self._m3e_apply_row_bg(row, 4, 20, surface_mid, primary_c, False)
            rec = [row, 4, 20, False]
            groups[cid] = (row, prev_count + 1, rec)
            tracked.append(rec)

    def _release_m3e_rows(self):
        tracked = getattr(self, "_m3e_rows", None)
        if tracked:
            rel = sculpt_method("sculpt.M3eControls", "releasePressMorph")
            if rel is not None:
                for rec in tracked:
                    try:
                        rel.invoke(None, rec[0])
                    except Exception:
                        pass
            tracked.clear()
        groups = getattr(self, "_m3e_groups", None)
        if groups is not None:
            groups.clear()

    def clear_body(self):
        self._release_m3e_rows()
        super().clear_body()

    def dispose(self):
        self._release_m3e_rows()
        super().dispose()

    def retint(self):
        super().retint()
        self._recolor_m3e_rows()

    def colors_changed(self):
        super().colors_changed()
        self._recolor_m3e_rows()

    def _recolor_m3e_rows(self):
        if not self._is_m3e():
            return
        tracked = getattr(self, "_m3e_rows", None)
        if not tracked:
            return
        pal = m3e.tonal_palette(self.owner.colors)
        surface_mid = int(pal["surface_mid"])
        primary_c = int(pal["primary_container"])
        set_state = sculpt_method("sculpt.M3eControls", "setPressMorphState")
        for row, top_dp, bot_dp, is_flat in tracked:
            if is_flat:
                continue
            if set_state is not None:
                try:
                    set_state.invoke(None, row, JInteger(surface_mid), JInteger(primary_c), JBoolean(False))
                    continue
                except Exception:
                    pass
            self._m3e_apply_row_bg(row, top_dp, bot_dp, surface_mid, primary_c, False)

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
        if self._is_m3e():
            _, _, _, _, cover_r = self._m3e_metrics()
            r_dp = (size // 2) if round_image else (min(24, max(12, size // 6)) if size > 64 else cover_r)
            radius = _dp(r_dp)
            pal = m3e.tonal_palette(owner.colors)
            image = jclass("org.telegram.ui.Components.BackupImageView")(owner.context)
            image.setRoundRadius(radius)
            bg = jclass("android.graphics.drawable.GradientDrawable")()
            bg.setStroke(0, 0)
            bg.setColor(signed(int(pal["surface_highest"]) & 0xFFFFFFFF))
            bg.setCornerRadius(float(radius))
            image.setBackground(bg)
        else:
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
        if self._is_m3e():
            # M3E segmented grouped list: no enclosing card plate or outline; child rows own their tonal cards
            plate.setPadding(0, 0, 0, 0)
            plate.setTag("m3e_seg_group")
            place = Params(-1, -2)
            place.setMargins(_dp(16), 0, _dp(16), 0)
        elif self.look.divider:
            # rows divided by hairlines lie on the page itself, edge to edge
            plate.setPadding(0, _dp(4), 0, _dp(4))
            place = Params(-1, -2)
        else:
            plate.setPadding(0, _dp(4), 0, _dp(4))
            plate.setBackground(card_plate(self.owner, _dp(self.look.card_radius), self.look))
            place = Params(-1, -2)
            place.setMargins(_dp(12), 0, _dp(12), 0)
        container.addView(plate, place)
        return plate

    def item_row(self, container, title, subtitle, action=None, image=None, icons=None, trailing=None,
                 title_role="text", link=None, _m3e_skip=False):
        row, name, second = super().item_row(container, title, subtitle, action=action, image=image, icons=icons,
                                             trailing=trailing, title_role=title_role, link=link)
        if not _m3e_skip and self._is_m3e() and str(container.getTag() or "") == "m3e_seg_group":
            _, flat, _, _, _ = self._m3e_metrics()
            pal = m3e.tonal_palette(self.owner.colors)
            row.setPadding(_dp(16), row.getPaddingTop(), _dp(16), row.getPaddingBottom())
            self._m3e_prepare_row(container, row, None, pal, flat, already_added=True)
        return row, name, second

    def item_rows(self, container, items):
        is_m3e = self._is_m3e()
        if is_m3e:
            compact, flat, row_h, cover_sz, _ = self._m3e_metrics()
            pal = m3e.tonal_palette(self.owner.colors)
        for item in items:
            if not isinstance(item, dict):
                continue
            kind = kind_of(item)
            if kind == "track":
                self.track_row(container, item)
                continue
            details = KINDS.get(kind, kind) + (" · %s" % item["artists"] if item.get("artists") and kind != "artist" else "")
            if is_m3e:
                img = self.remote_image(item, kind == "artist", size=cover_sz)
                row, name_v, second = self.item_row(
                    container, item.get("name") or "", details,
                    lambda i=item, k=kind: self.owner.open_remote(k, i.get("provider_id"), i.get("id"), i),
                    image=img, _m3e_skip=True,
                )
                row.setMinimumHeight(_dp(row_h))
                row.setPadding(_dp(10 if compact else 12), _dp(6 if compact else 8), _dp(14 if compact else 16),
                               _dp(6 if compact else 8))
                img_lp = img.getLayoutParams()
                if img_lp is not None and (int(img_lp.width) != _dp(cover_sz) or int(img_lp.height) != _dp(cover_sz)):
                    img_lp.width = _dp(cover_sz)
                    img_lp.height = _dp(cover_sz)
                    img.setLayoutParams(img_lp)
                if name_v is not None:
                    name_v.setTextColor(signed(int(pal["on_surface"]) & 0xFFFFFFFF))
                if second is not None:
                    second.setTextColor(signed(int(pal["on_surface_var"]) & 0xFFFFFFFF))
                self._m3e_prepare_row(container, row, None, pal, flat, already_added=True)
            else:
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
        if self._is_m3e():
            # Zero borders/outlines in M3E: use tonal surface pills instead of stroked badges
            pal = m3e.tonal_palette(owner.colors)
            muted = outline or role == "textSecondary"
            bg_c = pal["surface_highest"] if muted else pal["secondary_container"]
            fg_c = pal["on_surface_var"] if muted else pal["on_secondary_container"]
            view = owner.text_view(11, True)
            view.setText(text)
            view.setTextColor(signed(int(fg_c) & 0xFFFFFFFF))
            view.setPadding(_dp(6), _dp(1), _dp(6), _dp(1))
            plate = jclass("android.graphics.drawable.GradientDrawable")()
            plate.setStroke(0, 0)
            plate.setCornerRadius(float(_dp(6)))
            plate.setColor(signed(int(bg_c) & 0xFFFFFFFF))
            view.setBackground(plate)
            return view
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
        is_m3e = self._is_m3e()
        if is_m3e:
            compact, flat, row_h, cover_sz, _ = self._m3e_metrics()
            pal = m3e.tonal_palette(owner.colors)
        else:
            compact, flat, row_h, cover_sz, pal = False, False, 64, 48, None
        row = LinearLayout(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        if is_m3e:
            row.setPadding(_dp(10 if compact else 12), _dp(6 if compact else 8), _dp(6), _dp(6 if compact else 8))
        else:
            row.setPadding(_dp(12), _dp(8), _dp(4), _dp(8))
        row.setMinimumHeight(_dp(row_h))
        if number is not None:
            place_number = self.label(16, "textSecondary")
            place_number.setText(str(number))
            place_number.setGravity(17)
            if is_m3e:
                place_number.setTextColor(signed(int(pal["on_surface_var"]) & 0xFFFFFFFF))
            row.addView(place_number, owner.params(36, cover_sz))
        else:
            row.addView(self.remote_image(item, size=cover_sz), owner.params(cover_sz, cover_sz))
        column = LinearLayout(owner.context)
        column.setOrientation(1)
        name = self.label(16, "text")
        name.setText(item.get("name") or "")
        if is_m3e:
            name.setTextColor(signed(int(pal["on_surface"]) & 0xFFFFFFFF))
        column.addView(name)
        line = LinearLayout(owner.context)
        line.setOrientation(0)
        line.setGravity(16)
        artist = self.label(13 if (not is_m3e or compact) else 14, "textSecondary")
        artist.setText(second if second is not None else (item.get("artists") or ""))
        if is_m3e:
            artist.setTextColor(signed(int(pal["on_surface_var"]) & 0xFFFFFFFF))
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
        place.setMarginStart(_dp(12 if is_m3e else 14))
        row.addView(column, place)
        if local:
            row.addView(self.icon_button(("msg_played", "player_play"), tr("Слушать с телефона"), self.play_local, item), owner.params(40, 40))
        row.addView(self.icon_button(("ic_ab_other", "msg_more"), tr("Ещё: %s") % (item.get("name") or ""), self.track_menu, item, row), owner.params(40, 40))
        self.click(row, self.track_pressed, item)
        self.long_click(row, lambda view: self.track_menu(item, view))
        row.setContentDescription("%s, %s%s" % (item.get("name") or "", item.get("artists") or "", tr(", уже есть на телефоне") if local else ""))
        row_lp = Params(-1, -2)
        if is_m3e:
            self._m3e_prepare_row(container, row, row_lp, pal, flat, already_added=False)
        else:
            row.setBackground(owner.selector(0))
        container.addView(row, row_lp)

    def track_pressed(self, item):
        if item.get("local_path"):
            self.play_local(item)
        elif self.listen_allowed():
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
        if not item.get("local_path") and self.listen_allowed():
            menu.add(icon("msg_played"), tr("Слушать без сохранения"), later(lambda: (menu.dismiss(), self.listen(item))))
        # BroNik 2026-12-11: one "Download" sheet (where to, service, quality) instead of four ways in the menu;
        # the chat has its own row, as it is used for showing a song to someone
        menu.add(icon("msg_download"), tr("Скачать…"), later(lambda: (menu.dismiss(), self.pick_service(item))))
        if not item.get("local_path") and self.chat_allowed():
            menu.add(icon("msg_forward") or icon("msg_share"), tr("Скачать в чат…"),
                     later(lambda: (menu.dismiss(), self.pick_service(item, "chat"))))
        if item.get("album_id"):
            menu.add(icon("msg_media"), tr("Открыть альбом"), later(lambda: (menu.dismiss(), owner.open_remote(
                "album", item.get("provider_id"), item["album_id"], {"name": item.get("album_name"), "cover_url": item.get("cover_url")}))))
        if item.get("artist_id"):
            menu.add(icon("msg_contacts"), tr("Открыть исполнителя"), later(lambda: (menu.dismiss(), owner.open_remote(
                "artist", item.get("provider_id"), item["artist_id"], {"name": item.get("artists")}))))
        owner.player.show_menu(menu)

    def listen_allowed(self):
        """Listening without saving is an experimental feature of developer mode for now (BroNik 2026-12-12)."""
        from .devmode import feature
        plugin = self.owner.plugin
        return feature(plugin, "listen_unsaved") \
            and getattr(getattr(plugin, "extensions", None), "listen", None) is not None

    def chat_allowed(self):
        """Download to chat is an experimental feature of developer mode for now (BroNik 2026-12-11)."""
        from .devmode import feature
        plugin = self.owner.plugin
        return feature(plugin, "chat_download") \
            and getattr(getattr(plugin, "extensions", None), "fetch_for_chat", None) is not None

    def pick_service(self, item, target="phone"):
        """The module mornye_search's download sheet: where to (target: phone, play, chat), service, quality."""
        modules = getattr(self.owner.plugin, "modules", None)
        sheet = modules.get("download_sheet") if modules is not None else None
        if sheet is None:
            self.say(tr("Скачивание — в модуле «Mornye: поиск и загрузки»: Настройки → Модули."))
            return
        try:
            made = sheet(self, item, target)
        except TypeError:  # the module before 1.0.13 knows no target
            made = sheet(self, item)
        made.show()

    def download_to_chat(self, item, service=None, quality=None):
        """A song straight into a chat, not onto the phone (BroNik 2026-12-11: to keep songs in one's own chat or send
        one to a friend, a quick lossy copy just to show it). The chat is picked first, then the song is fetched with
        the service and quality of the download sheet and sent by itself (send_chat)."""
        from .send_chat import fetch_to_chat, pick_chats
        plugin = self.owner.plugin
        item = dict(item)
        pick_chats(plugin, lambda choice: fetch_to_chat(plugin, item, choice, service, quality), say=self.say)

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
