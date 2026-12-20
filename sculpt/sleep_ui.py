# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The sleep timer's card in the middle of the screen (BroNik 2026-12-15, variant A of the mock-ups).

On top, three ways to stop as icons with words, no buttons: after some time, after some songs, after this song.
Under them a large readout between "-" and "+" (a tap on it types the number), what it means ("stops at 23:47"),
a slider whose scale is the presets themselves, each under its own place and tappable, then "Finish the song" (time only) and "Fade out". Every choice is kept
for the next time (settings sleep_*)."""

import time

from android_utils import run_on_ui_thread
from java import jclass

from .common import _dp
from .i18n import plural, tr
from .sleep_timer import CUSTOM_MAX, PRESETS, SONG_PRESETS, SONGS, SONGS_MAX, TIME, song_seconds_left

STEP = 5  # minutes for -, + and the slider; any other number is typed
PLACES = 60  # the slider's places between two marks
MODE_TIME, MODE_SONGS, MODE_SONG = "time", "songs", "song"
MENU_SWAP_MS = 180


def clock(minutes):
    """0:30, 1:05, 12:00."""
    return "%d:%02d" % divmod(int(minutes), 60)


def to_place(marks, number):
    """Where a number stands on a slider whose marks are evenly apart, 0 .. PLACES * (len(marks) - 1)."""
    if number <= marks[0]:
        return 0.0
    for k in range(1, len(marks)):
        if number <= marks[k]:
            return PLACES * (k - 1 + (number - marks[k - 1]) / float(marks[k] - marks[k - 1]))
    return float(PLACES * (len(marks) - 1))


def from_place(marks, place, step):
    """The number at a place of the slider, whole steps."""
    k = max(0, min(len(marks) - 2, int(place // PLACES)))
    number = marks[k] + (marks[k + 1] - marks[k]) * (place / float(PLACES) - k)
    return max(marks[0], min(marks[-1], int(number / step + 0.5) * step))


def songs_word(count):
    return plural(count, tr("песня"), tr("песни"), tr("песен"))


def _icon(context, names):
    res = context.getResources()
    package = context.getPackageName()
    for name in names:
        found = res.getIdentifier(name, "drawable", package)
        if found:
            return found
    return 0


def _int(plugin, key, default, low, high):
    try:
        return max(low, min(high, int(plugin.get_setting(key, default))))
    except (TypeError, ValueError):
        return default


def open_sheet(player, say=None):
    """Opens the card; say(text) tells what was set (the screen's bulletin)."""
    from .ext_ui import make_switch
    from .sheets import Sheet, pressable, with_alpha
    from .speed import _SwitchOwner, _make_slider, _set_switch

    plugin = player.plugin
    timer = plugin.sleep_timer
    context = player.context
    controller = jclass("org.telegram.messenger.MediaController").getInstance()

    state = {
        "mode": plugin.get_setting("sleep_mode", MODE_TIME),
        "minutes": _int(plugin, "sleep_minutes", 30, 1, CUSTOM_MAX),
        "songs": _int(plugin, "sleep_songs", 3, 2, SONGS_MAX),
        "finish": bool(plugin.get_setting("sleep_finish", True)),
        "fade": bool(plugin.get_setting("sleep_fade", True)),
        "syncing": False,
    }
    # what runs now wins over what was chosen last time
    if timer.mode == TIME:
        state["mode"], state["minutes"] = MODE_TIME, timer.minutes_left()
        state["finish"], state["fade"] = timer.finish, timer.fade_on
    elif timer.mode == SONGS:
        state["fade"] = timer.fade_on
        if timer.songs_left > 1:
            state["mode"], state["songs"] = MODE_SONGS, timer.songs_left
        else:
            state["mode"] = MODE_SONG
    elif timer.at_song_end():
        state["mode"] = MODE_SONG
    if state["mode"] not in (MODE_TIME, MODE_SONGS, MODE_SONG):
        state["mode"] = MODE_TIME
    running = timer.running() or timer.at_song_end()

    cleanup = []  # sliders
    switches = []
    ticker = {"on": True}

    def on_close():
        ticker["on"] = False
        for slider, listeners, kind in cleanup:
            for listener in listeners:
                for attr in ("action", "changed", "done"):
                    if hasattr(listener, attr):
                        setattr(listener, attr, None)
            try:
                if kind == "material":
                    slider.clearOnChangeListeners()
                    slider.clearOnSliderTouchListeners()
                else:
                    slider.setOnSeekBarChangeListener(None)
            except Exception:
                pass
        del cleanup[:]
        from .ext_ui import release_m3e_switch
        for view, listener in switches:
            for attr in ("action", "view", "changed"):
                if hasattr(listener, attr):
                    setattr(listener, attr, None)
            release_m3e_switch(view)
            try:
                view.setOnClickListener(None)
            except Exception:
                pass
        del switches[:]

    sheet = Sheet(context, owner=player, on_close=on_close, center=True)
    colors = sheet.colors
    LinearLayout = jclass("android.widget.LinearLayout")
    ImageView = jclass("android.widget.ImageView")
    View = jclass("android.view.View")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    TruncateAt = jclass("android.text.TextUtils$TruncateAt")
    Filter = jclass("android.graphics.PorterDuffColorFilter")
    SrcIn = jclass("android.graphics.PorterDuff$Mode").SRC_IN

    sheet.title(tr("Таймер сна"))

    # DESIGN: the three ways to stop as icons with words, no buttons; the chosen one in the accent on a soft plate
    modes = LinearLayout(context)
    modes.setOrientation(0)
    mode_views = {}
    for key, icons, text in ((MODE_TIME, ("msg_timer", "msg_recent", "msg_mute_period"), tr("Время")),
                             (MODE_SONGS, ("msg_list", "msg_playlist", "msg_media"), tr("Песни")),
                             (MODE_SONG, ("msg_played", "media_music", "msg_filled_data_music"), tr("Эта песня"))):
        item = LinearLayout(context)
        item.setOrientation(1)
        item.setGravity(17)
        item.setPadding(_dp(4), _dp(8), _dp(4), _dp(7))
        icon = ImageView(context)
        found = _icon(context, icons)
        if found:
            icon.setImageResource(found)
        icon.setScaleType(jclass("android.widget.ImageView$ScaleType").CENTER)
        item.addView(icon, Params(_dp(28), _dp(26)))
        word = sheet.label(12, colors.gray, bold=True, center=True)
        word.setText(text)
        word.setSingleLine(True)
        word.setEllipsize(TruncateAt.END)
        at = Params(-1, -2)
        at.topMargin = _dp(3)
        item.addView(word, at)
        item.setContentDescription(text)
        sheet.click(item, lambda key=key: set_mode(key))
        at = Params(0, -2, 1.0)
        at.leftMargin = at.rightMargin = _dp(3)
        modes.addView(item, at)
        mode_views[key] = (item, icon, word)
    sheet.view(modes, top=10)

    # DESIGN: the readout between "-" and "+", plain glyphs in the accent (a ripple, no plate); a tap types it
    readout = LinearLayout(context)
    readout.setOrientation(0)
    readout.setGravity(17)

    def glyph(text, action):
        if sheet.m3e:
            view = sheet.label(24, colors.on_secondary_container, center=True)
            view.setText(text)
            view.setGravity(17)
            pressable(view, colors.secondary_container, _dp(22), with_alpha(colors.on_secondary_container, 45))
        else:
            view = sheet.label(26, colors.accent, center=True)
            view.setText(text)
            view.setGravity(17)
            pressable(view, 0, _dp(22), with_alpha(colors.accent, 50))
        sheet.click(view, action)
        return view

    minus = glyph("−", lambda: nudge(-1))
    value = sheet.label(36, colors.text, bold=True, center=True)
    value.setSingleLine(True)
    try:
        value.setFontFeatureSettings("tnum")
    except Exception:
        pass
    value.setPadding(_dp(14), 0, _dp(14), 0)
    pressable(value, 0, _dp(16), with_alpha(colors.text, 34))
    sheet.click(value, lambda: open_custom())
    plus = glyph("+", lambda: nudge(1))
    readout.addView(minus, Params(_dp(44), _dp(44)))
    readout.addView(value, Params(-2, -2))
    readout.addView(plus, Params(_dp(44), _dp(44)))
    sheet.view(readout, top=12)

    status = sheet.label(13, colors.gray, center=True)
    status.setSingleLine(True)
    status.setEllipsize(TruncateAt.END)
    sheet.view(status, top=2)

    # DESIGN: one slider per way (minutes, songs); the presets are its scale: evenly apart, each with a tick under the very
    # place the handle takes for it (BroNik 2026-12-20: words spread evenly under a plain slider read as a wrong scale)
    def slider_box(presets, step, first, label):
        box = LinearLayout(context)
        box.setOrientation(1)
        slider, setter = _make_slider(context, colors, 0.0, float(PLACES * (len(presets) - 1)), 1.0, to_place(presets, first),
                                      lambda v: on_slider(from_place(presets, v, step)),
                                      lambda v: on_slider(from_place(presets, v, step), True), cleanup)
        box.addView(slider, Params(-1, _dp(42)))
        try:
            inset = int(slider.getTrackSidePadding())
        except Exception:
            inset = _dp(16)
        cell = min(2 * inset, _dp(34))

        def scale(height, top, make):
            """A row of cells, the first one's middle at the track's start and the last one's at its end."""
            row = LinearLayout(context)
            row.setOrientation(0)
            row.setPadding(inset - cell // 2, 0, inset - cell // 2, 0)
            for k, number in enumerate(presets):
                if k:
                    row.addView(View(context), Params(0, 1, 1.0))
                row.addView(make(number), Params(cell, _dp(height)))
            at = Params(-1, -2)
            at.topMargin = _dp(top)
            box.addView(row, at)

        def tick(number):
            holder = LinearLayout(context)
            holder.setGravity(17)
            line = View(context)
            line.setBackgroundColor(with_alpha(colors.text, 90))
            holder.addView(line, Params(max(2, _dp(1.5)), _dp(6)))
            return holder

        views = []

        def word(number):
            mark = sheet.label(13, colors.gray, bold=True, center=True)
            mark.setText(label(number))
            mark.setMaxLines(1)
            mark.setAutoSizeTextTypeUniformWithConfiguration(8, 13, 1, 1)  # dp; "3 год" in a narrow card
            mark.setGravity(17)
            mark.setPadding(0, 0, 0, 0)
            pressable(mark, 0, _dp(12), with_alpha(colors.text, 34))
            sheet.click(mark, lambda: pick(number))
            views.append((mark, number))
            return mark

        scale(6, -6, tick)
        scale(32, 0, word)
        sheet.view(box, top=8)
        return box, lambda number: setter(to_place(presets, number)), views

    time_box, set_time_slider, time_marks = slider_box(
        PRESETS, STEP, state["minutes"], lambda m: str(m) if m < 120 else tr("%d ч") % (m // 60))
    songs_box, set_songs_slider, songs_marks = slider_box(SONG_PRESETS, 1, state["songs"], str)

    # DESIGN: the two choices as rows with the app's switch; the whole row toggles it
    owner = _SwitchOwner(context, colors, player)

    def switch_row(text, key):
        row = LinearLayout(context)
        row.setOrientation(0)
        row.setGravity(16)
        if sheet.m3e:
            row.setPadding(_dp(14), _dp(10), _dp(12), _dp(10))
        else:
            row.setPadding(_dp(4), _dp(6), _dp(2), _dp(6))
        words = sheet.label(15, colors.text)
        words.setText(text)
        row.addView(words, Params(0, -2, 1.0))

        def changed(on):
            if state["syncing"]:
                return
            state[key] = bool(on)
            refresh()

        view, listener = make_switch(owner, state[key], changed, text)
        switches.append((view, listener))
        own = view.getLayoutParams()
        row.addView(view, Params(own.width, own.height) if own is not None else Params(-2, -2))

        def flip():
            state[key] = not state[key]
            _set_switch(view, state[key])
            refresh()

        if sheet.m3e:
            pressable(row, colors.plate, _dp(18), with_alpha(colors.text, 30))
            sheet.click(row, flip)
            sheet.view(row, top=6)
        else:
            pressable(row, 0, _dp(12), with_alpha(colors.text, 30))
            sheet.click(row, flip)
            sheet.view(row, top=2)
        return row

    finish_row = switch_row(tr("Доиграть песню до конца"), "finish")
    switch_row(tr("Плавно затихать"), "fade")

    sheet.button(tr("Включить"), lambda: turn_on(), kind="primary")
    if running:
        sheet.button(tr("Выключить"), lambda: turn_off(), kind="tonal")
    else:
        sheet.button(tr("Отмена"), None, kind="tonal")

    # -- state to views

    def paint_modes():
        for key, (item, icon, word) in mode_views.items():
            on = key == state["mode"]
            if sheet.m3e:
                tint = colors.on_primary_container if on else colors.gray
                word.setTextColor(tint)
                icon.setColorFilter(Filter(tint, SrcIn))
                pressable(item, colors.primary_container if on else colors.plate, _dp(20),
                          with_alpha(colors.on_primary_container if on else colors.text, 45))
            else:
                tint = colors.accent if on else colors.gray
                word.setTextColor(tint)
                icon.setColorFilter(Filter(tint, SrcIn))
                pressable(item, with_alpha(colors.accent, 30) if on else 0, _dp(16), with_alpha(colors.accent, 50))

    def refresh(update_slider=False):
        state["syncing"] = True
        try:
            mode = state["mode"]
            time_box.setVisibility(0 if mode == MODE_TIME else 8)
            songs_box.setVisibility(0 if mode == MODE_SONGS else 8)
            finish_row.setVisibility(0 if mode == MODE_TIME else 8)
            for view in (minus, plus):
                view.setVisibility(0 if mode != MODE_SONG else 4)
            marks, current = (), None
            if mode == MODE_TIME:
                minutes = state["minutes"]
                value.setText(clock(minutes))
                at = time.strftime("%H:%M", time.localtime(time.time() + minutes * 60))
                status.setText((tr("около %s, когда кончится песня") if state["finish"] else tr("остановится в %s")) % at)
                if update_slider:
                    set_time_slider(minutes)
                marks, current = time_marks, minutes
            elif mode == MODE_SONGS:
                count = state["songs"]
                value.setText(str(count))
                status.setText(tr("%d %s, эта — первая") % (count, songs_word(count)))
                if update_slider:
                    set_songs_slider(count)
                marks, current = songs_marks, count
            else:
                playing = controller.getPlayingMessageObject()
                left = song_seconds_left(playing)
                value.setText("%d:%02d" % divmod(int(left), 60) if left is not None else "—")
                title = playing.getMusicTitle() if playing is not None else None
                status.setText(tr("до конца «%s»") % title if title else tr("до конца этой песни"))
            for mark, number in marks:
                if sheet.m3e:
                    on = number == current
                    mark.setTextColor(colors.on_primary_container if on else colors.gray)
                    pressable(mark, colors.primary_container if on else 0, _dp(16),
                              with_alpha(colors.on_primary_container if on else colors.text, 40))
                else:
                    mark.setTextColor(colors.accent if number == current else colors.gray)
        finally:
            state["syncing"] = False

    def set_mode(mode):
        state["mode"] = mode
        paint_modes()
        refresh(update_slider=True)

    def on_slider(number, done=False):
        if state["syncing"]:
            return
        key = "minutes" if state["mode"] == MODE_TIME else "songs"
        if number != state[key] or done:
            state[key] = number
            refresh(update_slider=done)  # let go: the handle goes to the number's own place

    def nudge(direction):
        if state["mode"] == MODE_TIME:
            minutes = state["minutes"]
            # whole fives: 12 + 5 is 15, 12 - 5 is 10
            target = (minutes // STEP + (1 if direction > 0 else 0)) * STEP if minutes % STEP else minutes + direction * STEP
            state["minutes"] = max(1, min(CUSTOM_MAX, target))
        elif state["mode"] == MODE_SONGS:
            state["songs"] = max(2, min(SONGS_MAX, state["songs"] + direction))
        refresh(update_slider=True)

    def pick(number):
        state["minutes" if state["mode"] == MODE_TIME else "songs"] = number
        refresh(update_slider=True)

    def remember():
        plugin.set_setting("sleep_mode", state["mode"])
        plugin.set_setting("sleep_minutes", int(state["minutes"]))
        plugin.set_setting("sleep_songs", int(state["songs"]))
        plugin.set_setting("sleep_finish", bool(state["finish"]))
        plugin.set_setting("sleep_fade", bool(state["fade"]))

    def open_custom():
        if state["mode"] == MODE_SONG:
            return
        snapshot = dict(state)
        sheet.close()
        run_on_ui_thread(lambda: ask_custom(player, snapshot, say), MENU_SWAP_MS)

    def turn_on():
        remember()
        start(player, state, say)

    def turn_off():
        timer.cancel()
        if say is not None:
            say(tr("Таймер сна выключен."))

    def tick():
        # the readout of "This song" counts down while the card is open
        if not ticker["on"]:
            return
        if state["mode"] == MODE_SONG:
            refresh()
        run_on_ui_thread(tick, 1000)

    paint_modes()
    refresh()
    sheet.show()
    run_on_ui_thread(tick, 1000)
    return True


def start(player, state, say=None):
    timer = player.plugin.sleep_timer
    mode = state["mode"]
    if mode == MODE_TIME:
        timer.start(state["minutes"], state["finish"], state["fade"])
        if say is not None:
            say(tr("Музыка остановится через %s") % clock(state["minutes"]))
    elif mode == MODE_SONGS:
        if timer.start_songs(state["songs"], state["fade"]) and say is not None:
            say(tr("Музыка остановится после %d %s") % (state["songs"], songs_word(state["songs"])))
    elif timer.until_song_end(state["fade"]) and say is not None:
        say(tr("Музыка остановится в конце этой песни."))


def ask_custom(player, state, say=None):
    """Any whole minutes (up to CUSTOM_MAX) or songs (up to SONGS_MAX), typed on a card; turned on at once."""
    from .sheets import ask_text
    minutes = state["mode"] == MODE_TIME
    top = CUSTOM_MAX if minutes else SONGS_MAX
    low = 1 if minutes else 2

    def number(text):
        try:
            return int(str(text).strip())
        except ValueError:
            return None

    def check(text):
        value = number(text)
        if value is None or not low <= value <= top:
            return (tr("Число минут от 1 до %d") % top) if minutes else (tr("Число песен от 2 до %d") % top)
        return None

    def done(text):
        value = number(text)
        if value is None or not low <= value <= top:
            return
        chosen = dict(state)
        chosen["minutes" if minutes else "songs"] = value
        player.plugin.set_setting("sleep_minutes" if minutes else "sleep_songs", value)
        start(player, chosen, say)

    current = state["minutes"] if minutes else state["songs"]
    ask_text(player.context, tr("Своё время") if minutes else tr("Сколько песен"), str(current), tr("Включить"), done,
             owner=player, hint=tr("Минуты") if minutes else tr("Песни"),
             text=(tr("От 1 до %d минут") % top) if minutes else (tr("От 2 до %d песен") % top), max_length=3, check=check)
