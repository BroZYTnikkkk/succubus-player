# SPDX-License-Identifier: LGPL-3.0-only
# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
# Search and downloads go through Mornye extensions (Mornye by zarzet, https://github.com/mornyeapp/Mornye, LGPL-3.0-only).

"""The Mornye tab's search for songs to download, albums and authors from a service, the downloads, their settings."""

from .player import names, part
import json
import re

from java import dynamic_proxy, jclass

plural, tr = names("i18n", "plural", "tr")
SEARCH_HISTORY, _dp, _log, advanced = names("common", "SEARCH_HISTORY", "_dp", "_log", "advanced")
from android_utils import run_on_ui_thread
from .extensions import QUALITIES, STAGES, describe
ExtScreen = part("ext_ui").ExtScreen
TextChanged, chip_colors, field_radius, field_roles, shaped = names("library_ui", "TextChanged", "chip_colors", "field_radius", "field_roles", "shaped")
popularity = part("popularity")
_library = part("library_ui")
# Succubus' glass cards, chips and line fields (player 0.87.0); an older player draws its plates
card_plate = getattr(_library, "card_plate", None)
chip_plate = getattr(_library, "chip_plate", None)
field_plate = getattr(_library, "field_plate", None)
# the rows of service results stay in the player (sculpt/rows.py): the tag editor and the song card use them too
(BEST_ORDER, EditorAction, FILTER_ICONS, FocusChanged, HEALTH_AMBER, HEALTH_COLORS, KINDS, OnClick, QUALITY_NAMES, RemoteRows, SECTIONS, SIMPLE_QUALITIES, SUGGESTIONS, SheetClosed, URL, filter_kind, kind_of, mark_local, signed, simple_qualities) = names("rows", "BEST_ORDER", "EditorAction", "FILTER_ICONS", "FocusChanged", "HEALTH_AMBER", "HEALTH_COLORS", "KINDS", "OnClick", "QUALITY_NAMES", "RemoteRows", "SECTIONS", "SIMPLE_QUALITIES", "SUGGESTIONS", "SheetClosed", "URL", "filter_kind", "kind_of", "mark_local", "signed", "simple_qualities")

LIVE_SEARCH_MS = 400  # a pause in typing this long searches what is typed: an older search gives way to it
FILTER_WORDS = (("track", tr("Песни")), ("song", tr("Песни")), ("music", tr("Песни")), ("album", tr("Альбомы")),
                ("artist", tr("Исполнители")), ("playlist", tr("Плейлисты")))

# where a download goes (BroNik 2026-12-11: one sheet for every way to download, the menu stays short)
TARGETS = (("phone", tr("На телефон"), ("msg_download",)), ("play", tr("Скачать и слушать"), ("msg_played",)),
           ("chat", tr("В чат"), ("msg_forward", "msg_share")))


