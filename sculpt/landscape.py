# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
"""Landscape geometry for the two-pane player, compact dock, floating cards and sheets.

Pure functions of sizes and insets so every layout number can be checked without a phone. Pass dp=_dp in the app;
leave dp=None to work directly in dp.
"""

DOCK_H = 48.0  # compact bottom dock height in landscape (dp); icons only, no labels
HEADER_H = 44.0  # compact top header height in landscape (dp); fits 40 dp buttons and 2-line title
FLOAT_MAX = 480.0  # max width (dp) for mini player, selection bar, bottom sheets, cards and song info
COVER_SIDE = 20.0  # min horizontal gutter around the cover in the left stage pane (dp)
COVER_PAD = 8.0  # min top/bottom margin around the cover block in the left stage pane (dp)
STRIP_H = (24.0, 44.0)  # the least and the most room for the visualizer's bars between the lyrics and the dock (dp)
PILL_H = 24.0  # quality pill height (dp)
PILL_GAP = 4.0  # gap between the quality pill and the title under it (dp)
BARS_EDGE = 4.0  # what the visualizer's bars keep from the top of the player and from the dock (dp)
BARS_SHARE = 0.15  # of the height between them: the most that each row of bars takes from the cover
PANE_MIN_INNER = 288.0  # inner width kept for 6-8 buttons in a narrow right pane (dp, e.g. 640x360)
PANE_MIN_MARGIN = 12.0  # smallest side gutter in a narrow right pane (dp)


def _scale(dp=None):
    return dp if dp is not None else (lambda value: int(round(float(value))))


