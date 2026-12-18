# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Mornye extensions come from Mornye by zarzet (https://github.com/mornyeapp/Mornye), LGPL-3.0-only.

"""ExtScreen, the base of the player's list screens (settings, modules, the module mornye_search's screens), and
the dialog and switch helpers they share."""

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jint

from .i18n import tr
from .common import _dp, _log, advanced, fence_scroll_to, fenced_scroll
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

    def clear_body(self):
        keep, tints, switches, watchers = self.marks
        self.release(self.keep[keep:], self.switches[switches:], self.watchers[watchers:])
        del self.keep[keep:]
        del self.tints[tints:]
        del self.switches[switches:]
        del self.watchers[watchers:]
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
        self.release([], self.switches, self.watchers)
        self.switches = []
        self.watchers = []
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
        label = self.heavy_label(look.section_sp, look.section_role, look.section_heavy)
        label.setText(title)
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, -2)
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
        row.setPadding(_dp(20), _dp(10), _dp(16), _dp(10))
        row.setMinimumHeight(_dp(max(56, look.row_h - 8) if image is not None else 56))
        if image is not None:
            side = max(40, look.row_cover - 8)
            row.addView(image, owner.params(side, side))
        elif icons is not None:
            icon = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(icon, icons)
            self.tint_icon(icon, "icon")
            row.addView(icon, owner.params(24, 24))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        name = self.label(16, title_role)
        name.setText(title)
        column.addView(name)
        second = None
        if subtitle:
            second = self.label(13 if image is not None else 12, "textSecondary")  # a description is quieter than a song
            second.setSingleLine(False)
            second.setMaxLines(3)
            second.setText(subtitle)
            column.addView(second)
        place = Params(0, -2, 1.0)
        if image is not None or icons is not None:
            place.setMarginStart(_dp(16))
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
        elif action is not None:
            row.setBackground(owner.selector(0))
        if action is not None:
            self.click(row, action)
        container.addView(row, Params(-1, -2))
        if link:
            self.linked(row, link)
        return row, name, second

    def fold_header(self, container, icons, title, subtitle, action):
        """The head of a folding block, the way "Search the internet" looks: an icon, the name with a line under it,
        an arrow that turns when it opens. Returns (head, arrow)."""
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        head = jclass("android.widget.LinearLayout")(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(20), _dp(12), _dp(16), _dp(12))
        head.setBackground(card_plate(owner, _dp(self.look.card_radius), self.look))
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, icons)
        self.tint_icon(icon, "accent")
        head.addView(icon, owner.params(22, 22))
        column = jclass("android.widget.LinearLayout")(owner.context)
        column.setOrientation(1)
        name = self.label(16, "text", True)
        name.setText(title)
        column.addView(name)
        if subtitle:
            second = self.label(13, "textSecondary")
            second.setText(subtitle)
            column.addView(second)
        at = Params(0, -2, 1.0)
        at.setMarginStart(_dp(12))
        head.addView(column, at)
        arrow = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(arrow, ("arrow_more", "msg_arrow_more"))
        self.tint_icon(arrow, "textSecondary")
        head.addView(arrow, owner.params(20, 20))
        head.setContentDescription(tr("%s, развернуть") % title)
        self.click(head, action)
        place = Params(-1, -2)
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
    which the plugin answers itself (SettingLinkHook -> plugin.open_setting_link)."""
    from .common import PLUGIN_ID
    return "https://t.me/exteraSettings?p=%s&s=%s" % (PLUGIN_ID, alias)


def make_switch(owner, checked, changed, description):
    """A switch of the app's own kind: exteraGram's Switch draws itself in the style the user picked for the app
    (Material 3 or Telegram's), here in the player's colors (sculpt.Md3). android.widget.Switch where that is
    missing. Returns (view, listener); changed(on) runs on every change."""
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