class DownloadSheet:
    """The download sheet: where the song goes (the phone, the phone and play it, a chat), the download services as
    chips with their health, then the chosen one's qualities; a quality row starts it."""

    def __init__(self, screen, item, target="phone"):
        self.screen = screen
        self.owner = screen.owner
        self.item = item
        # "to a chat" only where the player allows it (an experimental feature of developer mode for now)
        allowed = getattr(screen, "chat_allowed", None)
        self.targets = [t for t in TARGETS if t[0] != "chat" or (allowed is not None and allowed())]
        self.target = target if target in [t[0] for t in self.targets] else "phone"
        self.target_row = None
        self.sheet = None
        self.services = []
        self.health = {}
        self.chosen = ""
        self.chips = None
        self.qualities = None
        self.keep = []
        self.chip_views = []
        self.target_views = []

    def show(self):
        def task(manager):
            services = []
            for ext in manager.priorities("download"):
                man = manager.manifest(ext)
                raw = man.raw if isinstance(man.raw, dict) else {}
                services.append({"id": ext, "name": man.display_name, "icon": manager.icon_path(ext),
                                 "qualities": [dict(q, kind=man.quality_kind(q)) for q in man.quality_options],
                                 "health": bool(raw.get("serviceHealth") or raw.get("service_health"))})
            return services, manager.default_service()

        self.screen.run(task, self.build)

    def build(self, data):
        self.services, default = data
        owner = self.owner
        if not self.services:
            self.screen.say(tr("Нет включённых сервисов скачивания. Включи их в «Расширениях»."))
            return
        ids = [s["id"] for s in self.services]
        self.chosen = default if default in ids else ids[0]
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        LinearLayout = jclass("android.widget.LinearLayout")
        column = LinearLayout(owner.context)
        column.setOrientation(1)
        column.setPadding(0, _dp(8), 0, _dp(16))
        head = LinearLayout(owner.context)
        head.setOrientation(0)
        head.setGravity(16)
        head.setPadding(_dp(20), _dp(8), _dp(20), _dp(12))
        head.addView(self.screen.remote_image(self.item, size=56), owner.params(56, 56))
        names = LinearLayout(owner.context)
        names.setOrientation(1)
        title = owner.text_view(18, True)
        title.setTextColor(owner.color("text"))
        title.setText(self.item.get("name") or "")
        names.addView(title)
        artist = owner.text_view(14)
        artist.setTextColor(owner.color("textSecondary"))
        artist.setText(self.item.get("artists") or "")
        names.addView(artist)
        at = Params(0, -2, 1.0)
        at.setMarginStart(_dp(14))
        head.addView(names, at)
        column.addView(head)
        column.addView(self.heading(tr("Куда")))
        self.target_row = LinearLayout(owner.context)
        self.target_row.setOrientation(0)
        self.target_row.setPadding(_dp(16), 0, _dp(16), 0)
        targets = jclass("android.widget.HorizontalScrollView")(owner.context)
        targets.setHorizontalScrollBarEnabled(False)
        targets.addView(self.target_row)
        column.addView(targets)
        column.addView(self.heading(tr("Сервис")))
        self.chips = LinearLayout(owner.context)
        self.chips.setOrientation(1)
        self.chips.setPadding(_dp(16), 0, _dp(16), 0)
        column.addView(self.chips)
        column.addView(self.heading(tr("Качество")))
        self.qualities = LinearLayout(owner.context)
        self.qualities.setOrientation(1)
        column.addView(self.qualities)
        scroll = jclass("android.widget.ScrollView")(owner.context)
        scroll.addView(column)
        self.sheet = jclass("org.telegram.ui.ActionBar.BottomSheet")(owner.context, False)
        self.sheet.setCustomView(scroll)
        self.sheet.setBackgroundColor(owner.color("background"))
        self.sheet.setOnDismissListener(SheetClosed(self.release))
        self.draw_targets()
        self.draw_chips()
        self.draw_qualities()
        self.sheet.show()
        extensions = owner.plugin.extensions
        for service in self.services:
            if service["health"]:
                ext = service["id"]
                extensions.work(lambda m, e=ext: extensions.health(e), lambda status, e=ext: self.got_health(e, status))

    def heading(self, text):
        label = self.owner.text_view(17, True)
        label.setTextColor(self.owner.color("text"))
        label.setText(text)
        label.setPadding(_dp(20), _dp(16), _dp(20), _dp(10))
        return label

    def got_health(self, ext, status):
        if self.sheet is None:
            return
        self.health[ext] = status
        self.draw_chips()

    def draw_chips(self):
        """Chips wrap onto new lines by their measured width."""
        owner = self.owner
        for view in self.chip_views:
            view.setOnClickListener(None)
        self.chip_views = []
        self.chips.removeAllViews()
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        LinearLayout = jclass("android.widget.LinearLayout")
        width = int(owner.context.getResources().getDisplayMetrics().widthPixels) - _dp(32)
        spec = jclass("android.view.View$MeasureSpec").makeMeasureSpec(0, 0)
        line, used = None, 0
        for service in self.services:
            chip = self.chip(service)
            chip.measure(spec, spec)
            need = int(chip.getMeasuredWidth()) + _dp(8)
            if line is None or used + need > width:
                line = LinearLayout(owner.context)
                line.setOrientation(0)
                place = Params(-1, -2)
                place.bottomMargin = _dp(8)
                self.chips.addView(line, place)
                used = 0
            at = Params(-2, _dp(44))
            at.setMarginEnd(_dp(8))
            line.addView(chip, at)
            used += need

    def chip(self, service):
        owner = self.owner
        chosen = service["id"] == self.chosen
        chip = jclass("android.widget.LinearLayout")(owner.context)
        chip.setOrientation(0)
        chip.setGravity(16)
        chip.setPadding(_dp(14), 0, _dp(14), 0)
        tint = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("accent"), 60 if chosen else 22)
        chip.setBackground(owner.rounded(tint, _dp(22)))
        if chosen:
            check = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(check, ("msg_text_check",))
            owner.tint(check, owner.color("accent"))
            chip.addView(check, owner.params(18, 18))
        if service["icon"]:
            bitmap = jclass("android.graphics.BitmapFactory").decodeFile(service["icon"])
            if bitmap is not None:
                image = jclass("org.telegram.ui.Components.BackupImageView")(owner.context)
                image.setRoundRadius(_dp(5))
                image.setImageBitmap(bitmap)
                at = owner.params(20, 20)
                at.setMarginStart(_dp(4) if chosen else 0)
                chip.addView(image, at)
        name = owner.text_view(15, chosen)
        name.setTextColor(owner.color("accent") if chosen else owner.color("text"))
        name.setText(service["name"])
        at = jclass("android.widget.LinearLayout$LayoutParams")(-2, -2)
        at.setMarginStart(_dp(6))
        chip.addView(name, at)
        description = service["name"]
        if service["health"] and service["id"] in self.health:
            status = self.health[service["id"]]
            dot = jclass("android.view.View")(owner.context)
            dot.setBackground(owner.rounded(signed(HEALTH_COLORS.get(status, HEALTH_AMBER)), _dp(4)))
            at = owner.params(8, 8)
            at.setMarginStart(_dp(8))
            chip.addView(dot, at)
            description += {"online": tr(", работает"), "offline": tr(", не отвечает")}.get(status, tr(", работает с перебоями"))
        chip.setContentDescription(description + (tr(", выбран") if chosen else ""))
        chip.setOnClickListener(OnClick(lambda: self.choose(service["id"])))
        self.chip_views.append(chip)
        return chip

    def draw_targets(self):
        owner = self.owner
        for view in self.target_views:
            view.setOnClickListener(None)
        self.target_views = []
        self.target_row.removeAllViews()
        for key, label, icons in self.targets:
            chosen = key == self.target
            chip = jclass("android.widget.LinearLayout")(owner.context)
            chip.setOrientation(0)
            chip.setGravity(16)
            chip.setPadding(_dp(14), 0, _dp(16), 0)
            tint = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("accent"), 60 if chosen else 22)
            chip.setBackground(owner.rounded(tint, _dp(22)))
            icon = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(icon, icons)
            owner.tint(icon, owner.color("accent") if chosen else owner.color("text"))
            chip.addView(icon, owner.params(18, 18))
            name = owner.text_view(15, chosen)
            name.setTextColor(owner.color("accent") if chosen else owner.color("text"))
            name.setText(label)
            at = jclass("android.widget.LinearLayout$LayoutParams")(-2, -2)
            at.setMarginStart(_dp(6))
            chip.addView(name, at)
            chip.setContentDescription(label + (tr(", выбрано") if chosen else ""))
            chip.setOnClickListener(OnClick(lambda k=key: self.aim(k)))
            self.target_views.append(chip)
            at = jclass("android.widget.LinearLayout$LayoutParams")(-2, _dp(44))
            at.setMarginEnd(_dp(8))
            self.target_row.addView(chip, at)

    def aim(self, target):
        self.target = target
        self.draw_targets()

    def choose(self, ext):
        self.chosen = ext
        self.draw_chips()
        self.draw_qualities()

    def draw_qualities(self):
        owner = self.owner
        for view in self.keep:
            view.setOnClickListener(None)
        self.keep = []
        self.qualities.removeAllViews()
        service = next((s for s in self.services if s["id"] == self.chosen), None)
        options = list(service["qualities"]) if service else []
        if not advanced(owner.plugin):
            options = simple_qualities(options)
        if not options:
            options = [{"id": "", "label": tr("Лучшее доступное"), "description": tr("Сервис сам выберет качество")}]
        for option in options:
            qid = str(option.get("id") or "")
            if option.get("simple"):
                label, description = option["label"], option["description"]
            else:
                label, description = QUALITY_NAMES.get(qid.upper(), (str(option.get("label") or qid), ""))
                description = str(option.get("description") or "") or description
            row = jclass("android.widget.LinearLayout")(owner.context)
            row.setOrientation(0)
            row.setGravity(16)
            row.setPadding(_dp(20), _dp(12), _dp(16), _dp(12))
            row.setMinimumHeight(_dp(64))
            icon = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(icon, ("msg_played",))
            owner.tint(icon, owner.color("accent"))
            row.addView(icon, owner.params(24, 24))
            column = jclass("android.widget.LinearLayout")(owner.context)
            column.setOrientation(1)
            name = owner.text_view(16, True)
            name.setTextColor(owner.color("text"))
            name.setText(label)
            column.addView(name)
            if description:
                second = owner.text_view(13)
                second.setTextColor(owner.color("textSecondary"))
                second.setText(description)
                column.addView(second)
            at = jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0)
            at.setMarginStart(_dp(16))
            row.addView(column, at)
            arrow = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(arrow, ("msg_arrowright",))
            owner.tint(arrow, owner.color("textSecondary"))
            row.addView(arrow, owner.params(20, 20))
            row.setBackground(owner.selector(0))
            row.setContentDescription(tr("Скачать в качестве %s") % label)
            row.setOnClickListener(OnClick(lambda q=qid or None: self.pick(q)))
            self.keep.append(row)
            self.qualities.addView(row)

    def pick(self, quality):
        service = self.chosen
        sheet, self.sheet = self.sheet, None
        if sheet is not None:
            sheet.dismiss()
        if self.target == "chat":
            self.screen.download_to_chat(self.item, service, quality)
        else:
            self.screen.download([self.item], self.target == "play", service, quality)

    def release(self):
        for view in self.keep + self.chip_views + self.target_views:
            try:
                view.setOnClickListener(None)
            except Exception:
                pass
        self.keep = []
        self.chip_views = []
        self.target_views = []
        self.sheet = None


