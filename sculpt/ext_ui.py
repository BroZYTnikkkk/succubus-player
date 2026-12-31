# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Mornye extensions come from Mornye by zarzet (https://github.com/mornyeapp/Mornye), LGPL-3.0-only.

"""ExtScreen, the base of the player's list screens (settings, modules, the module mornye_search's screens), and
the dialog and switch helpers they share."""

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jint
from java.lang import Boolean as JBoolean, Integer as JInteger

from . import m3e
from .i18n import tr
from .common import _dp, _log, advanced, fence_scroll_to, fenced_scroll, sculpt_method
from .library_ui import Screen, TextChanged, card_plate, chip_plate, mark_words

SAVE_DELAY_MS = 800  # a typed setting is saved this long after the last letter


class Checked(dynamic_proxy(jclass("android.widget.CompoundButton$OnCheckedChangeListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onCheckedChanged(self, button, checked):
        if self.action is not None:
            self.action(bool(checked))


class ButtonClick(dynamic_proxy(jclass("org.telegram.ui.ActionBar.AlertDialog$OnButtonClickListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onClick(self, dialog, which):
        action, self.action = self.action, None
        if action is not None:
            action()


class ItemClick(dynamic_proxy(jclass("android.content.DialogInterface$OnClickListener"))):
    """A list dialog's row: action(index)."""

    def __init__(self, action):
        super().__init__()
        self.action = action

    def onClick(self, dialog, which):
        action, self.action = self.action, None
        if action is not None:
            action(int(which))


def work(task, done, failed):
    """task(None) on a thread of its own; done(result) or failed(message) on the UI thread. ExtScreen.run without the
    module mornye_search, whose Extensions.work hands the task its extension manager instead."""
    import threading

    def run():
        try:
            result = task(None)
        except Exception as e:
            _log("screen work: %s: %s" % (type(e).__name__, e))
            message = str(e) or type(e).__name__
            run_on_ui_thread(lambda: failed(message))
            return
        run_on_ui_thread(lambda: done(result))

    threading.Thread(target=run, name="sculpt-screen", daemon=True).start()


class ExtScreen(Screen):
    """A header over a scrolling column; a part of the column is rebuilt from data loaded off the UI thread."""

    LINK = None  # the screen's part of its settings' links (SettingsView.open_link): None, the screen has no links

    def __init__(self, owner, title, subtitle=""):
        super().__init__(owner, title, subtitle)
        self.alive = True
        self.switches = []
        self.watchers = []
        self.content = None
        self.body = None
        self.marks = (0, 0, 0, 0)
        self._m3e_auto_groups = []
        self._m3e_seg_posted = False
        self._m3e_icon_plates = []
        self._m3e_fold_heads = []
        self._m3e_icon_mark = 0
        self._m3e_fold_mark = 0

    def _m3e_release_auto_groups(self):
        groups = getattr(self, "_m3e_auto_groups", None)
        if not groups:
            return
        rel = sculpt_method("sculpt.M3eControls", "releasePressMorph")
        for group in groups:
            if rel is None or group is None:
                continue
            try:
                for i in range(int(group.getChildCount())):
                    child = group.getChildAt(i)
                    if child is not None:
                        rel.invoke(None, child)
            except Exception:
                pass
        self._m3e_auto_groups = []

    def _m3e_paint_auto_groups(self):
        if getattr(self.look, "key", None) != "m3e":
            return
        groups = getattr(self, "_m3e_auto_groups", None)
        plugin = getattr(self, "plugin", None) or getattr(self.owner, "plugin", None)
        flat = m3e.get(plugin, "m3e_list_style") == m3e.LIST_FLAT
        if groups:
            from .kit import apply_segmented_group
            for group in groups:
                apply_segmented_group(group, self.look, self.owner.colors, compact=True, flat=flat)
        pal = m3e.tonal_palette(self.owner.colors)
        icon_plates = getattr(self, "_m3e_icon_plates", None)
        if icon_plates:
            bg_c = _m3e_signed(pal["secondary_container"])
            fg_c = _m3e_signed(pal["on_secondary_container"])
            for plate_bg, icon_v in icon_plates:
                try:
                    plate_bg.setColor(bg_c)
                    self.owner.tint(icon_v, fg_c)
                    icon_v.invalidate()
                except Exception:
                    pass
        fold_heads = getattr(self, "_m3e_fold_heads", None)
        if fold_heads:
            surf_c = _m3e_signed(pal["surface_mid"])
            for head_bg, head_v in fold_heads:
                try:
                    head_bg.setColor(surf_c)
                    head_v.invalidate()
                except Exception:
                    pass
        if getattr(self, "sliders", None):
            try:
                from .settings_ui import _m3e_recolor_sliders
                _m3e_recolor_sliders(self, pal, flat)
            except Exception:
                pass

    def m3e_segment_body(self):
        """Synchronously wraps contiguous rows into M3E segmented tonal cards."""
        self._m3e_auto_segment_now()

    def _m3e_auto_segment_soon(self):
        if getattr(self.look, "key", None) != "m3e" or self._m3e_seg_posted:
            return
        self._m3e_seg_posted = True

        def run():
            self._m3e_seg_posted = False
            if self.alive:
                self._m3e_auto_segment_now()

        run_on_ui_thread(run, 0)

    def _m3e_auto_segment_now(self):
        """Automatically wraps contiguous rows of any ExtScreen into M3E segmented cards unless manually grouped."""
        if getattr(self.look, "key", None) != "m3e":
            return
        if getattr(self, "_m3e_groups", None):
            return
        target = self.body if self.body is not None else self.content
        if target is None or int(target.getChildCount()) <= 0:
            return
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        TextView = jclass("android.widget.TextView")
        total = int(target.getChildCount())
        items = [target.getChildAt(i) for i in range(total)]
        # Skip if already segmented and no new loose rows were added.
        if all(it is None or isinstance(it, TextView) or str(it.getTag() or "") == "m3e_auto_group" for it in items):
            self._m3e_paint_auto_groups()
            return
        # Unwrap any prior auto-groups before rebuilding contiguous runs so repeated calls are idempotent.
        self._m3e_release_auto_groups()
        flat_items = []
        for it in items:
            if it is None:
                continue
            if str(it.getTag() or "") == "m3e_auto_group" and isinstance(it, LinearLayout):
                for j in range(int(it.getChildCount())):
                    ch = it.getChildAt(j)
                    if ch is not None:
                        flat_items.append(ch)
                it.removeAllViews()
            else:
                flat_items.append(it)
        target.removeAllViews()
        groups = []
        run = []

        def flush():
            if not run:
                return
            group = LinearLayout(self.owner.context)
            group.setOrientation(1)
            group.setTag("m3e_auto_group")
            for child in run:
                try:
                    child.setPadding(_dp(16), child.getPaddingTop(), _dp(16), child.getPaddingBottom())
                except Exception:
                    pass
                lp = child.getLayoutParams()
                if lp is not None:
                    try:
                        lp.leftMargin = 0
                        lp.rightMargin = 0
                    except Exception:
                        pass
                    group.addView(child, lp)
                else:
                    group.addView(child, Params(-1, -2))
            glp = Params(-1, -2)
            glp.setMargins(_dp(16), _dp(4), _dp(16), _dp(4))
            target.addView(group, glp)
            groups.append(group)
            run.clear()

        for child in flat_items:
            if isinstance(child, TextView) or str(child.getTag() or "") == "m3e_keep":
                flush()
                lp = child.getLayoutParams()
                target.addView(child, lp if lp is not None else Params(-1, -2))
            else:
                run.append(child)
        flush()
        self._m3e_auto_groups = groups
        self._m3e_paint_auto_groups()

    def retint(self):
        super().retint()
        self._m3e_paint_auto_groups()
        for view, listener in list(self.switches):
            paint = getattr(listener, "paint", None)
            if paint is not None:
                try:
                    paint()
                except Exception:
                    pass
            else:
                try:
                    if isinstance(view, jclass("android.widget.Switch")):
                        tint_switch(view, self.owner)
                except Exception:
                    pass

    def refresh_m3e(self):
        self._m3e_paint_auto_groups()
        for _, listener in list(self.switches):
            paint = getattr(listener, "paint", None)
            if paint is not None:
                try:
                    paint()
                except Exception:
                    pass

    def page(self, trailing=None, large=False):
        owner = self.owner
        LinearLayout = jclass("android.widget.LinearLayout")
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        page = LinearLayout(owner.context)
        page.setOrientation(1)
        page.addView(self.header(large, trailing))
        self.content = LinearLayout(owner.context)
        self.content.setOrientation(1)
        self.content.setPadding(0, 0, 0, _dp(24))
        self.scroll = fenced_scroll(owner.context, self.content)  # a row rebuilt lays out the page, not the player
        page.addView(self.scroll, Params(-1, 0, 1.0))
        self.view = page

    def start_body(self):
        """Everything added to self.body after this is the rebuilt part."""
        self.body = jclass("android.widget.LinearLayout")(self.owner.context)
        self.body.setOrientation(1)
        self.content.addView(self.body, jclass("android.widget.LinearLayout$LayoutParams")(-1, -2))
        self.marks = (len(self.keep), len(self.tints), len(self.switches), len(self.watchers))
        self._m3e_icon_mark = len(getattr(self, "_m3e_icon_plates", ()))
        self._m3e_fold_mark = len(getattr(self, "_m3e_fold_heads", ()))

    def clear_body(self):
        self._m3e_release_auto_groups()
        keep, tints, switches, watchers = self.marks
        self.release(self.keep[keep:], self.switches[switches:], self.watchers[watchers:])
        del self.keep[keep:]
        del self.tints[tints:]
        del self.switches[switches:]
        del self.watchers[watchers:]
        if getattr(self, "_m3e_icon_plates", None) is not None:
            del self._m3e_icon_plates[getattr(self, "_m3e_icon_mark", 0):]
        if getattr(self, "_m3e_fold_heads", None) is not None:
            del self._m3e_fold_heads[getattr(self, "_m3e_fold_mark", 0):]
        self.body.removeAllViews()
        self.link_section = None

    @staticmethod
    def release(keep, switches, watchers):
        for view, kind in keep:
            try:
                if kind == "click":
                    view.setOnClickListener(None)
                else:
                    view.setOnLongClickListener(None)
            except Exception:
                pass
        for switch, listener in switches:
            listener.action = None
            if hasattr(listener, "view"):
                listener.view = None  # the tap of an app switch (_Flip)
            try:
                _M3E_SWITCHES.pop(switch.hashCode(), None)
            except Exception:
                pass
            try:
                switch.setOnClickListener(None)
            except Exception:
                pass
            try:
                switch.setOnCheckedChangeListener(None)
            except Exception:
                pass
        for field, watcher in watchers:
            watcher.action = None
            try:
                field.removeTextChangedListener(watcher)
            except Exception:
                pass

    def dispose(self):
        self.alive = False
        self._m3e_release_auto_groups()
        self.release([], self.switches, self.watchers)
        self.switches = []
        self.watchers = []
        if getattr(self, "_m3e_icon_plates", None) is not None:
            self._m3e_icon_plates.clear()
        if getattr(self, "_m3e_fold_heads", None) is not None:
            self._m3e_fold_heads.clear()
        super().dispose()

    # -- work off the UI thread

    def run(self, task, done, failed=None):
        def finished(result):
            if self.alive:
                self.guarded(done, result)

        def broke(text):
            if not self.alive:
                return
            if failed is not None:
                self.guarded(failed, text)
            else:
                self.say(text)

        extensions = getattr(self.owner.plugin, "extensions", None)
        if extensions is not None:
            extensions.work(task, finished, broke)
        else:
            work(task, finished, broke)

    def say(self, text, animation="info"):
        self.owner.plugin.bulletin(self.owner.player.sheet, animation, text)

    # -- links to a setting or a module, as exteraGram's own settings have them

    def link_on_hold(self, row, alias):
        """A long press on row offers its link: exteraGram's kind (t.me/exteraSettings), which opens it here."""
        self.long_click(row, lambda view: self.link_menu(view, setting_link(alias)))

    def linked(self, row, key):
        """row gets the link <LINK>.<key>: a long press offers it, a link opens the screen with the row lit. A section
        heading waiting for a link (section) takes ~<key> from the first setting under it."""
        if not self.LINK:
            return
        rows = getattr(self, "link_rows", None)
        if rows is None:
            rows = self.link_rows = {}
        rows[key] = row
        self.link_on_hold(row, "%s.%s" % (self.LINK, key))
        heading = getattr(self, "link_section", None)
        if heading is not None and not key.startswith(SECTION_MARK):
            self.link_section = None
            self.linked(heading, SECTION_MARK + key)

    def highlight(self, key):
        row = getattr(self, "link_rows", {}).get(key)
        if row is None:
            self.say(tr("Такой настройки здесь нет."))
            return
        self.flash(row)

    def link_menu(self, anchor, link):
        owner = self.owner
        menu = owner.make_menu(anchor, False)
        later = owner.player.start_menu()
        menu.add(owner.resource("msg_copy") or 0, tr("Копировать ссылку"),
                 later(lambda: (menu.dismiss(), self.copy_link(link))))
        menu.add(owner.resource("msg_share") or 0, tr("Поделиться ссылкой"),
                 later(lambda: (menu.dismiss(), self.share_link(link))))
        owner.player.show_menu(menu)
        return True

    def copy_link(self, link):
        jclass("org.telegram.messenger.AndroidUtilities").addToClipboard(link)
        self.say(tr("Ссылка скопирована."))

    def share_link(self, link):
        alert = jclass("org.telegram.ui.Components.ShareAlert").createShareAlert(self.owner.context, None, link, False,
                                                                                link, False)
        alert.show()

    def flash(self, row):
        """The row a link points at: scrolled into view and lit for a moment."""
        from java import cast
        from .common import _java_class
        View = jclass("android.view.View")
        scroll_class = _java_class("android.widget.ScrollView")
        view, y = row, 0
        for _ in range(12):
            y += view.getTop()
            try:
                parent = view.getParent()
            except Exception:
                parent = None  # the page's sculpt.Fence: Python cannot hold it, y is already inside it
            if parent is None:
                scroll = getattr(self, "scroll", None)
                if scroll is not None:
                    fence_scroll_to(scroll, max(0, y - _dp(96)), True)
                break
            if scroll_class.isInstance(parent):
                cast(jclass("android.widget.ScrollView"), parent).smoothScrollTo(0, max(0, y - _dp(96)))
                break
            view = cast(View, parent)
        before = row.getBackground()
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        row.setBackground(jclass("android.graphics.drawable.ColorDrawable")(
            ColorUtils.setAlphaComponent(self.owner.color("accent"), 60)))

        def back():
            try:
                row.setBackground(before)
            except Exception:
                pass

        run_on_ui_thread(back, 1600)

    # -- building blocks

    def note(self, container, text, role="textSecondary", size=13, top=8):
        label = self.label(size, role)
        label.setSingleLine(False)
        label.setText(text)
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        place.setMargins(_dp(20), _dp(top), _dp(20), 0)
        container.addView(label, place)
        return label

    def section(self, container, title, link=None):
        """A heading. On a screen with links it is linked too: as ~<link>, or as ~<key> of the first setting under it."""
        look = self.look
        is_m3e = getattr(look, "key", None) == "m3e"
        label = self.heavy_label(look.section_sp, "accent" if is_m3e else look.section_role, look.section_heavy)
        label.setText(title)
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
        if is_m3e:
            place.setMargins(_dp(20), _dp(20), _dp(20), _dp(10))
        else:
            place.setMargins(_dp(20), _dp(24), _dp(20), _dp(4))
        container.addView(label, place)
        self.link_section = None
        if link:
            self.linked(label, SECTION_MARK + link)
        elif self.LINK:
            self.link_section = label
        return label

    def item_row(self, container, title, subtitle, action=None, image=None, icons=None, trailing=None, title_role="text",
                 link=None):
        """A row of a list: an image or an icon, two lines, something at the end. Returns (row, title, subtitle).
        link: the row's key in the screen's links (linked)."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        look = self.look
        is_m3e = getattr(look, "key", None) == "m3e"
        row.setPadding(_dp(16 if is_m3e else 20), _dp(10), _dp(16), _dp(10))
        row.setMinimumHeight(_dp(max(60 if is_m3e else 56, look.row_h - 8) if image is not None else (60 if is_m3e else 56)))
        if image is not None:
            side = max(40, look.row_cover - 8)
            row.addView(image, owner.params(side, side))
        elif icons is not None:
            icon = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(icon, icons)
            if is_m3e:
                pal = m3e.tonal_palette(owner.colors)
                plate_bg = jclass("android.graphics.drawable.GradientDrawable")()
                plate_bg.setShape(0)
                plate_bg.setStroke(0, 0)
                plate_bg.setCornerRadius(float(_dp(18)))
                plate_bg.setColor(_m3e_signed(pal["secondary_container"]))
                icon.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
                icon.setPadding(_dp(8), _dp(8), _dp(8), _dp(8))
                icon.setBackground(plate_bg)
                owner.tint(icon, _m3e_signed(pal["on_secondary_container"]))
                plates = getattr(self, "_m3e_icon_plates", None)
                if plates is None:
                    plates = self._m3e_icon_plates = []
                plates.append((plate_bg, icon))
                row.addView(icon, owner.params(36, 36))
            else:
                self.tint_icon(icon, "icon")
                row.addView(icon, owner.params(24, 24))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        name = self.label(15 if is_m3e else 16, title_role, bold=is_m3e)
        name.setText(title)
        column.addView(name)
        second = None
        if subtitle:
            second = self.label(13 if (image is not None or is_m3e) else 12, "textSecondary")  # a description is quieter than a song
            second.setSingleLine(False)
            second.setMaxLines(3)
            second.setText(subtitle)
            column.addView(second)
        place = Params(0, -2, 1.0)
        if image is not None or icons is not None:
            place.setMarginStart(_dp(14 if is_m3e else 16))
        row.addView(column, place)
        if trailing is not None:
            own = trailing.getLayoutParams()  # a switch of the app's kind brings its size: it has no size of its own
            at = Params(own.width, own.height) if own is not None else Params(-2, -2)
            at.setMarginStart(_dp(12))
            row.addView(trailing, at)
        if look.divider or look.nav_divider:
            start = 20
            if image is not None:
                start += max(40, look.row_cover - 8) + 16
            elif icons is not None:
                start += 24 + 16
            self.line_under(row, _dp(start))
        elif action is not None and not is_m3e:
            row.setBackground(owner.selector(0))
        if action is not None:
            self.click(row, action)
        container.addView(row, Params(-1, -2))
        if getattr(look, "key", None) == "m3e" and container in (self.body, self.content):
            self._m3e_auto_segment_soon()
        if link:
            self.linked(row, link)
        return row, name, second

    def _chevron(self):
        arrow = jclass("android.widget.ImageView")(self.owner.context)
        self.owner.set_icon(arrow, ("msg_arrowright", "arrow_more"))
        self.tint_icon(arrow, "textSecondary")
        arrow.setLayoutParams(self.owner.params(20, 20))
        return arrow

    def fold_header(self, container, icons, title, subtitle, action):
        """The head of a folding block, the way "Search the internet" looks: an icon, the name with a line under it,
        an arrow that turns when it opens. Returns (head, arrow)."""
        owner = self.owner
        is_m3e = getattr(self.look, "key", None) == "m3e"
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        head = jclass("android.widget.LinearLayout")(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        if is_m3e:
            pal = m3e.tonal_palette(owner.colors)
            head.setPadding(_dp(16), _dp(12), _dp(14), _dp(12))
            head_bg = jclass("android.graphics.drawable.GradientDrawable")()
            head_bg.setShape(0)
            head_bg.setStroke(0, 0)
            head_bg.setCornerRadius(float(_dp(20)))
            head_bg.setColor(_m3e_signed(pal["surface_mid"]))
            head.setBackground(head_bg)
            head.setTag("m3e_keep")
            folds = getattr(self, "_m3e_fold_heads", None)
            if folds is None:
                folds = self._m3e_fold_heads = []
            folds.append((head_bg, head))
        else:
            head.setPadding(_dp(20), _dp(12), _dp(16), _dp(12))
            head.setBackground(card_plate(owner, _dp(self.look.card_radius), self.look))
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, icons)
        if is_m3e:
            plate_bg = jclass("android.graphics.drawable.GradientDrawable")()
            plate_bg.setShape(0)
            plate_bg.setStroke(0, 0)
            plate_bg.setCornerRadius(float(_dp(18)))
            plate_bg.setColor(_m3e_signed(pal["secondary_container"]))
            icon.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER_INSIDE)
            icon.setPadding(_dp(8), _dp(8), _dp(8), _dp(8))
            icon.setBackground(plate_bg)
            owner.tint(icon, _m3e_signed(pal["on_secondary_container"]))
            plates = getattr(self, "_m3e_icon_plates", None)
            if plates is None:
                plates = self._m3e_icon_plates = []
            plates.append((plate_bg, icon))
            head.addView(icon, owner.params(36, 36))
        else:
            self.tint_icon(icon, "accent")
            head.addView(icon, owner.params(22, 22))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        name = self.label(15 if is_m3e else 16, "text", True)
        name.setText(title)
        column.addView(name)
        if subtitle:
            second = self.label(13, "textSecondary")
            second.setText(subtitle)
            column.addView(second)
        at = Params(0, -2, 1.0)
        at.setMarginStart(_dp(14 if is_m3e else 12))
        head.addView(column, at)
        arrow = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(arrow, ("arrow_more", "msg_arrow_more"))
        self.tint_icon(arrow, "textSecondary")
        head.addView(arrow, owner.params(20, 20))
        head.setContentDescription(tr("%s, развернуть") % title)
        self.click(head, action)
        place = Params(-1, -2)
        if is_m3e:
            place.setMargins(_dp(16), _dp(12), _dp(16), _dp(6))
        else:
            place.setMargins(_dp(12), _dp(12), _dp(12), _dp(4))
        container.addView(head, place)
        return head, arrow

    def switch(self, checked, action, description):
        view, listener = make_switch(self.owner, checked, lambda on: self.guarded(action, on), description)
        self.switches.append((view, listener))
        return view

    def pill(self, text, filled, action, chip=False):
        """A small button at the end of a row. While its work runs, it keeps its strength and changes its words.
        chip: it is a filter that is on or off (filled = on); in Succubus it stays a capsule then."""
        owner = self.owner
        if chip and self.look.glass:
            button = self.label(14, "background" if filled else "text", True)
            button.setText(text)
            button.setGravity(17)
            button.setPadding(_dp(14), 0, _dp(14), 0)
            button.setMinHeight(_dp(34))
            button.setBackground(chip_plate(owner, self.look, filled, _dp(17))[0])
            if action is not None:
                self.click(button, action)
            return button
        if self.look.button_mark:  # Succubus: spaced capitals on a plate of glass, the main one tinted
            button = self.label(13, "text" if filled else "textSecondary", True)
            mark_words(button)
            button.setText(text)
            button.setGravity(17)
            button.setPadding(_dp(14), _dp(8), _dp(14), _dp(8))
            button.setMinHeight(_dp(36))
            self.back(button, "mark" if filled else "bare", 0)
            if action is not None:
                self.click(button, action)
            return button
        # the main action on the accent, the others on the tonal color: both from the cover, as in Mornye
        button = self.label(14, "onAccent" if filled else "onTonal", True)
        button.setText(text)
        button.setGravity(17)
        button.setPadding(_dp(16), _dp(8), _dp(16), _dp(8))
        button.setMinHeight(_dp(36))
        self.back(button, "accent" if filled else "tonal", _dp(self.look.button_radius))
        if action is not None:
            self.click(button, action)
        return button

    def icon_image(self, path):
        """An extension's own icon, or the plugin icon when it has none."""
        owner = self.owner
        bitmap = None
        if path:
            try:
                bitmap = jclass("android.graphics.BitmapFactory").decodeFile(path)
            except Exception:
                bitmap = None
        if bitmap is not None:
            image = jclass("org.telegram.ui.Components.BackupImageView")(owner.context)
            image.setRoundRadius(_dp(10))
            image.setImageBitmap(bitmap)
            return image
        image = jclass("android.widget.ImageView")(owner.context)
        image.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        image.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(10)))
        owner.set_icon(image, ("msg_plugins", "msg_bots"))
        self.tint_icon(image, "icon")
        return image


class _Flip(dynamic_proxy(jclass("android.view.View$OnClickListener"))):
    """Telegram's Switch does not turn itself on a tap (its cell does), and the app's build drops its change
    listener: the tap turns it here, animated, and says so to the action."""

    def __init__(self, view, action):
        super().__init__()
        self.view = view
        self.action = action

    def onClick(self, _):
        view = self.view
        if view is None:
            return
        on = not view.isChecked()
        view.setChecked(on, True)
        if self.action is not None:
            self.action(on)


SECTION_MARK = "~"  # a link to a section heading: <screen>.~<key>


def setting_link(alias):
    """t.me/exteraSettings?p=<plugin>&s=<alias>: exteraGram hands such a link to PluginsController.openPluginSettings,
    which the plugin answers itself (SettingLinkHook -> plugin.open_setting_link). A whole screen ("popup.") goes
    without its dot: Telegram leaves a dot at the end out of the link, and the plugin's page opened instead."""
    from .common import PLUGIN_ID
    return "https://t.me/exteraSettings?p=%s&s=%s" % (PLUGIN_ID, alias.rstrip("."))


def _is_m3e_owner(owner):
    if owner is None:
        return False
    look = getattr(owner, "look", None)
    if getattr(look, "key", None) == "m3e":
        return True
    plugin = getattr(owner, "plugin", None)
    return plugin is not None and m3e.has(plugin, "lists")


def _m3e_signed(color):
    value = int(color) & 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


_M3E_SWITCHES = {}


def is_switch_checked(view):
    """Returns switch checked state uniformly for M3E FrameLayout switches, exteraGram Switches, and Android Switches."""
    if view is None:
        return False
    try:
        flip = _M3E_SWITCHES.get(view.hashCode())
        if flip is not None:
            return bool(flip.state["on"])
    except Exception:
        pass
    try:
        return bool(view.isChecked())
    except Exception:
        return bool(view.isSelected())


def set_switch_checked(view, checked, animate=True):
    """Sets switch checked state uniformly for M3E FrameLayout switches, exteraGram Switches, and Android Switches."""
    if view is None:
        return
    try:
        flip = _M3E_SWITCHES.get(view.hashCode())
        if flip is not None:
            flip.set_checked(bool(checked), animate=bool(animate))
            return
    except Exception:
        pass
    try:
        view.setChecked(bool(checked), bool(animate))
    except Exception:
        try:
            view.setChecked(bool(checked))
        except Exception:
            pass


def release_m3e_switch(view):
    if view is None:
        return
    try:
        _M3E_SWITCHES.pop(view.hashCode(), None)
    except Exception:
        pass


class _M3eFlip(dynamic_proxy(jclass("android.view.View$OnClickListener"))):
    """Interactive M3E pill switch controller with live track-palette repainting and programmatic set_checked."""

    def __init__(self, state, paint_fn, set_checked, action):
        super().__init__()
        self.state = state
        self.paint = paint_fn
        self._set_checked = set_checked
        self.action = action

    def set_checked(self, on, animate=True):
        self._set_checked(on, animate)

    def onClick(self, _):
        on = not self.state["on"]
        self.set_checked(on, animate=True)
        if self.action is not None:
            self.action(on)


def m3e_switch_parts(owner, checked, description):
    """One 52x32dp switch for whole-row taps and independent switches."""
    context = owner.context
    FrameLayout = jclass("android.widget.FrameLayout")
    FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    View = jclass("android.view.View")

    track = FrameLayout(context)
    track.setContentDescription(description)
    track_bg = GradientDrawable()
    track_bg.setShape(0)
    track_bg.setStroke(0, 0)
    track_bg.setCornerRadius(float(_dp(16)))
    track.setBackground(track_bg)

    thumb = View(context)
    thumb.setClickable(False)
    thumb_bg = GradientDrawable()
    thumb_bg.setShape(1)  # OVAL
    thumb_bg.setStroke(0, 0)
    thumb.setBackground(thumb_bg)
    thumb_size = _dp(24)
    track.addView(thumb, FrameParams(thumb_size, thumb_size, 16))  # CENTER_VERTICAL

    state = {"on": bool(checked)}
    track.setClickable(False)
    track.setLayoutParams(jclass("android.widget.LinearLayout$LayoutParams")(_dp(52), _dp(32)))

    def paint(pal=None, animate=True):
        if pal is None:
            pal = m3e.tonal_palette(getattr(owner, "colors", None))
        on = state["on"]
        if animate:
            method = sculpt_method("sculpt.M3eControls", "toggleSwitch")
            if method is not None:
                try:
                    method.invoke(None, track, thumb, JBoolean(on), JBoolean(True),
                                  JInteger(int(pal["surface_highest"])), JInteger(int(pal["primary"])),
                                  JInteger(int(pal["on_surface_var"])), JInteger(int(pal["on_primary"])))
                    return
                except Exception as e:
                    _log("M3E switch: %s" % e)
        track.setSelected(on)
        track_bg.setColor(_m3e_signed(pal["primary"] if on else pal["surface_highest"]))
        thumb_bg.setColor(_m3e_signed(pal["on_primary"] if on else pal["on_surface_var"]))
        right = on != (track.getLayoutDirection() == 1)
        thumb.setTranslationX(float(_dp(24 if right else 4)))
        thumb.setScaleX(1.0 if on else 16.0 / 24.0)
        thumb.setScaleY(1.0 if on else 16.0 / 24.0)

    def set_checked(on, animate=True):
        state["on"] = bool(on)
        if not animate:
            m3e.stop_motion(track)
        paint(animate=animate)

    paint(animate=False)
    return track, state, paint, set_checked


def make_m3e_switch(owner, checked, changed, description):
    track, state, paint, set_checked = m3e_switch_parts(owner, checked, description)
    flip = _M3eFlip(state, paint, set_checked, changed)
    track.setOnClickListener(flip)
    _M3E_SWITCHES[track.hashCode()] = flip
    return track, flip


def make_switch(owner, checked, changed, description):
    """A switch of the app's own kind: M3E live-recoloring pill switch in Material 3 Expressive, else exteraGram's
    Switch (sculpt.Md3) or android.widget.Switch. Returns (view, listener); changed(on) runs on every change."""
    if _is_m3e_owner(owner):
        return make_m3e_switch(owner, checked, changed, description)
    from .common import sculpt_method
    make = sculpt_method("sculpt.Md3", "toggle")
    if make is not None:
        try:
            from java import cast
            Theme = jclass("org.telegram.ui.ActionBar.Theme")
            keys = [Theme.key_switchTrack, Theme.key_switchTrackChecked, Theme.key_windowBackgroundWhite,
                    Theme.key_switchTrackBlueThumbChecked]
            colors = [owner.color("icon"), owner.color("accent"), owner.color("background"), owner.color("accent")]
            Switch = jclass("org.telegram.ui.Components.Switch")
            view = cast(Switch, make.invoke(None, owner.context, jarray(jint)(keys), jarray(jint)(colors)))
            view.setColors(keys[0], keys[1], keys[2], keys[2])
            view.setChecked(bool(checked), False)
            view.setContentDescription(description)
            flip = _Flip(view, changed)
            view.setOnClickListener(flip)
            view.setLayoutParams(jclass("android.widget.LinearLayout$LayoutParams")(_dp(46), _dp(32)))
            return view, flip
        except Exception as e:
            from .common import _log
            _log("app switch: %s" % e)  # the plain one below works the same
    view = jclass("android.widget.Switch")(owner.context)
    view.setChecked(bool(checked))
    view.setContentDescription(description)
    tint_switch(view, owner)
    listener = Checked(changed)
    view.setOnCheckedChangeListener(listener)
    return view, listener


def tint_switch(view, owner):
    """The player's colors on an android.widget.Switch: the app theme's own colors differ between client versions
    (13.2 left them grey), so every switch of the plugin sets them itself."""
    States = jclass("android.content.res.ColorStateList")
    ColorUtils = jclass("androidx.core.graphics.ColorUtils")

    def colors(checked, unchecked):
        states = jarray(jarray(jint))([[16842912], []])  # android.R.attr.state_checked, then any other
        return States(states, jarray(jint)([checked, unchecked]))

    view.setThumbTintList(colors(owner.color("accent"), owner.color("icon")))
    view.setTrackTintList(colors(ColorUtils.setAlphaComponent(owner.color("accent"), 110),
                                 ColorUtils.setAlphaComponent(owner.color("icon"), 70)))