def side_margin(pane_width, wanted_dp, dp=None):
    """Horizontal gutter inside the right controls pane: keeps the style's margin unless the pane is narrow."""
    d = _scale(dp)
    wanted = d(wanted_dp)
    room = max(d(PANE_MIN_MARGIN), (int(pane_width) - d(PANE_MIN_INNER)) // 2)
    return max(d(PANE_MIN_MARGIN), min(wanted, room))


def lying(metrics):
    """The screen lies on its side, by its DisplayMetrics. Widths in dp do not tell: with a small display size (Android
    settings) a phone held upright is wider than 480 dp too, and the upright layouts must stay as they are."""
    return int(metrics.widthPixels) > int(metrics.heightPixels)


def dock_geometry(layout_width, content_left, content_width, usable_height, sheet_pad=0, dp=None):
    """Where the compact landscape dock sits: tabs between safe insets, divider and frost glass edge to edge."""
    d = _scale(dp)
    panel_h = d(DOCK_H)
    panel_top = int(usable_height) - panel_h
    bar_left = int(sheet_pad)
    bar_width = max(0, int(layout_width) - 2 * bar_left)
    return {
        "panel_top": panel_top,
        "panel_h": panel_h,
        "dock_left": int(content_left),
        "dock_width": max(0, int(content_width)),
        "bar_left": bar_left,
        "bar_width": bar_width,
    }


def float_span(content_left, content_width, side_dp, landscape, dp=None):
    """(left, width) for the mini player and selection bar: full width in portrait, <= 480 dp centered in landscape."""
    d = _scale(dp)
    side = d(side_dp)
    avail = max(0, int(content_width) - 2 * side)
    if not landscape:
        return int(content_left) + side, avail
    width = min(avail, d(FLOAT_MAX))
    return int(content_left) + (int(content_width) - width) // 2, width


def sheet_width(avail_width, margin_dp=0.0, cap_dp=FLOAT_MAX, dp=None):
    """Clamped width for dialogs, centered cards and bottom sheets (at most cap_dp)."""
    d = _scale(dp)
    room = max(0, int(avail_width) - 2 * d(margin_dp))
    return min(d(cap_dp), room) if room > 0 else d(cap_dp)


def player_geometry(content_top, usable_height, stage_left, stage_width, pane_left, pane_width, *,
                    shows_album=True, tools_above_seek=False, inline_times=False,
                    has_tool_labels=False, pill=False, bars=(0, 0), dp=None):
    """Two-pane landscape layout for all 8 player designs.

    Left pane (stage): square cover between header and dock, with room over and under it for the visualizer's bars
    (bars: the heights wanted, px). Those over it rise beside the header, whose title stands in the screen's middle.
    Right pane: the quality pill (pill: it stands over the title), title, artist, optional album, seek bar with
    times, transport row and action row in the design's portrait order, vertically centered. When height is tight
    (360 dp), gaps shrink first, then the album line and the tools' names hide; a pill that does not fit even then
    goes to the cover's corner ("pill": False). The controls always stay.
    """
    d = _scale(dp)
    header_h = d(HEADER_H)
    header_bottom = int(content_top) + header_h
    panel_h = d(DOCK_H)
    panel_top = int(usable_height) - panel_h
    free = max(0, panel_top - header_bottom)

    # Left stage: square cover and the bars' room, centered in the stage pane.
    bars_top = int(content_top) + d(BARS_EDGE)
    bars_bottom = panel_top - d(BARS_EDGE)
    most = int(max(0, bars_bottom - bars_top) * BARS_SHARE)
    ceiling = max(header_bottom + d(COVER_PAD), bars_top + min(most, int(bars[0])))
    floor = min(panel_top - d(COVER_PAD), bars_bottom - min(most, int(bars[1])))
    max_cover_w = max(0, int(stage_width) - 2 * d(COVER_SIDE))
    cover_size = float(max(0, min(max_cover_w, floor - ceiling)))
    cover_left = float(stage_left) + (int(stage_width) - cover_size) / 2.0
    cover_top = ceiling + max(0.0, floor - ceiling - cover_size) / 2.0

    # Right pane: control blocks and adaptive vertical gaps.
    text_no_album = d(56)   # TITLE_H (28) + ARTIST_OFFSET (28)
    text_with_album = d(76) # TEXT_BLOCK (54 + 22)
    times_h = d(18)
    transport_h = d(72)
    button_h = d(40)
    label_extra = d(8)      # Succubus tool label overhang below 40 dp button
    pad_top_min = d(2)
    pad_bot_min = d(4)
    pad_min = pad_top_min + pad_bot_min

    def spec(with_album, with_labels):
        text_h = text_with_album if with_album else text_no_album
        tool_h = button_h + (label_extra if with_labels else 0)
        if not tools_above_seek:
            fixed = text_h + times_h + transport_h + tool_h
            bounds = ((d(8), d(16)), (d(8), d(12)), (d(2), d(10)), (d(2), d(10)))
        elif inline_times:
            fixed = text_h + button_h + transport_h
            bounds = ((d(2), d(10)), (d(16), d(22)), (d(12), d(20)))
        else:
            fixed = text_h + button_h + times_h + transport_h
            bounds = ((d(2), d(10)), (d(12), d(18)), (d(8), d(10)), (d(2), d(10)))
        min_gaps = sum(lo for lo, _ in bounds)
        return text_h, tool_h, fixed, bounds, min_gaps

    # what fits, tried from everything to the bare controls: the pill, the album line and the tools' names go in turn
    album, labels = bool(shows_album), bool(has_tool_labels)
    above = d(PILL_H + PILL_GAP) if pill else 0
    tries = [(above, album, labels), (above, False, labels), (above, False, False)] if above else []
    tries += [(0, album, labels), (0, False, labels), (0, False, False)]
    for pill_room, show_album, show_tool_labels in tries:
        text_h, tool_h, fixed, bounds, min_gaps = spec(show_album, show_tool_labels)
        if free - pill_room >= fixed + min_gaps + pad_min:
            break
    free -= pill_room

    max_gaps = sum(hi for _, hi in bounds)
    room = max(0, free - pad_min - fixed)
    span = max(1, max_gaps - min_gaps)
    ratio = max(0.0, min(1.0, (room - min_gaps) / float(span)))
    gaps = [int(round(lo + ratio * (hi - lo))) for lo, hi in bounds]

    stack_h = fixed + sum(gaps)
    slack = free - stack_h
    if slack >= pad_min:
        title_top = header_bottom + pill_room + pad_top_min + (slack - pad_min) // 2
    else:
        title_top = header_bottom + pill_room + max(0, slack // 2)

    if not tools_above_seek:
        g_seek, g_times, g_trans, g_tools = gaps
        line_center = title_top + text_h + g_seek
        times_top = line_center + g_times
        transport_top = times_top + times_h + g_trans
        toolbar_top = transport_top + transport_h + g_tools
        controls_bottom = toolbar_top + tool_h
    elif inline_times:
        g_tools, g_seek, g_trans = gaps
        toolbar_top = title_top + text_h + g_tools
        line_center = toolbar_top + button_h + g_seek
        times_top = line_center - d(9)
        transport_top = line_center + g_trans
        controls_bottom = transport_top + transport_h
    else:
        g_tools, g_seek, g_times, g_trans = gaps
        toolbar_top = title_top + text_h + g_tools
        line_center = toolbar_top + button_h + g_seek
        times_top = line_center + g_times
        transport_top = times_top + times_h + g_trans
        controls_bottom = transport_top + transport_h

    return {
        "header_h": header_h,
        "header_bottom": header_bottom,
        "panel_h": panel_h,
        "panel_top": panel_top,
        "stage_top": header_bottom + d(4),
        "stage_bottom": panel_top - d(4),
        "cover_size": cover_size,
        "cover_left": cover_left,
        "cover_top": cover_top,
        "bars_top": bars_top,
        "bars_bottom": bars_bottom,
        "strip_h": max(d(STRIP_H[0]), min(d(STRIP_H[1]), (bars_bottom - bars_top) // 10)),
        "pill": bool(pill_room),
        "title_top": int(title_top),
        "text_h": int(text_h),
        "line_center": int(line_center),
        "times_top": int(times_top),
        "transport_top": int(transport_top),
        "toolbar_top": int(toolbar_top),
        "tool_h": int(tool_h),
        "controls_bottom": int(controls_bottom),
        "show_album": show_album,
        "show_tool_labels": show_tool_labels,
    }