class DownloadSearchScreen(RemoteRows):
    """Mornye's search: a title, a field with the service picker and a clear button, filter chips with "All",
    results in sections on plates. As the Search tab's first screen it has no back arrow and, before a search,
    shows the recent searches and a place for the mixes that come later."""

    def __init__(self, owner, root=False, query=None, provider=None):
        self.root_tab = root
        self.start_query = query  # from Home: searched as soon as the services are known
        self.start_provider = provider
        self.field = None
        self.suggest = None
        self.chips = []
        self.suggest_rows = []
        self.action = None
        self.watcher = None
        self.clear_button = None
        self.pill_view = None
        super().__init__(owner, tr("Поиск"))
        self.providers = []
        self.provider = ""
        self.filter = None
        self.query = ""
        self.results = None
        self.asking = None  # the CallContext of the search that is on its way
        self.sequence = 0  # every search counts up; an answer to an older one is dropped
        self.typed = 0  # every change of the field counts up; a live search waits for the typing to pause
        self.focus = None
        self.page()
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        self.content.addView(self.search_field(), self.field_place())
        self.suggest = jclass("android.widget.LinearLayout")(owner.context)
        self.suggest.setOrientation(1)
        self.suggest.setVisibility(8)
        place = Params(-1, -2)
        place.setMargins(_dp(12), 0, _dp(12), _dp(4))
        self.content.addView(self.suggest, place)
        scroller, self.filters = self.sideways()
        scroller.setPadding(_dp(16), _dp(4), _dp(16), _dp(4))
        scroller.setTag("succubus_field")  # mini_player.FIELD_TAG: the filters stay clear of the mini player
        self.content.addView(scroller, Params(-1, -2))
        self.start_body()
        self.note(self.body, tr("Загружаю…"))
        self.run(self.load_providers, self.providers_loaded)

    def header(self, large=False, trailing=None):
        owner = self.owner
        row = jclass("android.widget.LinearLayout")(owner.context)
        row.setOrientation(0)
        row.setGravity(16)
        row.setPadding(_dp(8), _dp(8), _dp(8), _dp(4))
        if not self.root_tab:
            row.addView(self.icon_button(("ic_ab_back",), tr("Назад"), owner.back), owner.params(40, 40))
        else:
            # as on every tab: the arrow that closes the player
            row.addView(self.icon_button(("arrow_more",), tr("Закрыть плеер"), owner.close_player), owner.params(40, 40))
            row.setTag("succubus_field")  # mini_player.FIELD_TAG
        look = self.look
        self.title_view = self.heavy_label(max(30.0, look.big_sp) if look.big_heavy else 30, "text", look.big_heavy)
        self.title_view.setText(tr("Поиск"))
        at = jclass("android.widget.LinearLayout$LayoutParams")(0, -2, 1.0)
        at.setMarginStart(_dp(8))
        row.addView(self.title_view, at)
        self.subtitle_view = owner.text_view(13)
        return row

    @staticmethod
    def field_place():
        place = jclass("android.widget.LinearLayout$LayoutParams")(-1, _dp(52))
        place.setMargins(_dp(16), _dp(4), _dp(16), _dp(8))
        return place

    def search_field(self):
        """The pill: a search icon with an arrow that picks the service, the field, a clear cross."""
        owner = self.owner
        pill = jclass("android.widget.LinearLayout")(owner.context)
        pill.setOrientation(0)
        pill.setGravity(16)
        pill.setPadding(_dp(8), 0, _dp(4), 0)
        self.pill_view = pill
        self.paint_pill()
        picker = jclass("android.widget.LinearLayout")(owner.context)
        picker.setOrientation(0)
        picker.setGravity(16)
        picker.setPadding(_dp(8), 0, _dp(4), 0)
        words = field_roles(self.look)[1]
        icon = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(icon, ("outline_search_1_24", "msg_search"))
        self.tint_icon(icon, words)
        picker.addView(icon, owner.params(22, 22))
        arrow = jclass("android.widget.ImageView")(owner.context)
        owner.set_icon(arrow, ("arrow_more", "msg_arrow_more"))
        self.tint_icon(arrow, words)
        picker.addView(arrow, owner.params(14, 14))
        picker.setContentDescription(tr("Сервис поиска"))
        picker.setBackground(owner.selector(_dp(16)))
        self.click(picker, self.provider_menu, picker)
        pill.addView(picker, jclass("android.widget.LinearLayout$LayoutParams")(-2, -1))
        self.field = jclass("android.widget.EditText")(owner.context)
        self.field.setHint(tr("Песня, альбом, исполнитель или ссылка"))
        self.field.setTextSize(2, 17.0)
        self.field.setSingleLine(True)
        self.field.setBackground(None)
        self.field.setPadding(_dp(10), 0, _dp(8), 0)
        self.field.setImeOptions(3)  # EditorInfo.IME_ACTION_SEARCH
        self.paint_field()
        self.action = EditorAction(lambda: self.guarded(self.search))
        self.field.setOnEditorActionListener(self.action)
        self.watcher = TextChanged(lambda text: self.guarded(self.typed_text, text))
        self.field.addTextChangedListener(self.watcher)
        self.focus = FocusChanged(lambda focused: self.guarded(self.focused, focused))
        self.field.setOnFocusChangeListener(self.focus)
        pill.addView(self.field, jclass("android.widget.LinearLayout$LayoutParams")(0, -1, 1.0))
        self.clear_button = self.icon_button(("msg_close", "ic_close_white"), tr("Очистить"), self.clear)
        self.clear_button.setVisibility(8)
        pill.addView(self.clear_button, owner.params(40, 40))
        return pill

    def typed_text(self, text):
        self.clear_button.setVisibility(0 if text else 8)
        self.draw_suggestions()
        query = text.strip()
        self.typed += 1
        mark = self.typed
        if len(query) < 2 or URL.match(query) or query == self.query or not self.providers:
            return
        # search as one types: when the typing pauses, without closing the keyboard or keeping it in the history
        run_on_ui_thread(lambda: self.alive and mark == self.typed and self.guarded(self.search, True), LIVE_SEARCH_MS)

    def focused(self, focused):
        if focused:
            self.draw_suggestions(True)
        else:
            # a tap on a recent search takes the focus from the field first: the list waits for the tap to land
            run_on_ui_thread(lambda: self.alive and not self.field.hasFocus() and self.guarded(self.draw_suggestions, False), 300)

    def draw_suggestions(self, focused=None):
        """Under the field while it is pressed: the recent searches that fit what is typed."""
        if self.suggest is None:
            return
        if focused is None:
            focused = self.field is not None and self.field.hasFocus()
        for row, _ in self.suggest_rows:
            row.setOnClickListener(None)
        self.suggest_rows = []
        self.suggest.removeAllViews()
        typed = str(self.field.getText()).strip().casefold() if self.field is not None else ""
        queries = [q for q in self.history() if typed in q.casefold() and q.casefold() != typed][:SUGGESTIONS]
        if not focused or not queries or not self.root_tab:
            self.suggest.setVisibility(8)
            return
        plate = jclass("android.widget.LinearLayout")(self.owner.context)
        plate.setOrientation(1)
        plate.setPadding(0, _dp(4), 0, _dp(4))
        if card_plate is not None:
            plate.setBackground(card_plate(self.owner, _dp(self.look.card_radius), self.look))
        else:
            plate.setBackground(self.owner.rounded(self.owner.color("surfaceContainer"), _dp(self.look.card_radius)))
        from android_utils import OnClickListener
        for query in queries:
            row, _, _ = self.item_row(plate, query, None, None, icons=("msg_recent", "msg_clock", "msg_search"))
            row.setBackground(self.owner.selector(0))
            # its own listener, like the chips: a live answer arriving under the open list would let go of it
            listener = OnClickListener(lambda _, q=query: self.guarded(self.search_again, q))
            row.setOnClickListener(listener)
            self.suggest_rows.append((row, listener))
        self.suggest.addView(plate)
        self.suggest.setVisibility(0)

    def paint_pill(self):
        if field_plate is not None:
            self.pill_view.setBackground(field_plate(self.owner, self.look, field_radius(self.look, 52)))
            return
        back = field_roles(self.look)[0]
        self.pill_view.setBackground(self.owner.rounded(self.owner.color(back), field_radius(self.look, 52)))

    def paint_field(self):
        if self.look.field_fill == "inverse":
            words = self.owner.color("background")
            self.field.setTextColor(words)
            self.field.setHintTextColor(jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(words, 160))
            return
        self.field.setTextColor(self.owner.color("text"))
        self.field.setHintTextColor(self.owner.color("textSecondary"))

    def colors_changed(self):
        self.paint_field()
        self.paint_pill()

    def clear(self):
        self.field.setText("")
        self.query = ""
        self.results = None
        self.draw()
        self.open_keyboard()

    @staticmethod
    def load_providers(manager):
        providers = []
        for ext in manager.search_providers():
            man = manager.manifest(ext)
            behavior = man.search_behavior or {}
            filters = [{"id": str(f.get("id")), "label": str(f.get("label") or f.get("id"))}
                       for f in (behavior.get("filters") or []) if isinstance(f, dict)]
            providers.append({"id": ext, "name": man.display_name, "placeholder": behavior.get("placeholder") or "", "filters": filters})
        return providers, manager.search_provider(), len(manager.manifests)

    def providers_loaded(self, data):
        self.providers, self.provider, installed = data
        if not installed:
            self.clear_body()
            self.note(self.body, tr("Поиск и скачивание идут через расширения Mornye: Deezer, Qobuz, Tidal, YouTube Music, "
                                 "SoundCloud и другие. Установи нужные в каталоге."), size=15)
            button = self.pill(tr("Открыть каталог"), True, self.owner.open_catalog)
            place = jclass("android.widget.LinearLayout$LayoutParams")(-2, -2)
            place.setMargins(_dp(20), _dp(16), 0, 0)
            self.body.addView(button, place)
            return
        if self.start_provider and any(p["id"] == self.start_provider for p in self.providers):
            self.provider = self.start_provider
        self.start_provider = None
        self.draw_filters()
        self.draw()
        query, self.start_query = self.start_query, None
        if query:
            self.field.setText(query)
            self.field.setSelection(len(query))
            self.typed += 1  # the live search the new text asked for is this one
            self.search()
            self.remember(query)
        elif not self.root_tab:
            self.open_keyboard()  # a tab is opened to look around too: there the keyboard waits for a tap

    def refresh(self):
        """An extension was installed or removed: the search tab picks the services up again."""
        if self.root_tab and self.results is None:
            self.run(self.load_providers, self.providers_loaded)

    def tab_again(self):
        """A second press on the Search tab: ready for a new query."""
        if self.field is None:
            return
        self.field.selectAll()
        self.open_keyboard()

    # -- recent searches, kept in the plugin's settings

    def history(self):
        try:
            value = json.loads(self.owner.plugin.get_setting("search_history", "[]") or "[]")
            return [str(q) for q in value if isinstance(q, str) and q.strip()][:SEARCH_HISTORY]
        except Exception:
            return []

    def remember(self, query):
        queries = [query] + [q for q in self.history() if q.lower() != query.lower()]
        self.owner.plugin.set_setting("search_history", json.dumps(queries[:SEARCH_HISTORY], ensure_ascii=False))

    def forget_all(self):
        self.owner.plugin.set_setting("search_history", "[]")
        self.draw()

    def search_again(self, query):
        self.field.setText(query)
        self.field.setSelection(len(query))
        self.search()
        self.suggest.setVisibility(8)

    def draw_start(self):
        """Before a search: what was looked for lately, and the mixes that are a plan for now."""
        queries = self.history()
        if queries:
            plate = self.card(self.body, tr("Недавние"))
            for query in queries:
                self.item_row(plate, query, None, lambda q=query: self.search_again(q), icons=("msg_recent", "msg_clock", "msg_search"))
            clear = self.pill(tr("Очистить недавние"), False, self.forget_all)
            place = jclass("android.widget.LinearLayout$LayoutParams")(-2, -2)
            place.setMargins(_dp(20), _dp(12), 0, 0)
            self.body.addView(clear, place)
        else:
            self.note(self.body, tr("Что послушаем? Ищи песни, альбомы и исполнителей или вставь ссылку на трек, альбом или плейлист."), size=15)
        plate = self.card(self.body, tr("Миксы и подборки"))
        self.note(plate, tr("Появятся позже: подборки по жанрам и миксы из того, что ты слушаешь."), size=15, top=12)
        spacer = jclass("android.view.View")(self.owner.context)
        plate.addView(spacer, jclass("android.widget.LinearLayout$LayoutParams")(-1, _dp(12)))

    def current(self):
        return next((p for p in self.providers if p["id"] == self.provider), None)

    def provider_menu(self, anchor):
        owner = self.owner
        menu = owner.make_menu(anchor, False)
        later = owner.player.start_menu()
        check = owner.resource("msg_text_check")
        for provider in self.providers:
            menu.add(check if provider["id"] == self.provider else 0, provider["name"],
                     later(lambda p=provider["id"]: (menu.dismiss(), self.pick_provider(p))))
        owner.player.show_menu(menu)

    def draw_filters(self):
        self.release_chips()
        self.filters.removeAllViews()
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        current = self.current()
        if current is None:
            return
        self.field.setHint(current["placeholder"] or tr("Искать в %s") % current["name"])
        for option in [{"id": None, "label": tr("Все")}] + current["filters"]:
            chip = self.filter_chip(option, option["id"] == self.filter)
            at = Params(-2, _dp(self.look.chip_h))
            at.setMarginEnd(_dp(8))
            self.filters.addView(chip, at)

    def filter_chip(self, option, chosen):
        owner = self.owner
        chip = jclass("android.widget.LinearLayout")(owner.context)
        chip.setOrientation(0)
        chip.setGravity(16)
        chip.setPadding(_dp(14), 0, _dp(16), 0)
        look = self.look
        if look.chip_on == "tint":
            plate = jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("accent"), 60 if chosen else 22)
            words, role = None, "accent" if chosen else "text"
        else:
            plate, words = chip_colors(owner, look, chosen)
            role = "text"
        if chip_plate is not None and getattr(look, "glass", False):
            chip.setBackground(chip_plate(owner, look, chosen, _dp(look.chip_radius))[0])
        else:
            chip.setBackground(owner.rounded(plate, _dp(look.chip_radius)))
        chip.setForeground(owner.selector(_dp(look.chip_radius)))  # a press shows on the chip, as on every other button
        key = str(option["id"] or "").lower()
        icon_name = next((name for word, name in FILTER_ICONS.items() if word in key), None)
        if icon_name:
            icon = jclass("android.widget.ImageView")(owner.context)
            owner.set_icon(icon, (icon_name,))
            if words is None:
                self.tint_icon(icon, "accent")
            else:
                owner.tint(icon, words)
            at = owner.params(18, 18)
            at.setMarginEnd(_dp(6))
            chip.addView(icon, at)
        if words is None:
            name = self.label(15, role, chosen)
        else:
            name = owner.text_view(14, chosen)
            name.setTextColor(words)
        # the service names its filters in English: the known kinds get the player's own words
        label = next((words for word, words in FILTER_WORDS if word in key), None) or option["label"]
        name.setText(label)
        chip.addView(name)
        chip.setContentDescription(label + (tr(", выбрано") if chosen else ""))
        # not self.click: those listeners belong to the results, and every new answer let go of them, so the chips
        # (above the results, made after them) stopped answering after the first search
        from android_utils import OnClickListener
        listener = OnClickListener(lambda _, f=option["id"]: self.guarded(self.pick_filter, f))
        chip.setOnClickListener(listener)
        self.chips.append((chip, listener))
        return chip

    def release_chips(self):
        for chip, _ in getattr(self, "chips", []):
            try:
                chip.setOnClickListener(None)
            except Exception:
                pass
        self.chips = []

    def pick_provider(self, provider):
        self.provider = provider
        self.filter = None
        self.draw_filters()
        if self.query:
            self.search()

    def pick_filter(self, filter_id):
        self.filter = filter_id
        self.draw_filters()
        if self.query:
            self.search()

    def search(self, live=False):
        query = str(self.field.getText()).strip()
        if len(query) < 2:
            return
        self.query = query
        if not live:
            self.close_keyboard()
            self.suggest.setVisibility(8)
            if self.root_tab and not URL.match(query):
                self.remember(query)
        self.sequence += 1
        sequence = self.sequence
        if self.results is None or not live:
            self.results = "loading"
            self.draw()
        provider, filter_id, music = self.provider, self.filter, self.owner.data
        from .ext.ext_runtime import CallContext
        if self.asking is not None:
            self.asking.cancel()  # the words have changed: the service's next answer is for these
        self.asking = asking = CallContext()

        def task(manager):
            if URL.match(query):
                ext = manager.find_url_handler(query)
                if not ext:
                    raise RuntimeError(tr("Ни одно расширение не понимает эту ссылку. Установи расширение того сервиса, откуда она."))
                return {"url": manager.provider_call(ext, "handleUrl", [query], 45000), "provider": ext}
            if provider:
                with manager.lock:
                    manager.state["search_provider"] = provider
                    manager.save_state()
            used, items = manager.search(query, filter_id, provider or None, asking)
            items = list(items)[:120]
            # services often leave the kind out of a filtered answer: Mornye reads it from the filter too
            kind = filter_kind(filter_id)
            if kind is not None:
                for item in items:
                    if isinstance(item, dict) and not item.get("item_type"):
                        item["item_type"] = kind
            _log("download search: filter %s, %d results" % (filter_id, len(items)))
            return {"items": mark_local(music, items), "provider": used}

        def failed(text):
            if sequence == self.sequence:
                self.results = {"error": text}
                self.draw()

        self.run(task, lambda result: sequence == self.sequence and self.found(result), failed)

    def found(self, result):
        self.results = result
        items = result.get("items") or []
        if items:
            marked = sum(1 for i in items if isinstance(i, dict) and i.get("local_path"))
            _log("download search: %d results, %d already here" % (len(items), marked))
        if result.get("provider") and not self.provider:
            self.provider = result["provider"]
            self.draw_filters()
        self.draw()

    def draw(self):
        self.clear_body()
        result = self.results
        if result is None:
            if self.root_tab:
                self.draw_start()
            else:
                self.note(self.body, tr("Что послушаем? Ищи песни, альбомы и исполнителей или вставь ссылку на трек, альбом или плейлист."), size=15)
            return
        if result == "loading":
            self.note(self.body, tr("Ищу «%s»…") % self.query, size=15)
            return
        if result.get("error"):
            self.note(self.body, tr("Не получилось найти. %s") % result["error"], size=15)
            return
        if "url" in result:
            self.draw_url(result.get("url") or {}, result.get("provider"))
            return
        items = [i for i in (result.get("items") or []) if isinstance(i, dict)]
        if not items:
            self.note(self.body, tr("Ничего не нашлось по «%s». Попробуй другой запрос или другой сервис.") % self.query, size=15)
            return
        for kind, title in SECTIONS:
            group = [i for i in items if kind_of(i) == kind]
            if group:
                self.item_rows(self.card(self.body, title, self.section_filter(kind)), group)
        self.fetch_popular()

    def section_filter(self, kind):
        """A section's name opens the service's filter of that kind, with more of them; None if it has none."""
        current = self.current()
        if current is None or self.filter is not None:
            return None
        for option in current["filters"]:
            if filter_kind(option["id"]) == kind:
                return lambda f=option["id"]: self.pick_filter(f)
        return None

    def draw_url(self, value, ext):
        items = ([value["track"]] if isinstance(value.get("track"), dict) else []) + list(value.get("tracks") or [])
        mark_local(self.owner.data, items)
        if items:
            self.item_rows(self.card(self.body, tr("Песни")), items)
        for kind in ("album", "artist"):
            found = value.get(kind)
            if isinstance(found, dict):
                found.setdefault("item_type", kind)
                found.setdefault("provider_id", ext)
                self.item_rows(self.card(self.body, KINDS.get(kind)), [found])
                if not items:
                    self.owner.open_remote(kind, ext, found.get("id"), found, loaded=found)
                return
        if not items:
            self.note(self.body, tr("По ссылке ничего не нашлось."), size=15)

    def open_keyboard(self):
        if self.field is not None and self.alive:
            self.field.requestFocus()
            jclass("org.telegram.messenger.AndroidUtilities").showKeyboard(self.field)

    def close_keyboard(self):
        if self.field is not None:
            try:
                jclass("org.telegram.messenger.AndroidUtilities").hideKeyboard(self.field)
                self.field.clearFocus()
            except Exception:
                pass

    def dispose(self):
        self.close_keyboard()
        if self.asking is not None:
            self.asking.cancel()
        if self.action is not None:
            self.action.action = None
            try:
                self.field.setOnEditorActionListener(None)
            except Exception:
                pass
        if self.watcher is not None:
            self.watcher.action = None
            try:
                self.field.removeTextChangedListener(self.watcher)
            except Exception:
                pass
        self.release_chips()
        for row, _ in self.suggest_rows:
            row.setOnClickListener(None)
        self.suggest_rows = []
        if self.focus is not None:
            self.focus.action = None
            try:
                self.field.setOnFocusChangeListener(None)
            except Exception:
                pass
        super().dispose()


