# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Pieces the screens share so they look alike: a slider like exteraGram's own settings have, and a switch between
two or three parts drawn like Mornye's bottom bar. Colors come from the player (the cover's), through the screen."""

from android_utils import OnClickListener
from java import dynamic_proxy, jarray, jclass, jfloat, jint
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from . import m3e
from .common import SLIDER_HELPERS, _dp, _log, first_class, sculpt_method
from .i18n import tr

_proxies = {}
_down_chevron = {}


def _m3e_palette(owner, colors=None):
    src = colors if colors is not None else getattr(owner, "colors", None)
    return m3e.tonal_palette(src)


def _signed(color):
    value = int(color) & 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def _chevron_down_bitmap():
    """Crisp 18dp downward chevron for M3E SplitButton (identical across exteraGram 13.2 and AyuGram 13.1)."""
    size = max(1, _dp(18))
    cached = _down_chevron.get(size)
    if cached is not None:
        return cached
    Bitmap = jclass("android.graphics.Bitmap")
    bmp = Bitmap.createBitmap(size, size, jclass("android.graphics.Bitmap$Config").ARGB_8888)
    canvas = jclass("android.graphics.Canvas")(bmp)
    paint = jclass("android.graphics.Paint")(1)
    paint.setARGB(255, 255, 255, 255)  # setColor(-1) picks setColor(long) and throws
    paint.setStyle(jclass("android.graphics.Paint$Style").FILL)
    path = jclass("android.graphics.Path")()
    s = float(size) / 24.0
    path.moveTo(float(7.0 * s), float(10.0 * s))
    path.lineTo(float(12.0 * s), float(15.0 * s))
    path.lineTo(float(17.0 * s), float(10.0 * s))
    path.close()
    canvas.drawPath(path, paint)
    _down_chevron[size] = bmp
    return bmp


def _tint_subtree(view, primary_col, secondary_col=None, depth=0):
    """Recolors TextViews/ImageViews inside a playing segmented row without touching DEX views."""
    if view is None or depth > 4:
        return
    try:
        TextView = jclass("android.widget.TextView")
        ImageView = jclass("android.widget.ImageView")
        ViewGroup = jclass("android.view.ViewGroup")
        if isinstance(view, TextView):
            size_px = float(view.getTextSize())
            is_sub = secondary_col is not None and size_px <= float(_dp(14.5))
            view.setTextColor(_signed(secondary_col if is_sub else primary_col))
        elif isinstance(view, ImageView):
            mode = jclass("android.graphics.PorterDuff$Mode").SRC_IN
            view.setColorFilter(jint(_signed(primary_col)), mode)
        elif isinstance(view, ViewGroup):
            for i in range(view.getChildCount()):
                try:
                    child = view.getChildAt(i)
                except Exception:
                    continue
                _tint_subtree(child, primary_col, secondary_col, depth + 1)
    except Exception:
        pass


def _proxy(name):
    """The listener classes are made when first needed: a missing Material slider must not break the import."""
    found = _proxies.get(name)
    if found is not None:
        return found
    if name == "run":
        class Run(dynamic_proxy(jclass("java.lang.Runnable"))):
            def __init__(self, action):
                super().__init__()
                self.action = action

            def run(self):
                if self.action is not None:
                    self.action()
        found = Run
    elif name == "popup_dismiss":
        class Dismissed(dynamic_proxy(jclass("android.widget.PopupWindow$OnDismissListener"))):
            def __init__(self, action):
                super().__init__()
                self.action = action

            def onDismiss(self):
                action, self.action = self.action, None
                if action is not None:
                    action()
        found = Dismissed
    elif name == "change":
        class Changed(dynamic_proxy(jclass("com.google.android.material.slider.Slider$OnChangeListener"))):
            def __init__(self, action):
                super().__init__()
                self.action = action

            def onValueChange(self, slider, value, from_user, *more):
                if self.action is not None:
                    self.action(float(value))
        found = Changed
    elif name == "touch":
        class Touched(dynamic_proxy(jclass("com.google.android.material.slider.Slider$OnSliderTouchListener"))):
            def __init__(self, action):
                super().__init__()
                self.action = action

            def onStartTrackingTouch(self, slider, *more):
                pass

            def onStopTrackingTouch(self, slider, *more):
                if self.action is not None:
                    self.action(float(slider.getValue()))
        found = Touched
    else:
        class Seeked(dynamic_proxy(jclass("android.widget.SeekBar$OnSeekBarChangeListener"))):
            def __init__(self, changed, done):
                super().__init__()
                self.changed, self.done = changed, done

            def onProgressChanged(self, bar, progress, from_user, *more):
                if self.changed is not None:
                    self.changed(int(progress))

            def onStartTrackingTouch(self, bar, *more):
                pass

            def onStopTrackingTouch(self, bar, *more):
                if self.done is not None:
                    self.done(int(bar.getProgress()))
        found = Seeked
    _proxies[name] = found
    return found


def snap(value, low, high, step):
    value = max(low, min(high, value))
    return low + round((value - low) / step) * step


def slider_row(screen, container, title, low, high, step, value, label, done, live=None, link=None):
    """A title with the value on a small tonal plate, and a slider across the row.

    label(value) -> the plate's words; done(value) when the finger lets go; live(value) while it moves.
    link: the setting's key in the screen's links (ExtScreen.linked), held on the title line."""
    owner = screen.owner
    look = getattr(screen, "look", None)
    is_m3e = look is not None and getattr(look, "key", None) == "m3e"
    pal = _m3e_palette(owner) if is_m3e else None
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    LinearLayout = jclass("android.widget.LinearLayout")
    column = LinearLayout(owner.context)
    column.setOrientation(1)
    column.setPadding(_dp(20), _dp(12), _dp(20), _dp(8 if is_m3e else 4))
    top = LinearLayout(owner.context)
    top.setOrientation(0)
    top.setGravity(16)
    name = screen.label(16, "text")
    name.setText(title)
    if is_m3e:
        name.setTextColor(_signed(pal["on_surface"]))
    top.addView(name, Params(0, -2, 1.0))
    if is_m3e:
        plate = owner.text_view(13, True)
        plate.setPadding(_dp(10), _dp(4), _dp(10), _dp(4))
        plate.setTextColor(_signed(pal["on_secondary_container"]))
        plate_bg = jclass("android.graphics.drawable.GradientDrawable")()
        plate_bg.setCornerRadius(float(_dp(12)))
        plate_bg.setStroke(0, 0)
        plate_bg.setColor(_signed(pal["secondary_container"]))
        plate.setBackground(plate_bg)
    else:
        plate = screen.label(13, "onTonal", True)
        plate.setPadding(_dp(10), _dp(4), _dp(10), _dp(4))
        screen.back(plate, "tonal", _dp(8))
    top.addView(plate)
    column.addView(top, Params(-1, -2))
    value = snap(value, low, high, step)
    plate.setText(label(value))

    def moved(current):
        current = snap(current, low, high, step)
        plate.setText(label(current))
        if live is not None:
            screen.guarded(live, current)

    def stopped(current):
        screen.guarded(done, snap(current, low, high, step))

    slider = None
    if is_m3e:
        attach = sculpt_method("sculpt.M3eControls", "attachSlider")
        get_val = sculpt_method("sculpt.M3eControls", "getSliderValue")
        if attach is not None and get_val is not None:
            try:
                m3e.apply_java(getattr(owner, "plugin", None))
                holder = jclass("android.widget.FrameLayout")(owner.context)
                live_run = _proxy("run")(lambda: moved(float(get_val.invoke(None, holder))))
                done_run = _proxy("run")(lambda: stopped(float(get_val.invoke(None, holder))))
                attach.invoke(
                    None, holder,
                    JFloat(float(low)), JFloat(float(high)), JFloat(float(step)), JFloat(float(value)),
                    JInteger(int(pal["primary"])), JInteger(int(pal["surface_highest"])),
                    JInteger(int(pal["surface_mid"])),
                    live_run, done_run,
                )
                screen.sliders.append((holder, (live_run, done_run), "m3e"))
                slider = holder
            except Exception as e:
                _log("slider: m3e failed (%s), falling back" % e)
                slider = None
    if slider is None:
        try:
            Helper = jclass(first_class(SLIDER_HELPERS).getName())  # moved to utils.ui.material in 13.2
            slider = Helper.create(owner.context)
            Helper.applyContinuousStyle(slider)
            Helper.applyColors(slider, owner.color("accent"), _track(owner))
            slider.setValueFrom(float(low))
            slider.setValueTo(float(high))
            slider.setStepSize(float(step))
            Helper.setValue(slider, float(value))
            changed, touched = _proxy("change")(moved), _proxy("touch")(stopped)
            slider.addOnChangeListener(changed)
            slider.addOnSliderTouchListener(touched)
            screen.sliders.append((slider, (changed, touched), "material"))
        except Exception as e:
            _log("slider: material failed (%s), the system one" % type(e).__name__)
            slider = jclass("android.widget.SeekBar")(owner.context)
            count = int(round((high - low) / step))
            slider.setMax(count)
            slider.setProgress(int(round((value - low) / step)))
            tint = jclass("android.content.res.ColorStateList").valueOf(owner.color("accent"))
            slider.setProgressTintList(tint)
            slider.setThumbTintList(tint)
            listener = _proxy("seek")(lambda n: moved(low + n * step), lambda n: stopped(low + n * step))
            slider.setOnSeekBarChangeListener(listener)
            screen.sliders.append((slider, (listener,), "system"))
    slider_h = _dp(36) if (is_m3e and slider is not None and screen.sliders and screen.sliders[-1][2] == "m3e") else _dp(44)
    column.addView(slider, Params(-1, slider_h))
    container.addView(column, Params(-1, -2))
    if link and hasattr(screen, "linked"):
        screen.linked(top, link)
    return slider


def _track(owner):
    try:
        return owner.color("track")
    except Exception:
        return jclass("androidx.core.graphics.ColorUtils").setAlphaComponent(owner.color("text"), 50)


def release_sliders(screen):
    for slider, listeners, kind in getattr(screen, "sliders", []):
        for listener in listeners:
            for attr in ("action", "changed", "done"):
                if hasattr(listener, attr):
                    setattr(listener, attr, None)
        try:
            if kind == "m3e":
                rel = sculpt_method("sculpt.M3eControls", "releaseSlider")
                if rel is not None:
                    rel.invoke(None, slider)
            elif kind == "material":
                slider.clearOnChangeListeners()
                slider.clearOnSliderTouchListeners()
            else:
                slider.setOnSeekBarChangeListener(None)
        except Exception:
            pass
    screen.sliders = []


def segments(screen, items, selected, choose):
    """Two or three parts in one capsule with a thin outline, like Mornye's bottom bar: each an icon and its name in
    a line; the chosen one sits on a tonal pill that slides over to the part pressed.

    items: (icons, title). choose(index) when another one is pressed. Returns the row and a repaint(index)."""
    from android_utils import run_on_ui_thread
    owner = screen.owner
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    FrameParams = jclass("android.widget.FrameLayout$LayoutParams")
    LinearLayout = jclass("android.widget.LinearLayout")
    ImageView = jclass("android.widget.ImageView")
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    ColorUtils = jclass("androidx.core.graphics.ColorUtils")
    from .library_ui import chip_colors
    look = getattr(screen, "look", None)
    mode = look.segments if look is not None else "capsule"
    # capsule: Mornye's bottom bar; ios: a segmented control; chips: separate filter chips; connected: M3E's
    # connected button group (2-4 parts, 44dp height, 2dp gap, spring corner morph + reactive width)
    height = _dp({"ios": 36, "connected": 44, "chips": look.chip_h if look is not None else 40}.get(mode, 48))
    inner = _dp(2 if mode == "ios" else (0 if mode in ("chips", "connected") else 4))
    outer = LinearLayout(owner.context)
    outer.setPadding(_dp(16), _dp(4), _dp(16), _dp(10))
    capsule = jclass("android.widget.FrameLayout")(owner.context)
    outline = GradientDrawable()
    outline.setCornerRadius(float(height / 2))
    capsule.setBackground(outline)
    capsule.setPadding(inner, inner, inner, inner)
    pill = jclass("android.view.View")(owner.context)
    capsule.addView(pill, FrameParams(0, height - 2 * inner))
    if mode in ("chips", "connected"):
        pill.setVisibility(8)
    row = LinearLayout(owner.context)
    row.setOrientation(0)
    capsule.addView(row, FrameParams(-1, height - 2 * inner))
    outer.addView(capsule, Params(-1, height))
    parts = []
    many_connected = mode == "connected" and len(items) >= 4
    for index, (icons, title) in enumerate(items):
        part = LinearLayout(owner.context)
        part.setOrientation(0)
        part.setGravity(17)
        icon = ImageView(owner.context)
        has_icon = bool(icons) and mode != "ios"
        if has_icon:
            icon_list = (icons,) if isinstance(icons, str) else icons
            owner.set_icon(icon, icon_list)
            icon.setScaleType(jclass("android.widget.ImageView$ScaleType").FIT_CENTER)
            icon_dp = 16 if many_connected else (18 if mode == "chips" else 20)
            part.addView(icon, owner.params(icon_dp, icon_dp))
        else:
            icon.setVisibility(8)
            part.addView(icon, owner.params(1, 1))
        text_sp = 13 if (mode == "ios" or many_connected) else 14
        name = owner.text_view(text_sp)
        name.setText(title)
        at = Params(-2, -2)
        if has_icon:
            at.setMarginStart(_dp(4 if many_connected else (6 if mode == "chips" else 8)))
        part.addView(name, at)
        part.setContentDescription(title)
        screen.click(part, choose, index)
        if mode == "chips":
            part.setPadding(_dp(14), 0, _dp(16), 0)
            chip_at = Params(-2, -1)
            chip_at.setMarginEnd(_dp(8))
            row.addView(part, chip_at)
        else:
            if mode == "connected":
                hpad = _dp(4 if many_connected else 6)
                part.setPadding(hpad, 0, hpad, 0)
            part_at = Params(0, -1, 1.0)
            if mode == "connected" and index:
                part_at.setMarginStart(_dp(2))
            row.addView(part, part_at)
        parts.append((icon, name, has_icon))
    state = {"current": selected, "placed": False, "cg_attached": False}

    def place(animate, tries=0):
        width = int(row.getWidth())
        if width <= 0:
            if tries < 20:
                run_on_ui_thread(lambda: place(False, tries + 1), 50)
            return
        share = width // max(1, len(parts))
        params = pill.getLayoutParams()
        if int(params.width) != share:
            params.width = share
            pill.setLayoutParams(params)
        target = float(share * state["current"])
        pill.animate().cancel()
        if animate and state["placed"]:
            pill.animate().translationX(target).setDuration(220).setInterpolator(
                jclass("android.view.animation.DecelerateInterpolator")()).start()
        else:
            pill.setTranslationX(target)
        state["placed"] = True

    def connected_part(index, on, pal):
        """Fallback drawable when M3eControls DEX is unavailable: round when chosen, else round at ends."""
        drawable = GradientDrawable()
        drawable.setStroke(0, 0)
        drawable.setColor(_signed(pal["primary_container"] if on else pal["surface_high"]))
        full, small = float(_dp(22)), float(_dp(4))
        if on:
            corners = [full] * 4
        else:
            start = full if index == 0 else small
            end = full if index == len(parts) - 1 else small
            if owner.context.getResources().getConfiguration().getLayoutDirection() == 1:
                start, end = end, start
            corners = [start, end, end, start]
        drawable.setCornerRadii(jarray(jfloat)([c for c in corners for _ in (0, 1)]))
        return drawable

    def paint(current):
        moved = current != state["current"]
        state["current"] = current
        pal = _m3e_palette(owner) if mode == "connected" else None
        if mode == "ios":
            outline.setStroke(0, 0)
            outline.setColor(owner.color("surfaceContainer"))
            outline.setCornerRadius(float(_dp(10)))
            lifted = ColorUtils.blendARGB(owner.color("surfaceContainer"), owner.color("text"), 0.22)
            pill.setBackground(owner.rounded(lifted, _dp(8)))
        elif mode in ("chips", "connected"):
            outline.setStroke(0, 0)
            outline.setColor(0)
        else:
            outline.setColor(0)
            outline.setStroke(max(1, _dp(1)), ColorUtils.setAlphaComponent(owner.color("textSecondary"), 110))
            pill.setBackground(owner.rounded(owner.color("tonal"), (height - 2 * inner) // 2))

        if mode == "connected":
            bg_c = int(pal["surface_high"])
            act_bg = int(pal["primary_container"])
            fg_c = int(pal["on_surface_var"])
            act_fg = int(pal["on_primary_container"])
            mask = 1 << int(current) if 0 <= int(current) < len(parts) else 0
            cg_ok = False
            try:
                if not state["cg_attached"]:
                    attach = sculpt_method("sculpt.M3eControls", "attachConnectedGroup")
                    if attach is not None:
                        m3e.apply_java(getattr(owner, "plugin", None))
                        attach.invoke(
                            None, row,
                            JInteger(22), JInteger(4), JInteger(22),
                            JInteger(bg_c), JInteger(act_bg), JInteger(fg_c), JInteger(act_fg),
                            JBoolean(True),
                        )
                        state["cg_attached"] = True
                upd = sculpt_method("sculpt.M3eControls", "updateConnectedGroup")
                if state["cg_attached"] and upd is not None:
                    upd.invoke(
                        None, row, JInteger(mask),
                        JInteger(bg_c), JInteger(act_bg), JInteger(fg_c), JInteger(act_fg),
                    )
                    cg_ok = True
            except Exception as e:
                _log("connected group: %s" % e)
                cg_ok = False
            for index, (icon, name, has_icon) in enumerate(parts):
                on = index == current
                if not cg_ok:
                    row.getChildAt(index).setBackground(connected_part(index, on, pal))
                words = _signed(act_fg if on else fg_c)
                if has_icon:
                    owner.tint(icon, words)
                name.setTextColor(words)
                name.setTypeface(owner.bold if on else owner.regular)
                name.setSelected(on)
            return

        for index, (icon, name, has_icon) in enumerate(parts):
            on = index == current
            if mode == "chips":
                plate, words = chip_colors(owner, look, on)
                row.getChildAt(index).setBackground(owner.rounded(plate, _dp(look.chip_radius)))
            elif mode == "ios":
                words = owner.color("text")
            else:
                words = owner.color("onTonal") if on else owner.color("textSecondary")
            if has_icon:
                owner.tint(icon, words)
            name.setTextColor(words)
            name.setTypeface(owner.bold if on else owner.regular)
            name.setSelected(on)
        if mode not in ("chips", "connected"):
            place(moved)

    paint(selected)
    return outer, paint


def split_button(screen, container, label, icon_name, on_main, menu_items):
    """Material 3 Expressive Split Button: primary pill + 2dp gap + chevron trigger opening a spring menu.

    menu_items: sequence of (title, action) or (icon_name, title, action).
    Returns the horizontal button wrapper view."""
    owner = screen.owner
    context = owner.context
    pal = _m3e_palette(owner)
    bg_c = int(pal["primary_container"])
    fg_c = int(pal["on_primary_container"])

    LinearLayout = jclass("android.widget.LinearLayout")
    FrameLayout = jclass("android.widget.FrameLayout")
    ImageView = jclass("android.widget.ImageView")
    ScaleType = jclass("android.widget.ImageView$ScaleType")
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    Params = jclass("android.widget.LinearLayout$LayoutParams")
    FrameParams = jclass("android.widget.FrameLayout$LayoutParams")

    wrap = LinearLayout(context)
    wrap.setOrientation(0)
    wrap.setGravity(16)

    main_btn = LinearLayout(context)
    main_btn.setOrientation(0)
    main_btn.setGravity(17)
    main_btn.setPadding(_dp(16), 0, _dp(16), 0)
    main_btn.setContentDescription(label)
    if icon_name:
        icons = (icon_name,) if isinstance(icon_name, str) else icon_name
        icon = ImageView(context)
        owner.set_icon(icon, icons)
        icon.setScaleType(ScaleType.FIT_CENTER)
        owner.tint(icon, _signed(fg_c))
        icon_lp = owner.params(18, 18)
        icon_lp.setMarginEnd(_dp(8))
        main_btn.addView(icon, icon_lp)
    text_view = owner.text_view(14, True)
    text_view.setText(label)
    text_view.setTextColor(_signed(fg_c))
    main_btn.addView(text_view, Params(-2, -2))
    if on_main is not None:
        screen.click(main_btn, on_main)
    wrap.addView(main_btn, Params(-2, _dp(44)))

    drop_btn = FrameLayout(context)
    drop_btn.setContentDescription(tr("Ещё"))
    chevron = ImageView(context)
    chevron.setScaleType(ScaleType.CENTER)
    chevron.setImageBitmap(_chevron_down_bitmap())
    owner.tint(chevron, _signed(fg_c))
    drop_btn.addView(chevron, FrameParams(_dp(18), _dp(18), 17))
    drop_lp = Params(_dp(44), _dp(44))
    drop_lp.setMarginStart(_dp(2))
    wrap.addView(drop_btn, drop_lp)

    attached = False
    try:
        attach = sculpt_method("sculpt.M3eControls", "attachSplitButton")
        if attach is not None:
            m3e.apply_java(getattr(owner, "plugin", None))
            attach.invoke(None, main_btn, drop_btn, chevron, JInteger(bg_c), JInteger(fg_c))
            attached = True
    except Exception as e:
        _log("split_button attach: %s" % e)

    if not attached:
        outer_r, inner_r = float(_dp(22)), float(_dp(4))
        main_bg = GradientDrawable()
        main_bg.setStroke(0, 0)
        main_bg.setColor(_signed(bg_c))
        main_bg.setCornerRadii(jarray(jfloat)([outer_r, outer_r, inner_r, inner_r, inner_r, inner_r, outer_r, outer_r]))
        main_btn.setBackground(main_bg)
        drop_bg = GradientDrawable()
        drop_bg.setStroke(0, 0)
        drop_bg.setColor(_signed(bg_c))
        drop_bg.setCornerRadii(jarray(jfloat)([inner_r, inner_r, outer_r, outer_r, outer_r, outer_r, inner_r, inner_r]))
        drop_btn.setBackground(drop_bg)

    state = {"popup": None}

    def set_open(opened):
        try:
            fn = sculpt_method("sculpt.M3eControls", "setSplitOpen")
            if fn is not None:
                fn.invoke(None, drop_btn, JBoolean(bool(opened)))
                return
        except Exception:
            pass
        chevron.setRotation(180.0 if opened else 0.0)

    def toggle_menu():
        cur = state["popup"]
        if cur is not None:
            try:
                cur.dismiss()
            except Exception:
                pass
            state["popup"] = None
            return
        items_list = list(menu_items or ())
        if not items_list:
            return
        cur_pal = _m3e_palette(owner)
        menu_col = LinearLayout(context)
        menu_col.setOrientation(1)
        menu_col.setPadding(_dp(4), _dp(4), _dp(4), _dp(4))
        menu_col.setMinimumWidth(_dp(220))
        menu_bg = GradientDrawable()
        menu_bg.setStroke(0, 0)
        menu_bg.setColor(_signed(cur_pal["surface_high"]))
        menu_bg.setCornerRadius(float(_dp(20)))
        menu_col.setBackground(menu_bg)
        menu_col.setElevation(float(_dp(8)))

        PopupWindow = jclass("android.widget.PopupWindow")
        popup = PopupWindow(menu_col, -2, -2, True)
        popup.setOutsideTouchable(True)
        popup.setFocusable(True)
        popup.setBackgroundDrawable(jclass("android.graphics.drawable.ColorDrawable")(0))
        popup.setElevation(float(_dp(8)))

        row_views = []
        ColorUtils = jclass("androidx.core.graphics.ColorUtils")
        ripple_c = ColorUtils.setAlphaComponent(_signed(cur_pal["on_surface"]), 26)
        Theme = jclass("org.telegram.ui.ActionBar.Theme")

        for idx, entry in enumerate(items_list):
            if len(entry) == 3:
                item_icon, item_title, item_action = entry
            else:
                item_icon, item_title, item_action = None, entry[0], entry[1]
            item_row = LinearLayout(context)
            item_row.setOrientation(0)
            item_row.setGravity(16)
            item_row.setPadding(_dp(16), 0, _dp(16), 0)
            item_row.setMinimumHeight(_dp(44))
            item_row.setBackground(Theme.createRadSelectorDrawable(ripple_c, _dp(16), _dp(16)))
            if item_icon:
                ic_view = ImageView(context)
                owner.set_icon(ic_view, (item_icon,) if isinstance(item_icon, str) else item_icon)
                ic_view.setScaleType(ScaleType.FIT_CENTER)
                owner.tint(ic_view, _signed(cur_pal["on_surface"]))
                ic_lp = owner.params(18, 18)
                ic_lp.setMarginEnd(_dp(10))
                item_row.addView(ic_view, ic_lp)
            lbl = owner.text_view(14, False)
            lbl.setText(str(item_title))
            lbl.setTextColor(_signed(cur_pal["on_surface"]))
            item_row.addView(lbl, Params(-2, -2))

            def picked(_, act=item_action, pop=popup):
                try:
                    pop.dismiss()
                except Exception:
                    pass
                if act is not None:
                    screen.guarded(act)

            item_row.setOnClickListener(OnClickListener(picked))
            row_views.append(item_row)
            r_lp = Params(-1, _dp(44))
            if idx:
                r_lp.topMargin = _dp(2)
            menu_col.addView(item_row, r_lp)

        def on_dismiss():
            state["popup"] = None
            set_open(False)
            for rv in row_views:
                try:
                    rv.setOnClickListener(None)
                except Exception:
                    pass
            row_views.clear()

        popup.setOnDismissListener(_proxy("popup_dismiss")(on_dismiss))
        state["popup"] = popup
        set_open(True)
        popup.showAsDropDown(wrap, 0, _dp(8))
        plugin = getattr(owner, "plugin", None)
        cut = bool(getattr(getattr(plugin, "power", None), "cut_motion", False))
        springs_on = m3e.get(plugin, "m3e_springs") if plugin is not None else True
        if not cut:
            menu_col.setPivotX(0.0)
            menu_col.setPivotY(0.0)
            menu_col.setAlpha(0.0)
            menu_col.setScaleX(0.88)
            menu_col.setScaleY(0.88)
            menu_col.setTranslationY(float(-_dp(6)))
            interp = (jclass("android.view.animation.OvershootInterpolator")(1.25) if springs_on
                      else jclass("android.view.animation.DecelerateInterpolator")(1.6))
            menu_col.animate().alpha(1.0).scaleX(1.0).scaleY(1.0).translationY(0.0) \
                .setDuration(200).setInterpolator(interp).start()

    screen.click(drop_btn, toggle_menu)
    if container is not None:
        container.addView(wrap, Params(-2, _dp(44)))
    return wrap


def loader_pill(screen, container, label, on_click):
    """Material 3 Expressive 44dp full-pill action button hosting M3eShapes.attachLoader.

    Returns (pill_view, set_running_fn) where set_running_fn(running, text=None) controls the loader."""
    owner = screen.owner
    context = owner.context
    pal = _m3e_palette(owner)

    LinearLayout = jclass("android.widget.LinearLayout")
    FrameLayout = jclass("android.widget.FrameLayout")
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    Params = jclass("android.widget.LinearLayout$LayoutParams")

    pill = LinearLayout(context)
    pill.setOrientation(0)
    pill.setGravity(16)
    pill.setPadding(_dp(12), 0, _dp(16), 0)
    pill.setContentDescription(label)

    holder = FrameLayout(context)
    holder.setClipChildren(False)
    holder_lp = Params(_dp(24), _dp(24))
    holder_lp.setMarginEnd(_dp(8))
    pill.addView(holder, holder_lp)

    text_view = owner.text_view(13, False)
    text_view.setText(label)
    text_view.setTextColor(_signed(pal["on_surface"]))
    pill.addView(text_view, Params(-2, -2))

    fallback_bg = None
    morph_attached = False
    try:
        attach_morph = sculpt_method("sculpt.M3eControls", "attachPressMorph")
        if attach_morph is not None:
            m3e.apply_java(getattr(owner, "plugin", None))
            attach_morph.invoke(
                None, pill,
                JInteger(22), JInteger(14), JInteger(22),
                JInteger(int(pal["surface_high"])), JInteger(int(pal["secondary_container"])),
                JBoolean(False),
            )
            morph_attached = True
    except Exception as e:
        _log("loader_pill morph: %s" % e)

    if not morph_attached:
        fallback_bg = GradientDrawable()
        fallback_bg.setStroke(0, 0)
        fallback_bg.setCornerRadius(float(_dp(22)))
        fallback_bg.setColor(_signed(pal["surface_high"]))
        pill.setBackground(fallback_bg)

    try:
        attach_loader = sculpt_method("sculpt.M3eShapes", "attachLoader")
        if attach_loader is not None:
            attach_loader.invoke(None, holder, JInteger(int(pal["primary"])), JInteger(24))
    except Exception as e:
        _log("loader_pill loader: %s" % e)

    if on_click is not None:
        screen.click(pill, on_click)

    state = {"running": False, "morph": morph_attached, "bg": fallback_bg}

    def set_running(running, text=None):
        running = bool(running)
        state["running"] = running
        cur_pal = _m3e_palette(owner)
        fg = cur_pal["on_secondary_container"] if running else cur_pal["on_surface"]
        loader_c = cur_pal["on_secondary_container"] if running else cur_pal["primary"]
        text_view.setTextColor(_signed(fg))
        text_view.setTypeface(owner.bold if running else owner.regular)
        if text is not None:
            text_view.setText(str(text))
            pill.setContentDescription(str(text))
        if state["morph"]:
            try:
                set_state = sculpt_method("sculpt.M3eControls", "setPressMorphState")
                if set_state is not None:
                    set_state.invoke(
                        None, pill,
                        JInteger(int(cur_pal["surface_high"])),
                        JInteger(int(cur_pal["secondary_container"])),
                        JBoolean(running),
                    )
            except Exception:
                pass
        elif state["bg"] is not None:
            state["bg"].setColor(_signed(cur_pal["secondary_container"] if running else cur_pal["surface_high"]))
        try:
            set_run = sculpt_method("sculpt.M3eShapes", "setLoaderRunning")
            if set_run is not None:
                set_run.invoke(None, holder, JBoolean(running))
            set_col = sculpt_method("sculpt.M3eShapes", "setLoaderColor")
            if set_col is not None:
                set_col.invoke(None, holder, JInteger(int(loader_c)))
        except Exception as e:
            _log("loader_pill update: %s" % e)

    if container is not None:
        container.addView(pill, Params(-2, _dp(44)))
    return pill, set_running


def apply_segmented_group(container, look, colors, compact=False, flat=False, playing_index=-1):
    """Styles visible children of a LinearLayout group with M3E segmented cards or flat transparent rows.

    Segmented mode: [20,20,4,4] / [4,4,4,4] / [4,4,20,20] / [20,20,20,20] dp corners, 2dp vertical gap,
    surface_mid tonal fill, zero outlines; playing_index stands out as a 20dp primary_container capsule
    with 4dp vertical margin (cleanly splitting adjacent segments).
    Flat mode: transparent 12dp rows with 4dp vertical gap (playing row stays 20dp primary_container capsule)."""
    if container is None:
        return
    if look is not None and getattr(look, "key", None) != "m3e":
        return
    children = []
    for idx in range(container.getChildCount()):
        try:
            child = container.getChildAt(idx)
        except Exception:
            continue
        if child is not None and child.getVisibility() != 8:
            children.append(child)
    count = len(children)
    if count == 0:
        return
    pal = m3e.tonal_palette(colors)
    surface_mid = int(pal["surface_mid"])
    primary_c = int(pal["primary_container"])
    on_primary_c = int(pal["on_primary_container"])
    on_primary_sub = _signed((on_primary_c & 0x00FFFFFF) | 0xCC000000)
    attach_morph = sculpt_method("sculpt.M3eControls", "attachRowMorph")
    min_h = _dp(60 if compact else 72)

    for i, child in enumerate(children):
        is_playing = (i == playing_index)
        if is_playing:
            top_r, bot_r = 20, 20
            top_m = _dp(4) if i > 0 else 0
            bot_m = _dp(4) if i < count - 1 else 0
        elif flat:
            top_r, bot_r = 12, 12
            top_m = 0
            bot_m = 0 if (i == count - 1 or i + 1 == playing_index) else _dp(4)
        else:
            is_first = (i == 0) or (i - 1 == playing_index)
            is_last = (i == count - 1) or (i + 1 == playing_index)
            top_r = 20 if is_first else 4
            bot_r = 20 if is_last else 4
            top_m = 0
            bot_m = 0 if (i == count - 1 or i + 1 == playing_index) else _dp(2)

        lp = child.getLayoutParams()
        if lp is not None and hasattr(lp, "topMargin"):
            if int(lp.topMargin) != top_m or int(lp.bottomMargin) != bot_m:
                lp.topMargin = top_m
                lp.bottomMargin = bot_m
                child.setLayoutParams(lp)

        cur_min = int(child.getMinimumHeight())
        if cur_min > 0 and cur_min != min_h and cur_min <= _dp(76):
            child.setMinimumHeight(min_h)

        if flat and not is_playing:
            m3e.apply_segmented_bg(child, 0, 1, 0, outer_dp=12, inner_dp=12)
        elif attach_morph is not None and child.isClickable():
            try:
                attach_morph.invoke(
                    None, child,
                    JInteger(top_r), JInteger(bot_r), JInteger(16), JInteger(20),
                    JInteger(surface_mid), JInteger(primary_c), JBoolean(is_playing),
                )
            except Exception:
                _apply_row_radii(child, top_r, bot_r, primary_c if is_playing else surface_mid)
        else:
            _apply_row_radii(child, top_r, bot_r, primary_c if is_playing else surface_mid)

        if is_playing:
            _tint_subtree(child, on_primary_c, on_primary_sub)


def _apply_row_radii(view, top_dp, bot_dp, color):
    """Applies a zero-stroke GradientDrawable with distinct top and bottom corner radii in dp."""
    top_px = float(_dp(top_dp))
    bot_px = float(_dp(bot_dp))
    radii = jarray(jfloat)([top_px, top_px, top_px, top_px, bot_px, bot_px, bot_px, bot_px])
    GradientDrawable = jclass("android.graphics.drawable.GradientDrawable")
    drawable = None
    try:
        existing = view.getBackground()
        if existing is not None and str(existing.getClass().getName()) == "android.graphics.drawable.GradientDrawable":
            drawable = existing.mutate()
    except Exception:
        drawable = None
    if drawable is None:
        drawable = GradientDrawable()
        drawable.setShape(0)
        view.setBackground(drawable)
    drawable.setStroke(0, 0)
    drawable.setColor(_signed(color))
    drawable.setCornerRadii(radii)
