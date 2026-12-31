# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

import os
import random
import re
import struct
import time

from android_utils import OnClickListener, run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jfloat, jint
from java.lang import Boolean as JBoolean, Integer as JInteger

from .i18n import tr
from . import m3e, notices, profiler
from .common import add_own_view, fenced_pages, fenced_scroll, no_player_tab, sculpt_method, soft_edges, swallow_touches, text_grow, MEDIA_CONTROLLER, PLAYER_COVERS, COLORS_SECONDS, COVERS_DELIVERY_MS, GROUP_COVER_TRIES, NO_TRACK_NUMBER, PANEL_ACTIVE, PERMISSION_POLLS, PERMISSION_REQUEST, PREVIEW_MAX, THUMB_AREA, THUMB_H, THUMB_MIN_ROWS, TILE_RADIUS, TILE_SIZE, TILES_AT_ONCE, TILES_LATER, BATCH_WAIT_MS, _dp, drop_picture, tab_scrim
from .music import first_letter, format_time, local_path, songs_label, sort_text, track_number
from .looks import current as look_now, face, use as use_look
# at load, not in dispose: an update through the client's install sheet replaces the files before the old version
# lets go of its views, and a module first imported then is the new version's, or fails to load at all
from .kit import _apply_row_radii, apply_segmented_group, loader_pill, release_sliders, split_button
from .icons import drawn as drawn_icon
from .spread import run


def _is_m3e_look(look):
    return getattr(look, "key", None) == "m3e"


def _m3e_art(holder, look, compact):
    """A recycled row can outlive a density change. Resize the actual tile, including its badges."""
    image = holder.get("image")
    if image is None or holder.get("compact", False) == compact:
        return
    side = 44 if compact else look.row_cover
    radius = 10 if compact else look.row_radius
    tile = holder.get("avatar", holder.get("frame", image))
    params = tile.getLayoutParams()
    params.width = params.height = _dp(side)
    tile.setLayoutParams(params)
    image.setRoundRadius(_dp(side / 2.0) if "avatar" in holder else int(shaped(_dp(radius))))
    holder["compact"] = compact


def _m3e_release_control(method_name, view, cls_name="sculpt.M3eControls"):
    if view is None:
        return
    fn = sculpt_method(cls_name, method_name)
    if fn is not None:
        try:
            fn.invoke(None, view)
        except Exception:
            pass


def _m3e_play_ordered(owner, tracks, title, source=None):
    if not tracks:
        notices.show_notice(owner.plugin, tr("В этом списке нет песен."))
        return
    try:
        config = jclass("org.telegram.messenger.SharedConfig")
        if bool(config.shuffleMusic):
            jclass(MEDIA_CONTROLLER).getInstance().setPlaybackOrderType(0)
            if owner.player is not None:
                owner.player.update_order()
    except Exception:
        pass
    if any("chat" in t for t in tracks):
        from .tg_library import play_mixed
        owner.player.show_tab(PANEL_ACTIVE)
        play_mixed(owner.plugin, list(tracks), 0, title, source)
        return
    owner.play(list(tracks), 0, title, source=source)


def _m3e_play_smart_mix(owner, tracks, title, source=None):
    if not tracks:
        notices.show_notice(owner.plugin, tr("В этом списке нет песен."))
        return
    from . import smart_shuffle
    try:
        owner.plugin.set_setting(smart_shuffle.SMART_KEY, True)
        config = jclass("org.telegram.messenger.SharedConfig")
        if not bool(config.shuffleMusic):
            jclass(MEDIA_CONTROLLER).getInstance().setPlaybackOrderType(2)
            if owner.player is not None:
                owner.player.update_order()
    except Exception:
        pass
    index = random.randrange(len(tracks))
    if any("chat" in t for t in tracks):
        from .tg_library import play_mixed
        owner.player.show_tab(PANEL_ACTIVE)
        play_mixed(owner.plugin, list(tracks), index, title, source)
    else:
        owner.play(list(tracks), index, title, source=source)
    smart = getattr(owner.plugin, "smart", None)
    if smart is not None:
        run_on_ui_thread(lambda: smart.arrange(), 350)
    notices.show_notice(owner.plugin, tr("Умное перемешивание"))


def _m3e_append_to_queue(owner, tracks):
    local_tracks = [t for t in (tracks or ()) if "chat" not in t and t.get("path")]
    if not local_tracks:
        notices.show_notice(owner.plugin, tr("В этом списке нет песен."))
        return
    for track in local_tracks[:200]:
        try:
            owner.data.play_last(track)
        except Exception:
            break
    notices.show_notice(owner.plugin, tr("Добавлено в конец очереди."), animation="saved_messages")


# ---------------------------------------------------------------------------
# Media library: the screens
# ---------------------------------------------------------------------------

# The row a search tap lands on: where it sits under the top edge, and how its highlight holds and fades
REVEAL_TOP_DP = 96
FLASH_HOLD_MS = 500
FLASH_FADE_MS = 900
AGAIN_MS = 900  # a tab made ahead is made again this long after its library changed (LibraryView.stale)
FLASH_STEP_MS = 50
FLASH_ALPHA = 96


BRIGHTER = ("tonal", "onTonal", "surfaceContainer")  # roles made lighter by LibraryView.brighter