class DownloadsScreen(ExtScreen):
    """What is downloading, waiting, done or failed; rows keep their views while only the progress moves."""

    STATUS = {"queued": tr("В очереди"), "done": tr("Скачано, уже в медиатеке"), "cancelled": tr("Отменено")}

    ROOT = False  # the first screen of the Downloads tab: a large header, the extensions on top

    def __init__(self, owner):
        super().__init__(owner, tr("Загрузки"))
        self.page(self.icon_button(("msg_settings",), tr("Настройки скачивания"), owner.open_download_settings), self.ROOT)
        if self.ROOT:
            self.nav_row(self.content, ("outline_search_1_24", "msg_search"), tr("Поиск в сервисах"), owner.open_download_search)
            self.nav_row(self.content, ("msg_plugins", "filter_plugins", "msg_bots"), tr("Расширения"), owner.open_extensions)
        # DESIGN: placement and counter style for "Проверить теги" in Downloads (hidden when N == 0)
        self.tags_box = jclass("android.widget.LinearLayout")(owner.context)
        self.tags_box.setOrientation(1)
        self.tags_box.setVisibility(8)
        self.tags_count = self.nav_row(self.tags_box, ("menu_tag_edit", "msg_edit"), tr("Проверить теги"), self.open_tag_check)
        self.content.addView(self.tags_box, jclass("android.widget.LinearLayout$LayoutParams")(-1, -2))
        self.tags_need = 0
        self.rows = {}
        self.names = {}
        self.signature = None
        self.start_body()
        self.note(self.body, tr("Загружаю…"))
        self.watched = owner.plugin.extensions  # kept: the module may be gone by dispose()
        self.watched.listeners.append(self.on_download_change)
        if not owner.data.loaded:
            owner.data.scan()
        self.refresh()

    def on_download_change(self):
        self.refresh(check_tags=False)

    def refresh(self, check_tags=True):
        extensions = self.owner.plugin.extensions
        data = self.owner.data
        tracks = list(data.tracks) if check_tags else None

        def task(manager):
            self.names = {ext: man.display_name for ext, man in manager.manifests.items()}
            need = self.tags_need
            if tracks is not None:
                tag_ui = part("tag_ui")
                issues = getattr(tag_ui, "tag_issues", None)
                need = sum(1 for t in tracks if issues(t, data.covers, check_disk=True)) if issues is not None else 0
            return extensions.downloads().snapshot(), need

        self.run(task, self.show)

    @staticmethod
    def needs_check(item):
        return item["status"] == "failed" and (item.get("error_type") == "verification_required"
                                               or "verification required" in str(item.get("error") or "").lower())

    def check(self, ext):
        from .verify import verify
        name = self.names.get(ext, ext)
        extensions = self.owner.plugin.extensions

        def again():
            def task(manager):
                queue = extensions.downloads()
                for item in queue.snapshot():
                    if self.needs_check(item) and item.get("service") == ext:
                        queue.retry(item["id"])

            self.run(task, lambda _: self.refresh())

        verify(self.owner.plugin, ext, name, self.say, again)

    def show(self, data):
        items, need = data
        self.tags_need = need
        self.tags_box.setVisibility(0 if need > 0 else 8)
        self.tags_count.setText(str(need) if need > 0 else "")
        self.tags_box.setContentDescription(tr("Проверить теги (%d)") % need if need > 0 else "")
        signature = tuple((i["id"], i["status"]) for i in items)
        if signature == self.signature:
            for item in items:
                parts = self.rows.get(item["id"])
                if parts is not None:
                    self.paint(parts, item)
            return
        self.signature = signature
        self.clear_body()
        self.rows = {}
        active = sum(1 for i in items if i["status"] in ("queued", "running"))
        self.set_subtitle(tr("идёт: %d") % active if active else "")
        if not items:
            self.note(self.body, tr("Пока ничего не скачивается. Найди песню на «Главной» и нажми «Скачать»: "
                                    "здесь будет видно, как она качается, а готовая появится в медиатеке."), size=15)
            self.item_row(self.body, tr("Открыть поиск"), "", self.open_search, icons=("outline_search_1_24", "msg_search"))
            return
        if any(i["status"] in ("done", "failed", "cancelled") for i in items):
            self.item_row(self.body, tr("Убрать завершённые"), tr("Файлы останутся на телефоне."), self.clear_finished, icons=("msg_clear", "msg_delete"))
        for item in reversed(items):
            self.add_row(item)

    def add_row(self, item):
        owner = self.owner
        Params = jclass("android.widget.LinearLayout$LayoutParams")
        holder = jclass("android.widget.LinearLayout")(owner.context)
        holder.setOrientation(1)
        image = jclass("org.telegram.ui.Components.BackupImageView")(owner.context)
        image.setRoundRadius(_dp(6))
        image.setBackground(owner.rounded(owner.color("surfaceContainer"), _dp(6)))
        if item.get("cover"):
            image.setImage(str(item["cover"]), "96_96", None)
        status = item["status"]
        if status in ("queued", "running"):
            button = self.icon_button(("msg_close", "ic_close_white"), tr("Отменить загрузку"), self.act, "cancel", item["id"])
        elif self.needs_check(item) and item.get("service"):
            button = self.pill(tr("Проверить"), True, lambda e=item["service"]: self.check(e))
            button.setContentDescription(tr("Пройти проверку сессии сервиса"))
        elif status in ("failed", "cancelled"):
            button = self.icon_button(("msg_retry", "msg_reset", "msg_redo"), tr("Скачать снова"), self.act, "retry", item["id"])
        else:
            button = self.icon_button(("msg_delete",), tr("Убрать из списка"), self.act, "remove", item["id"])
        action = (lambda: self.play(item["path"])) if status == "done" and item.get("path") else None
        row, _, _ = self.item_row(holder, item.get("title") or "", item.get("artist") or "", action, image=image, trailing=button)
        if status == "done" and item.get("path"):
            # DESIGN: long-press menu on a finished download row to send it to a chat (or play it)
            self.long_click(row, lambda view, p=item["path"]: self.row_menu(p, view))
        status_line = self.label(13, "accent" if status == "failed" else "textSecondary")
        status_line.setSingleLine(False)
        status_line.setMaxLines(3)
        place = Params(-1, -2)
        place.setMargins(_dp(76), 0, _dp(16), 0)
        holder.addView(status_line, place)
        bar = jclass("android.widget.ProgressBar")(owner.context, None, 16842872)  # android.R.attr.progressBarStyleHorizontal
        bar.setMax(1000)
        bar.setProgressTintList(jclass("android.content.res.ColorStateList").valueOf(owner.color("accent")))
        place = Params(-1, _dp(4))
        place.setMargins(_dp(76), _dp(4), _dp(16), _dp(8))
        holder.addView(bar, place)
        self.body.addView(holder, Params(-1, -2))
        parts = {"status": status_line, "bar": bar}
        self.rows[item["id"]] = parts
        self.paint(parts, item)

    def paint(self, parts, item):
        status = item["status"]
        if status == "running":
            stage = STAGES.get(item.get("stage") or "", tr("Скачиваю"))
            percent = int(round((item.get("progress") or 0.0) * 100))
            parts["status"].setText("%s… %d%%" % (stage, percent) if percent else "%s…" % stage)
        elif self.needs_check(item):
            name = self.names.get(item.get("service") or "", item.get("service") or tr("Сервис"))
            parts["status"].setText(tr("Сервис «%s» просит пройти проверку сессии. Нажми «Проверить»: откроется его страница, "
                                    "после проверки загрузка начнётся снова.") % name)
        elif status == "failed":
            parts["status"].setText(tr("Не скачалось. %s") % describe(item.get("error") or tr("неизвестная ошибка")))
        else:
            parts["status"].setText(self.STATUS.get(status, status))
        running = status == "running"
        parts["bar"].setVisibility(0 if running else 8)
        if running:
            parts["bar"].setProgress(int((item.get("progress") or 0.0) * 1000))

    def act(self, what, item_id):
        extensions = self.owner.plugin.extensions
        self.run(lambda m: getattr(extensions.downloads(), what)(item_id), lambda _: self.refresh())

    def clear_finished(self):
        extensions = self.owner.plugin.extensions
        self.run(lambda m: extensions.downloads().clear_finished(), lambda _: self.refresh())

    def open_tag_check(self):
        opener = getattr(self.owner, "open_batch_tags", None)
        if opener is not None:
            opener()

    def open_search(self):
        PANEL_SEARCH = part("common").PANEL_SEARCH
        self.owner.player.show_tab(PANEL_SEARCH)

    def play(self, path):
        track = self.owner.data.by_path.get(path)
        if track is None:
            self.say(tr("Песни ещё нет в медиатеке: она появится через пару секунд после скачивания."))
            return
        self.owner.play([track], 0, tr("Скачанное"))

    def send_to_chat(self, path):
        try:
            part("send_chat").send_files_to_chat(self.owner.plugin, [path], say=self.say)
        except Exception as e:
            _log("downloads send_chat: %s" % e)
            self.say(tr("Не получилось открыть выбор чата."))

    def row_menu(self, path, anchor):
        owner = self.owner
        menu = owner.make_menu(anchor, False)
        later = owner.player.start_menu()
        icon = owner.resource
        menu.add(icon("msg_played"), tr("Слушать с телефона"), later(lambda: (menu.dismiss(), self.play(path))))
        menu.add(icon("msg_forward") or icon("msg_share"), tr("Отправить в чат…"),
                 later(lambda: (menu.dismiss(), self.send_to_chat(path))))
        owner.player.show_menu(menu)

    def dispose(self):
        listeners = self.watched.listeners
        if self.on_download_change in listeners:
            listeners.remove(self.on_download_change)
        super().dispose()


