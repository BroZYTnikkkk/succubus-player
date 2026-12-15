# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""The sleep timer's card: built like the speed sheet (speed.open_sheet), but in the middle of the screen.

A large readout of the minutes with -5 / +5 beside it, a slider, preset chips and "Until the song ends"; the readout
and "Custom" type any minutes up to CUSTOM_MAX. The choice is kept (setting sleep_minutes) for the next time."""

from android_utils import run_on_ui_thread

from .common import _dp
from .i18n import tr
from .sleep_timer import CUSTOM_MAX, PRESETS

SLIDER_MAX = 180  # minutes on the slider; more is typed
STEP = 5
DEFAULT = 30
SETTING = "sleep_minutes"
SONG_END = None  # state["minutes"] for "until the song ends"
MENU_SWAP_MS = 180


def minutes_label(minutes):
    if minutes is SONG_END:
        return tr("До конца песни")
    hours, rest = divmod(int(minutes), 60)
    if hours and rest:
        return tr("%d ч %d мин") % (hours, rest)
    if hours:
        return tr("%d ч") % hours
    return tr("%d мин") % rest


def open_sheet(player, say=None):
    """Opens the card; say(text) tells what was set (the screen's bulletin)."""
    from .sheets import Sheet, pressable, with_alpha
    from .speed import _make_slider
    from java import jclass

    plugin = player.plugin
    timer = plugin.sleep_timer
    context = player.context
    left = timer.minutes_left()
    running = left is not None or timer.at_song_end()
    if left is not None:
        start = left
    elif timer.at_song_end():
        start = SONG_END
    else:
        try:
            start = int(plugin.get_setting(SETTING, DEFAULT))
        except (TypeError, ValueError):
            start = DEFAULT
    state = {"minutes": start if start is SONG_END else max(1, min(CUSTOM_MAX, start)), "syncing": False}
    cleanup = []

    def on_close():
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

    sheet = Sheet(context, owner=player, on_close=on_close, center=True)
    colors = sheet.colors
    LinearLayout = jclass("android.widget.LinearLayout")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    TruncateAt = jclass("android.text.TextUtils$TruncateAt")

    sheet.title(tr("Таймер сна"))

    # DESIGN: the speed sheet's readout: large minutes between -5 / +5, a tap on them types any minutes
    readout = LinearLayout(context)
    readout.setOrientation(0)
    readout.setGravity(17)

    def step_button(label, action):
        button = sheet.label(14, colors.accent, bold=True, center=True)
        button.setText(label)
        button.setSingleLine(True)
        button.setPadding(_dp(10), 0, _dp(10), 0)
        pressable(button, with_alpha(colors.accent, 28), _dp(12), with_alpha(colors.accent, 60))
        sheet.click(button, action)
        return button

    minus = step_button("−%d" % STEP, lambda: nudge(-STEP))
    value = sheet.label(30, colors.text, bold=True, center=True)
    value.setSingleLine(True)
    try:
        value.setFontFeatureSettings("tnum")
    except Exception:
        pass
    value.setPadding(_dp(12), _dp(2), _dp(12), _dp(2))
    pressable(value, 0, _dp(14), with_alpha(colors.text, 34))
    sheet.click(value, lambda: open_custom())
    plus = step_button("+%d" % STEP, lambda: nudge(STEP))
    at = Params(-2, _dp(36))
    at.rightMargin = _dp(6)
    readout.addView(minus, at)
    readout.addView(value, Params(-2, -2))
    at = Params(-2, _dp(36))
    at.leftMargin = _dp(6)
    readout.addView(plus, at)
    sheet.view(readout, top=8)

    status = sheet.label(13, colors.gray, center=True)
    status.setSingleLine(True)
    status.setEllipsize(TruncateAt.END)
    sheet.view(status, top=4)

    # DESIGN: slider 1..SLIDER_MAX minutes with its ends under it
    box = LinearLayout(context)
    box.setOrientation(1)
    first = SLIDER_MAX if state["minutes"] is SONG_END else state["minutes"]
    slider, set_slider = _make_slider(context, colors, 1.0, float(SLIDER_MAX), 1.0, float(min(SLIDER_MAX, first)),
                                      lambda v: on_slider(v), lambda v: on_slider(v), cleanup)
    box.addView(slider, Params(-1, _dp(42)))
    ends = LinearLayout(context)
    ends.setOrientation(0)
    ends.setPadding(_dp(6), 0, _dp(6), 0)
    low = sheet.label(12, colors.gray)
    low.setText(minutes_label(1))
    high = sheet.label(12, colors.gray)
    high.setText(minutes_label(SLIDER_MAX))
    ends.addView(low, Params(0, -2, 1.0))
    ends.addView(high, Params(-2, -2))
    box.addView(ends, Params(-1, -2))
    sheet.view(box, top=6)

    # DESIGN: preset chips in two rows (fits a 360 dp card): 15 30 45 60 / 90, until the song ends, custom
    chips = LinearLayout(context)
    chips.setOrientation(1)
    chip_views = []  # (view, minutes or SONG_END or "custom")

    def chip_row(items, top):
        row = LinearLayout(context)
        row.setOrientation(0)
        for index, (label, key, action, weight) in enumerate(items):
            chip = sheet.label(14, colors.text, bold=True, center=True)
            chip.setText(label)
            chip.setSingleLine(True)
            chip.setEllipsize(TruncateAt.END)
            chip.setPadding(_dp(6), 0, _dp(6), 0)
            sheet.click(chip, action)
            at = Params(0, _dp(38), float(weight))
            at.leftMargin = _dp(3) if index else 0
            at.rightMargin = _dp(3) if index < len(items) - 1 else 0
            row.addView(chip, at)
            chip_views.append((chip, key))
        chips.addView(row, sheet.params(-1, -2, top=top))

    chip_row([(str(m), m, (lambda m=m: pick(m)), 1.0) for m in PRESETS[:4]], 0)
    chip_row([(str(m), m, (lambda m=m: pick(m)), 1.0) for m in PRESETS[4:]]
             + [(tr("До конца песни"), SONG_END, lambda: pick(SONG_END), 2.4),
                (tr("Своё…"), "custom", lambda: open_custom(), 1.4)], 6)
    sheet.view(chips, top=10)

    hint = sheet.label(12, colors.gray, center=True)
    hint.setText(tr("Последнюю минуту музыка плавно затихает"))
    sheet.view(hint, top=10)

    # DESIGN: the card's buttons side by side, as ask_text adds them (the card lays the first on the right):
    # turn on, and turn off (only while it runs) or cancel
    sheet.button(tr("Включить"), lambda: turn_on(), kind="primary")
    if running:
        sheet.button(tr("Выключить"), lambda: turn_off(), kind="tonal")
    else:
        sheet.button(tr("Отмена"), None, kind="tonal")

    def refresh(update_slider=False):
        state["syncing"] = True
        try:
            minutes = state["minutes"]
            value.setText(minutes_label(minutes))
            song_end = minutes is SONG_END
            minus.setEnabled(not song_end and minutes > 1)
            minus.setAlpha(0.4 if song_end or minutes <= 1 else 1.0)
            plus.setEnabled(not song_end and minutes < CUSTOM_MAX)
            plus.setAlpha(0.4 if song_end or minutes >= CUSTOM_MAX else 1.0)
            if update_slider and not song_end:
                set_slider(float(min(SLIDER_MAX, minutes)))
            slider.setAlpha(0.4 if song_end else 1.0)
            hint.setVisibility(4 if song_end else 0)  # the song ends by itself: no fade then
            if left is not None:
                status.setText(tr("Сейчас: остановится через %d мин.") % left)
            elif timer.at_song_end():
                status.setText(tr("Сейчас: остановится в конце песни"))
            else:
                status.setText(tr("Таймер выключен"))
            matched = minutes if minutes is SONG_END or minutes in PRESETS else "custom"
            for chip, key in chip_views:
                active = key == matched if key is not SONG_END else matched is SONG_END
                if key == "custom":
                    chip.setText(tr("Своё…") if not active else minutes_label(minutes))
                chip.setTextColor(colors.accent if active else colors.text)
                pressable(chip, with_alpha(colors.accent, 32) if active else colors.plate, _dp(13),
                          with_alpha(colors.accent if active else colors.text, 50),
                          outline=with_alpha(colors.accent, 150) if active else colors.edge)
        finally:
            state["syncing"] = False

    def on_slider(raw):
        if state["syncing"]:
            return
        minutes = max(1, min(SLIDER_MAX, int(round(float(raw)))))
        if minutes != state["minutes"]:
            state["minutes"] = minutes
            refresh()

    def nudge(delta):
        minutes = state["minutes"]
        if minutes is SONG_END:
            return
        # -5 / +5 land on whole fives: 12 + 5 is 15, 12 - 5 is 10
        target = (minutes // STEP + (1 if delta > 0 else 0)) * STEP if minutes % STEP else minutes + delta
        state["minutes"] = max(1, min(CUSTOM_MAX, target))
        refresh(update_slider=True)

    def pick(minutes):
        state["minutes"] = minutes
        refresh(update_slider=True)

    def open_custom():
        typed_from = state["minutes"] if state["minutes"] is not SONG_END else DEFAULT
        sheet.close()
        run_on_ui_thread(lambda: ask_custom(player, typed_from, say), MENU_SWAP_MS)

    def turn_on():
        minutes = state["minutes"]
        if minutes is SONG_END:
            if timer.until_song_end() and say is not None:
                say(tr("Музыка остановится в конце этой песни."))
            return
        plugin.set_setting(SETTING, int(minutes))
        timer.start(minutes)
        if say is not None:
            say(tr("Музыка затихнет и остановится через %s") % minutes_label(minutes))

    def turn_off():
        timer.cancel()
        if say is not None:
            say(tr("Таймер сна выключен."))

    refresh()
    sheet.show()
    return True


def ask_custom(player, minutes, say=None):
    """Any whole minutes, 1 to CUSTOM_MAX, typed on a card; turned on at once."""
    from .sheets import ask_text

    def number(text):
        try:
            return int(str(text).strip())
        except ValueError:
            return None

    def check(text):
        value = number(text)
        if value is None or not 1 <= value <= CUSTOM_MAX:
            return tr("Число минут от 1 до %d") % CUSTOM_MAX
        return None

    def done(text):
        value = number(text)
        if value is None or not 1 <= value <= CUSTOM_MAX:
            return
        player.plugin.set_setting(SETTING, value)
        player.plugin.sleep_timer.start(value)
        if say is not None:
            say(tr("Музыка затихнет и остановится через %s") % minutes_label(value))

    ask_text(player.context, tr("Своё время"), str(minutes), tr("Включить"), done, owner=player,
             hint=tr("Минуты"), text=tr("От 1 до %d минут") % CUSTOM_MAX, max_length=3, check=check)
