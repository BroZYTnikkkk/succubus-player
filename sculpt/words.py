# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Song-change word transitions for the big player, delegating all per-frame animation to sculpt.Words (Java).

Coordinates titleView, artistView (ClippingTextViewSwitcher inner TextViews), player.album, quality pill, and
headerSubtitle so they move together in one staggered wave after bindMessage without fighting applyTransitions.
"""

import time

from java import jclass
from java.lang import Float as JFloat, Integer as JInteger

from .common import MEDIA_CONTROLLER, PANEL_ACTIVE, _dp, _log, sculpt_method

# DESIGN: visual tuning constants (BroNik / Claude can adjust on the phone)
SHIFT_DP = 12.0   # horizontal slip distance in the direction of the song change
BLUR_DP = 3.5     # peak defocus blur radius on Android 12+ (0 when power.cut_motion)
LEAVE_STAGGER_MS = 15  # the same on the way out with a swiped cover
STAGGER_MS = 35   # delay between title, artist, album, and quality pill
RECENT_S = 0.6    # window in which a late-probed quality pill inherits the swipe direction

FLAG_NO_SHIFT = 1
FLAG_REQUEST_LAYOUT = 2
FLAG_HIDE_IF_EMPTY = 4


def _method(name):
    return sculpt_method("sculpt.Words", name)


def animators_enabled():
    try:
        return bool(jclass("android.animation.ValueAnimator").areAnimatorsEnabled())
    except Exception:
        return True


def finish():
    """Cancel any running word animation and snap every view to its clean final state."""
    method = _method("finish")
    if method is None:
        return
    try:
        method.invoke(None)
    except Exception as e:
        _log("words.finish: %s" % e)


def release():
    """Finish animations and release all static view references in Words."""
    method = _method("release")
    if method is None:
        finish()
        return
    try:
        method.invoke(None)
    except Exception as e:
        _log("words.release: %s" % e)


def _blur_px(plugin):
    if getattr(getattr(plugin, "power", None), "cut_motion", False):  # cut_blur sets it too
        return 0.0
    return float(_dp(BLUR_DP))


def _shift_px():
    return float(_dp(SHIFT_DP))


def _text_of(view):
    if view is None:
        return ""
    try:
        text = view.getText()
        return "" if text is None else str(text)
    except Exception:
        return ""


def _switcher_text(switcher):
    if switcher is None:
        return ""
    try:
        return _text_of(switcher.getTextView())
    except Exception:
        return ""


def _direction(plugin, player, sheet):
    try:
        pending = plugin.sheet_fields.int(sheet, "pendingDirection")
    except Exception:
        pending = 0
    if pending != 0:
        return 1 if pending > 0 else -1
    landing = getattr(player, "landing", 0)
    if landing:
        return 1 if landing > 0 else -1
    if getattr(plugin, "song_ended", False):
        return 1
    return 0


def leave(plugin, player, direction, coming):
    """A swipe of the cover was let go: the old words go with the covers, not after them. The song changes only once
    the cover has landed, and after_bind then brings the new words in. coming: the song that will play, or None."""
    if player.active_tab != PANEL_ACTIVE or not animators_enabled():
        return
    method = _method("leave")
    if method is None:
        return
    finish()
    title, artist = player.titleView.getTextView(), player.artistView.getTextView()
    views = []
    if coming is None or str(coming.getMusicTitle() or "") != _text_of(title):
        views.append(title)
    # what stays the same does not move; without the coming song only the title is sure to change
    if coming is not None and str(coming.getMusicAuthor() or "") != _text_of(artist):
        views.append(artist)
        if player.album is not None and player.album.getVisibility() == 0 and _text_of(player.album):
            views.append(player.album)
    quality = getattr(player, "quality", None)
    if coming is not None and quality is not None and quality.leaves_for(coming):
        views.append(quality.view)
    shift, blur = JFloat(_shift_px()), JFloat(_blur_px(plugin))
    for slot, view in enumerate(views):
        method.invoke(None, view, JInteger(direction), shift, blur, JInteger(slot * LEAVE_STAGGER_MS))


def before_bind(plugin, sheet, animated, playing=None, last=None):
    """Snapshot old texts and direction before MusicPlayerSheet.bindMessage overwrites them."""
    plugin._words_pending = None
    plugin._suppress_switcher = False
    if not animated:
        return
    player = plugin.player
    if player is None or player.sheet != sheet:
        return
    if _method("begin") is None or not animators_enabled():
        return
    try:
        if playing is None:
            playing = jclass(MEDIA_CONTROLLER).getInstance().getPlayingMessageObject()
        if last is None:
            last = plugin.sheet_fields.get(sheet, "lastMessageObject")
    except Exception:
        return
    if playing is None or last is None or playing == last:
        return

    # Snap any in-flight animation first so old_* reflects the real previous song cleanly.
    finish()
    if player.active_tab != PANEL_ACTIVE:
        # a tab covers these words: nobody would see them move. The client's own clip animation would end by hiding
        # its old TextView (GONE), a layout of the whole player; without it the new words go in at once.
        plugin._suppress_switcher = True
        return

    direction = _direction(plugin, player, sheet)
    album_view = player.album
    album_old = _text_of(album_view) if (album_view is not None and album_view.getVisibility() == 0) else ""
    quality = getattr(player, "quality", None)
    q_view = quality.view if quality is not None else None
    pill_old = _text_of(q_view) if (q_view is not None and q_view.getVisibility() == 0) else ""
    sub_view = player.headerSubtitle
    sub_old = _text_of(sub_view) if (sub_view is not None and sub_view.getVisibility() == 0) else ""

    plugin._words_pending = {
        "sheet": sheet,
        "direction": direction,
        "old": {
            "title": _switcher_text(player.titleView),
            "artist": _switcher_text(player.artistView),
            "album": album_old,
            "pill": pill_old,
            "header_sub": sub_old,
        },
        "pill_set": False,
        "pill_new": "",
    }
    plugin._suppress_switcher = True


def moving(player):
    """The words may still be on their way: the client binds the same song again right after the change."""
    last = getattr(player, "_words_last", None)
    return last is not None and time.monotonic() - last[1] <= RECENT_S


def capture_pill(plugin, new_text):
    """Called by QualityPill.show during bindMessage so the pill joins the staggered wave."""
    state = getattr(plugin, "_words_pending", None)
    if state is None:
        return False
    state["pill_set"] = True
    state["pill_new"] = new_text or ""
    return True


def set_text(view, text):
    """New words that change nothing but the view itself (sculpt.Words.setText)."""
    quietly = _method("setText")
    if quietly is None:
        view.setText(text)
    else:
        quietly.invoke(None, view, text)


def after_bind(plugin, sheet, new_album):
    """Kick off the single Java Choreographer wave for every view whose text actually changed."""
    plugin._suppress_switcher = False
    state = getattr(plugin, "_words_pending", None)
    plugin._words_pending = None
    if state is None or state["sheet"] != sheet:
        return False
    player = plugin.player
    if player is None or player.sheet != sheet:
        return False

    begin = _method("begin")
    add_switcher = _method("addSwitcher")
    add_text = _method("addText")
    go = _method("go")
    if begin is None or add_switcher is None or add_text is None or go is None:
        return False

    direction = state["direction"]
    old = state["old"]
    player._words_last = (direction, time.monotonic())
    player.album_checked = time.monotonic()  # prevent DrawHook from overwriting album mid-animation

    begin.invoke(None, JInteger(direction), JFloat(_shift_px()), JFloat(_blur_px(plugin)))
    slot = 0

    # 1. Title (ClippingTextViewSwitcher inner TextViews)
    if player.titleView is not None:
        new_title = _switcher_text(player.titleView)
        if old["title"] != new_title:
            add_switcher.invoke(None, player.titleView.getTextView(), player.titleView.getNextTextView(),
                                old["title"], JInteger(slot * STAGGER_MS))
            slot += 1

    # 2. Artist (ClippingTextViewSwitcher inner TextViews)
    if player.artistView is not None:
        new_artist = _switcher_text(player.artistView)
        if old["artist"] != new_artist:
            add_switcher.invoke(None, player.artistView.getTextView(), player.artistView.getNextTextView(),
                                old["artist"], JInteger(slot * STAGGER_MS))
            slot += 1

    # 3. Album (single TextView)
    if player.album is not None:
        album_visible = (player.style.shows_album and player.album.getVisibility() == 0
                         and float(player.album.getAlpha()) > 0.02)
        if album_visible and old["album"] != new_album:
            add_text.invoke(None, player.album, old["album"], new_album, JInteger(slot * STAGGER_MS), JInteger(0))
            slot += 1
        elif _text_of(player.album) != new_album:
            set_text(player.album, new_album)

    # 4. Quality pill (single TextView, only when updated synchronously during bindMessage)
    quality = getattr(player, "quality", None)
    if state["pill_set"] and quality is not None and quality.view is not None:
        q_view = quality.view
        new_pill = state["pill_new"]
        pill_visible = not quality.faded and quality.where() != 0
        if pill_visible and old["pill"] != new_pill:
            if new_pill or old["pill"]:
                q_view.setVisibility(0)
            add_text.invoke(None, q_view, old["pill"], new_pill, JInteger(slot * STAGGER_MS),
                            JInteger(FLAG_REQUEST_LAYOUT | FLAG_HIDE_IF_EMPTY))
            slot += 1
        else:
            if not new_pill:
                quality.hide()
            else:
                q_view.setText(new_pill)
                q_view.setVisibility(4 if quality.faded else 0)
                quality.resize()

    # 5. Header subtitle (e.g. "3 из 93", modest fade-only when it changes)
    sub_view = player.headerSubtitle
    if sub_view is not None and sub_view.getVisibility() == 0:
        new_sub = _text_of(sub_view)
        if old["header_sub"] != new_sub:
            add_text.invoke(None, sub_view, old["header_sub"], new_sub, JInteger(0), JInteger(FLAG_NO_SHIFT))

    go.invoke(None)
    return True


def animate_pill(plugin, player, view, old_text, new_text, faded):
    """Gentle transition when the quality pill updates asynchronously (after file probe)."""
    if view is None or faded or player.active_tab != PANEL_ACTIVE or not animators_enabled():
        return False  # the same words go to Java too: the old ones may be leaving for a pill with nothing to say
    pill = _method("pill")
    if pill is None:
        return False
    direction = 0
    if not old_text:
        last = getattr(player, "_words_last", None)
        if last is not None and time.monotonic() - last[1] <= RECENT_S:
            direction = last[0]
    pill.invoke(None, view, old_text, new_text, JInteger(direction),
                JFloat(_shift_px() if direction else 0.0), JFloat(_blur_px(plugin)),
                JInteger(FLAG_REQUEST_LAYOUT | FLAG_HIDE_IF_EMPTY))
    return True


def animate_album_late(plugin, player, old_text, new_text):
    """Gentle fade when a song's album tag arrives after bindMessage (via DrawHook)."""
    if (player.album is None or player.active_tab != PANEL_ACTIVE or not player.style.shows_album or player.album.getVisibility() != 0
            or float(player.album.getAlpha()) < 0.05 or old_text == new_text or not animators_enabled()):
        return False
    pill = _method("pill")
    if pill is None:
        return False
    pill.invoke(None, player.album, old_text, new_text, JInteger(0),
                JFloat(0.0), JFloat(_blur_px(plugin)), JInteger(0))
    return True