class DownloadsRoot(DownloadsScreen):
    ROOT = True


class DownloadSettingsScreen(ExtScreen):
    """Which service downloads, in what quality, what comes next when it fails, and whose metadata wins."""

    def __init__(self, owner):
        super().__init__(owner, tr("Скачивание"))
        self.page()
        self.start_body()
        self.note(self.body, tr("Загружаю…"))
        self.refresh()

    def refresh(self):
        def task(manager):
            names = {ext: man.display_name for ext, man in manager.manifests.items()}
            return {"names": names, "download": manager.priorities("download"), "metadata": manager.priorities("metadata"), "lyrics": manager.priorities("lyrics"),
                    "service": manager.default_service(), "quality": manager.state.get("quality") or "LOSSLESS",
                    "fallback": manager.state.get("auto_fallback", True), "local": bool(manager.state.get("allow_local", False)), "search": manager.state.get("search_provider") or "",
                    "searchers": manager.search_providers()}

        self.run(task, self.show)

    def show(self, data):
        self.clear_body()
        names = data["names"]

        def name(ext):
            return names.get(ext, ext)

        plugin = self.owner.plugin
        full = advanced(plugin)
        self.choice(tr("Основной сервис скачивания"), name(data["service"]) if data["service"] else tr("Нет включённых"),
                    [(ext, name(ext)) for ext in data["download"]], data["service"], lambda v: self.save("default_service", v))
        qualities = list(QUALITIES) if full else list(SIMPLE_QUALITIES)
        current = dict(qualities).get(data["quality"]) or (tr("Лучшее") if data["quality"] in BEST_ORDER else tr("Экономное"))
        self.choice(tr("Качество"), current, qualities, data["quality"], lambda v: self.save("quality", v))
        direct = self.switch(plugin.get_setting("download_direct", False),
                             lambda on: plugin.set_setting("download_direct", bool(on)), tr("Качать сразу основным сервисом"))
        self.item_row(self.body, tr("Качать сразу основным сервисом"),
                      tr("Нажатие на песню в поиске скачивает её без вопроса «Скачать из»."), trailing=direct)
        self.folder_setting()
        switch = self.switch(data["fallback"], lambda on: self.save("auto_fallback", on), tr("Запасные сервисы"))
        self.item_row(self.body, tr("Запасные сервисы"), tr("Если основной сервис не нашёл песню, пробовать следующие по порядку."), trailing=switch)
        if not full:
            self.popularity_settings()
            self.note(self.body, tr("Сервис поиска, порядок сервисов и приоритет метаданных — в расширенном режиме: Настройки → Mornye."),
                      size=13, top=16)
            return
        searchers = [("", tr("Автоматически"))] + [(ext, name(ext)) for ext in data["searchers"]]
        self.choice(tr("Сервис поиска"), name(data["search"]) if data["search"] else tr("Автоматически"), searchers, data["search"],
                    lambda v: self.save("search_provider", v))
        self.order(tr("Порядок сервисов скачивания"), "download", data["download"], name,
                   tr("Сверху тот, кого пробовать первым, когда основной не справился."))
        self.order(tr("Приоритет метаданных"), "metadata", data["metadata"], name,
                   tr("Чьи название, альбом, обложка и теги берутся первыми при поиске и скачивании."))
        if data["lyrics"]:
            self.order(tr("Приоритет текстов"), "lyrics", data["lyrics"], name,
                       tr("У кого текст песни спрашивать первым. Если никто не нашёл, текст берётся из LRCLIB."))
        local = self.switch(data["local"], lambda on: self.save("allow_local", bool(on)), tr("Локальная сеть"))
        self.item_row(self.body, tr("Локальная сеть"),
                      tr("Пускать расширения к адресам домашней сети: свой сервер (Jellyfin и подобные) на роутере или компьютере."),
                      trailing=local)
        self.popularity_settings()

    def folder_setting(self):
        """Where downloaded songs go: Music/Mornye unless another folder was chosen."""
        from .extensions import FOLDER_KEY, default_folder
        from .folder_ui import FolderScreen, pretty
        plugin = self.owner.plugin
        chosen = str(plugin.get_setting(FOLDER_KEY, "") or "")
        current = chosen or default_folder()

        def picked(path):
            plugin.set_setting(FOLDER_KEY, "" if path == default_folder() else path)
            self.say(tr("Папка для новых песен: %s. Уже скачанные остаются на месте.") % pretty(path), "info")
            self.refresh()

        def browse():
            self.owner.push(FolderScreen(self.owner, current, picked))

        def answered(code, intent):
            if not self.alive or code != -1 or intent is None or intent.getData() is None:
                return
            from .extensions import writable
            from .folder_ui import tree_path
            path = tree_path(intent.getData())
            if path is None:
                self.say(tr("Эту папку плеер не может открыть. Выбери её в списке папок плеера."), "info")
                browse()
                return
            try:
                writable(path)
            except Exception:
                self.say(tr("Android не даёт плееру писать в эту папку. Выбери папку внутри Music или Download."), "info")
                return
            picked(path)

        def system_picker():
            tags = part("tags")
            from .folder_ui import start_id
            if not tags.pick_folder(plugin, lambda code, intent: self.guarded(answered, code, intent), start_id(current)):
                browse()

        self.item_row(self.body, tr("Папка для скачанного"), pretty(current) + ("" if chosen else tr(" (по умолчанию)")),
                      system_picker)
        self.item_row(self.body, tr("Выбрать в списке плеера"),
                      tr("Если системное окно не даёт выбрать нужную папку (корень памяти, Download)."), browse)
        if chosen:
            self.item_row(self.body, tr("Вернуть папку по умолчанию"), pretty(default_folder()),
                          lambda: picked(default_folder()))

    def popularity_settings(self):
        """Where the popularity of found authors and songs comes from, when the extension gives none."""
        plugin = self.owner.plugin
        self.section(self.body, tr("Популярность в поиске"))
        spotify = self.switch(plugin.get_setting("popularity_spotify", True),
                              lambda on: plugin.set_setting("popularity_spotify", bool(on)), tr("Из Spotify"))
        self.item_row(self.body, tr("Из Spotify"), tr("Слушатели в месяц и прослушивания, как в Spotify, когда ты вошёл в него "
                                                      "для Canvas в настройках плеера."), trailing=spotify)
        deezer = self.switch(plugin.get_setting("popularity_deezer", True),
                             lambda on: plugin.set_setting("popularity_deezer", bool(on)), tr("Из Deezer"))
        self.item_row(self.body, tr("Из Deezer"), tr("Фанаты исполнителей и место песен в топе, когда расширение их не даёт. "
                                                     "В Deezer уходят только название и исполнитель."), trailing=deezer)
        key = str(plugin.get_setting("lastfm_key", "") or "")
        self.item_row(self.body, tr("Ключ API Last.fm"),
                      tr("Задан: слушатели и прослушивания берутся из Last.fm.") if key
                      else tr("Свой ключ с last.fm/api даёт настоящие числа слушателей и прослушиваний."),
                      self.ask_lastfm, icons=("msg_link", "msg_info"))

    def ask_lastfm(self):
        owner = self.owner

        def save(key):
            owner.plugin.set_setting("lastfm_key", key)
            self.refresh()

        part("sheets").ask_text(owner.context, tr("Ключ API Last.fm"),
                                str(owner.plugin.get_setting("lastfm_key", "") or ""), tr("Сохранить"), save,
                                owner=owner, hint=tr("Ключ API"), icons=("msg_link", "msg_info"),
                                text=tr("Свой ключ с last.fm/api даёт настоящие числа слушателей и прослушиваний."))

    def choice(self, label, current, options, value, chosen):
        row, _, _ = self.item_row(self.body, label, current, None)
        row.setBackground(self.owner.selector(0))
        self.click(row, self.menu, row, options, value, chosen)

    def menu(self, row, options, value, chosen):
        owner = self.owner
        menu = owner.make_menu(row, False)
        later = owner.player.start_menu()
        check = owner.resource("msg_text_check")
        for key, label in options:
            menu.add(check if key == value else 0, label, later(lambda k=key: (menu.dismiss(), chosen(k))))
        owner.player.show_menu(menu)

    def order(self, title, kind, ids, name, hint):
        self.section(self.body, title)
        self.note(self.body, hint, size=12, top=0)
        if not ids:
            self.note(self.body, tr("Нет включённых расширений этого вида."), size=14)
            return
        for index, ext in enumerate(ids):
            buttons = jclass("android.widget.LinearLayout")(self.owner.context)
            buttons.setOrientation(0)
            if index > 0:
                buttons.addView(self.icon_button(("msg_go_up",), tr("Выше: %s") % name(ext), self.move, kind, ids, index, -1), self.owner.params(40, 40))
            if index < len(ids) - 1:
                buttons.addView(self.icon_button(("msg_go_down",), tr("Ниже: %s") % name(ext), self.move, kind, ids, index, 1), self.owner.params(40, 40))
            self.item_row(self.body, "%d. %s" % (index + 1, name(ext)), "", trailing=buttons)

    def move(self, kind, ids, index, step):
        order = list(ids)
        order[index], order[index + step] = order[index + step], order[index]
        self.run(lambda m: m.set_priority(kind, order), lambda _: self.refresh())

    def save(self, key, value):
        def task(manager):
            with manager.lock:
                manager.state[key] = value
                manager.save_state()

        self.run(task, lambda _: self.refresh())