class Run(dynamic_proxy(jclass("java.lang.Runnable"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def run(self):
        if self.action is not None:
            self.action()


def release_on_dismiss(menu, runs):
    """Chaquopy cannot collect a cycle that runs through Java and Python, and a menu item's Runnable holds the
    menu that holds it. When the menu closes, the Runnables let go of everything they captured."""

    def release():
        for item in runs:
            # a view of the menu's own (a header with a button) lets go of its listener here too
            cleanup = getattr(item, "cleanup", None)
            if cleanup is not None:
                item.cleanup = None
                cleanup()
            item.action = None

    closer = Run(release)
    runs.append(closer)
    menu.setOnDismiss(closer)


class LongClick(dynamic_proxy(jclass("android.view.View$OnLongClickListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onLongClick(self, view):
        self.action(view)
        return True


class RowClick(dynamic_proxy(jclass("android.widget.AdapterView$OnItemClickListener"))):
    def __init__(self, screen):
        super().__init__()
        self.screen = screen

    def onItemClick(self, parent, view, position, row_id):
        index = position - self.screen.list.getHeaderViewsCount()
        if index >= 0:
            self.screen.guarded(self.screen.row_clicked, index, view)


class RowLongClick(dynamic_proxy(jclass("android.widget.AdapterView$OnItemLongClickListener"))):
    def __init__(self, screen):
        super().__init__()
        self.screen = screen

    def onItemLongClick(self, parent, view, position, row_id):
        index = position - self.screen.list.getHeaderViewsCount()
        if index < 0:
            return False
        self.screen.guarded(self.screen.row_long_clicked, index, view)
        return True


class RowsAdapter(dynamic_proxy(jclass("android.widget.ListAdapter"))):
    """RecyclerView.Adapter is a class and a proxy can only be an interface, so the long lists are ListViews."""

    def __init__(self, screen):
        super().__init__()
        self.screen = screen
        self.observers = []
        if profiler.enabled():
            self.getView = profiler.timed("rows.getView", self.getView)

    def changed(self):
        for observer in list(self.observers):
            observer.onChanged()

    def registerDataSetObserver(self, observer):
        self.observers.append(observer)

    def unregisterDataSetObserver(self, observer):
        self.observers = [o for o in self.observers if not o.equals(observer)]

    def getCount(self):
        return self.screen.count()

    def getItem(self, position):
        return None

    def getItemId(self, position):
        return position

    def hasStableIds(self):
        return False

    def getView(self, position, convert, parent):
        try:
            return self.screen.row_view(position, convert)
        except Exception as e:
            self.screen.owner.plugin.report("row", e)
            return convert if convert is not None else jclass("android.view.View")(parent.getContext())

    def getItemViewType(self, position):
        return 0

    def getViewTypeCount(self):
        return 1

    def isEmpty(self):
        return self.screen.count() == 0

    def areAllItemsEnabled(self):
        return True

    def isEnabled(self, position):
        return True

    def getAutofillOptions(self):
        return None


class TextChanged(dynamic_proxy(jclass("android.text.TextWatcher"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def afterTextChanged(self, text):
        if self.action is not None:
            self.action(str(text))

    def beforeTextChanged(self, text, start, count, after):
        pass

    def onTextChanged(self, text, start, before, count):
        pass


class ThumbTouch(dynamic_proxy(jclass("android.view.View$OnTouchListener"))):
    def __init__(self, screen):
        super().__init__()
        self.screen = screen

    def onTouch(self, view, event):
        try:
            return self.screen.thumb_touched(view, event)
        except Exception as e:
            self.screen.owner.plugin.report("thumb", e)
            return False


class ListScrolled(dynamic_proxy(jclass("android.widget.AbsListView$OnScrollListener"))):
    def __init__(self, screen):
        super().__init__()
        self.screen = screen

    def onScrollStateChanged(self, view, state):
        self.screen.scroll_state_changed(state)

    def onScroll(self, view, first, visible, total):
        self.screen.list_scrolled(first, visible, total)


def later_batch(owner, job):
    """Queues a batch of new views (a row's next tiles) for a later frame: one batch a frame for all rows together,
    so three rows going on at once do not stack up into one long frame. The first waits out the sheet's opening
    (its animation and the library's scan make a tile three times dearer then)."""
    jobs = getattr(owner, "view_jobs", None)
    if jobs is None:
        jobs = owner.view_jobs = []
    jobs.append(job)
    if not getattr(owner, "view_jobs_busy", False):
        owner.view_jobs_busy = True
        run_on_ui_thread(lambda: _next_batch(owner), BATCH_WAIT_MS)


def _next_batch(owner):
    jobs = owner.view_jobs
    if jobs:
        job = jobs.pop(0)
        try:
            job()
        except Exception as e:
            owner.plugin.report("tiles", e)
    if jobs:
        run_on_ui_thread(lambda: _next_batch(owner), 16)
    else:
        owner.view_jobs_busy = False


class Screen:
    """One level of the library: a header and a body. It stays alive under the next one, so going back keeps its place."""

    gone = False  # disposed: a row still being filled then takes no listeners, nobody would let go of them

    def __init__(self, owner, title, subtitle=""):
        self.owner = owner
        self.tints = []
        self.keep = []
        self.title_text = title
        self.subtitle_text = subtitle
        self.view = None
        self.title_view = None
        self.subtitle_view = None
        self.backs = []  # (view, role, radius): plates in a color of the player, painted again with it
        self.lines = []  # (view, start): rows with a hairline under them, painted again with the colors
        self.arrays = {}  # "tints", "backs", "lines" -> their views for sculpt.Repaint (views_of)
        self.sliders = []  # kit.slider_row's sliders and their listeners
        self.look = look_now()  # the design's look when the screen was built (looks.py)
        self.parts = None  # what is left to build of a screen that is made slowly, ahead of its opening (spread.py)

    def guarded(self, action, *args):
        try:
            action(*args)
        except Exception as e:
            self.owner.plugin.report("library", e)

    def click(self, view, action, *args):
        if self.gone:
            return
        listener = OnClickListener(lambda _: self.guarded(action, *args))
        self.keep.append((view, "click"))
        view.setOnClickListener(listener)

    def long_click(self, view, action):
        if self.gone:
            return
        listener = LongClick(lambda v: self.guarded(action, v))
        self.keep.append((view, "long"))
        view.setOnLongClickListener(listener)

    def dispose(self):
        """Lets go of every listener by hand.

        A Python listener held by a Java view, whose closure holds this screen and its views, is a cycle that
        Chaquopy never collects: a screen left like that stays in memory with all its views and covers.
        """
        self.gone = True
        for view, kind in self.keep:
            try:
                if kind == "click":
                    view.setOnClickListener(None)
                else:
                    view.setOnLongClickListener(None)
            except Exception:
                pass
        self.keep = []
        self.tints = []
        self.backs = []
        self.lines = []
        self.arrays = {}
        self._m3e_icon_plates = []
        if self.morphs:
            from .playlist_looks import release
            release(self)
        p138_back = getattr(self, "_m3e_p138_back", None)
        if p138_back is not None:
            _m3e_release_control("releasePressMorph", p138_back[0])
            self._m3e_p138_back = None
        release_sliders(self)

    def back(self, view, role, radius):
        """A plate in one of the player's colors behind the view; it follows the cover's colors."""
        self.backs.append((view, role, radius))
        view.setBackground(plate_for(self.owner, role, radius))
        return view

    def tint_text(self, view, role):
        self.tints.append((True, view, role))
        view.setTextColor(self.owner.color(role))
        return view

    def tint_icon(self, view, role):
        self.tints.append((False, view, role))
        self.owner.tint(view, self.owner.color(role))
        return view

    morphs = ()  # plates with springs, made by playlist_looks

    def raise_up(self, slowly):
        """building(): the whole screen now, or in parts left for whoever asked for it slowly."""
        if slowly:
            self.parts = self.building()
        else:
            run(self.building())

    def refreshing(self):
        """refresh() in parts."""
        self.refresh()
        return
        yield

    def retint(self):
        run(self.retinting())

    def retinting(self):
        """retint() in parts."""
        owner = self.owner
        if self.morphs:
            from .playlist_looks import retint
            retint(self)
            yield
        if not self.repaint("tints", self.repaint_tints):
            for index, (is_text, view, role) in enumerate(list(self.tints)):
                if index % 8 == 7:
                    yield
                if is_text:
                    view.setTextColor(owner.color(role))
                else:
                    owner.tint(view, owner.color(role))
        yield
        if not self.repaint("plates", self.repaint_plates):
            for view, role, radius in list(self.backs):
                yield
                view.setBackground(plate_for(owner, role, radius))
        yield
        if not self.repaint("lines", self.repaint_lines):
            for view, start in list(self.lines):
                yield
                view.setBackground(owner.lined(start))
        yield
        icon_plates = getattr(self, "_m3e_icon_plates", None)
        if icon_plates and _is_m3e_look(self.look):
            pal = m3e.tonal_palette(owner.colors)
            bg_c = int(pal["secondary_container"])
            fg_c = int(pal["on_secondary_container"])
            for plate_bg, icon_v in icon_plates:
                try:
                    plate_bg.setColor(bg_c)
                    owner.tint(icon_v, fg_c)
                    icon_v.invalidate()
                except Exception:
                    pass
        for sw_list in (getattr(self, "switch_listeners", ()),):
            for _, listener in sw_list:
                paint = getattr(listener, "paint", None)
                if paint is not None:
                    try:
                        paint()
                    except Exception:
                        pass
        p138_back = getattr(self, "_m3e_p138_back", None)
        if p138_back is not None and _is_m3e_look(self.look):
            btn, icon, lbl = p138_back
            pal = m3e.tonal_palette(owner.colors)
            bg_c = int(pal["surface_high"])
            act_c = int(pal["secondary_container"])
            fg_c = int(pal["on_surface"])
            set_morph = sculpt_method("sculpt.M3eControls", "setPressMorphState")
            if set_morph is not None:
                try:
                    set_morph.invoke(None, btn, JInteger(bg_c), JInteger(act_c), JBoolean(False))
                except Exception:
                    btn.setBackground(owner.rounded(bg_c, _dp(18)))
            else:
                btn.setBackground(owner.rounded(bg_c, _dp(18)))
            owner.tint(icon, fg_c)
            lbl.setTextColor(fg_c)
        self.colors_changed()

    def repaint(self, name, work):
        """One call of sculpt.Repaint for all of the screen's words and icons, plates or lines; False: it cannot, they
        go one by one. Beside a busy Python thread each call into Java waits up to 5 ms, and one by one there are
        hundreds (P-235)."""
        method = sculpt_method("sculpt.Repaint", name)
        try:
            return method is not None and work(method)
        except Exception as e:
            self.owner.plugin.report("repaint " + name, e)
            return False

    def views_of(self, name, found, at):
        """The views of self.tints, self.backs or self.lines as a Java array, made once for as long as they stay."""
        last = found[-1] if found else None
        kept = self.arrays.get(name)
        if kept is None or kept[0] != len(found) or kept[1] is not last:
            kept = self.arrays[name] = (len(found), last, jarray(jclass("android.view.View"))([each[at] for each in found]))
        return kept[2]

    def repaint_tints(self, method):
        color = self.owner.color
        return not self.tints or int(method.invoke(None, self.views_of("tints", self.tints, 1),
                                                   jarray(jint)([int(color(role)) for _, _, role in self.tints]))) == 0

    def repaint_plates(self, method):
        looks = {}
        for _, role, radius in self.backs:
            if (role, radius) not in looks:
                looks[role, radius] = plate_look(self.owner, role, radius)
        if None in looks.values():  # a button of Succubus among them: layers, not one shape
            plain = [each for each in self.backs if looks[each[1], each[2]] is not None]
            for view, role, radius in self.backs:
                if looks[role, radius] is None:
                    view.setBackground(plate_for(self.owner, role, radius))
        else:
            plain = self.backs
        if plain:
            method.invoke(None, self.views_of("backs", plain, 0),
                          jarray(jint)([number for _, role, radius in plain for number in looks[role, radius]]))
        return True

    def set_plates(self, pairs):
        """[(view, plate_look())]: rounded plates behind them all in one call."""
        method = sculpt_method("sculpt.Repaint", "plates")
        if method is not None:
            method.invoke(None, jarray(jclass("android.view.View"))([view for view, _ in pairs]),
                          jarray(jint)([number for _, look in pairs for number in look]))
            return
        for view, (fill, corner, edge, width) in pairs:
            plate = jclass("android.graphics.drawable.GradientDrawable")()
            plate.setColor(fill)
            plate.setCornerRadius(struct.unpack("<f", struct.pack("<i", corner))[0])
            if width:
                plate.setStroke(width, edge)
            view.setBackground(plate)

    def frame_look(self):
        """The hairline around a block of covers (added_row, played_row), as plate_look()."""
        return 0, _bits(_dp(16)), _alpha(self.owner.color("textSecondary"), 110), max(1, _dp(1))

    def repaint_lines(self, method):
        if not self.lines:
            return True
        line, press = self.owner.line_colors()
        return int(method.invoke(None, self.views_of("lines", self.lines, 0), JInteger(line), JInteger(press))) == 0

    def line_under(self, view, start):
        """A pressable row with a hairline along its bottom from `start` px on (the designs with dividers)."""
        self.lines.append((view, start))
        view.setBackground(self.owner.lined(start))
        return view

    def heavy_label(self, size, role, heavy):
        """A title in the design's weight: bold, or the display weight."""
        view = self.label(size, role, True)
        if heavy:
            view.setTypeface(face(True))
        return view

    def empty_look(self, view, icons):
        """An empty state as the design draws it: its size and weight, and for some a big faint icon over it."""
        look = self.look
        view.setTextSize(2, float(look.empty_sp))
        if look.empty_bold:
            view.setTypeface(face(True))
        if not look.empty_icon:
            return
        owner = self.owner
        resource = 0
        for name in icons:
            resource = owner.resource(name)
            if resource:
                break
        if not resource:
            return
        drawable = owner.context.getResources().getDrawable(resource, None).mutate()
        drawable.setBounds(0, 0, _dp(56), _dp(56))
        drawable.setAlpha(128)
        self.empty_icons = getattr(self, "empty_icons", []) + [(view, drawable)]
        view.setCompoundDrawablePadding(_dp(14))
        view.setCompoundDrawablesRelative(None, drawable, None, None)
        self.paint_empty()

    def paint_empty(self):
        mode = jclass("android.graphics.PorterDuff$Mode").SRC_IN
        for view, drawable in getattr(self, "empty_icons", ()):
            drawable.setColorFilter(jclass("android.graphics.PorterDuffColorFilter")(self.owner.color("textSecondary"), mode))
            view.invalidate()

    def colors_changed(self):
        pass

    def label(self, size, role, bold=False):
        return self.tint_text(self.owner.text_view(size, bold), role)

    def icon_button(self, icons, description, action, *args):
        owner = self.owner
        button = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(button, icons)
        button.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        button.setContentDescription(description)
        button.setBackground(owner.selector(_dp(20)))
        self.tint_icon(button, "icon")
        self.click(button, action, *args)
        return button

    def header(self, large=False, trailing=None):
        owner = self.owner
        LinearLayout = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)  # center vertically
        row.setPadding(_dp(8), _dp(8), _dp(8), _dp(8))
        if large:
            if _is_m3e_look(self.look) and no_player_tab(owner.plugin):
                pal = m3e.tonal_palette(owner.colors)
                bg_c = int(pal["surface_high"])
                act_c = int(pal["secondary_container"])
                fg_c = int(pal["on_surface"])
                back_pill = jclass("android.widget.LinearLayout")(owner.context)
                back_pill.setOrientation(0)
                back_pill.setGravity(16)
                back_pill.setPadding(_dp(10), 0, _dp(14), 0)
                back_pill.setContentDescription(tr("Вернуться в Telegram"))
                back_ic = jclass("android.widget.ImageView")(owner.context)
                owner.set_icon(back_ic, ("ic_ab_back",))
                back_ic.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER)
                owner.tint(back_ic, fg_c)
                ic_lp = owner.params(18, 18)
                ic_lp.setMarginEnd(_dp(6))
                back_pill.addView(back_ic, ic_lp)
                back_lbl = owner.text_view(13, True)
                back_lbl.setText(tr("В Telegram"))
                back_lbl.setTextColor(fg_c)
                back_pill.addView(back_lbl, LinearLayout(-2, -2))
                attach_m = sculpt_method("sculpt.M3eControls", "attachPressMorph")
                attached_m = False
                if attach_m is not None:
                    try:
                        attach_m.invoke(None, back_pill, JInteger(18), JInteger(12), JInteger(18),
                                        JInteger(bg_c), JInteger(act_c), JBoolean(False))
                        attached_m = True
                    except Exception:
                        pass
                if not attached_m:
                    gd = jclass("android.graphics.drawable.GradientDrawable")()
                    gd.setShape(0)
                    gd.setStroke(0, 0)
                    gd.setCornerRadius(float(_dp(18)))
                    gd.setColor(bg_c)
                    back_pill.setBackground(gd)
                self.click(back_pill, lambda: owner.player.sheet.dismiss())
                self._m3e_p138_back = (back_pill, back_ic, back_lbl)
                p_lp = LinearLayout(-2, _dp(36))
                p_lp.setMarginStart(_dp(8))
                row.addView(back_pill, p_lp)
            else:
                self.exit_button = self.icon_button(("arrow_more",), tr("Закрыть плеер"), owner.close_player)
                self.show_exit()
                row.addView(self.exit_button, owner.params(40, 40))
        else:
            row.addView(self.icon_button(("ic_ab_back",), tr("Назад"), owner.back), owner.params(40, 40))
        look = self.look
        size, heavy, below = ((look.big_sp, look.big_heavy, look.big_below) if large
                              else (look.title_sp, look.title_heavy, look.title_below))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        self.title_view = self.heavy_label(size, "text", heavy)
        self.title_view.setText(self.title_text)
        column.addView(self.title_view)
        self.subtitle_view = self.label(14 if below else 13, "textSecondary")
        self.subtitle_view.setText(self.subtitle_text)
        self.subtitle_view.setVisibility(0 if self.subtitle_text else 8)
        column.addView(self.subtitle_view)
        if below:
            # a large title: the buttons keep their row, the title takes the whole width under it
            row.addView(jclass("android.view.View")(owner.context), LinearLayout(0, _dp(40), 1.0))
            if trailing is not None:
                row.addView(trailing, owner.params(40, 40))
            outer = jclass("android.widget.LinearLayout")(owner.context)
            outer.setOrientation(1)
            row.setPadding(_dp(8), _dp(8), _dp(8), 0)
            outer.addView(row, LinearLayout(-1, -2))
            column.setPadding(_dp(20), _dp(2), _dp(20), _dp(8))
            outer.addView(column, LinearLayout(-1, -2))
            if large:
                outer.setTag("succubus_field")  # the tab's title and its close button: the mini player stays off it
            return outer
        place = LinearLayout(0, -2, 1.0)
        place.setMarginStart(_dp(8))
        row.addView(column, place)
        if trailing is not None:
            row.addView(trailing, owner.params(40, 40))
        if large:
            row.setTag("succubus_field")  # the tab's title and its close button: the mini player stays off it
        return row

    exit_button = None  # the arrow in a tab's header

    def show_exit(self):
        """The arrow points where the sheet goes: down, or left, back to Telegram (leaving.py)."""
        if self.exit_button is None:
            return
        left = self.owner.player.leaving.sideways()
        self.owner.set_icon(self.exit_button, ("ic_ab_back",) if left else ("arrow_more",))
        self.exit_button.setContentDescription(tr("Вернуться в Telegram") if left else tr("Закрыть плеер"))

    def set_subtitle(self, text):
        self.subtitle_view.setText(text)
        self.subtitle_view.setVisibility(0 if text else 8)

    def refresh(self):
        pass

    def tile(self, image_path, title, subtitle, action, long_action=None, size=None):
        """A cover with two lines under it, for the rows that scroll sideways (and the grid of some designs)."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        tile = jclass("android.widget.LinearLayout")(owner.context)
        tile.setOrientation(1)
        size = size or self.look.tile_size
        image = owner.cover_view(self.look.tile_radius, size)
        owner.bind_cover(image, image_path, size)
        tile.addView(image, owner.params(size, size))
        look = self.look
        name = self.label(look.tile_title_sp, "text", look.tile_title_bold)
        name.setText(title)
        top = Params(_dp(size), -2)
        top.topMargin = _dp(6)
        tile.addView(name, top)
        second = self.label(look.tile_sub_sp or (13 if size > TILE_SIZE else 12), "textSecondary")
        second.setText(subtitle)
        tile.addView(second, Params(_dp(size), -2))
        self.click(tile, action)
        if long_action is not None:
            self.long_click(tile, long_action)
        return {"view": tile, "image": image, "name": name, "second": second}

    def nav_row(self, container, icons, title, action, link=None):
        """A place to go: an icon, the name, room for a count, an arrow. Returns the count's view.
        link: an alias a long press offers as a link to that place (settings: ext_ui.setting_link)."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        ImageView = jclass("android.widget.ImageView")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        look = self.look
        is_m3e = _is_m3e_look(look)
        row.setPadding(_dp(16 if is_m3e else 20), _dp(12) if is_m3e else 0, _dp(16), _dp(12) if is_m3e else 0)
        if is_m3e:
            row.setMinimumHeight(_dp(look.nav_h))
        row.setBackground(None if is_m3e else owner.selector(0))
        icon = ImageView(owner.context)
        owner.set_icon(icon, icons)
        icon.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
        kind = look.nav_icon
        plate_role = look.nav_plate
        on_plate = "onTonal" if plate_role == "tonal" else "icon"
        if is_m3e:
            # Material 3 Expressive circular 40x40dp tonal icon badge (secondary_container / on_secondary_container).
            pal = m3e.tonal_palette(owner.colors)
            plate_bg = jclass("android.graphics.drawable.GradientDrawable")()
            plate_bg.setShape(0)
            plate_bg.setStroke(0, 0)
            plate_bg.setCornerRadius(float(_dp(20)))
            plate_bg.setColor(int(pal["secondary_container"]))
            icon.setPadding(_dp(10), _dp(10), _dp(10), _dp(10))
            icon.setBackground(plate_bg)
            owner.tint(icon, int(pal["on_secondary_container"]))
            plates = getattr(self, "_m3e_icon_plates", None)
            if plates is None:
                plates = self._m3e_icon_plates = []
            plates.append((plate_bg, icon))
            side = 40
        elif kind == "plate":
            # the icon on a round plate in the cover's tonal color, the way Mornye marks its places to go
            icon.setPadding(_dp(8), _dp(8), _dp(8), _dp(8))
            self.back(icon, plate_role, _dp(18))
            self.tint_icon(icon, on_plate)
            side = 36
        elif kind == "square":
            icon.setPadding(_dp(9), _dp(9), _dp(9), _dp(9))
            self.back(icon, plate_role, _dp(12 if side_of(look) >= 40 else 10))
            self.tint_icon(icon, on_plate)
            side = side_of(look)
        elif kind == "tile":
            icon.setPadding(_dp(14), _dp(14), _dp(14), _dp(14))
            self.back(icon, plate_role, _dp(look.row_radius))
            self.tint_icon(icon, on_plate)
            side = 52
            row.setPadding(_dp(look.row_pad), 0, _dp(16), 0)
        else:
            self.tint_icon(icon, "accent" if kind == "accent" else "icon")
            side = 28 if kind == "accent" else 24
        row.addView(icon, owner.params(side, side))
        name = self.label(15.0 if is_m3e else look.nav_sp, "text", True if is_m3e else kind == "tile")
        name.setText(title)
        name_at = Params(0, -2, 1.0)
        gap = 16 if is_m3e else (16 if kind in ("bare", "accent") else 14)
        name_at.setMarginStart(_dp(gap))
        row.addView(name, name_at)
        count = self.label(14, "textSecondary")
        row.addView(count)
        if look.nav_arrow:
            arrow = ImageView(owner.context)
            owner.set_icon(arrow, ("msg_arrowright",))
            self.tint_icon(arrow, "textSecondary")
            arrow_sz = 18 if is_m3e else 24
            arrow_at = owner.params(arrow_sz, arrow_sz)
            arrow_at.setMarginStart(_dp(6 if is_m3e else 4))
            row.addView(arrow, arrow_at)
        if look.nav_divider:
            self.line_under(row, _dp(20 + side + gap))
        self.click(row, action)
        if link:
            self.link_on_hold(row, link)
        container.addView(row, Params(-1, -2 if is_m3e else _dp(look.nav_h)))
        return count

    def nav_tiles(self, container, entries, columns=2):
        """Places to go as plates in a grid (the Succubus settings' first screen): the icon in the accent at the
        top, the name at the bottom. Three in a row are smaller and centered, like the library's authors, albums and
        genres. entries: (icons, title, action) or (icons, title, action, link), link as nav_row has it."""
        owner = self.owner
        small = columns > 2
        gap = _dp(8 if small else 10)
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        radius = _dp(max(14, self.look.card_radius))
        grid = LinearLayout(owner.context)
        grid.setOrientation(1)
        grid.setPadding(_dp(16), _dp(4), _dp(16), _dp(4))
        for start in range(0, len(entries), columns):
            line = LinearLayout(owner.context)
            line.setOrientation(0)
            for index in range(columns):
                at = Params(0, _dp(92 if small else 88), 1.0)
                if index:
                    at.setMarginStart(gap)
                if start + index >= len(entries):
                    line.addView(jclass("android.view.View")(owner.context), at)
                    continue
                icons, title, action = entries[start + index][:3]
                link = entries[start + index][3] if len(entries[start + index]) > 3 else None
                plate = LinearLayout(owner.context)
                plate.setOrientation(1)
                if small:
                    plate.setPadding(_dp(6), _dp(14), _dp(6), _dp(8))
                    plate.setGravity(1)
                else:
                    plate.setPadding(_dp(14), _dp(14), _dp(14), _dp(12))
                self.back(plate, "card", radius)
                plate.setClipToOutline(True)
                plate.setForeground(owner.selector(0))
                icon = jclass("android.widget.ImageView")(owner.context)
                owner.set_icon(icon, icons)
                icon.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
                self.tint_icon(icon, "accent")
                plate.addView(icon, owner.params(24, 24))
                name = self.label(13 if small else 15, "text", True)
                name.setText(title)
                if small:  # one line or two, the icons of a row stay level: the name is centered in the rest
                    name.setSingleLine(False)
                    name.setGravity(17)
                    self.fit_words(name, title, (owner.screen_width()
                                                 - _dp(32) - gap * (columns - 1)) // columns - _dp(12))
                    plate.addView(name, Params(-1, 0, 1.0))
                else:
                    plate.addView(jclass("android.view.View")(owner.context), Params(-1, 0, 1.0))
                    plate.addView(name, Params(-1, -2))
                name.setMaxLines(2)
                self.click(plate, action)
                if link:
                    self.link_on_hold(plate, link)
                line.addView(plate, at)
            at = Params(-1, -2)
            if start:
                at.topMargin = gap
            grid.addView(line, at)
        container.addView(grid, Params(-1, -2))

    @staticmethod
    def fit_words(view, text, width):
        """Makes the text smaller until its longest word fits the width: a long one is not torn in two."""
        paint = view.getPaint()
        widest = max(float(paint.measureText(word)) for word in text.split())
        if widest > width:
            view.setTextSize(0, max(float(_dp(10)), float(view.getTextSize()) * width / widest * 0.98))

    def search_pill(self, container, text, action):
        """A field-shaped button that opens a search screen; the field itself, with the keyboard, is there."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        pill = jclass("android.widget.LinearLayout")(owner.context)
        pill.setOrientation(0)
        pill.setGravity(16)
        look = self.look
        _, words = field_roles(look)
        pill.setPadding(_dp(2 if look.field_line else 16 if look.field_h >= 44 else 10), 0, _dp(16), 0)
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("outline_search_1_24", "msg_search"))
        self.tint_icon(icon, words)
        side = 24 if look.field_h >= 44 and not look.field_line else 20
        pill.addView(icon, owner.params(side, side))
        label = self.label(15 if look.field_line else 16, words, look.field_fill == "inverse")
        label.setText(text)
        label_at = Params(0, -2, 1.0)
        label_at.setMarginStart(_dp(12 if look.field_h >= 44 and not look.field_line else 8))
        pill.addView(label, label_at)
        pill.setContentDescription(text)
        pill.setTag("succubus_field")  # mini_player.FIELD_TAG: the mini player is not let go over it
        self.click(pill, action)
        place = Params(-1, _dp(look.field_h))
        place.setMargins(_dp(16), _dp(4), _dp(16), _dp(8))
        container.addView(pill, place)
        self.pills = getattr(self, "pills", []) + [pill]
        self.paint_pills()
        return pill

    def paint_pills(self):
        owner = self.owner
        for pill in getattr(self, "pills", ()):
            pill.setBackground(field_plate(owner, self.look, field_radius(self.look, self.look.field_h)))

    def sideways(self):
        """(scroller, row) for covers in a line."""
        owner = self.owner
        scroller = jclass("android.widget.HorizontalScrollView")(owner.context)
        scroller.setHorizontalScrollBarEnabled(False)
        soft_edges(scroller)
        scroller.setClipToPadding(False)
        scroller.setPadding(_dp(20), 0, _dp(8), 0)
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        scroller.addView(row)
        return scroller, row


class ListScreen(Screen):
    """A header and a long list with a slider at the edge that jumps through it and names the place."""

    EMPTY_ICONS = ("msg_played",)  # over the empty state, in the designs that draw one

    def divider_start(self):
        """Where the hairline between rows starts: under the text, past the cover."""
        look = self.look
        return _dp(look.row_pad + look.row_cover + look.row_gap)

    def paint_divider(self):
        if self.list is None or not self.look.divider:
            return
        line = jclass("android.graphics.drawable.ColorDrawable")(self.owner.hairline())
        self.list.setDivider(jclass("android.graphics.drawable.InsetDrawable")(line, self.divider_start(), 0, 0, 0))
        self.list.setDividerHeight(max(1, _dp(1) // 2))

    def __init__(self, owner, title, subtitle="", list_header=None):
        super().__init__(owner, title, subtitle)
        self.list_header = list_header
        self.holders = {}  # row view id -> its parts; the screen's own, so the rows go when the screen does
        self.adapter = None
        self.list = None
        self.empty = None
        self.track_view = None
        self.thumb = None
        self.bubble = None
        self.scrolling = False
        self.change_waiting = False

    def build(self, trailing=None, empty_text=""):
        owner = self.owner
        context = owner.context
        Linear = jclass("android.widget.LinearLayout$LayoutParams")
        Frame = jclass("android.widget.FrameLayout$LayoutParams")
        page = jclass("android.widget.LinearLayout")(context)
        page.setOrientation(1)
        page.addView(self.header(False, trailing))
        bar = self.toolbar()
        if bar is not None:
            page.addView(bar)
        body = jclass("android.widget.FrameLayout")(context)
        page.addView(body, Linear(-1, 0, 1.0))
        self.view = page

        rows = jclass("android.widget.ListView")(context)
        rows.setDivider(None)
        rows.setDividerHeight(0)
        self.list = rows
        self.paint_divider()
        rows.setCacheColorHint(0)
        rows.setVerticalScrollBarEnabled(False)
        soft_edges(rows)
        rows.setClipToPadding(False)
        if _is_m3e_look(self.look):
            m3e_flat = m3e.get(owner.plugin, "m3e_list_style") == m3e.LIST_FLAT
            rows.setPadding(_dp(16), _dp(4), _dp(16), _dp(12))
            rows.setDivider(jclass("android.graphics.drawable.ColorDrawable")(0))
            rows.setDividerHeight(_dp(4 if m3e_flat else 2))
            rows.setSelector(jclass("android.graphics.drawable.ColorDrawable")(0))
            rows.setDrawSelectorOnTop(False)
        else:
            rows.setPadding(0, 0, 0, _dp(8))
            rows.setSelector(owner.selector(0))
            rows.setDrawSelectorOnTop(True)
        self.list = rows
        if self.list_header is not None:
            header = self.list_header(self)
            if header is not None:
                rows.addHeaderView(header, None, False)
        self.adapter = RowsAdapter(self)
        rows.setAdapter(self.adapter)
        rows.setOnItemClickListener(RowClick(self))
        rows.setOnItemLongClickListener(RowLongClick(self))
        rows.setOnScrollListener(ListScrolled(self))
        body.addView(rows, Frame(-1, -1))

        self.empty = self.label(15, "textSecondary")
        self.empty.setText(empty_text)
        self.empty.setGravity(17)
        self.empty.setSingleLine(False)
        self.empty.setPadding(_dp(32), 0, _dp(32), _dp(32))
        self.empty.setVisibility(8)
        self.empty_look(self.empty, self.EMPTY_ICONS)
        # as tall as its words (and icon) and centered: a full-height view would put the icon at its top edge
        body.addView(self.empty, Frame(-1, -2, 17))

        # The slider: wide enough for a finger to catch, with a thin mark and a bubble naming the place.
        self.track_view = jclass("android.view.View")(context)
        self.track_view.setOnTouchListener(ThumbTouch(self))
        body.addView(self.track_view, Frame(_dp(THUMB_AREA), -1, 8388613))  # end
        self.thumb = jclass("android.view.View")(context)
        mark = Frame(_dp(4), _dp(THUMB_H), 8388661)  # top end
        mark.setMarginEnd(_dp(4))
        body.addView(self.thumb, mark)
        self.bubble = owner.text_view(22, True)
        self.bubble.setGravity(17)
        self.bubble.setVisibility(8)
        place = Frame(_dp(84), _dp(56), 8388661)
        place.setMarginEnd(_dp(THUMB_AREA + 8))
        body.addView(self.bubble, place)
        self.paint_slider()
        self.refresh()

    def toolbar(self):
        return None

    def paint_slider(self):
        owner = self.owner
        self.thumb.setBackground(owner.rounded(owner.color("accent"), _dp(2)))
        self.bubble.setTextColor(owner.color("onAccent"))
        self.bubble.setBackground(owner.rounded(owner.color("accent"), _dp(16)))

    def colors_changed(self):
        self.paint_slider()
        self.paint_divider()
        self.paint_empty()
        self.adapter.changed()

    def refresh_m3e(self):
        """Applies live M3E list style and row density changes to an open ListScreen."""
        if not _is_m3e_look(self.look) or self.list is None:
            return
        m3e_flat = m3e.get(self.owner.plugin, "m3e_list_style") == m3e.LIST_FLAT
        self.list.setDividerHeight(_dp(4 if m3e_flat else 2))
        for holder in self.holders.values():
            holder.pop("m3e_seg", None)
            holder.pop("look", None)
            holder.pop("back", None)
        if self.adapter is not None:
            self.adapter.changed()

    def dispose(self):
        super().dispose()
        try:
            self.list.setOnItemClickListener(None)
            self.list.setOnItemLongClickListener(None)
            self.list.setOnScrollListener(None)
            self.list.setAdapter(None)
            self.track_view.setOnTouchListener(None)
        except Exception:
            pass
        if self.adapter is not None:
            self.adapter.observers = []
        self.holders = {}

    def data_refreshed(self):
        count = self.count()
        self.empty.setVisibility(8 if count else 0)
        self.list.setVisibility(0 if count else 8)
        show = 0 if count >= THUMB_MIN_ROWS else 8
        self.thumb.setVisibility(show)
        self.track_view.setVisibility(show)
        self.adapter.changed()

    def scroll_state_changed(self, state):
        """0 is idle: a rebind put off while the finger or the fling moved the list happens now."""
        self.scrolling = state != 0
        if not self.scrolling and self.change_waiting:
            self.change_waiting = False
            self.adapter.changed()

    def changed_when_still(self):
        """Rebinding every row in the middle of a fling costs frames: it waits for the list to stop."""
        if self.scrolling:
            self.change_waiting = True
        else:
            self.adapter.changed()

    def list_scrolled(self, first, visible, total):
        room = total - visible
        height = self.list.getHeight() - _dp(THUMB_H)
        if room > 0 and height > 0 and self.thumb is not None:
            self.thumb.setTranslationY(float(height) * first / room)

    def thumb_touched(self, view, event):
        action = event.getActionMasked()
        if action in (1, 3):  # up, cancel
            self.bubble.setVisibility(8)
            return True
        if action not in (0, 2):  # down, move
            return True
        view.getParent().requestDisallowInterceptTouchEvent(True)
        height = max(1, view.getHeight())
        share = max(0.0, min(1.0, event.getY() / height))
        count = self.count()
        if count <= 0:
            return True
        index = min(count - 1, int(share * count))
        self.list.setSelectionFromTop(index + self.list.getHeaderViewsCount(), 0)
        self.bubble.setText(self.letter(index))
        self.bubble.setVisibility(0)
        self.bubble.setTranslationY(float(max(0, int(share * height) - _dp(28))))
        return True

    def count(self):
        return 0

    def letter(self, index):
        return ""

    def row_view(self, position, convert):
        raise NotImplementedError

    def row_clicked(self, index, view):
        pass

    def row_long_clicked(self, index, view):
        pass


# Sorting: each way once, its direction apart (a second tap turns it). The usual ways sit in the menu, the rarer ones
# one step deeper. Ways whose newest or most comes first by nature start that way.
SORT_MAIN = ("title", "artist", "album", "added", "played", "plays", "duration")
SORT_MORE = ("file", "album_artist", "composer", "genre", "track", "year", "modified")
SORT_FIRST_MOST = {"added", "played", "plays", "year", "modified"}
SORT_TEXT = {"title", "file", "artist", "album", "album_artist", "composer", "genre"}
SORT_DATES = {"added", "played", "modified"}


def sort_name(mode, fav_dates=False):
    if mode == "added" and fav_dates:
        return tr("Дата добавления в любимые")
    return {"title": tr("Название"), "file": tr("Имя файла"), "album": tr("Альбом"), "artist": tr("Исполнитель"),
            "album_artist": tr("Исполнитель альбома"), "composer": tr("Композитор"), "genre": tr("Жанр"),
            "track": tr("Номер трека"), "duration": tr("Длительность"), "year": tr("Год"),
            "modified": tr("Дата изменения файла"), "added": tr("Дата добавления"),
            "played": tr("Последнее прослушивание"), "plays": tr("Популярность")}.get(mode, mode)


def year_of(track):
    try:
        return int(str(track.get("year") or "")[:4])
    except ValueError:
        return None


class Filter:
    """A search over a list, which narrows it as one types: a screen puts filter_bar() (or filter_field_pill() in a row of
    its own) over the list and asks matches_filter() in its refresh."""

    FILTER_FROM = 1  # fewer rows than this need no search
    FILTER_WAIT_MS = 0  # a pause in typing before the list follows, where every row is built anew
    filter_query = ""
    filter_field = filter_watcher = filter_clear = filter_pill = filter_box = None

    def filter_field_pill(self):
        owner = self.owner
        pill = jclass("android.widget.LinearLayout")(owner.context)
        pill.setOrientation(0)
        pill.setGravity(16)
        pill.setPadding(_dp(2 if self.look.field_line else 14), 0, _dp(4), 0)
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("outline_search_1_24", "msg_search"))
        self.tint_icon(icon, "textSecondary")
        pill.addView(icon, owner.params(20, 20))
        field = jclass("android.widget.EditText")(owner.context)
        field.setHint(tr("Искать в списке"))
        field.setTextSize(2, 15.0)
        field.setSingleLine(True)
        field.setBackground(None)
        field.setPadding(_dp(10), 0, _dp(4), 0)
        field.setImeOptions(6)  # EditorInfo.IME_ACTION_DONE: the list narrows as one types
        self.filter_field = field
        self.paint_filter()
        self.filter_watcher = TextChanged(lambda text: self.guarded(self.filter_changed, text))
        field.addTextChangedListener(self.filter_watcher)
        pill.addView(field, jclass("android.widget.LinearLayout$LayoutParams")(0, -1, 1.0))
        self.filter_clear = self.icon_button(("msg_close", "ic_close_white"), tr("Очистить поиск"), self.clear_filter)
        self.filter_clear.setVisibility(8)
        pill.addView(self.filter_clear, owner.params(36, 36))
        self.filter_pill = pill
        return pill

    def filter_bar(self):
        """The field alone in a row, for a list with nothing beside it."""
        box = jclass("android.widget.LinearLayout")(self.owner.context)
        box.setOrientation(1)
        box.setPadding(_dp(16), _dp(2), _dp(16), _dp(8))
        height = 52 if _is_m3e_look(self.look) else min(44, self.look.field_h)
        box.addView(self.filter_field_pill(), jclass("android.widget.LinearLayout$LayoutParams")(-1, _dp(height)))
        self.paint_bar()
        self.filter_box = box
        return box

    def matches_filter(self, *texts):
        query = self.filter_query.casefold()
        return not query or any(query in (text or "").casefold() for text in texts)

    def filter_shown(self, total):
        """total: rows without the search."""
        if self.filter_box is not None:
            self.filter_box.setVisibility(0 if total >= self.FILTER_FROM or self.filter_query else 8)

    def paint_filter(self):
        self.filter_field.setTextColor(self.owner.color("text"))
        self.filter_field.setHintTextColor(self.owner.color("textSecondary"))

    def paint_bar(self):
        look = self.look
        radius = _dp(26) if _is_m3e_look(look) else field_radius(look, min(44, look.field_h))
        self.filter_pill.setBackground(field_plate(self.owner, look, radius))

    def colors_changed(self):
        super().colors_changed()
        if self.filter_field is not None:
            self.paint_filter()
            self.paint_bar()

    def filter_changed(self, text):
        query = text.strip()
        self.filter_clear.setVisibility(0 if text else 8)
        if query == self.filter_query:
            return
        self.filter_query = query
        if not self.FILTER_WAIT_MS:
            self.filter_refresh()
            return
        run_on_ui_thread(lambda: self.guarded(self.filter_refresh)
                         if self.filter_watcher is not None and self.filter_query == query else None, self.FILTER_WAIT_MS)

    def filter_refresh(self):
        self.refresh()
        if getattr(self, "list", None) is not None:
            self.list.setSelection(0)

    def clear_filter(self):
        if self.filter_field is not None:
            self.filter_field.setText("")
        self.close_keyboard()

    def close_keyboard(self):
        if self.filter_field is not None:
            try:
                jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.filter_field)
                self.filter_field.clearFocus()
            except Exception:
                pass

    def dispose(self):
        if self.filter_watcher is not None:
            self.close_keyboard()
            self.filter_watcher.action = None
            try:
                self.filter_field.removeTextChangedListener(self.filter_watcher)
            except Exception:
                pass
            self.filter_watcher = None
        super().dispose()


class SongsScreen(Filter, ListScreen):
    """A list of songs. Any of them starts the whole list from itself. Over the list: a search that narrows
    it and "Shuffle", which starts a random song of it."""

    FILTERED = True  # the library's own search screen has its own field instead

    def __init__(self, owner, title, source, list_id=None, default_sort="title", empty_text="", list_header=None, fav_dates=False):
        super().__init__(owner, title, "", list_header)
        self.shuffle_pill = None
        self.empty_text = empty_text
        self.source = source
        self.list_id = list_id
        # where a queue started here comes from (queues.QueueStore.library_started), for the endless playlist
        self.queue_source = {"all": {"kind": "library"}, "favorites": {"kind": "loved"}, "added": {"kind": "added"},
                             None: {"kind": "recent"}, "artist": {"kind": "artist", "value": title},
                             "album": {"kind": "album", "value": title},
                             "genre": {"kind": "genre", "value": title}}.get(list_id)
        self.default_sort = default_sort
        self.fav_dates = fav_dates
        self.flash_path = None  # the song whose row glows for a moment after a search took the user to it
        self.flash_start = 0.0
        self.flash_token = 0  # a newer glow (or the screen's end) retires the older one's timer
        self.tracks = []
        self.sort_mode, self.reverse = self.read_sort()
        owner.player.selection.watch(self)
        trailing = None
        if list_id is not None:
            trailing = self.icon_button(("msg_filter",), tr("Сортировка"), self.show_sort)
        self.build(trailing, empty_text)

    def toolbar(self):
        if not self.FILTERED:
            return None
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        bar = jclass("android.widget.LinearLayout")(owner.context)
        bar.setOrientation(0)
        bar.setGravity(16)
        bar.setPadding(_dp(16), _dp(2), _dp(16), _dp(8))

        pill = self.filter_field_pill()
        bar.addView(pill, Params(0, _dp(min(44, self.look.field_h)), 1.0))

        look = self.look
        if _is_m3e_look(look):
            bar.setOrientation(1)
            bar.setGravity(0)
            bar.setPadding(_dp(16), _dp(2), _dp(16), _dp(8))
            pill.setLayoutParams(Params(-1, _dp(52)))
            self._m3e_split_drop = None
            menu_items = (
                (("player_new_order", "msg_sort"), tr("Воспроизвести по порядку"),
                 lambda: _m3e_play_ordered(owner, self.tracks, self.title_text, self.queue_source)),
                (("player_new_shuffle", "msg_shuffle"), tr("Умное перемешивание"),
                 lambda: _m3e_play_smart_mix(owner, self.tracks, self.title_text, self.queue_source)),
                (("player_new_queue", "msg_list"), tr("Добавить в конец очереди"),
                 lambda: _m3e_append_to_queue(owner, self.tracks)),
            )
            wrap = split_button(
                self,
                None,
                tr("Перемешать"),
                ("player_new_shuffle", "player_shuffle", "msg_shuffle"),
                self.shuffle,
                menu_items,
            )
            if wrap.getChildCount() >= 2:
                self._m3e_split_drop = wrap.getChildAt(1)
            self.shuffle_pill = wrap
            s_lp = Params(-2, _dp(44))
            s_lp.topMargin = _dp(8)
            bar.addView(wrap, s_lp)
            self.paint_bar()
            return bar
        mode = look.shuffle
        words_role, mark_role = {"filled": ("onAccent", "onAccent"), "inverse": ("background", "background"),
                                 "circle": ("onAccent", "onAccent"), "wide": ("accent", "accent"),
                                 "mark": ("text", "text")}.get(mode, ("accent", "accent"))
        shuffle = jclass("android.widget.LinearLayout")(owner.context)
        shuffle.setOrientation(0)
        shuffle.setGravity(17)
        shuffle.setPadding(_dp(14), 0, _dp(16), 0)
        mark = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(mark, ("player_new_shuffle", "player_shuffle", "msg_shuffle"))
        self.tint_icon(mark, mark_role)
        shuffle.setContentDescription(tr("Перемешать: включить случайную песню из этого списка"))
        self.click(shuffle, self.shuffle)
        self.long_click(shuffle, self.shuffle_menu)
        self.shuffle_pill = shuffle
        if mode == "circle":
            # one round button with the mark only, the way the play button sits at the end of the bar
            shuffle.setPadding(0, 0, 0, 0)
            shuffle.addView(mark, owner.params(24, 24))
            place = Params(_dp(48), _dp(48))
            place.setMarginStart(_dp(12))
            bar.addView(shuffle, place)
        else:
            shuffle.addView(mark, owner.params(18 if mode == "mark" else 20, 18 if mode == "mark" else 20))
            word = self.label(15, words_role, True)
            word.setText(tr("Перемешать"))
            if mode == "mark":
                mark_words(word)
                shuffle.setPadding(_dp(14), 0, _dp(14), 0)
            at = Params(-2, -2)
            at.setMarginStart(_dp(6))
            shuffle.addView(word, at)
            if mode == "wide":
                # a whole row under the field, as wide buttons sit under a list's title
                bar.setOrientation(1)
                bar.setGravity(0)
                field_at = Params(-1, _dp(min(44, look.field_h)))
                pill.setLayoutParams(field_at)
                place = Params(-1, _dp(44))
                place.topMargin = _dp(10)
                bar.addView(shuffle, place)
            else:
                place = Params(-2, _dp(44))
                place.setMarginStart(_dp(8))
                bar.addView(shuffle, place)
        self.paint_bar()
        return bar

    def paint_bar(self):
        super().paint_bar()
        owner = self.owner
        look = self.look
        if _is_m3e_look(look):
            pal = m3e.tonal_palette(owner.colors)
            drop = getattr(self, "_m3e_split_drop", None)
            if drop is not None:
                set_cols = sculpt_method("sculpt.M3eControls", "setSplitColors")
                if set_cols is not None:
                    try:
                        set_cols.invoke(None, drop, JInteger(int(pal["primary_container"])),
                                        JInteger(int(pal["on_primary_container"])))
                    except Exception:
                        pass
            return
        mode = look.shuffle
        if mode == "mark":
            self.shuffle_pill.setBackground(mark_plate(owner, True))
            return
        if mode in ("filled", "circle"):
            color = owner.color("accent")
        elif mode == "inverse":
            color = owner.color("text")
        elif mode == "wide":
            color = owner.color("surfaceContainer")
        else:
            color = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("accent"), 40)
        radius = _dp(24) if mode == "circle" else (_dp(22) if look.shuffle_radius >= 20 else _dp(look.shuffle_radius))
        self.shuffle_pill.setBackground(owner.rounded(color, radius))

    def filtered(self, tracks):
        return [t for t in tracks if self.matches_filter(t["title"], t["artist"], t.get("album"))]

    def shuffle_menu(self, anchor):
        """The other ways to play the list, on a long press (a split button in M3E)."""
        owner = self.owner
        menu = owner.make_menu(anchor, False)
        later = owner.player.start_menu()
        for icons, title, action in (
                (("player_new_order", "msg_sort"), tr("Воспроизвести по порядку"),
                 lambda: _m3e_play_ordered(owner, self.tracks, self.title_text, self.queue_source)),
                (("player_new_shuffle", "msg_shuffle"), tr("Умное перемешивание"),
                 lambda: _m3e_play_smart_mix(owner, self.tracks, self.title_text, self.queue_source)),
                (("player_new_queue", "msg_list"), tr("Добавить в конец очереди"),
                 lambda: _m3e_append_to_queue(owner, self.tracks))):
            icon = owner.resource(icons[0]) or owner.resource(icons[1])
            menu.add(icon, title, later(lambda run=action: owner.menu_action(menu, run)))
        owner.player.show_menu(menu)

    def shuffle(self):
        """A random song of this list (of what the search left); the player's shuffle mode decides the rest."""
        if not self.tracks:
            notices.show_notice(self.owner.plugin, tr("В этом списке нет песен."))
            return
        self.close_keyboard()
        self.start_at(random.randrange(len(self.tracks)))

    def start_at(self, index):
        """The list plays from a song; with songs from Telegram it is a queue of both kinds (tg_library.play_mixed)."""
        if any("chat" in t for t in self.tracks):
            from .tg_library import play_mixed
            self.owner.player.show_tab(PANEL_ACTIVE)
            play_mixed(self.owner.plugin, self.tracks, index, self.title_text, self.queue_source)
            return
        self.owner.play(self.tracks, index, self.title_text, source=self.queue_source)

    def dispose(self):
        self.owner.player.selection.unwatch(self)
        self.flash_token += 1
        self.flash_path = None
        if getattr(self, "_m3e_split_drop", None) is not None:
            _m3e_release_control("releaseSplitButton", self._m3e_split_drop)
            self._m3e_split_drop = None
        super().dispose()

    def read_sort(self):
        """(way, turned): turned means against the way's own first direction (see SORT_FIRST_MOST)."""
        if self.list_id is None:
            return None, False
        stored = str(self.owner.plugin.get_setting("sort_" + self.list_id, self.default_sort + ":0"))
        mode, _, flag = stored.partition(":")
        if mode not in SORT_MAIN + SORT_MORE:
            mode, flag = self.default_sort, "0"
        return mode, flag == "1"

    def ascending(self):
        return (self.sort_mode in SORT_FIRST_MOST) == self.reverse

    def show_sort(self):
        """Each way once: a tap picks it, a tap on the picked one turns it; "Reset" goes back to the list's own."""
        owner = self.owner
        check = owner.resource("msg_text_check")
        arrow = owner.resource("msg_arrowright")
        menu = owner.make_menu(self.title_view, True)
        later = owner.player.start_menu()

        def title(mode):
            name = sort_name(mode, self.fav_dates)
            if mode == self.sort_mode:
                name += "  " + ("↑" if self.ascending() else "↓")
            return name

        def tap(mode):
            if mode == self.sort_mode:
                self.pick_sort(menu, mode, not self.reverse)
            else:
                self.pick_sort(menu, mode, False)

        main = list(SORT_MAIN)
        more = list(SORT_MORE)
        if self.default_sort == "track":
            more.remove("track")
            main.insert(0, "track")
        submenu = menu.makeSwipeback()
        submenu.add(owner.resource("ic_ab_back"), tr("Назад"), later(menu.closeSwipeback))
        submenu.addGap()
        for mode in more:
            submenu.add(check if mode == self.sort_mode else 0, title(mode), later(lambda m=mode: tap(m)))
        for mode in main:
            menu.add(check if mode == self.sort_mode else 0, title(mode), later(lambda m=mode: tap(m)))
        rare = self.sort_mode in more
        menu.add(check if rare else 0, (tr("Ещё: %s") % title(self.sort_mode)) if rare else tr("Ещё признаки"),
                 later(lambda: menu.openSwipeback(submenu)))
        last = menu.getLast()
        if last is not None:
            last.setRightIcon(arrow)
        if (self.sort_mode, self.reverse) != (self.default_sort, False):
            menu.addGap()
            menu.add(owner.resource("msg_reset") or owner.resource("msg_retry"), tr("Сбросить"),
                     later(lambda: self.pick_sort(menu, self.default_sort, False)))
        extensions = getattr(owner.plugin, "extensions", None)
        if self.list_id == "album" and getattr(extensions, "find_album", None) is not None:
            menu.addGap()
            menu.add(owner.resource("msg_download"), tr("Докачать недостающие песни"),
                     later(lambda: (menu.dismiss(), self.find_album_online())))
        owner.player.show_menu(menu)

    def find_album_online(self):
        """The album on a service (mornye_search's find_album): its page marks the songs the phone has, and its
        Download takes only the others."""
        owner = self.owner
        tracks = list(self.source() or [])
        if not tracks:
            return
        artists = {}
        for track in tracks:
            name = track.get("album_artist") or track.get("artist") or ""
            artists[name] = artists.get(name, 0) + 1
        artist = max(artists, key=artists.get) if artists else ""
        album = tracks[0].get("album") or self.title_text
        owner.plugin.bulletin(owner.player.sheet, "info", tr("Ищу альбом в сервисах…"))

        def done(found):
            if found is None:
                owner.plugin.bulletin(owner.player.sheet, "info", tr("Сервисы не знают этот альбом в таком же издании."))
                return
            ext, item = found
            owner.open_remote("album", ext, item.get("id"), item)

        owner.plugin.extensions.work(lambda manager: owner.plugin.extensions.find_album(album, artist, len(tracks)), done,
                                     lambda message: owner.plugin.bulletin(owner.player.sheet, "info", message))

    def pick_sort(self, menu, mode, reverse):
        try:
            menu.dismiss()
            self.sort_mode, self.reverse = mode, reverse
            self.owner.plugin.set_setting("sort_" + self.list_id, "%s:%d" % (mode, 1 if reverse else 0))
            self.refresh()
            self.list.setSelection(0)
        except Exception as e:
            self.owner.plugin.report("sort", e)

    def when(self, track):
        return self.owner.data.favorites.get(track["path"], 0) if self.fav_dates else track.get("added", 0)

    def sort_value(self, track, mode, played):
        """What the way sorts by; None: the song has nothing for it and goes last either way."""
        if mode == "title":
            return sort_text(track["title"])
        if mode == "file":
            return sort_text(os.path.basename(track["path"]))
        if mode in ("artist", "album", "album_artist", "composer", "genre"):
            return sort_text(track.get(mode) or "") or None
        if mode == "track":
            number = track_number(track)
            return number if number < NO_TRACK_NUMBER else None
        if mode == "duration":
            return track.get("duration", 0)
        if mode == "year":
            return year_of(track)
        if mode == "modified":
            return track.get("mtime") or None
        if mode == "added":
            return self.when(track) or None
        if mode == "played":
            return played.get(track["path"]) or None
        if mode == "plays":
            return played.get(track["path"], 0)
        return sort_text(track["title"])

    def sort_values(self):
        """For the ways that need the history: the last time or the count of each song, found once per sort."""
        data = self.owner.data
        if self.sort_mode == "played":
            seen = {}
            for entry in data.history:
                seen.setdefault(entry["path"], entry["at"])
            return seen
        if self.sort_mode == "plays":
            counts = dict(data.plays)
            for entry in data.history:
                counts.setdefault(entry["path"], 1)
            return counts
        return {}

    def sorted_tracks(self, tracks):
        """Ties keep the order of the song names (of the track numbers in an album); songs without the value last."""
        mode = self.sort_mode
        if mode in ("album", "artist", "album_artist"):
            tracks.sort(key=lambda t: (sort_text(t.get("album") or ""), track_number(t), sort_text(t["title"])))
        elif mode != "title":
            tracks.sort(key=lambda t: sort_text(t["title"]))
        played = self.sort_values()
        valued, missing = [], []
        for track in tracks:
            value = self.sort_value(track, mode, played)
            (missing if value is None else valued).append((value, track))
        valued.sort(key=lambda pair: pair[0], reverse=not self.ascending())
        self.sort_cache = played
        return [t for _, t in valued] + [t for _, t in missing]

    def refresh(self):
        everything = list(self.source())
        tracks = self.filtered(everything) if self.FILTERED else everything
        if self.sort_mode is not None:
            tracks = self.sorted_tracks(tracks)
        self.tracks = tracks
        if self.FILTERED and self.filter_query:
            self.set_subtitle(tr("%d из %s") % (len(tracks), songs_label(len(everything))))
            if self.empty is not None:
                self.empty.setText(tr("Ничего не нашлось по «%s» в этом списке.") % self.filter_query)
        else:
            self.set_subtitle(songs_label(len(tracks)) if tracks else "")
            if self.empty is not None and self.FILTERED:
                self.empty.setText(self.empty_text)
        if self.shuffle_pill is not None:
            self.shuffle_pill.setVisibility(0 if tracks else 8)
        self.data_refreshed()

    def count(self):
        return len(self.tracks)

    def letter(self, index):
        track = self.tracks[index]
        mode = self.sort_mode
        if mode == "file":
            return first_letter(os.path.basename(track["path"]))
        if mode in SORT_TEXT:
            return first_letter(track.get(mode) or "")
        if mode in SORT_DATES:
            value = self.sort_value(track, mode, getattr(self, "sort_cache", {}))
            return time.strftime("%m.%y", time.localtime(value)) if value else "#"
        if mode == "duration":
            return tr("%d мин") % (track.get("duration", 0) // 60)
        if mode == "track":
            number = track_number(track)
            return str(number % 1000) if number < NO_TRACK_NUMBER else "#"
        if mode == "year":
            year = year_of(track)
            return str(year) if year else "#"
        if mode == "plays":
            return str(getattr(self, "sort_cache", {}).get(track["path"], 0))
        return first_letter(track["title"])

    def row_view(self, position, convert):
        owner = self.owner
        if convert is None:
            convert = owner.song_row(self.holders, self)
        holder = self.holders[convert.hashCode()]
        track = self.tracks[position]
        path = track["path"]
        owner.bind_more(holder, position)
        if "chat" in track:
            owner.bind_chat_cover(holder, track, self)
        else:
            owner.bind_cover(holder["image"], path, 48)
            owner.show_badge(holder, False)
        holder["title"].setText(track["title"])
        holder["subtitle"].setText(track["artist"])
        holder["time"].setText(format_time(track["duration"]) if track.get("duration") else "")  # a chat may not tell it
        playing = path == owner.playing_path()
        if _is_m3e_look(self.look):
            c = m3e.cfg(owner.plugin)
            pal = m3e.tonal_palette(owner.colors)
            flat = (c["m3e_list_style"] == m3e.LIST_FLAT)
            compact = bool(c["m3e_compact_rows"])
            _m3e_art(holder, self.look, compact)
            want_h = int(_dp(60 if compact else 72) * text_grow())
            lp = convert.getLayoutParams()
            if lp is not None and int(lp.height) != want_h:
                lp.height = want_h
                convert.setLayoutParams(lp)
            count = len(self.tracks)
            playing_p = owner.playing_path()
            prev_play = position > 0 and self.tracks[position - 1]["path"] == playing_p
            next_play = position < count - 1 and self.tracks[position + 1]["path"] == playing_p
            if playing:
                top_r, bot_r = 20, 20
                bg_c = int(pal["primary_container"])
                t_col = int(pal["on_primary_container"])
                s_col = int(pal["on_primary_container_var"])
            elif flat:
                top_r, bot_r = 12, 12
                bg_c = 0
                t_col = int(pal["on_surface"])
                s_col = int(pal["on_surface_var"])
            else:
                top_r = 20 if (position == 0 or prev_play) else 4
                bot_r = 20 if (position == count - 1 or next_play) else 4
                bg_c = int(pal["surface_mid"])
                t_col = int(pal["on_surface"])
                s_col = int(pal["on_surface_var"])
            look_key = (playing, t_col, s_col)
            if holder.get("look") != look_key:
                holder["look"] = look_key
                holder["title"].setTextColor(t_col)
                holder["title"].setTypeface(owner.bold if playing or self.look.row_title_bold else owner.regular)
                holder["subtitle"].setTextColor(s_col)
                holder["time"].setTextColor(s_col)
                more = holder.get("more")
                if more is not None:
                    holder["more_color"] = s_col
                    owner.tint(more, s_col)
            glow = self.flash_color() if path == self.flash_path else None
            chosen = owner.player.selection.has(path)
            if glow is not None or chosen:
                holder.pop("m3e_seg", None)
                owner.mark_row(convert, holder, chosen, glow)
            else:
                owner.mark_row(convert, holder, False, None, base=None)
                seg_key = (top_r, bot_r, bg_c)
                if holder.get("m3e_seg") != seg_key:
                    holder["m3e_seg"] = seg_key
                    _apply_row_radii(convert, top_r, bot_r, bg_c)
            return convert
        # colors change rarely and a row is bound for every step of a scroll: each set is a call into Java
        look = (playing, owner.color("accent"), owner.color("text"), owner.color("textSecondary"))
        if holder.get("look") != look:
            holder["look"] = look
            holder["title"].setTextColor(look[1] if playing else look[2])
            holder["title"].setTypeface(owner.bold if playing or self.look.row_title_bold else owner.regular)
            holder["subtitle"].setTextColor(look[3])
            holder["time"].setTextColor(look[3])
        self.paint_flash(convert, holder, path)
        return convert

    def selection_changed(self):
        self.adapter.changed()

    def more_clicked(self, holder):
        index = holder.get("index", -1)
        if 0 <= index < len(self.tracks):
            self.row_more(index, holder["more"])

    def row_more(self, index, view):
        track = self.tracks[index]
        if "chat" in track:
            self.owner.chat_song_menu(view, track, self)
        else:
            self.owner.song_menu(view, track)

    def message_found(self):
        """A song from Telegram got its message: the rows show its cover."""
        self.changed_when_still()

    def choosing(self, index):
        """While songs are chosen a tap chooses or lets go: True when it did."""
        selection = self.owner.player.selection
        if not selection.active():
            return False
        selection.toggle(self.tracks[index], self.owner)
        return True

    def row_clicked(self, index, view):
        if self.choosing(index):
            return
        self.close_keyboard()
        if self.FILTERED and self.filter_query:
            # a found song: the search ends and the whole list shows it, so starting it plays the list
            self.leave_filter(self.tracks[index]["path"])
            return
        self.start_at(index)

    def row_long_clicked(self, index, view):
        self.close_keyboard()
        self.owner.player.selection.toggle(self.tracks[index], self.owner)

    def leave_filter(self, path):
        """Drops the query without the usual jump to the top, then shows the song in the full list."""
        self.filter_query = ""
        if self.filter_field is not None:
            self.filter_field.setText("")  # the watcher finds nothing new to do
        if self.filter_clear is not None:
            self.filter_clear.setVisibility(8)
        self.refresh()
        if not self.reveal(path):
            self.list.setSelection(0)

    def reveal(self, path):
        """Scrolls the list so the song is in view, a little below the top, and makes its row glow."""
        for index, track in enumerate(self.tracks):
            if track["path"] == path:
                position = index + self.list.getHeaderViewsCount()
                self.list.setSelectionFromTop(position, _dp(REVEAL_TOP_DP))
                # the list is laid out again with its full rows, and once more when the keyboard leaves: both
                # passes can put it back at the top, so the place is set again after each
                for delay in (80, 400):
                    run_on_ui_thread(lambda: self.guarded(self.keep_revealed, path, position), delay)
                self.flash_path = path
                self.flash_start = time.monotonic()
                self.flash_token += 1
                self.flash_step(self.flash_token)
                return True
        return False

    def keep_revealed(self, path, position):
        if self.flash_path == path and not self.filter_query:
            first, last = int(self.list.getFirstVisiblePosition()), int(self.list.getLastVisiblePosition())
            if not first <= position < last:
                self.list.setSelectionFromTop(position, _dp(REVEAL_TOP_DP))

    def flash_color(self):
        """The glow's color right now; None once it has faded."""
        if self.flash_path is None:
            return None
        passed = (time.monotonic() - self.flash_start) * 1000.0 - FLASH_HOLD_MS
        if passed >= FLASH_FADE_MS:
            return None
        alpha = FLASH_ALPHA if passed <= 0 else int(FLASH_ALPHA * (1.0 - passed / FLASH_FADE_MS))
        return jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(self.owner.color("accent"), max(1, alpha))

    def paint_flash(self, row, holder, path):
        # a recycled row never keeps the glow or the mark of the song it showed before
        color = self.flash_color() if path == self.flash_path else None
        self.owner.mark_row(row, holder, self.owner.player.selection.has(path), color)

    def flash_step(self, token):
        """Repaints the visible rows until the glow is gone; the rows' own binding covers the recycled ones."""
        if token != self.flash_token or self.list is None or self.flash_path is None:
            return
        first = self.list.getFirstVisiblePosition() - self.list.getHeaderViewsCount()
        for at in range(self.list.getChildCount()):
            index = first + at
            row = self.list.getChildAt(at)
            holder = self.holders.get(row.hashCode())
            if holder is not None and 0 <= index < len(self.tracks):
                self.paint_flash(row, holder, self.tracks[index]["path"])
        if self.flash_color() is None:
            self.flash_path = None
        else:
            run_on_ui_thread(lambda: self.guarded(self.flash_step, token), FLASH_STEP_MS)


class GroupsScreen(Filter, ListScreen):
    """Authors, albums or genres; a tap opens the songs of one. A long press chooses all its songs (selection.py),
    and while songs are chosen a tap chooses or lets go of the whole group (BroNik 2026-12-11). A search over them
    (BroNik 2026-12-22) stays as it was left when a group is opened from it."""

    def __init__(self, owner, kind, title):
        super().__init__(owner, title)
        self.kind = kind
        self.items = []
        empty = {"artists": tr("Здесь появятся авторы твоих песен."),
                 "albums": tr("Здесь появятся альбомы. Песни без альбома в тегах сюда не попадают."),
                 "genres": tr("Здесь появятся жанры. Android знает их только из тегов файлов, а у этих песен жанр не указан.")}[kind]
        self.empty_text = empty
        self.build(None, empty)
        owner.player.selection.watch(self)

    def dispose(self):
        self.owner.player.selection.unwatch(self)
        super().dispose()

    def selection_changed(self):
        self.adapter.changed()

    def chosen(self, item):
        """Whether every song of the group is chosen."""
        selection = self.owner.player.selection
        if not selection.active():
            return False
        paths = [t["path"] for t in item["tracks"] if t.get("path")]
        return bool(paths) and all(selection.has(path) for path in paths)

    def toggle(self, index):
        item = self.items[index]
        selection = self.owner.player.selection
        selection.owner = self.owner
        selection.choose(item["tracks"], not self.chosen(item))

    def refresh(self):
        everything = self.owner.data.groups()[self.kind]
        self.items = [g for g in everything if self.matches_filter(g["name"], g.get("artist"))]
        self.filter_shown(len(everything))
        found = self.filter_query and everything
        self.set_subtitle(tr("%d из %s") % (len(self.items), len(everything)) if found else str(len(everything)) if everything else "")
        if self.empty is not None:
            self.empty.setText(tr("Ничего не нашлось по «%s» в этом списке.") % self.filter_query if found else self.empty_text)
        self.data_refreshed()

    def count(self):
        return len(self.items)

    def letter(self, index):
        return first_letter(self.items[index]["name"])

    def row_view(self, position, convert):
        owner = self.owner
        if convert is None:
            convert = owner.group_row(self.kind, self.holders)
        holder = self.holders[convert.hashCode()]
        item = self.items[position]
        holder["title"].setText(item["name"])
        holder["title"].setTextColor(owner.color("text"))
        count = songs_label(len(item["tracks"]))
        holder["subtitle"].setText("%s, %s" % (item["artist"], count) if self.kind == "albums" else count)
        holder["subtitle"].setTextColor(owner.color("textSecondary"))
        if "letter" in holder:
            holder["letter"].setText(first_letter(item["name"]))
            holder["letter"].setTextColor(owner.color("textSecondary"))
        if "image" in holder:
            owner.bind_cover(holder["image"], owner.group_cover(item["tracks"]), 48)
        chosen = self.chosen(item)
        if _is_m3e_look(self.look):
            c = m3e.cfg(owner.plugin)
            pal = m3e.tonal_palette(owner.colors)
            flat = (c["m3e_list_style"] == m3e.LIST_FLAT)
            compact = bool(c["m3e_compact_rows"])
            _m3e_art(holder, self.look, compact)
            want_h = int(_dp(60 if compact else 72) * text_grow())
            lp = convert.getLayoutParams()
            if lp is not None and int(lp.height) != want_h:
                lp.height = want_h
                convert.setLayoutParams(lp)
            count = len(self.items)
            if flat:
                top_r, bot_r, bg_c = 12, 12, 0
            else:
                top_r = 20 if position == 0 else 4
                bot_r = 20 if position == count - 1 else 4
                bg_c = int(pal["surface_mid"])
            if chosen:
                holder.pop("m3e_seg", None)
                owner.mark_row(convert, holder, True)
            else:
                owner.mark_row(convert, holder, False)
                seg_key = (top_r, bot_r, bg_c)
                if holder.get("m3e_seg") != seg_key:
                    holder["m3e_seg"] = seg_key
                    _apply_row_radii(convert, top_r, bot_r, bg_c)
        else:
            owner.mark_row(convert, holder, chosen)
        return convert

    def toolbar(self):
        return self.filter_bar()

    def row_clicked(self, index, view):
        self.close_keyboard()
        if self.owner.player.selection.active():
            self.toggle(index)
            return
        self.owner.open_group(self.kind, self.items[index])

    def row_long_clicked(self, index, view):
        self.close_keyboard()
        self.toggle(index)

    def divider_start(self):
        return super().divider_start() if self.kind in ("artists", "albums") else _dp(self.look.row_pad)


class SearchScreen(SongsScreen):
    """Songs of the library by name, author or album; each letter narrows the list."""

    HINT = tr("Начни вводить название песни, автора или альбом.")
    FILTERED = False

    def __init__(self, owner):
        self.query = ""
        self.field = None
        self.watcher = None
        self.leaving = False
        super().__init__(owner, tr("Поиск"), self.matches, None, "title", self.HINT)
        run_on_ui_thread(self.open_keyboard, 250)

    def header(self, large=False, trailing=None):
        owner = self.owner
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(8), _dp(8), _dp(8), _dp(8))
        row.addView(self.icon_button(("ic_ab_back",), tr("Назад"), owner.back), owner.params(40, 40))
        self.field = jclass("android.widget.EditText")(owner.context)
        self.field.setHint(tr("Песня, автор или альбом"))
        self.field.setTextSize(2, 18.0)
        self.field.setSingleLine(True)
        self.field.setBackground(None)
        self.field.setPadding(_dp(12), 0, _dp(8), 0)
        self.paint_field()
        self.watcher = TextChanged(lambda text: self.guarded(self.searched, text))
        self.field.addTextChangedListener(self.watcher)
        row.addView(self.field, jclass("android.widget.LinearLayout$LayoutParams")(0, _dp(48), 1.0))
        # the list's subtitle has nowhere to go here: views of their own, never shown
        self.title_view = owner.text_view(13)
        self.subtitle_view = owner.text_view(13)
        return row

    def paint_field(self):
        self.field.setTextColor(self.owner.color("text"))
        self.field.setHintTextColor(self.owner.color("textSecondary"))

    def colors_changed(self):
        super().colors_changed()
        self.paint_field()

    def matches(self):
        query = self.query.casefold()
        if not query:
            return []
        found = [t for t in self.owner.library_tracks()
                 if query in t["title"].casefold() or query in t["artist"].casefold() or query in (t.get("album") or "").casefold()]
        # a title that starts with the query, then one with a word that does, then any title that has it,
        # then the authors and albums
        word = re.compile(r"(?:^|\W)" + re.escape(query))

        def rank(track):
            title = track["title"].casefold()
            return (not title.startswith(query), not word.search(title), query not in title, sort_text(track["title"]))

        found.sort(key=rank)
        return found

    def searched(self, text):
        query = text.strip()
        if query == self.query:
            return
        self.query = query
        self.refresh()
        self.list.setSelection(0)

    def refresh(self):
        super().refresh()
        if self.empty is not None:
            self.empty.setText(tr("Ничего не нашлось по запросу «%s».") % self.query if self.query else self.HINT)

    def open_keyboard(self):
        if self.field is not None and self.owner.visible:
            self.field.requestFocus()
            jclass("org.telegram.messenger.AndroidUtilities").showKeyboard(self.field)

    def close_keyboard(self):
        if self.field is not None:
            try:
                jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.field)
                self.field.clearFocus()
            except Exception:
                pass

    def row_clicked(self, index, view):
        """A found song leads into "All songs" at that song; nothing starts, and Back goes past the search."""
        if self.choosing(index):
            return
        if self.leaving:
            return
        self.leaving = True
        self.close_keyboard()
        path = self.tracks[index]["path"]
        # the search closes after the tap has been handled, not from inside its own list's click
        run_on_ui_thread(lambda: self.guarded(self.owner.open_all_at, path, self), 0)

    def dispose(self):
        self.close_keyboard()
        if self.watcher is not None:
            self.watcher.action = None
            try:
                self.field.removeTextChangedListener(self.watcher)
            except Exception:
                pass
        self.watcher = None
        self.field = None
        super().dispose()


class RootScreen(Screen):
    """The first level: places to go. The rows of recent covers moved to Home (home_ui), which borrows preview and
    fill from here."""

    def __init__(self, owner, slowly=False):
        super().__init__(owner, tr("Медиатека"))
        self.raise_up(slowly)

    def building(self):
        owner = self.owner
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        context = owner.context
        page = LinearLayout(context)
        page.setOrientation(1)
        page.addView(self.header(True))
        self.content = LinearLayout(context)
        self.content.setOrientation(1)
        self.content.setPadding(0, 0, 0, _dp(16))
        self.scroll = fenced_scroll(context, self.content)  # covers added frame by frame lay out the page alone
        page.addView(self.scroll, Params(-1, 0, 1.0))
        yield

        self.message = self.label(15, "textSecondary")
        self.message.setGravity(17)
        self.message.setSingleLine(False)
        self.message.setPadding(_dp(32), 0, _dp(32), _dp(16))
        self.button = self.label(15, "onAccent", True)
        self.button.setGravity(17)
        self.button.setText(tr("Разрешить"))
        self.click(self.button, owner.ask_permission)
        self.notice = LinearLayout(context)
        self.notice.setOrientation(1)
        self.notice.setGravity(17)
        self.notice.addView(self.message, Params(-1, -2))
        button_at = Params(_dp(180), _dp(44))
        button_at.gravity = 1
        self.notice.addView(self.button, button_at)
        page.addView(self.notice, Params(-1, 0, 1.0))
        self.view = page
        yield

        self.counts = {}
        self.tile_views = []
        self.chip_views = []
        self.m3e_nav_groups = []
        self.m3e_albums_head = None
        self.m3e_albums_scroller = None
        self.m3e_albums_row = None
        self.m3e_album_tiles = []
        self._m3e_albums_shown = None
        self.albums_row = None  # the same albums as the other designs draw their rows of covers
        self._m3e_split_drop = None
        self._m3e_loader_pill = None
        self._m3e_loader_holder = None
        self._m3e_loader_set = None
        self._m3e_switch_morph = set()
        self._m3e_chip_morph = set()
        groups = self.look.groups
        self.empty_look(self.message, ListScreen.EMPTY_ICONS)
        self.switch_views = []
        if _is_m3e_look(self.look):
            self.search_pill(self.content, tr("Искать в медиатеке"), owner.open_search)
            yield
            self._build_m3e_actions()
            yield
            self.switch_row = self.source_switch()
            yield
            self._build_m3e_albums()
            g1 = self._make_m3e_group()
            yield
            self.nav("all", ("su_all_songs", "su_headphones", "msg_played"), tr("Все песни"), owner.open_all, container=g1)
            yield
            self.nav("favorites", ("media_like",), tr("Любимые"), owner.open_favorites, container=g1)
            yield
            self.nav("stats", ("msg_stats",), tr("Статистика"), owner.open_stats, container=g1)
            yield
            self.week = self.week_preview()
            g2 = self._make_m3e_group()
            yield
            for kind, title, icons in self.GROUPS:
                self.nav(None, icons, title, lambda k=kind, t=title: owner.open_groups(k, t), container=g2)
                yield
            self.nav(None, ("su_playlists", "msg_list", "files_music"), tr("Плейлисты"), owner.open_playlists, container=g2)
            yield
            self.nav("sources", ("msg_channel", "msg_groups", "msg_contacts"), tr("Каналы и чаты"), owner.open_sources, container=g2)
            yield
            self.colors_changed()
            yield
            yield from self.refreshing()
            return
        if groups == "chips":
            self.chips()  # filters first, under the title, the way the services start their libraries
            yield
        self.search_pill(self.content, tr("Искать в медиатеке"), owner.open_search)
        yield
        self.switch_row = self.source_switch()  # under the search, over "All songs" (BroNik)
        yield
        grid = self.look.previews == "grid"
        if not grid:
            self.albums_row = self.albums_preview()
            yield
        self.nav("all", ("su_all_songs", "su_headphones", "msg_played"), tr("Все песни"), owner.open_all)
        yield
        self.nav("favorites", ("media_like",), tr("Любимые"), owner.open_favorites)
        yield
        self.nav("stats", ("msg_stats",), tr("Статистика"), owner.open_stats)
        yield
        self.week = self.week_preview()
        yield
        if groups == "rows":
            for kind, title, icons in self.GROUPS:
                self.nav(None, icons, title, lambda k=kind, t=title: owner.open_groups(k, t))
                yield
        elif groups == "tiles":
            self.tiles()
            yield
        self.nav(None, ("su_playlists", "msg_list", "files_music"), tr("Плейлисты"), owner.open_playlists)
        yield
        self.nav("sources", ("msg_channel", "msg_groups", "msg_contacts"), tr("Каналы и чаты"), owner.open_sources)
        yield
        if grid:  # covers two in a row are tall: under the places to go
            self.albums_row = self.albums_preview()
            yield
        self.colors_changed()
        yield
        yield from self.refreshing()

    def albums_preview(self):
        """Recent albums in the design's own row of covers: a tap opens the album, the head all of them."""
        owner = self.owner
        block = self.preview(tr("Недавние альбомы"), lambda: owner.open_groups("albums", tr("Альбомы")))
        if self.look.previews != "grid":
            row = block["scroller"]
            row.setPadding(row.getPaddingLeft(), row.getPaddingTop(), row.getPaddingRight(), _dp(12))
        block["facts"] = lambda album: (owner.group_cover(album["tracks"]), album["name"],
                                        album.get("artist") or songs_label(len(album["tracks"])))
        block["open"] = lambda index: owner.open_group("albums", block["tracks"][index])
        return block

    def fill_albums(self):
        run(self.filling_albums())

    def filling_albums(self):
        block = self.albums_row
        if block is None:
            return
        shown = bool(self.owner.plugin.get_setting("library_albums", True))
        albums = self.owner.data.recent_albums() if shown else []
        yield from self.filling(block, albums, "")
        block["head"].setVisibility(0 if albums else 8)
        block["hint"].setVisibility(8)

    def _make_m3e_group(self):
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        box = LinearLayout(self.owner.context)
        box.setOrientation(1)
        lp = Params(-1, -2)
        lp.setMargins(_dp(16), _dp(4), _dp(16), _dp(8))
        self.content.addView(box, lp)
        self.m3e_nav_groups.append(box)
        return box

    def _build_m3e_actions(self):
        owner = self.owner
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        scroller, row = self.sideways()
        scroller.setPadding(_dp(16), _dp(2), _dp(16), _dp(8))
        menu_items = (
            (("player_new_order", "msg_sort"), tr("Воспроизвести по порядку"),
             lambda: _m3e_play_ordered(owner, owner.library_tracks(), tr("Все песни"), {"kind": "library"})),
            (("player_new_shuffle", "msg_shuffle"), tr("Умное перемешивание"),
             lambda: _m3e_play_smart_mix(owner, owner.library_tracks(), tr("Все песни"), {"kind": "library"})),
            (("player_new_queue", "msg_list"), tr("Добавить в конец очереди"),
             lambda: _m3e_append_to_queue(owner, owner.library_tracks())),
        )
        wrap = split_button(
            self,
            None,
            tr("Перемешать"),
            ("player_new_shuffle", "player_shuffle", "msg_shuffle"),
            self._m3e_shuffle_all,
            menu_items,
        )
        if wrap.getChildCount() >= 2:
            self._m3e_split_drop = wrap.getChildAt(1)
        w_lp = Params(-2, _dp(44))
        w_lp.setMarginEnd(_dp(8))
        row.addView(wrap, w_lp)
        pill, set_running = loader_pill(self, row, tr("Обновить"), self._m3e_rescan)
        self._m3e_loader_pill = pill
        self._m3e_loader_holder = pill.getChildAt(0) if pill.getChildCount() > 0 else None
        self._m3e_loader_set = set_running
        self.content.addView(scroller, Params(-1, -2))

    def _m3e_shuffle_all(self):
        tracks = list(self.owner.library_tracks())
        if not tracks:
            notices.show_notice(self.owner.plugin, tr("В этом списке нет песен."))
            return
        idx = random.randrange(len(tracks))
        if any("chat" in t for t in tracks):
            from .tg_library import play_mixed
            self.owner.player.show_tab(PANEL_ACTIVE)
            play_mixed(self.owner.plugin, tracks, idx, tr("Все песни"), {"kind": "library"})
            return
        self.owner.play(tracks, idx, tr("Все песни"), source={"kind": "library"})

    def _m3e_rescan(self):
        setter = self._m3e_loader_set
        if setter is not None:
            setter(True, tr("Сканирую…"))

        def done():
            if self._m3e_loader_set is not None:
                self._m3e_loader_set(False, tr("Обновить"))
            self.guarded(self.refresh)
            notices.show_notice(self.owner.plugin, tr("Медиатека обновлена"), animation="saved_messages")

        self.owner.data.scan(then=done)

    def _build_m3e_albums(self):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        ImageView = jclass("android.widget.ImageView")
        head = jclass("android.widget.LinearLayout")(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(20), 0, _dp(16), 0)
        head.setBackground(owner.selector(0))
        name = self.heavy_label(22.0, "text", True)
        name.setText(tr("Недавние альбомы"))
        head.addView(name, Params(0, -2, 1.0))
        arrow = ImageView(owner.context)
        owner.set_icon(arrow, ("msg_arrowright",))
        arrow.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        self.back(arrow, "tonal", _dp(18))
        self.tint_icon(arrow, "onTonal")
        head.addView(arrow, owner.params(36, 36))
        self.click(head, owner.open_groups, "albums", tr("Альбомы"))
        head_lp = Params(-1, _dp(48))
        head_lp.topMargin = _dp(4)
        self.content.addView(head, head_lp)
        scroller, row = self.sideways()
        scroller.setPadding(_dp(16), _dp(4), _dp(8), _dp(8))
        self.content.addView(scroller, Params(-1, -2))
        self.m3e_albums_head = head
        self.m3e_albums_scroller = scroller
        self.m3e_albums_row = row

    def fill_m3e_albums(self):
        run(self.filling_m3e_albums())

    def filling_m3e_albums(self):
        if self.m3e_albums_head is None:
            return
        owner = self.owner
        show = bool(m3e.get(owner.plugin, "m3e_show_carousel"))
        ordered = owner.data.recent_albums() if show else []
        shown = [(a["name"], len(a["tracks"])) for a in ordered]
        if shown != self._m3e_albums_shown:
            self._m3e_albums_shown = shown
            Params = jclass("android.widget.LinearLayout$LayoutParams")
            tiles = self.m3e_album_tiles
            for idx, album in enumerate(ordered):
                yield
                if idx == len(tiles):
                    held = {"album": album}
                    t = self.tile(None, "", "", lambda h=held: owner.open_group("albums", h["album"]), size=124)
                    t["held"] = held
                    lp = Params(-2, -2)
                    lp.setMarginEnd(_dp(12))
                    self.m3e_albums_row.addView(t["view"], lp)
                    tiles.append(t)
                tile = tiles[idx]
                tile["held"]["album"] = album
                owner.bind_cover(tile["image"], owner.group_cover(album["tracks"]), 124)
                tile["name"].setText(album["name"])
                tile["second"].setText(album.get("artist") or songs_label(len(album["tracks"])))
                tile["view"].setVisibility(0)
            for tile in tiles[len(ordered):]:
                tile["view"].setVisibility(8)
        vis = 0 if ordered else 8
        self.m3e_albums_head.setVisibility(vis)
        self.m3e_albums_scroller.setVisibility(vis)

    def _apply_m3e_groups(self):
        run(self._applying_m3e_groups())

    def _applying_m3e_groups(self):
        if not _is_m3e_look(self.look) or not self.m3e_nav_groups:
            return
        c = m3e.cfg(self.owner.plugin)
        flat = (c["m3e_list_style"] == m3e.LIST_FLAT)
        compact = bool(c["m3e_compact_rows"])
        row_h = _dp(60 if compact else 72)
        for group in self.m3e_nav_groups:
            for idx in range(group.getChildCount()):
                child = group.getChildAt(idx)
                if child is not None:
                    lp = child.getLayoutParams()
                    if lp is not None and int(lp.height) != row_h:
                        lp.height = row_h
                        child.setLayoutParams(lp)
            apply_segmented_group(group, self.look, self.owner.colors, compact=compact, flat=flat)
            yield
        week = getattr(self, "week", None)
        if week is not None and week.get("row") is not None:
            wrow = week["row"]
            wlp = wrow.getLayoutParams()
            if wlp is not None and int(wlp.leftMargin) != _dp(16):
                wlp.setMargins(_dp(16), _dp(4), _dp(16), _dp(8))
                wrow.setLayoutParams(wlp)
            wrow.setPadding(_dp(16), _dp(10), _dp(16), _dp(10))
            pal = m3e.tonal_palette(self.owner.colors)
            gd = jclass("android.graphics.drawable.GradientDrawable")()
            gd.setShape(0)
            gd.setStroke(0, 0)
            gd.setCornerRadius(float(_dp(20)))
            gd.setColor(0 if flat else int(pal["surface_mid"]))
            wrow.setBackground(gd)

    def refresh_m3e(self):
        if not _is_m3e_look(self.look):
            return
        self.fill_m3e_albums()
        self._apply_m3e_groups()
        self.colors_changed()

    def dispose(self):
        if getattr(self, "_m3e_split_drop", None) is not None:
            _m3e_release_control("releaseSplitButton", self._m3e_split_drop)
            self._m3e_split_drop = None
        if getattr(self, "_m3e_loader_pill", None) is not None:
            _m3e_release_control("releasePressMorph", self._m3e_loader_pill)
            self._m3e_loader_pill = None
        if getattr(self, "_m3e_loader_holder", None) is not None:
            _m3e_release_control("releaseLoader", self._m3e_loader_holder, cls_name="sculpt.M3eShapes")
            self._m3e_loader_holder = None
        self._m3e_loader_set = None
        for chip, _, _ in getattr(self, "switch_views", ()):
            _m3e_release_control("releasePressMorph", chip)
        for chip, _ in getattr(self, "chip_views", ()):
            _m3e_release_control("releasePressMorph", chip)
        super().dispose()

    # BroNik 2026-12-11: genres a tag, albums the plain record
    GROUPS = (("artists", tr("Авторы"), ("msg_contacts",)), ("albums", tr("Альбомы"), ("su_disc", "msg_media")),
              ("genres", tr("Жанры"), ("su_genres", "menu_tag_edit", "msg_voice_headphones")))

    def colors_changed(self):
        owner = self.owner
        tile_look = plate_look(owner, "card", _dp(self.look.tile_radius if self.look.glass else 16))
        plates = [(self.button, plate_look(owner, "accent", _dp(22)))] + [(tile, tile_look) for tile in self.tile_views]
        if self.look.glass and self.chip_views and not _is_m3e_look(self.look):
            _, words = chip_colors(owner, self.look, False)
            line = (_alpha(owner.color("surfaceContainer"), 0), _bits(shaped(_dp(self.look.chip_radius))),
                    _alpha(owner.color("accent"), GLASS_EDGE), max(1, _dp(1)))  # chip_plate's hairline
            plates += [(chip, line) for chip, _ in self.chip_views]
        for chip, name in self.chip_views:
            if not self.look.glass or _is_m3e_look(self.look):
                plate, words = chip_plate(owner, self.look, False, _dp(self.look.chip_radius))
                chip.setBackground(plate)
            name.setTextColor(words)
        self.paint_switch()
        if not _is_m3e_look(self.look):
            for block in (getattr(self, "added_row", None), getattr(self, "played_row", None)):
                if block is not None and block.get("pill") is not None:
                    plates.append((block["pill"], self.frame_look()))
        else:
            pal = m3e.tonal_palette(owner.colors)
            if self._m3e_split_drop is not None:
                set_cols = sculpt_method("sculpt.M3eControls", "setSplitColors")
                if set_cols is not None:
                    try:
                        set_cols.invoke(None, self._m3e_split_drop, JInteger(int(pal["primary_container"])),
                                        JInteger(int(pal["on_primary_container"])))
                    except Exception:
                        pass
            if self._m3e_loader_set is not None:
                self._m3e_loader_set(bool(owner.data.scanning))
            self._apply_m3e_groups()
        self.set_plates(plates)
        self.paint_pills()
        self.paint_empty()
        self.paint_week()

    WEEK_H = 140  # dp: the week's bars under "Statistics" (BroNik 2026-12-11: a third taller)

    def week_preview(self):
        """This week at a glance under "Statistics": a bar a day in the theme's accent, today's brighter,
        with the days under it; a tap opens the statistics."""
        owner = self.owner
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        box = LinearLayout(owner.context)
        box.setOrientation(1)
        box.setPadding(_dp(24), _dp(4), _dp(24), _dp(10))
        box.setContentDescription(tr("Статистика за неделю"))
        picture = jclass("android.widget.ImageView")(owner.context)
        box.addView(picture, Params(-1, _dp(self.WEEK_H)))
        days = LinearLayout(owner.context)
        days.setOrientation(0)
        from .stats import locale_names
        names = locale_names()[0]
        for index in range(7):
            day = self.label(11, "textSecondary")
            day.setText(names[index][:2] if index < len(names) else "")
            day.setGravity(17)
            days.addView(day, Params(0, -2, 1.0))
        at = Params(-1, -2)
        at.topMargin = _dp(4)
        box.addView(days, at)
        empty = self.label(13, "textSecondary")
        empty.setText(tr("За эту неделю пока нет прослушиваний."))
        empty.setPadding(0, _dp(6), 0, _dp(4))
        empty.setVisibility(8)
        box.addView(empty, Params(-1, -2))
        self.click(box, owner.open_stats)
        self.content.addView(box, Params(-1, -2))
        return {"row": box, "picture": picture, "days": days, "empty": empty, "values": [0.0] * 7, "today": 0, "drawn": None}

    def fill_week(self):
        import datetime
        stats = getattr(self.owner.plugin, "stats", None)
        if stats is None:
            self.week["row"].setVisibility(8)
            return
        today = datetime.date.today()
        start = today - datetime.timedelta(days=today.weekday())
        values = [float(stats.total([(start + datetime.timedelta(days=i)).isoformat()])) for i in range(7)]
        self.week["values"] = values
        self.week["today"] = today.weekday()
        total = sum(values)
        from .stats import duration_text
        self.counts["stats"].setText(duration_text(total) if total else "")
        has_data = total > 0
        self.week["picture"].setVisibility(0 if has_data else 8)
        if self.week.get("days") is not None:
            self.week["days"].setVisibility(0 if has_data else 8)
        if self.week.get("empty") is not None:
            self.week["empty"].setVisibility(8 if has_data else 0)
        if has_data:
            self.paint_week()

    def paint_week(self):
        week = getattr(self, "week", None)
        if week is None:
            return
        owner = self.owner
        width = max(1, owner.screen_width() - _dp(48))
        key = (tuple(week["values"]), week["today"], width, owner.color("accent"), owner.color("textSecondary"))
        if week["drawn"] == key:
            return  # the same week in the same colors: the picture stands
        week["drawn"] = key
        from .stats import draw_week
        week["picture"].setImageBitmap(draw_week(owner, week["values"], week["today"], width, _dp(self.WEEK_H)))

    def on_width_changed(self):
        self.paint_week()

    def chips(self):
        """Authors, albums and genres as a row of filter chips that scrolls sideways."""
        owner = self.owner
        look = self.look
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        scroller, row = self.sideways()
        scroller.setPadding(_dp(16), _dp(4), _dp(8), _dp(10))
        for kind, title, icons in self.GROUPS:
            chip = jclass("android.widget.LinearLayout")(owner.context)
            chip.setOrientation(0)
            chip.setGravity(17)
            chip.setPadding(_dp(14), 0, _dp(14), 0)
            chip.setForeground(owner.selector(_dp(look.chip_radius)))
            name = owner.text_view(14, True)
            name.setText(title)
            chip.addView(name)
            chip.setContentDescription(title)
            self.click(chip, owner.open_groups, kind, title)
            place = Params(-2, _dp(look.chip_h))
            place.setMarginEnd(_dp(8))
            row.addView(chip, place)
            self.chip_views.append((chip, name))
        self.content.addView(scroller, Params(-1, -2))

    SWITCH = (("all", tr("Всё")), ("phone", tr("Телефон")), ("tg", tr("Telegram")))  # "All" first, the default

    def source_switch(self):
        """Phone / Telegram / All (P-129): which songs "All songs", the search and Shuffle take. Shown once there
        are songs from Telegram in the library."""
        owner = self.owner
        look = self.look
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setPadding(_dp(16), _dp(2), _dp(16), _dp(8))
        for index, (mode, title) in enumerate(self.SWITCH):
            chip = jclass("android.widget.LinearLayout")(owner.context)
            chip.setGravity(17)
            chip.setForeground(owner.selector(_dp(look.chip_radius)))
            name = owner.text_view(14, True)
            name.setText(title)
            chip.addView(name)
            chip.setContentDescription(title)
            self.click(chip, self.switch_to, mode)
            place = Params(0, _dp(look.chip_h), 1.0)
            if index:
                place.setMarginStart(_dp(8))
            row.addView(chip, place)
            self.switch_views.append((chip, name, mode))
        self.content.addView(row, Params(-1, -2))
        return row

    def switch_to(self, mode):
        library = getattr(self.owner.plugin, "tg_library", None)
        if library is None or library.mode() == mode:
            return
        library.set_mode(mode)
        self.paint_switch()
        self.refresh()

    def paint_switch(self):
        library = getattr(self.owner.plugin, "tg_library", None)
        mode = library.mode() if library is not None else "phone"
        is_m3e = _is_m3e_look(self.look)
        pal = m3e.tonal_palette(self.owner.colors) if is_m3e else None
        attach_m = sculpt_method("sculpt.M3eControls", "attachPressMorph") if is_m3e else None
        set_m = sculpt_method("sculpt.M3eControls", "setPressMorphState") if is_m3e else None
        for chip, name, own in getattr(self, "switch_views", ()):
            chosen = own == mode
            if is_m3e and pal is not None:
                bg_idle = int(pal["surface_high"])
                bg_act = int(pal["secondary_container"])
                fg = int(pal["on_secondary_container"] if chosen else pal["on_surface"])
                cid = chip.hashCode()
                if attach_m is not None and cid not in self._m3e_switch_morph:
                    try:
                        attach_m.invoke(None, chip, JInteger(8), JInteger(12), JInteger(18),
                                        JInteger(bg_idle), JInteger(bg_act), JBoolean(chosen))
                        self._m3e_switch_morph.add(cid)
                        chip.setForeground(None)
                    except Exception:
                        plate, _ = chip_plate(self.owner, self.look, chosen, _dp(18 if chosen else 8))
                        chip.setBackground(plate)
                elif set_m is not None and cid in self._m3e_switch_morph:
                    try:
                        set_m.invoke(None, chip, JInteger(bg_idle), JInteger(bg_act), JBoolean(chosen))
                    except Exception:
                        plate, _ = chip_plate(self.owner, self.look, chosen, _dp(18 if chosen else 8))
                        chip.setBackground(plate)
                else:
                    plate, _ = chip_plate(self.owner, self.look, chosen, _dp(18 if chosen else 8))
                    chip.setBackground(plate)
                name.setTextColor(fg)
                chip.setSelected(chosen)
                continue
            plate, words = chip_plate(self.owner, self.look, chosen, _dp(self.look.chip_radius))
            chip.setBackground(plate)
            name.setTextColor(words)
            chip.setSelected(chosen)

    def nav(self, key, icons, title, action, container=None):
        count = self.nav_row(container if container is not None else self.content, icons, title, action)
        if key is not None:
            self.counts[key] = count

    def tiles(self):
        owner = self.owner
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        ImageView = jclass("android.widget.ImageView")
        row = LinearLayout(owner.context)
        row.setOrientation(0)
        row.setPadding(_dp(16), _dp(8), _dp(16), _dp(8))
        for index, (kind, title, icons) in enumerate(self.GROUPS):
            tile = LinearLayout(owner.context)
            tile.setOrientation(1)
            tile.setGravity(17)
            icon = ImageView(owner.context)
            owner.set_icon(icon, icons)
            self.tint_icon(icon, "icon")
            tile.addView(icon, owner.params(24, 24))
            name = self.label(13, "text", True)
            name.setText(title)
            name.setGravity(17)
            top = Params(-1, -2)
            top.topMargin = _dp(6)
            tile.addView(name, top)
            self.click(tile, owner.open_groups, kind, title)
            place = Params(0, _dp(80), 1.0)
            if index:
                place.setMarginStart(_dp(8))
            row.addView(tile, place)
            self.tile_views.append(tile)
        self.content.addView(row, Params(-1, -2))

    def preview(self, title, action):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        ImageView = jclass("android.widget.ImageView")
        head = jclass("android.widget.LinearLayout")(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        look = self.look
        head.setPadding(_dp(20), 0, _dp(12 if look.more != "pill" else 16), 0)
        head.setBackground(owner.selector(0))
        name = self.heavy_label(look.preview_sp, "text", look.preview_heavy)
        name.setText(title)
        pill = None
        if look.more == "arrow":
            # the arrow right after the name, as a title that is itself the way in
            head.addView(name, Params(-2, -2))
            arrow = ImageView(owner.context)
            owner.set_icon(arrow, ("msg_arrowright",))
            self.tint_icon(arrow, "textSecondary")
            head.addView(arrow, owner.params(22, 22))
            head.addView(jclass("android.view.View")(owner.context), Params(0, 1, 1.0))
        else:
            head.addView(name, Params(0, -2, 1.0))
        if look.more == "words":
            more = self.label(14, "accent")
            more.setText(tr("Показать всё"))
            head.addView(more)
            arrow = ImageView(owner.context)
            owner.set_icon(arrow, ("msg_arrowright",))
            self.tint_icon(arrow, "accent")
            head.addView(arrow, owner.params(24, 24))
        elif look.more == "muted":
            more = self.label(13, "textSecondary", True)
            more.setText(tr("Показать всё"))
            head.addView(more)
        elif look.more == "pill":
            pill = self.label(13, "text", True)
            pill.setText(tr("Показать всё"))
            pill.setGravity(17)
            pill.setPadding(_dp(12), 0, _dp(12), 0)
            head.addView(pill, Params(-2, _dp(32)))
        elif look.more == "icon":
            arrow = ImageView(owner.context)
            owner.set_icon(arrow, ("msg_arrowright",))
            arrow.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
            self.back(arrow, "tonal", _dp(18))
            self.tint_icon(arrow, "onTonal")
            head.addView(arrow, owner.params(36, 36))
        head.setContentDescription(tr("%s, показать все") % title)
        self.click(head, action)
        top = Params(-1, _dp(52 if look.preview_sp > 18 else 44))
        top.topMargin = _dp(look.section_gap)
        self.content.addView(head, top)

        if look.previews == "grid":
            # two columns of covers, the way recent albums sit under a large title
            row = jclass("android.widget.LinearLayout")(owner.context)
            row.setOrientation(1)
            row.setPadding(_dp(20), 0, _dp(20), 0)
            scroller = row
        else:
            scroller, row = self.sideways()
        self.content.addView(scroller, Params(-1, -2))
        hint = self.label(14, "textSecondary")
        hint.setSingleLine(False)
        hint.setPadding(_dp(20), 0, _dp(20), 0)
        self.content.addView(hint, Params(-1, -2))
        return {"head": head, "scroller": scroller, "row": row, "hint": hint, "shown": None, "tracks": [], "title": title, "tiles": [],
                "pill": pill, "pairs": []}

    def fill(self, block, tracks, empty):
        """The row keeps its tiles and gives them new songs: a song heard every half minute would otherwise mean
        twenty new tiles, with their listeners, each time. A block of something else than songs has its own "facts"
        (an item's cover, title and second line) and "open" (a tap on an item by its index)."""
        run(self.filling(block, tracks, empty))

    def filling(self, block, tracks, empty):
        block["tracks"] = tracks
        facts, opens = block.get("facts") or song_facts, block.get("open")
        grid = self.look.previews == "grid"
        most = self.look.grid_max if grid else PREVIEW_MAX
        items = [facts(t) for t in tracks[:most]]
        shown = items if opens else [path for path, _, _ in items]
        if shown != block["shown"]:
            # a new tile costs ~4 ms: a screenful now, the rest on the next frames, one batch a frame (Home opened
            # 0.3 s late building forty of them at once). A row half made goes on from where it stopped.
            done = block.get("done", 0) if shown == block.get("partial") else 0
            block["shown"] = shown
            block["partial"] = None
            # later batches are smaller: right after the opening, other Python threads (covers, the scan) slow a tile
            budget = 0 if block.get("later") else TILES_LATER if done else TILES_AT_ONCE
            owner = self.owner
            tiles = block["tiles"]
            Params = jclass("android.widget.LinearLayout$LayoutParams")
            size = self.grid_size() if grid else self.look.tile_size
            made = 0
            for index, (path, title, second) in enumerate(items):
                if index < done:
                    continue
                if index == len(tiles):
                    if made == budget:
                        block["shown"] = None
                        block["partial"], block["done"] = shown, index
                        if not block.get("later"):
                            block["later"] = True
                            later_batch(self.owner, lambda: self.fill_rest(block, empty))
                        break
                    made += 1
                    yield
                    if opens:
                        tiles.append(self.tile(None, "", "", lambda i=index: opens(i), None, size))
                    else:
                        tiles.append(self.tile(None, "", "",
                                               lambda i=index: owner.play(block["tracks"], i, block["title"]),
                                               lambda view, i=index: owner.song_menu(view, block["tracks"][i]), size))
                    if grid:
                        if index % 2 == 0:
                            pair = jclass("android.widget.LinearLayout")(owner.context)
                            pair.setOrientation(0)
                            pair_at = Params(-1, -2)
                            pair_at.bottomMargin = _dp(14)
                            block["row"].addView(pair, pair_at)
                            block["pairs"].append(pair)
                        place = Params(_dp(size), -2)
                        if index % 2:
                            place.setMarginStart(_dp(16))
                        block["pairs"][index // 2].addView(tiles[index]["view"], place)
                    else:
                        place = Params(-2, -2)
                        place.setMarginEnd(_dp(self.look.tile_gap))
                        block["row"].addView(tiles[index]["view"], place)
                tile = tiles[index]
                owner.bind_cover(tile["image"], path, size)
                tile["name"].setText(title)
                tile["second"].setText(second)
                tile["view"].setVisibility(0)
            for tile in tiles[len(shown):]:
                tile["view"].setVisibility(8)
        block["scroller"].setVisibility(0 if tracks else 8)
        block["hint"].setVisibility(8 if tracks else 0)
        block["hint"].setText(empty)

    def fill_rest(self, block, empty):
        block["later"] = False
        self.fill(block, block["tracks"], empty)

    def grid_size(self):
        """A grid tile's side in dp: half the screen's width between the margins."""
        metrics = self.owner.context.getResources().getDisplayMetrics()
        width = float(self.owner.screen_width()) / float(metrics.density)
        return max(96, int((min(width, 600) - 40 - 16) / 2))

    def refresh(self):
        run(self.refreshing())

    def refreshing(self):
        data = self.owner.data
        library = getattr(self.owner.plugin, "tg_library", None)
        saved = library.count() if library is not None else 0
        self.switch_row.setVisibility(0 if saved else 8)
        self.paint_switch()  # the mode reads "phone" while nothing was saved, "all" from the first song
        sources = getattr(self.owner.plugin, "sources", None)
        pool = sources.total() if sources is not None else 0
        self.counts["sources"].setText(str(pool) if pool else "")
        has_songs = bool(data.all_tracks) or saved > 0
        if not has_songs and not data.has_permission():
            self.message.setText(tr("Разреши доступ к музыке на телефоне, чтобы песни появились в медиатеке."))
            self.button.setVisibility(0)
        elif not has_songs:
            self.message.setText(tr("Ищу музыку на телефоне.") if data.scanning or not data.loaded
                                 else tr("На телефоне пока нет песен. Добавь музыку, и она появится здесь."))
            self.button.setVisibility(8)
        self.scroll.setVisibility(0 if has_songs else 8)
        self.notice.setVisibility(8 if has_songs else 0)
        if not has_songs:
            return
        self.counts["all"].setText(str(len(self.owner.library_tracks())))
        favorites = data.favorite_tracks()
        self.counts["favorites"].setText(str(len(favorites)) if favorites else "")
        yield
        self.fill_week()
        yield
        yield from self.filling_albums()
        if _is_m3e_look(self.look):
            yield from self.filling_m3e_albums()
            yield
            yield from self._applying_m3e_groups()
            if self._m3e_loader_set is not None:
                self._m3e_loader_set(bool(data.scanning), tr("Сканирую…") if data.scanning else tr("Обновить"))


def song_facts(track):
    return track["path"], track["title"], track["artist"]


# the design's corners for every screen of the tabs (styles.py: shape_scale); pills stay pills
SHAPE = {"scale": 1.0}


def set_shape(scale, look=None):
    """The design's corners and, with them, its look for the screens built from now on (looks.py)."""
    SHAPE["scale"] = float(scale)
    if look is not None:
        use_look(look)


def side_of(look):
    """The rounded square under a place's icon: Mornye's 34 dp .ri, M3's 40 dp."""
    return 34 if look.nav_plate == "surfaceContainer" else 40


def field_roles(look):
    """(plate, words) of a search field: a container with muted words, or the text's color with the background's."""
    return ("text", "background") if look.field_fill == "inverse" else ("surfaceContainer", "textSecondary")


def field_radius(look, height):
    """A field's corner in px: a pill stays a pill whatever its height, a squarer one keeps the design's radius."""
    return _dp(height / 2.0) if look.field_radius >= 20 else _dp(look.field_radius)


def chip_colors(owner, look, chosen):
    """(plate, words) of a chip: a chosen one as the design marks it, the others on the container."""
    if _is_m3e_look(look):
        pal = m3e.tonal_palette(owner.colors)
        if chosen:
            return int(pal["secondary_container"]), int(pal["on_secondary_container"])
        return int(pal["surface_high"]), int(pal["on_surface"])
    if not chosen:
        return owner.color("surfaceContainer"), owner.color("text")
    if look.chip_on == "inverse":
        return owner.color("text"), owner.color("background")
    if look.chip_on == "accent":
        return owner.color("accent"), owner.color("onAccent")
    tint = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("accent"), 60)
    return tint, owner.color("accent")


def _alpha(color, alpha):
    """ColorUtils.setAlphaComponent, without a way into Java."""
    value = int(color) & 0xffffff | int(alpha) << 24
    return value - (1 << 32) if value >> 31 else value


GLASS_FILL = 225  # of 255: the cover's container color, almost solid (BroNik: glass, but with the color)
GLASS_EDGE = 90  # the hairline around it, in the accent
LINE_EDGE = 70  # a search field's line


def glass_plate(owner, radius, fill=GLASS_FILL):
    """A card in the glass designs: the cover's container color, a little see-through, with a hairline of the
    accent around it."""
    plate = jclass("android.graphics.drawable.GradientDrawable")()
    plate.setColor(_alpha(owner.color("surfaceContainer"), fill))
    plate.setCornerRadius(float(shaped(radius)))
    plate.setStroke(max(1, _dp(1)), _alpha(owner.color("accent"), GLASS_EDGE))
    return plate


def card_plate(owner, radius, look=None):
    """The plate of a card: the container's color, or glass where the design has it."""
    look = look or look_now()
    if _is_m3e_look(look):
        pal = m3e.tonal_palette(owner.colors)
        plate = jclass("android.graphics.drawable.GradientDrawable")()
        plate.setShape(0)
        plate.setStroke(0, 0)
        plate.setColor(int(pal["surface_mid"]))
        plate.setCornerRadius(float(radius))
        return plate
    if look.glass:
        return glass_plate(owner, radius)
    return owner.rounded(owner.color("surfaceContainer"), radius)


def chip_plate(owner, look, chosen, radius):
    """(plate, words) of a chip as a drawable: in the glass designs one not chosen is only a hairline."""
    plate, words = chip_colors(owner, look, chosen)
    if _is_m3e_look(look):
        gd = jclass("android.graphics.drawable.GradientDrawable")()
        gd.setShape(0)
        gd.setStroke(0, 0)
        gd.setColor(int(plate))
        gd.setCornerRadius(float(_dp(18 if chosen else 8)))
        return gd, words
    if look.glass and not chosen:
        return glass_plate(owner, radius, 0), words
    return owner.rounded(plate, radius), words


def field_plate(owner, look, radius):
    """A search field's plate: a filled pill, or in Succubus one line under the loupe and the words."""
    if _is_m3e_look(look):
        pal = m3e.tonal_palette(owner.colors)
        gd = jclass("android.graphics.drawable.GradientDrawable")()
        gd.setShape(0)
        gd.setStroke(0, 0)
        gd.setColor(int(pal["surface_high"]))
        gd.setCornerRadius(float(radius))
        return gd
    if not look.field_line:
        return owner.rounded(owner.color(field_roles(look)[0]), radius)
    return line_plate(owner.color("text"), owner.selector(0))


def line_plate(text, under=None):
    """One line of the text's color along the bottom (under: what lies over the rest, a press shade)."""
    Drawable = jclass("android.graphics.drawable.Drawable")
    line = jclass("android.graphics.drawable.GradientDrawable")()
    line.setColor(_alpha(text, LINE_EDGE))
    base = under if under is not None else jclass("android.graphics.drawable.ColorDrawable")(0)
    layers = jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([base, line]))
    layers.setLayerGravity(1, 80)  # Gravity.BOTTOM
    layers.setLayerHeight(1, max(1, _dp(1)))
    return layers


MARK_W, MARK_H = 22, 3  # dp: the mark under the main button, as under the chosen tab


def mark_plate(owner, main, color=None):
    """The back of a Succubus button: a plate of frosted glass, the main one tinted with the accent."""
    return glass_button(owner.color("accent") if color is None else color, owner.color("text"), main)


GLASS_BUTTON = (60, 140, 18, 36)  # of 255: the main one's tint and edge in the accent, another's in the text's color


def glass_button(tint, text, main, radius=12):
    """A Succubus button (P-80, BroNik 2026-12-11 chose "glass plates" of five drawn kinds): frosted glass with a
    hairline edge; the main one tinted with tint (the accent, or red for a dangerous one). The short mark under the
    words that it had before read as plain text or did not fit."""
    fill, edge, plain_fill, plain_edge = GLASS_BUTTON
    corner = float(shaped(_dp(radius)))
    plate = jclass("android.graphics.drawable.GradientDrawable")()
    plate.setCornerRadius(corner)
    plate.setColor(_alpha(tint if main else text, fill if main else plain_fill))
    plate.setStroke(max(1, _dp(1)), _alpha(tint if main else text, edge if main else plain_edge))
    press = jclass("org.telegram.ui.ActionBar.Theme").createRadSelectorDrawable(_alpha(text, 24), int(corner), int(corner))
    Drawable = jclass("android.graphics.drawable.Drawable")
    return jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([plate, press]))


def mark_words(view, size=13.0):
    """A Succubus button's words: small spaced capitals."""
    view.setAllCaps(True)
    view.setLetterSpacing(0.12)
    view.setTextSize(2, float(size))


def plate_for(owner, role, radius):
    """Screen.back's plates: a color of the player, or "card" (glass in Succubus), "mark" / "bare" (its buttons)."""
    if role == "card":
        return card_plate(owner, radius)
    if role == "mark":
        return mark_plate(owner, True)
    if role == "bare":
        return mark_plate(owner, False)
    return owner.rounded(owner.color(role), radius)


def plate_look(owner, role, radius):
    """plate_for() in numbers, for sculpt.Repaint: the fill, the corner (a float's bits), the edge's color and width.
    None: not one shape, plate_for makes it."""
    if role in ("mark", "bare"):
        return None
    fill, edge, width = owner.color("surfaceContainer" if role == "card" else role), 0, 0
    if role == "card":
        look = look_now()
        if _is_m3e_look(look):
            return int(m3e.tonal_palette(owner.colors)["surface_mid"]), _bits(radius), 0, 0
        if look.glass:
            fill, edge, width = _alpha(fill, GLASS_FILL), _alpha(owner.color("accent"), GLASS_EDGE), max(1, _dp(1))
    return int(fill), _bits(shaped(radius)), edge, width


def _bits(number):
    return struct.unpack("<i", struct.pack("<f", number))[0]


def shaped(radius):
    """A corner in px as the design draws it: cards and covers scale, anything 20 dp and rounder is a pill and stays."""
    if radius <= 0 or radius >= _dp(20):
        return radius
    return max(1.0, radius * SHAPE["scale"])


FILLED_S = 60  # a hidden tab filled within this time gets only the colors of a new song


class LibraryView:
    """The media library tab of one open player: a stack of screens above the bottom panel.

    The Mornye tab is the same kind of stack: it overrides the first screen and what showing it starts.
    """

    # whether it covers the player: the Java frame stops drawing the bars under it (frame.py)
    @property
    def visible(self):
        return self._visible

    @visible.setter
    def visible(self, value):
        changed = value != getattr(self, "_visible", None)
        self._visible = value
        link = getattr(getattr(self, "plugin", None), "frame", None)
        if changed and link is not None:
            link.soon()

    def __init__(self, player, context):
        self.player = player
        self.plugin = player.plugin
        self.data = self.plugin.music
        self.context = context
        self.colors = None
        self.colors_at = 0.0
        self.colors_waiting = False
        self.colors_dirty = False
        self.stack = []
        self.slots = {}
        self.waiters = {}
        self.visible = False
        self.fresh = False  # made ahead by prepare(), and nothing changed since
        self.fresh_till = None  # as fresh only until then (time.monotonic): what tells of no change may have changed
        self.making = None  # prepare()'s work under way
        self.filled_at = None  # when the hidden tab was last filled; None: the library changed since
        self.news = 0  # changes of the library while the tab is hidden
        self.messages_asked = set()  # songs from Telegram whose message was asked for (want_message)
        self.messages_wanted = []
        self.messages_posted = False
        self.ready_paths = set()
        self.ready_posted = False
        self.color_cache = {}
        self.media = jclass("org.telegram.messenger.MediaController")
        self.playing_at = 0.0
        self.playing_cached = None
        self.bold = jclass("org.telegram.messenger.AndroidUtilities").bold()
        self.regular = jclass("android.graphics.Typeface").DEFAULT
        self.root = jclass("android.widget.FrameLayout")(context)
        self.root.setBackgroundColor(0)  # the first background of a view lays out all around it
        self.pages = fenced_pages(self.root)  # the screens
        swallow_touches(self.root)
        self.root.setVisibility(8)
        add_own_view(player.layout, self.root)
        self.data.covers.listeners.append(self.cover_ready)

    # -- small helpers --------------------------------------------------------

    def color(self, role):
        # PlayerColors is a Java object: each field read goes through reflection, so a value is read once per change
        value = self.color_cache.get(role)
        if value is None:
            if m3e.has(self.plugin, "lists"):
                pal = m3e.tonal_palette(self.colors)
                m3e_map = {
                    "background": pal["surface"],
                    "surfaceContainer": pal["surface_high"],
                    "tonal": pal["secondary_container"],
                    "onTonal": pal["on_secondary_container"],
                    "accent": pal["primary"],
                    "onAccent": pal["on_primary"],
                    "text": pal["on_surface"],
                    "textSecondary": pal["on_surface_var"],
                    "icon": pal["on_surface"],
                    "divider": 0,
                }
                value = int(m3e_map[role]) if role in m3e_map else getattr(self.colors, role)
            else:
                from . import theme_colors
                tg = theme_colors.palette(self.colors, plugin=self.plugin, area="tabs")
                if tg is not None and role in tg:
                    value = int(tg[role])
                else:
                    value = self.brighter(role) if role in BRIGHTER else getattr(self.colors, role)
            self.color_cache[role] = value
        return value

    def brighter(self, role):
        """The player's tonal and container colors, lighter and more colorful: the plates, the fields, the circles
        under icons and the pills read as colored buttons, not as grey. Their text is picked against the result."""
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        colors = self.colors
        light_theme = float(ColorUtils.calculateLuminance(colors.background)) > 0.5
        if role == "onTonal":
            # dark words on a light plate, light ones on a dark plate: which of the two is dark depends on the theme
            light_plate = float(ColorUtils.calculateLuminance(self.color("tonal"))) > (0.2 if light_theme else 0.42)
            return colors.background if light_plate != light_theme else colors.text
        base, toward, lift, boost = ((colors.tonal, 0.30, 0.10, 0.30) if role == "tonal"
                                     else (colors.surfaceContainer, 0.20, 0.06, 0.25))
        mixed = ColorUtils.blendARGB(base, colors.accent, toward)
        hsl = jarray(jfloat)([0.0, 0.0, 0.0])
        ColorUtils.colorToHSL(mixed, hsl)
        hsl[1] = min(1.0, float(hsl[1]) * (1.0 + boost) + 0.06)
        if not light_theme:
            hsl[2] = min(0.62, float(hsl[2]) + lift)
        return ColorUtils.HSLToColor(hsl)

    def selector(self, radius):
        color = _alpha(self.colors.text, 24)
        return jclass("org.telegram.ui.ActionBar.Theme").createRadSelectorDrawable(color, radius, radius)

    def hairline(self):
        """The designs' divider: the player's own divider color, never weaker than a faint line of the text's."""
        try:
            color = self.colors.divider
        except Exception:
            color = 0
        if (int(color) >> 24) & 0xff < 24:
            color = _alpha(self.colors.text, 36)
        return color

    def line_colors(self):
        """lined()'s two colors: the hairline and the press."""
        kept = self.color_cache.get("lined")
        if kept is None:
            kept = self.color_cache["lined"] = int(self.hairline()), _alpha(self.colors.text, 24)
        return kept

    def lined(self, start):
        """A press selector with a hairline along the bottom from `start` px on."""
        Drawable = jclass("android.graphics.drawable.Drawable")
        line = jclass("android.graphics.drawable.ColorDrawable")(self.hairline())
        layers = jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([self.selector(0), line]))
        layers.setLayerGravity(1, 80)  # Gravity.BOTTOM
        layers.setLayerHeight(1, max(1, _dp(1) // 2))
        layers.setLayerInsetRelative(1, int(start), 0, 0, 0)
        return layers

    @staticmethod
    def tint(view, color):
        view.setColorFilter(jclass("android.graphics.PorterDuffColorFilter")(color, jclass("android.graphics.PorterDuff$Mode").SRC_IN))

    def resource(self, name):
        return self.context.getResources().getIdentifier(name, "drawable", self.context.getPackageName())

    def set_icon(self, view, icons):
        for name in icons:
            own = drawn_icon(name)
            if own is not None:
                view.setImageDrawable(own)
                return
            resource = self.resource(name)
            if resource:
                view.setImageResource(resource)
                return

    @staticmethod
    def params(width, height):
        return jclass("android.widget.LinearLayout$LayoutParams")(_dp(width), _dp(height))

    @staticmethod
    def rounded(color, radius):
        drawable = jclass("android.graphics.drawable.GradientDrawable")()
        drawable.setColor(color)
        drawable.setCornerRadius(float(shaped(radius)))
        return drawable

    def text_view(self, size, bold=False):
        view = jclass("android.widget.TextView")(self.context)
        view.setTextSize(2, float(size))
        view.setSingleLine(True)
        view.setEllipsize(jclass("android.text.TextUtils$TruncateAt").END)
        if bold:
            view.setTypeface(self.bold)
        return view

    def cover_view(self, radius, size):
        """An image over a plain tile with a note, which is what stays when a file has no cover."""
        image = jclass("org.telegram.ui.Components.BackupImageView")(self.context)
        image.setRoundRadius(int(shaped(_dp(radius))))
        note = self.context.getResources().getDrawable(self.resource("files_music") or self.resource("msg_played"), None).mutate()
        note.setColorFilter(jclass("android.graphics.PorterDuffColorFilter")(self.colors.textSecondary, jclass("android.graphics.PorterDuff$Mode").SRC_IN))
        inset = jclass("android.graphics.drawable.InsetDrawable")(note, _dp(size * 0.28))
        Drawable = jclass("android.graphics.drawable.Drawable")
        image.setBackground(jclass("android.graphics.drawable.LayerDrawable")(jarray(Drawable)([self.rounded(self.color("surfaceContainer"), _dp(radius)), inset])))
        return image

    def bind_cover(self, image, path, size):
        image_id = image.hashCode()
        if path is None:
            self.slots[image_id] = None
            drop_picture(image)
            return
        if self.slots.get(image_id) == path and image.getImageReceiver().hasImageSet():
            return
        self.slots[image_id] = path
        known, jpg = self.data.covers.cached(path)
        if jpg is not None:
            image.setImage(jpg, "%d_%d" % (size, size), None)
            return
        drop_picture(image)
        if not known:
            self.waiters.setdefault(path, []).append((image, size))
            self.data.covers.warm([path], first=True)

    def cover_ready(self, path):
        """Called on the covers' thread; many at once are handed to the screen in one go."""
        if path not in self.waiters:
            return
        self.ready_paths.add(path)
        if not self.ready_posted:
            self.ready_posted = True
            run_on_ui_thread(self.deliver_covers, COVERS_DELIVERY_MS)

    def deliver_covers(self):
        self.ready_posted = False
        paths, self.ready_paths = self.ready_paths, set()
        try:
            for path in paths:
                for image, size in self.waiters.pop(path, ()):
                    if self.slots.get(image.hashCode()) != path:
                        continue
                    jpg = self.data.covers.cached(path)[1]
                    if jpg is not None:
                        image.setImage(jpg, "%d_%d" % (size, size), None)
            if paths and self.stack and isinstance(self.stack[-1], GroupsScreen):
                # a group whose first songs had no cover picks another one: its row is bound again
                self.stack[-1].changed_when_still()
        except Exception as e:
            self.plugin.report("covers", e)

    def group_cover(self, tracks):
        """The first cover among a group's songs: what is read yet wins, and the unread ones get read."""
        covers = self.data.covers
        unknown = []
        for track in tracks[:GROUP_COVER_TRIES]:
            known, jpg = covers.cached(track["path"])
            if jpg is not None:
                return track["path"]
            if not known:
                unknown.append(track["path"])
        return unknown[0] if unknown else None

    def playing_path(self):
        """Asked by every row a list binds: one answer per moment is enough."""
        now = time.monotonic()
        if now - self.playing_at > 0.2:
            self.playing_at = now
            self.playing_cached = local_path(self.media.getInstance().getPlayingMessageObject())
        return self.playing_cached

    # -- rows -----------------------------------------------------------------

    def _row(self, height=None):
        look = look_now()
        row = jclass("android.widget.LinearLayout")(self.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(look.row_pad), 0, _dp(THUMB_AREA), 0)
        row.setLayoutParams(jclass("android.widget.AbsListView$LayoutParams")(-1, int(_dp(height or look.row_h) * text_grow())))
        return row

    def _texts(self, row, holder):
        look = look_now()
        column = jclass("android.widget.LinearLayout")(self.context)
        column.setOrientation(1)
        holder["title"] = self.text_view(look.row_title_sp)
        column.addView(holder["title"])
        holder["subtitle"] = self.text_view(look.row_sub_sp)
        column.addView(holder["subtitle"])
        place = jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0)
        place.setMarginStart(_dp(look.row_gap))
        row.addView(column, place)

    def song_row(self, holders, screen=None):
        """screen: a list whose rows get the "More" button (⋯) at the end; its more_clicked(holder) opens the menu."""
        holder = {}
        look = look_now()
        row = self._row()
        side = look.row_cover
        frame = jclass("android.widget.FrameLayout")(self.context)
        holder["image"] = self.cover_view(look.row_radius, side)
        frame.addView(holder["image"], jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))
        holder["frame"] = frame
        row.addView(frame, self.params(side, side))
        self._texts(row, holder)
        holder["time"] = self.text_view(13)
        place = jclass("android.widget.LinearLayout$LayoutParams")(-2, -2)
        place.setMarginStart(_dp(8))
        row.addView(holder["time"], place)
        if screen is not None:
            more = jclass("android.widget.ImageView")(self.context)
            self.set_icon(more, ("ic_ab_other",))
            more.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
            more.setContentDescription(tr("Ещё"))
            more.setBackground(self.selector(_dp(18)))
            place = jclass("android.widget.LinearLayout$LayoutParams")(_dp(34), _dp(40))
            place.setMarginStart(_dp(2))
            row.addView(more, place)
            screen.click(more, screen.more_clicked, holder)
            holder["more"] = more
        holders[row.hashCode()] = holder
        return row

    def more_shown(self):
        """The setting "⋯ in song rows", asked by every row bound: read once a second at most."""
        now = time.monotonic()
        if now - getattr(self, "more_at", -9.0) > 1.0:
            self.more_at = now
            self.more_cached = bool(self.plugin.get_setting("row_more", True))
        return self.more_cached

    def bind_more(self, holder, index):
        holder["index"] = index
        more = holder.get("more")
        if more is None:
            return
        shown = self.more_shown()
        if holder.get("more_on") != shown:
            holder["more_on"] = shown
            more.setVisibility(0 if shown else 8)
        color = self.color("textSecondary")
        if holder.get("more_color") != color:
            holder["more_color"] = color
            self.tint(more, color)

    def mark_row(self, row, holder, chosen, glow=None, base=None):
        """A chosen song (selection.py): a check over its cover and the row in the accent's tint. glow: the color of
        the moment's glow after a search, over all. base: the row's background otherwise (None in a ListView)."""
        if glow is not None:
            row.setBackground(self.rounded(glow, 0))
            holder["back"] = "glow"
        else:
            accent = self.color("accent")
            key = ("chosen", accent) if chosen else ("base", id(base))
            if holder.get("back") != key:
                holder["back"] = key
                row.setBackground(self.rounded(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(accent, 40), 0)
                                  if chosen else base)
        check = holder.get("check")
        if chosen and check is None and holder.get("frame") is not None:
            check = jclass("android.widget.ImageView")(self.context)
            self.set_icon(check, ("msg_check_s", "msg_check", "checkbig"))
            check.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
            check.setPadding(_dp(3), _dp(3), _dp(3), _dp(3))
            at = jclass("android.widget.FrameLayout$LayoutParams")(_dp(20), _dp(20), 8388693)  # bottom end
            holder["frame"].addView(check, at)
            holder["check"] = check
        if check is not None:
            if chosen:
                accent = self.color("accent")
                if holder.get("check_color") != accent:
                    holder["check_color"] = accent
                    plate = jclass("android.graphics.drawable.GradientDrawable")()
                    plate.setShape(1)  # oval
                    plate.setColor(accent)
                    if not m3e.has(self.plugin, "lists"):
                        plate.setStroke(_dp(2), self.color("background"))
                    else:
                        plate.setStroke(0, 0)
                    check.setBackground(plate)
                    self.tint(check, self.color("onAccent"))
            check.setVisibility(0 if chosen else 8)

    def group_row(self, kind, holders):
        holder = {}
        look = look_now()
        row = self._row()
        side = look.row_cover
        Frame = jclass("android.widget.FrameLayout$LayoutParams")
        if kind == "artists":
            frame = jclass("android.widget.FrameLayout")(self.context)
            holder["avatar"] = frame
            frame.setBackground(self.rounded(self.color("surfaceContainer"), _dp(side / 2.0)))
            holder["letter"] = self.text_view(20, True)
            holder["letter"].setGravity(17)
            frame.addView(holder["letter"], Frame(-1, -1))
            holder["image"] = jclass("org.telegram.ui.Components.BackupImageView")(self.context)
            holder["image"].setRoundRadius(_dp(side / 2.0))
            frame.addView(holder["image"], Frame(-1, -1))
            row.addView(frame, self.params(side, side))
        elif kind == "albums":
            holder["image"] = self.cover_view(look.row_radius, side)
            row.addView(holder["image"], self.params(side, side))
        self._texts(row, holder)
        holders[row.hashCode()] = holder
        return row

    # -- menus ------------------------------------------------------------------

    def make_menu(self, anchor, swipeback=True):
        return self.plugin.sheet_menu(self.player.sheet, anchor, swipeback)

    def song_menu(self, anchor, track, extra=None):
        """⋯ of a song of the phone: the name with the heart, what is done often, "More", and off the phone for good."""
        from types import SimpleNamespace
        from .song_menu import PlayerMenuScreen, SongMenu, add_delete, add_more
        path = track["path"]
        menu = self.make_menu(anchor)
        later = self.player.start_menu()
        song = SimpleNamespace(title=track["title"], artist=track["artist"], album=track.get("album") or "",
                               seconds=track.get("duration") or 0, path=path, message=None)
        head = SongMenu(PlayerMenuScreen(self.player), song, anchor)
        head.menu = menu
        menu.addView(head.header())
        # the list is not touched under an open menu: a song out of the favorites leaves it after
        closed = Run(None)
        closed.cleanup = lambda: run_on_ui_thread(self.data_changed) if head.hearted else None
        self.player.menu_runs.append(closed)
        if extra is not None:
            extra(menu, later)
        menu.add(self.resource("msg_played"), tr("Играть следующей"), later(lambda: self.menu_action(menu, self.queue_next, track)))
        menu.add(self.resource("player_new_queue"), tr("В конец очереди"), later(lambda: self.menu_action(menu, self.queue_last, track)))
        self.player.add_playlist_item(menu, path)
        menu.add(self.resource("msg_forward") or self.resource("msg_share"), tr("Отправить в чат…"),
                 later(lambda: self.menu_action(menu, self.send_to_chat, track)))
        rare = [(self.resource("msg_info"), tr("Информация о песне"), lambda: self.song_info(track)),
                # heard on its own, the queue untouched (BroNik 2026-12-16)
                (self.resource("msg_voice_headphones") or self.resource("msg_play"), tr("Предпросмотр"), lambda: self.preview(track)),
                (self.resource("menu_tag_edit") or self.resource("msg_edit"), tr("Изменить теги"), lambda: self.edit_tags(path))]
        if getattr(getattr(self.plugin, "extensions", None), "find_related", None) is not None:
            rare.append((self.resource("msg_search"), tr("Похожие"), lambda: self.similar(
                track["title"], track["artist"], track.get("album") or "", track.get("duration") or 0)))
        hidden = self.data.is_hidden(path)
        icon = self.resource("msg_archive" if hidden else "msg_archive_hide") or self.resource("msg_archive") or self.resource("msg_block")
        rare.append((icon, tr("Показать в медиатеке") if hidden else tr("Скрыть песню"), lambda: self.toggle_hidden(track)))
        add_more(menu, later, self.resource, rare)
        add_delete(menu, later, self.resource, lambda: self.delete_song(track))
        self.player.show_menu(menu)

    def delete_song(self, track):
        from .tags import confirm_delete
        confirm_delete(self.player, track["title"], track["path"], lambda text: self.plugin.bulletin(self.player.sheet, "info", text))

    def similar(self, title, artist, album="", duration=0):
        """Songs like this one from the services (mornye_search's find_related), on a page of their own in the tab the
        song was in."""
        extensions = getattr(self.plugin, "extensions", None)
        if getattr(extensions, "find_related", None) is None or not title:
            return
        seed = {"title": title, "artist": artist or "", "album": album or "", "duration": duration or 0}

        def say(text):
            self.plugin.bulletin(self.player.sheet, "info", text)

        def done(result):
            ext, tracks, related = result
            if not tracks:
                say(tr("Сервисы не нашли похожих песен.") if ext else
                    tr("Похожие песни ищут расширения Mornye: включи хотя бы одно для метаданных."))
                return
            cover = next((t.get("cover_url") for t in tracks if t.get("cover_url")), "")
            page = {"name": tr("Похожие на «%s»") % title, "tracks": tracks, "cover_url": cover,
                    "owner": "" if related else tr("Песни тех же исполнителей")}
            self.open_remote("playlist", ext, "related", page, page)

        say(tr("Ищу похожие песни…"))
        extensions.work(lambda manager: extensions.find_related([seed]), done, say)

    def menu_action(self, menu, action, *args):
        try:
            menu.dismiss()
            action(*args)
        except Exception as e:
            self.plugin.report("menu", e)

    def edit_tags(self, path):
        self.player.edit_tags(path)

    def send_to_chat(self, track):
        from .send_chat import send_files_to_chat
        send_files_to_chat(self.plugin, [track["path"]],
                           say=lambda text: self.plugin.bulletin(self.player.sheet, "info", text))

    def song_info(self, track):
        from .song_info import SongInfo
        SongInfo(self.player, track["path"], track["path"], {"title": track["title"], "artist": track["artist"],
                                                             "album": track["album"], "seconds": track.get("duration", 0)}).show()

    def preview(self, track):
        from .preview import open_preview
        open_preview(self.player, track["path"], track.get("title"), track.get("artist"), lambda: self.queue_next(track))

    def queue_next(self, track):
        self.data.play_next(track)
        notices.show_notice(self.plugin, tr("Песня заиграет следующей"), animation="saved_messages")

    def queue_last(self, track):
        self.data.play_last(track)
        notices.show_notice(self.plugin, tr("Песня добавлена в конец очереди"), animation="saved_messages")

    def toggle_hidden(self, track):
        path = track["path"]
        if self.data.is_hidden(path):
            self.data.unhide([path])
            notices.show_notice(self.plugin, tr("Песня возвращена в медиатеку."), animation="saved_messages")
        else:
            self.data.hide([track])
            notices.show_notice(self.plugin, tr("Песня скрыта. Вернуть можно в Настройках."))

    # -- navigation ----------------------------------------------------------

    def mornye_search(self, name="search_screen"):
        """What the module mornye_search provides under this name, None without the module."""
        modules = getattr(self.plugin, "modules", None)
        return modules.get(name) if modules is not None else None

    def open_module_screen(self, name, *args):
        opener = self.mornye_search(name)
        if opener is None:
            self.plugin.open_setting_link("module.mornye_search")
            return
        self.push(opener(self, *args))

    def open_remote(self, kind, ext, item_id, preview=None, loaded=None):
        if not ext or not item_id:
            self.plugin.bulletin(self.player.sheet, "info", tr("Сервис не дал ссылку на это."))
            return
        self.open_module_screen("remote", kind, ext, item_id, preview, loaded)

    @staticmethod
    def _reset_m3e_press(view):
        if view is None:
            return
        fn = sculpt_method("sculpt.M3eControls", "resetTreePressMorph")
        if fn is not None:
            try:
                fn.invoke(None, view)
            except Exception:
                pass

    def place(self, view):
        """view becomes the only screen on the tab: whatever else is still there goes (B34: after a design change a
        screen stayed under the new first screen, both drawn at once)."""
        root = self.pages
        keep = view.hashCode()
        for i in range(root.getChildCount() - 1, -1, -1):
            child = root.getChildAt(i)
            if child.hashCode() != keep:
                self._reset_m3e_press(child)
                child.animate().cancel()
                root.removeViewAt(i)
        self._reset_m3e_press(view)
        if view.getParent() is None:
            root.addView(view, jclass("android.widget.FrameLayout$LayoutParams")(-1, -1))

    def push(self, screen):
        self.stack.append(screen)
        self.place(screen.view)
        view = screen.view
        view.setAlpha(0.0)
        view.setTranslationX(float(_dp(24)))
        interpolator = jclass("android.view.animation.DecelerateInterpolator")()
        view.animate().alpha(1.0).translationX(0.0).setDuration(180).setInterpolator(interpolator).start()

    def back(self):
        top = self.stack[-1] if self.stack else None
        if top is not None and getattr(top, "back_pressed", None) is not None and top.back_pressed():
            return  # the screen closed something of its own (the statistics' sources panel)
        if top is not None and getattr(top, "filter_query", ""):
            top.clear_filter()
            return
        if len(self.stack) > 1:
            gone = self.stack.pop()
            gone.view.animate().cancel()
            self.pages.removeView(gone.view)
            gone.dispose()
            top = self.stack[-1]
            self.place(top.view)
            top.view.setAlpha(1.0)
            top.view.setTranslationX(0.0)
            top.refresh()
        else:
            self.player.leave_tab()

    def to_root(self):
        """Straight back to the first screen, as a second press on the tab asks; already there, the screen
        takes the press itself (the search opens its keyboard)."""
        if len(self.stack) <= 1:
            again = getattr(self.stack[0], "tab_again", None) if self.stack else None
            if again is not None:
                self.stack[0].guarded(again)
            return
        while len(self.stack) > 1:
            gone = self.stack.pop()
            self.pages.removeView(gone.view)
            gone.dispose()
        top = self.stack[0]
        self.place(top.view)
        view = top.view
        view.setAlpha(0.0)
        view.setTranslationX(float(-_dp(24)))
        interpolator = jclass("android.view.animation.DecelerateInterpolator")()
        view.animate().alpha(1.0).translationX(0.0).setDuration(180).setInterpolator(interpolator).start()
        top.guarded(top.refresh)

    def close_player(self):
        self.player.collapseButton.performClick()

    def screen_width(self):
        """Current tab screen width in px: the layout's contentWidth once laid out, else displayMetrics."""
        player = getattr(self, "player", None)
        if player is not None:
            try:
                _, width = player.content_span()
                if width > 0:
                    return width
            except Exception:
                pass
        return int(self.context.getResources().getDisplayMetrics().widthPixels)

    def show(self):
        self.visible = True
        self.root.setVisibility(0)
        self.root.setAlpha(0.0)
        self.root.animate().alpha(1.0).setDuration(150).start()
        self.begin()
        self.shown()

    def prepare(self, seconds=None, done=None):
        """Built, filled and laid out while nobody sees it (Fold.ready_tab): under a finger it only appears. It goes on
        a few ms a frame: at once it stood on the UI thread for up to 0.25 s, seen in whatever moved (P-221).
        seconds: opened later than that, it is filled again (ahead.py); done: called when it is ready."""
        if self.making is None and not self.visible and not self.fresh:
            self.making = self.preparing(seconds)
            next(self.making)
            self.plugin.spread.slowly(self.making, done)
        elif done is not None:
            self.plugin.spread.slowly(iter(()), done)  # after what is under way

    def preparing(self, seconds):
        try:
            self.root.setVisibility(4)  # in the same layout as the tab's coming in
            yield
            news, old = self.news, list(self.stack)
            filled = self.filled_at is not None and time.monotonic() - self.filled_at < FILLED_S
            yield from self.beginning()
            for index, screen in enumerate(list(self.stack)):
                # one just built is full; the first screen needs only the new song's colors, the lists over it mark the song
                if screen in old and (index or not filled):
                    yield
                    try:
                        yield from screen.refreshing()
                    except Exception as e:
                        self.plugin.report("library", e)
            self.fresh = True
            self.fresh_till = time.monotonic() + seconds if seconds else None
            if news == self.news and not (filled and old):
                self.filled_at = time.monotonic()
            if news != self.news or self.colors_dirty:
                self.stale()
        finally:
            self.making = None

    def finish_making(self):
        """The tab is opened before all of it was made: the rest at once."""
        if self.making is not None:
            try:
                run(self.making)
            except Exception as e:
                self.plugin.report("library", e)
            self.making = None

    def stale(self):
        """The library or the colors changed since prepare(): it is done again once the player over it has stood a while."""
        if self.fresh:
            self.fresh = False
            self.player.fold.ready_tab(AGAIN_MS)

    def appear(self):
        """show() under a finger: what was made ahead as it is; show() itself comes when the tab has come."""
        self.finish_making()
        if not self.fresh:
            self.show()
            return
        self.visible = True
        self.root.setVisibility(0)

    def begin(self):
        """The first screen is there, of this design and in these colors."""
        self.finish_making()
        run(self.beginning(slowly=False))

    def beginning(self, slowly=True):
        """begin() in parts."""
        if self.stack and getattr(self.stack[0], "look", None) is not look_now():
            # the design changed since these screens were built: the tab starts again from its first screen
            while self.stack:
                gone = self.stack.pop()
                self.pages.removeView(gone.view)
                gone.dispose()
        if not self.stack:
            if self.colors is None:
                from . import theme_colors
                self.colors = theme_colors.source(self.plugin.sheet_fields.get(self.player.sheet, "colors"), self.plugin, "tabs")
                self.color_cache = {}
            self.root.setBackgroundColor(int(m3e.tonal_palette(self.colors)["surface"]) if m3e.has(self.plugin, "lists") else tab_scrim(self.colors))
            if self.root.getWidth() == 0:  # later Player.fit_tab keeps them: any change here lays the whole player out
                self.root.setPadding(0, self.plugin.layout_fields.int(self.player.layout, "contentTop"), 0, 0)
            colors, screen = self.colors, self.first_screen(slowly)
            if screen.parts is not None:
                parts, screen.parts = screen.parts, None
                try:
                    for _ in parts:
                        if screen.view is not None and screen.view.getParent() is None:
                            self.place(screen.view)  # what comes in later is measured a little at a time
                        yield
                except BaseException:  # the player closed (GeneratorExit), or it cannot be built
                    if screen.view is not None:
                        self.pages.removeView(screen.view)
                    screen.guarded(screen.dispose)
                    raise
            if slowly:
                self.stack.append(screen)
                self.place(screen.view)
            else:
                self.push(screen)
            yield
            if self.colors is not colors:  # another song came meanwhile
                yield from self.painting()
        elif self.colors_dirty:
            yield from self.painting()

    def first_screen(self, slowly=False):
        """The tab's own first screen; slowly: one that can be built in parts leaves them to the caller (Screen.parts)."""
        return RootScreen(self, slowly)

    def catch_up(self):
        """data_changed(), unless prepare() has done it and nothing changed since."""
        fresh, self.fresh = self.fresh, False
        if not fresh or self.fresh_till is not None and time.monotonic() > self.fresh_till:
            self.data_changed()

    def shown(self):
        self.data.look()
        self.catch_up()
        from .stats import strip_ahead
        run_on_ui_thread(lambda: self.visible and strip_ahead(self.plugin.stats), 1200)

    def hide(self):
        self.visible = self.fresh = False
        self.filled_at = None
        self.root.animate().cancel()
        self._reset_m3e_press(self.root)
        self.root.setVisibility(4)  # not 8: to and from there Android lays the whole player out, 50 to 140 ms (P-215)
        for screen in self.stack:
            close = getattr(screen, "close_keyboard", None)
            if close is not None:
                close()

    def dispose(self):
        """The player closed: every screen lets go of its listeners, so all of it can be collected."""
        self.visible = False
        self.view_jobs = []  # tiles still to come (later_batch)
        if self.making is not None:
            self.making.close()
            self.making = None
        for screen in self.stack:
            screen.dispose()
        self.stack = []
        self.slots = {}
        self.waiters = {}
        self.ready_paths = set()
        if self.cover_ready in self.data.covers.listeners:
            self.data.covers.listeners.remove(self.cover_ready)

    def data_changed(self):
        if not self.visible:
            self.filled_at = None
            self.news += 1
            self.stale()
            return
        for screen in self.stack:
            screen.guarded(screen.refresh)

    def set_colors(self, colors, roles=None):
        """roles: one dict for all the tabs a new song paints: each color is worked out once, not once a tab."""
        from . import theme_colors
        self.colors = theme_colors.source(colors, self.plugin, "tabs")
        self.color_cache = {} if roles is None else roles
        editor = getattr(self.player, "theme_editor", None)
        if editor is not None:
            editor.colors_came(self)
        if not self.stack:
            return
        if not self.visible:
            self.colors_dirty = True
            self.stale()
            return
        # applyColors fires on every frame of a color animation: a few repaints a second are plenty here
        if time.monotonic() - self.colors_at >= COLORS_SECONDS:
            self.apply_colors()
        elif not self.colors_waiting:
            self.colors_waiting = True
            run_on_ui_thread(self.apply_colors, int(COLORS_SECONDS * 1000))

    def apply_colors(self):
        run(self.painting())

    def painting(self):
        """apply_colors() in parts."""
        self.colors_waiting = False
        self.colors_dirty = False
        self.colors_at = time.monotonic()
        try:
            self.root.setBackgroundColor(int(m3e.tonal_palette(self.colors)["surface"]) if m3e.has(self.plugin, "lists") else tab_scrim(self.colors))
            for screen in list(self.stack):
                yield
                if type(screen).retint is Screen.retint:
                    yield from screen.retinting()
                else:
                    screen.retint()
        except Exception as e:
            self.plugin.report("library colors", e)

    # -- opening things --------------------------------------------------------

    def open_search(self):
        self.push(SearchScreen(self))

    def all_screen(self):
        return SongsScreen(self, tr("Все песни"), self.library_tracks, "all", "title")

    def open_all(self):
        self.push(self.all_screen())

    def open_all_at(self, path, search):
        """The first screen's "All songs" scrolled to a song, in place of the search it was found in."""
        if not self.stack or self.stack[-1] is not search:
            search.leaving = False
            return
        gone = self.stack.pop()
        self.pages.removeView(gone.view)
        gone.dispose()
        screen = self.all_screen()
        self.push(screen)
        screen.reveal(path)

    def open_favorites(self):
        self.push(SongsScreen(self, tr("Любимые"), self.data.favorite_tracks, "favorites", "added",
                              tr("Здесь будут песни, которые ты отметишь сердечком. Отметить можно в плеере или долгим нажатием на песню."), fav_dates=True))

    def open_added(self):
        self.push(SongsScreen(self, tr("Недавно добавленные"), lambda: self.data.tracks, "added", "added"))

    def open_played(self):
        self.push(SongsScreen(self, tr("Недавно сыгранные"), self.data.history_tracks, None, "title",
                              tr("Здесь появятся песни, которые ты слушаешь. Песня попадёт сюда после 30 секунд.")))

    def open_stats(self):
        from .stats import StatsScreen
        self.push(StatsScreen(self))

    def open_playlists(self):
        """Playlists from the library (P-37): their own tab, whether or not it is in the panel."""
        from .common import PANEL_PLAYLISTS
        self.player.show_tab(PANEL_PLAYLISTS)

    def open_groups(self, kind, title):
        self.push(GroupsScreen(self, kind, title))

    def open_group(self, kind, item):
        visible = lambda: [t for t in item["tracks"] if not self.data.is_hidden(t["path"])]
        if kind == "artists":
            albums = self.data.artist_albums(item["tracks"])
            self.push(SongsScreen(self, item["name"], visible, "artist", "title",
                                  list_header=lambda screen: self.albums_header(screen, albums)))
        elif kind == "albums":
            self.push(SongsScreen(self, item["name"], visible, "album", "track"))
        else:
            self.push(SongsScreen(self, item["name"], visible, "genre", "title"))

    def albums_header(self, screen, albums):
        """The author's albums above the songs, when there is more than one to choose from."""
        if len(albums) < 2:
            return None
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        block = jclass("android.widget.LinearLayout")(self.context)
        block.setOrientation(1)
        block.setLayoutParams(jclass("android.widget.AbsListView$LayoutParams")(-1, -2))
        name = screen.label(17, "text", True)
        name.setText(tr("Альбомы"))
        name.setPadding(_dp(20), _dp(8), _dp(20), _dp(12))
        block.addView(name)
        scroller, row = screen.sideways()
        for album in albums:
            tile = screen.tile(self.group_cover(album["tracks"]), album["name"], songs_label(len(album["tracks"])),
                               lambda a=album: self.open_group("albums", a))
            place = Params(-2, -2)
            place.setMarginEnd(_dp(12))
            row.addView(tile["view"], place)
        block.addView(scroller, Params(-1, -2))
        songs = screen.label(17, "text", True)
        songs.setText(tr("Песни"))
        songs.setPadding(_dp(20), _dp(16), _dp(20), _dp(8))
        block.addView(songs)
        return block

    def play(self, tracks, index, title="", source=None):
        """source: where the queue comes from ({"kind": ..., "value": ...}), kept with it for the endless playlist."""
        self.player.show_tab(PANEL_ACTIVE)
        queues = getattr(self.plugin, "queues", None)
        if queues is not None:
            queues.coming_from(source)
        self.data.play(list(tracks), index, title)

    # -- songs from Telegram (P-129) ---------------------------------------------

    def library_tracks(self):
        """The library's songs by its switch: the phone's, the ones saved from Telegram, or both."""
        library = getattr(self.plugin, "tg_library", None)
        mode = library.mode() if library is not None else "phone"
        if mode == "phone":
            return self.data.tracks
        saved = library.tracks()
        return saved if mode == "tg" else list(self.data.tracks) + saved

    def show_badge(self, holder, shown):
        """The small mark on a cover: the song is in Telegram, not on the phone (P-123)."""
        badge = holder.get("badge")
        if not shown:
            holder["chat_cover"] = None
            if badge is not None:
                badge.setVisibility(8)
            return
        if badge is None:
            badge = jclass("android.widget.ImageView")(self.context)
            self.set_icon(badge, ("msg_send", "msg_forward"))
            badge.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
            badge.setPadding(_dp(3), _dp(3), _dp(3), _dp(3))
            badge.setContentDescription(tr("Песня из Telegram"))
            place = jclass("android.widget.FrameLayout$LayoutParams")(_dp(18), _dp(18), 8388693)  # bottom end
            holder["frame"].addView(badge, place)
            holder["badge"] = badge
        colors = (self.color("surfaceContainer"), self.color("accent"))
        if holder.get("badge_colors") != colors:
            holder["badge_colors"] = colors
            badge.setBackground(self.rounded(colors[0], _dp(9)))
            self.tint(badge, colors[1])
        badge.setVisibility(0)

    def bind_chat_cover(self, holder, track, screen):
        image = holder["image"]
        self.slots[image.hashCode()] = None  # a phone cover read late does not land on this row
        library = getattr(self.plugin, "tg_library", None)
        message = track.get("message") or (library.message(track["chat"]) if library is not None else None)
        if message is not None:
            track["message"] = message
            if holder.get("chat_cover") != track["path"]:
                holder["chat_cover"] = track["path"]
                jclass(PLAYER_COVERS).setCover(image.getImageReceiver(), message, 48, True)
        else:
            holder["chat_cover"] = None
            drop_picture(image)
            self.want_message(track["chat"], screen)
        self.show_badge(holder, True)

    def want_message(self, ref, screen):
        """Songs from Telegram shown without their message yet: asked for a few at a time, as the rows show."""
        from . import chat_songs
        key = chat_songs.key_of(ref)
        if key in self.messages_asked:
            return
        self.messages_asked.add(key)
        self.messages_wanted.append(ref)
        if not self.messages_posted:
            self.messages_posted = True
            run_on_ui_thread(lambda: self.fetch_messages(screen), 250)

    def fetch_messages(self, screen):
        from . import chat_songs
        self.messages_posted = False
        batch, self.messages_wanted = self.messages_wanted[:200], self.messages_wanted[200:]
        if not batch:
            return

        def loaded(found):
            library = getattr(self.plugin, "tg_library", None)
            if library is not None:
                library.found.update(found)
            if self.messages_wanted and not self.messages_posted:
                self.messages_posted = True
                run_on_ui_thread(lambda: self.fetch_messages(screen), 3000)  # Telegram holds back quick requests
            if screen in self.stack:
                screen.message_found()

        chat_songs.load(batch, loaded)

    def chat_song_menu(self, anchor, track, screen=None):
        """⋯ of a song from Telegram in the library's lists."""
        from . import chat_songs
        from .tg_library import save_to_phone, with_messages
        plugin = self.plugin
        library = plugin.tg_library
        key = chat_songs.key_of(track["chat"])
        saved = any(chat_songs.key_of(ref) == key for ref in library.own())
        in_library = saved or any(chat_songs.key_of(ref) == key for ref in library.refs())
        menu = self.make_menu(anchor)
        later = self.player.start_menu()

        def say(text):
            plugin.bulletin(self.player.sheet, "info", text)

        def with_message(action):
            with_messages(plugin, [track], lambda kept: action(kept[0]["message"]))

        def put(next_song):
            def go(message):
                self.data.insert_message(message, next_song)
                say(tr("Песня заиграет следующей") if next_song else tr("Песня добавлена в конец очереди"))
            with_message(go)

        def keep():
            if plugin.playlists.add_refs([track["chat"]]):
                say(tr("Добавлено в медиатеку."))
            else:
                say(tr("Эта песня уже есть в медиатеке."))

        def forget():
            library.remove(key)
            say(tr("Убрано из медиатеки. В Telegram песня осталась."))
            if screen is not None and screen in self.stack:
                screen.refresh()

        def skip():
            sources.skip(track["chat"])
            say(tr("Эта песня больше не попадёт в подборки. Канал остался источником."))
            if screen is not None and screen in self.stack:
                screen.refresh()

        def show_in_chat(message):
            actions = plugin.sheet_actions(self.player.sheet)
            if actions is not None:
                actions.showInChat(message)

        menu.add(self.resource("msg_played"), tr("Играть следующей"), later(lambda: self.menu_action(menu, put, True)))
        menu.add(self.resource("player_new_queue"), tr("В конец очереди"), later(lambda: self.menu_action(menu, put, False)))
        if saved:
            menu.add(self.resource("msg_remove") or self.resource("msg_delete"), tr("Убрать из медиатеки"),
                     later(lambda: self.menu_action(menu, forget)))
        elif not in_library:
            menu.add(self.resource("msg_fave") or self.resource("msg_add"), tr("В медиатеку"),
                     later(lambda: self.menu_action(menu, keep)))
        sources = getattr(plugin, "sources", None)
        if sources is not None and sources.has(track["chat"]):
            # a song of a chosen chat the person does not want: the chat stays a source, the song is left out
            menu.add(self.resource("msg_block") or self.resource("msg_cancel"), tr("Не брать эту песню"),
                     later(lambda: self.menu_action(menu, skip)))
        menu.add(self.resource("menu_download_round") or self.resource("msg_download"), tr("Сохранить на телефон"),
                 later(lambda: self.menu_action(menu, with_message, lambda m: save_to_phone(plugin, m, say))))
        menu.add(self.resource("msg_message"), tr("Показать в чате"),
                 later(lambda: self.menu_action(menu, with_message, show_in_chat)))
        self.player.show_menu(menu)

    def open_sources(self):
        from .sources_ui import SourcesScreen
        self.push(SourcesScreen(self))

    # -- permission --------------------------------------------------------------

    def ask_permission(self):
        activity = jclass("org.telegram.ui.LaunchActivity").instance
        permission = self.data.permission()
        if self.plugin.get_setting("permission_asked", False) and not activity.shouldShowRequestPermissionRationale(permission):
            # Android stopped showing the question after a refusal: only the app's settings page can change it now
            uri = jclass("android.net.Uri").fromParts("package", self.context.getPackageName(), None)
            activity.startActivity(jclass("android.content.Intent")("android.settings.APPLICATION_DETAILS_SETTINGS", uri))
        else:
            self.plugin.set_setting("permission_asked", True)
            activity.requestPermissions(jarray(jclass("java.lang.String"))([permission]), PERMISSION_REQUEST)
        self.wait_permission(PERMISSION_POLLS)

    def wait_permission(self, polls):
        if self.data.has_permission():
            self.data.scan()
            self.data_changed()
        elif polls > 0:
            run_on_ui_thread(lambda: self.wait_permission(polls - 1), 500)
