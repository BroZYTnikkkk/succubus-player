# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Touches of the whole player: a sideways drag pages between the tabs the way Telegram's chat folders do, the
tab following the finger with the next one coming in beside it; a tap on an empty place closes the lyrics.

A drag may start anywhere except on what is dragged itself: the seek bar, the cover's picture (a swipe on it
changes the song; the bars around it page the tabs), a strip that scrolls sideways, a slider and the queue's drag handles."""

import time

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jint
from java.lang import Float as JFloat

from .common import MODE_LYRICS, MODE_PLAYER, PANEL_ACTIVE, _dp, fenced, sculpt_method
from .i18n import tr

TAP_MS = 350
SETTLE_MS = 240
COMMIT_SHARE = 0.3  # of the width: past this the next tab comes even without a fling
FLING_PX_S = 1100.0
EDGE_PULL = 0.25  # how far a tab follows the finger where there is no tab beyond
DRAGGED = ("Seek", "Slider")  # class names of what follows a finger sideways by itself
OWN_TOUCHES = ("Seek", "Slider", "Controls", "EditText", "Switch", "CheckBox")
# packages whose views read their own touches without being clickable: LyricFy's lyrics (lyricfy.Pane) seek on a tap on
# a line and pause on a double tap; read as nothing, such a tap also closed the lyrics
OWN_PACKAGES = ("lyricfy.",)
OWN, STOP, DRAG = "own", "stop", "drag"
DRAG_TAG = "succubus_drag"  # a view tagged so takes its own drags and swipes (the mini player)


class Updates(dynamic_proxy(jclass("android.animation.ValueAnimator$AnimatorUpdateListener"))):
    def __init__(self, action):
        super().__init__()
        self.action = action

    def onAnimationUpdate(self, animator, *more):
        action = self.action
        if action is not None:
            action(float(animator.getAnimatedValue()))


class Ends(dynamic_proxy(jclass("android.animation.Animator$AnimatorListener"))):
    """Android also calls each of these with an isReverse flag (the interface's default methods): any extra
    argument is taken, or the call raises inside the animation and takes the whole app down."""

    def __init__(self, action):
        super().__init__()
        self.action = action

    def onAnimationEnd(self, animator, *more):
        action, self.action = self.action, None
        if action is not None:
            action()

    def onAnimationCancel(self, animator, *more):
        pass

    def onAnimationStart(self, animator, *more):
        pass

    def onAnimationRepeat(self, animator, *more):
        pass


class TabPager:
    def __init__(self, player):
        self.player = player
        self.slop = jclass("android.view.ViewConfiguration").get(player.context).getScaledTouchSlop()
        self.where = jarray(jint)(2)
        self.start = None  # (x, y, time) of the touch, while it may still become a drag or a tap
        self.can_drag = False
        self.dragging = False
        self.offset = 0.0
        self.width = 1.0
        self.neighbor = None
        self.last = (0.0, 0.0)  # (x, time) a moment ago, for the speed at the end
        self.speed = 0.0
        self.animator = None
        self.skip = None  # hashCode of a view the finger's lookup passes over: the tab bar's glass
        self._hit_scan = None
        self._bulletin_cls = None
        self._handle_desc = tr("Перетащить")
        self._dp16 = JFloat(float(_dp(16)))
        self._dp24 = JFloat(float(_dp(24)))
        self._dp4 = JFloat(float(_dp(4)))
        self._view_cls = jclass("android.view.View")
        self._group_cls = jclass("java.lang.Class").forName("android.view.ViewGroup")

    # -- touches

    def touch(self, event):
        """Every touch of the sheet before it is handed on. True: the drag took it, the views do not get it."""
        action = event.getActionMasked()
        if action == 2:  # move
            if self.start is None:
                return False
            fold, leaving = self.player.fold, self.player.leaving
            if fold.dragging:
                fold.drag(float(event.getRawY()), event.getEventTime() / 1000.0)
                return True
            if leaving.dragging:
                x = float(event.getRawX())
                leaving.follow(x - self.start[0], x)
                return True
            if self.dragging:
                x = float(event.getRawX())
                now = time.monotonic()
                self.follow(x - self.start[0], x, now)
                return True
            if not self.can_drag:
                return False
            x, y, now = float(event.getRawX()), float(event.getRawY()), time.monotonic()
            x0, y0, _ = self.start
            dx, dy = x - x0, y - y0
            if abs(dy) > self.slop * 1.5 and abs(dy) >= abs(dx):
                self.can_drag = False  # a scroll up or down: not a page any more
                move = fold.wanted(dy, x0, y0, self)
                if move is not None:
                    self.cancel_views(event)
                    fold.begin(y, event.getEventTime() / 1000.0, *move)
                    return True
                return False
            if abs(dx) > self.slop * 1.5 and abs(dx) > 1.5 * abs(dy):
                if self.under(x0, y0) == DRAG:
                    self.can_drag = False  # it started on something dragged by itself: that one moves
                    return False
                if dx > 0 and leaving.wanted():
                    self.cancel_views(event)
                    leaving.begin(x)
                    leaving.follow(dx, x)
                    return True
                self.begin(event, x)
            return self.dragging
        if action == 0:  # down
            if self.animator is not None:
                self.animator.end()  # a new touch while a tab settles: it lands at once
            self.player.fold.stop()
            if self.player.leaving.gone:
                self.start = None
                return True
            self.player.leaving.stop()
            self.start = (float(event.getRawX()), float(event.getRawY()), time.monotonic())
            self.can_drag = True  # what is under the finger is looked up once a drag or a tap needs it
            self.dragging = False
            return False
        if self.start is None:
            return False
        fold, leaving = self.player.fold, self.player.leaving
        if leaving.dragging and action in (1, 3, 5):
            if action == 1:
                x = float(event.getRawX())
                leaving.follow(x - self.start[0], x)
            self.start = None
            leaving.release(cancelled=action != 1)
            return action == 1
        if fold.dragging and action in (1, 3, 5):
            self.start = None
            if action == 1:
                fold.drag(float(event.getRawY()), event.getEventTime() / 1000.0)  # the last move may not have come
            fold.release(cancelled=action != 1)
            return action == 1
        if action == 5 or action == 3:  # a second finger, or taken over
            self.release(cancelled=True)
            return False
        if action == 1:  # up
            x, y, now = float(event.getRawX()), float(event.getRawY()), time.monotonic()
            x0, y0, t0 = self.start
            dx, dy = x - x0, y - y0
            if self.dragging:
                self.follow_speed(x, now)
                self.release()
                return True
            self.start = None
            if (abs(dx) < self.slop and abs(dy) < self.slop and (now - t0) * 1000 < TAP_MS and self.lyrics_open()
                    and self.under(x0, y0) in (None, STOP)):
                run_on_ui_thread(lambda: self.player.plugin.player is self.player and self.close_lyrics())
        return False

    def begin(self, event, x):
        """The touch becomes a page drag: the views under it get a cancel and nothing more of it."""
        self.dragging = True
        # a page is as wide as the tabs' screens (the pane), not the whole sheet: paged a sheet's width apart, two
        # screens left the sheet's side paddings between them, a strip of the bare player
        layout = self.player.layout
        page = self.player.tab_frame()[1]
        self.width = float(max(1, page if page > 0 else layout.getWidth()))
        self.last = (x, time.monotonic())
        self.speed = 0.0
        self.cancel_views(event)

    def cancel_views(self, event):
        cancel = jclass("android.view.MotionEvent").obtain(event)
        cancel.setAction(3)
        self.player.layout.dispatchTouchEvent(cancel)
        cancel.recycle()

    def follow_speed(self, x, now):
        last_x, last_t = self.last
        if now - last_t > 0.004:
            self.speed = 0.6 * self.speed + 0.4 * (x - last_x) / (now - last_t)
            self.last = (x, now)

    def follow(self, offset, x, now):
        self.follow_speed(x, now)
        player = self.player
        side = 1 if offset < 0 else -1  # the finger goes left: the tab on the right comes
        target = player.dock_neighbor(player.active_tab, side)  # by the panel's order (Settings → the bottom panel)
        if target is None:
            offset *= EDGE_PULL
        if target != self.neighbor:
            if self.neighbor is not None:
                player.shift_tab(self.neighbor, 0.0)
                player.end_peek(self.neighbor)
            self.neighbor = target
            if target is not None:
                player.peek(target)
        self.place(offset)

    def place(self, offset):
        self.offset = offset
        player = self.player
        player.shift_tab(player.active_tab, offset)
        if self.neighbor is not None:
            side = 1 if player.dock_pos(self.neighbor) > player.dock_pos(player.active_tab) else -1
            player.shift_tab(self.neighbor, offset + side * self.width)
        player.move_indicator(-offset / self.width)

    def release(self, cancelled=False):
        self.start = None
        if not self.dragging:
            return
        self.dragging = False
        neighbor = self.neighbor
        side = 0 if neighbor is None else (1 if self.player.dock_pos(neighbor) > self.player.dock_pos(self.player.active_tab) else -1)
        # side 1: the finger went left, offset and speed are negative while the next tab comes
        going = (not cancelled and neighbor is not None
                 and (abs(self.offset) > self.width * COMMIT_SHARE or -side * self.speed > FLING_PX_S)
                 and not side * self.speed > FLING_PX_S)  # flung back the other way
        self.settle(self.offset, -side * self.width if going else 0.0, going)

    def settle(self, begin, end, going):
        player = self.player
        animator = jclass("android.animation.ValueAnimator").ofFloat(0.0, 1.0)
        share = min(1.0, abs(end - begin) / self.width)
        animator.setDuration(int(max(90, SETTLE_MS * share)))
        animator.setInterpolator(jclass("android.view.animation.DecelerateInterpolator")(1.6))
        updates = Updates(lambda t: self.place(begin + (end - begin) * t))
        animator.addUpdateListener(updates)
        self.animator = animator

        def done():
            if self.animator is not animator:
                return
            self.animator = None
            updates.action = None
            neighbor, self.neighbor = self.neighbor, None
            player.shift_tab(player.active_tab, 0.0)
            player.move_indicator(0.0)
            if neighbor is not None:
                player.shift_tab(neighbor, 0.0)
                if going:
                    player.show_tab(neighbor, swiped=True)
                else:
                    player.end_peek(neighbor)

        animator.addListener(Ends(lambda: player.guarded_menu(done)))
        animator.start()

    def dispose(self):
        if self.animator is not None:
            self.animator.end()
        self.animator = None

    # -- the lyrics

    def lyrics_open(self):
        player = self.player
        return (player.active_tab == PANEL_ACTIVE and player.mode() == MODE_LYRICS
                and not (player.library_visible() or player.queue_visible()))

    def close_lyrics(self):
        if self.lyrics_open():
            self.player.set_mode(MODE_PLAYER)

    # -- what is under the finger

    def bounds(self, view):
        view.getLocationOnScreen(self.where)
        x, y = self.where[0], self.where[1]
        return x, y, x + view.getWidth(), y + view.getHeight()

    @staticmethod
    def shown(view):
        return view.getVisibility() == 0 and view.getAlpha() > 0.01 and view.getTransitionAlpha() > 0.01

    def under(self, x, y):
        """DRAG when the finger is on something dragged by itself; OWN when on something that takes the touch;
        STOP when only on a tab's screen that keeps the player under it from being pressed; None when on nothing."""
        player = self.player
        layout = player.layout
        if layout is None or not self.shown(layout):
            return OWN
        if self.on_notice(x, y):
            return DRAG
        over_player = not (player.library_visible() or player.queue_visible())
        cover = player.coverView if over_player and player.mode() != MODE_LYRICS else None
        hit_scan = self._hit_scan
        if hit_scan is None:
            hit_scan = self._hit_scan = sculpt_method("sculpt.Backdrop", "hitScan") or False
        if hit_scan:
            roots = [screen.root for _, screen in player.stacks() if screen is not None]
            if player.queue_screen is not None:
                roots.append(player.queue_screen.root)
            code = int(hit_scan.invoke(
                None, layout, JFloat(float(x)), JFloat(float(y)),
                jarray(self._view_cls)(roots), cover, self._handle_desc,
                self._dp16, self._dp24, self._dp4))
            return (None, OWN, STOP, DRAG)[code]
        catchers = {screen.root.hashCode() for _, screen in player.stacks() if screen is not None}
        if player.queue_screen is not None:
            catchers.add(player.queue_screen.root.hashCode())
        # the tab bar's live glass lies over the whole player and takes no touch; its view is of the plugin's own DEX,
        # which Python cannot hold: looked into, it read as "something unknown takes this", and a swipe on the cover or
        # the seek bar paged the tabs
        holder = getattr(getattr(player, "backdrop", None), "holder", None)
        self.skip = holder.hashCode() if holder is not None else None
        return self.scan(layout, x, y, self._group_cls, catchers, cover, self._handle_desc)

    def on_notice(self, x, y):
        """Whether the finger is on the client's notice ("added to favorites" and the like): it lies over the player
        in the sheet, outside the layout the lookup scans, and is swiped away sideways by itself (BroNik 2026-12-13:
        such a swipe paged the tabs instead)."""
        try:
            cls = self._bulletin_cls
            if cls is None:
                cls = self._bulletin_cls = jclass("org.telegram.ui.Components.Bulletin")
            notice = cls.getVisibleBulletin()
            view = notice.getLayout() if notice is not None else None
            if view is None or not view.isAttachedToWindow() or not self.shown(view):
                return False
            left, top, right, bottom = self.bounds(view)
            return left <= x < right and top <= y < bottom
        except Exception:
            return False

    def on_cover(self, view, x, y):
        """Whether the finger is on the cover's picture itself: the cover view spans the bars around it too, but
        takes a swipe only on the picture (PlayerCoverView.dispatchTouchEvent); around it a drag pages the tabs."""
        try:
            left, top, _, _ = self.bounds(view)
            rect = view.getCoverRect()
            if rect is not None and rect.width() > 0:
                return rect.left <= x - left < rect.right and rect.top <= y - top < rect.bottom
        except Exception:
            pass
        try:
            # a client without getCoverRect: the cover's square as the player lays it out
            player = self.player
            f = player.plugin.layout_fields
            left, top, _, _ = self.bounds(player.layout)
            cover_left, cover_top = f.float(player.layout, "coverLeft"), f.float(player.layout, "coverTop")
            size = f.float(player.layout, "coverSize")
            if size > 0:
                return cover_left <= x - left < cover_left + size and cover_top <= y - top < cover_top + size
        except Exception:
            pass
        return True

    def passes(self, view, name, x, y):
        """Views of exteraGram 13.2 larger than what they take: the seek bar takes a touch only near its line
        (WavySeekBar.onTouchEvent, 24 dp either way of a line 16 dp above its bottom), the row of buttons only on a
        button (PlayerControlsView.hitTest, 4 dp around each). Elsewhere a tap there is on empty space and closes
        the lyrics (BroNik 2026-12-11)."""
        try:
            if name == "WavySeekBar":
                _, top, _, bottom = self.bounds(view)
                return abs(y - (bottom - _dp(16))) > _dp(24)
            if name == "PlayerControlsView":
                field = getattr(self, "button_rects", None)
                if field is None:
                    field = self.button_rects = view.getClass().getDeclaredField("buttonRects")
                    field.setAccessible(True)
                left, _, _, _ = self.bounds(view)
                slop = _dp(4)
                return not any(r.left - slop <= x - left <= r.right + slop for r in field.get(view))
        except Exception:
            pass
        return False

    def scan(self, view, x, y, group, catchers, cover, handle):
        """A view that does nothing with a touch lets it through to the ones under it, the way Android hands it on."""
        if not group.isInstance(view):
            return None
        unknown = False
        inner = fenced(view)
        for i in range(view.getChildCount() - 1, -1, -1):
            try:
                child = inner if inner is not None else view.getChildAt(i)
            except TypeError:
                # a view of a previous build (the plugin's glass, a module's pane after an update without restarting
                # the app): its class has this build's name but not its loader, and Python cannot hold it
                unknown = True
                continue
            if not self.shown(child) or child.hashCode() == self.skip:
                continue
            left, top, right, bottom = self.bounds(child)
            if not (left <= x < right and top <= y < bottom):
                continue
            name = str(child.getClass().getSimpleName())
            if self.passes(child, name, x, y):
                continue  # the view lets this place through to what is under it
            if ((cover is not None and child.equals(cover) and self.on_cover(child, x, y)) or child.canScrollHorizontally(1) or child.canScrollHorizontally(-1)
                    or any(part in name for part in DRAGGED) or str(child.getContentDescription() or "") == handle
                    or str(child.getTag() or "") == DRAG_TAG):
                return DRAG
            if str(child.getClass().getName()).startswith(OWN_PACKAGES):
                return OWN
            inside = self.scan(child, x, y, group, catchers, cover, handle)
            if inside == DRAG:
                return DRAG
            if child.hashCode() in catchers:
                return inside or STOP  # it takes every touch: nothing under it gets one
            if inside is not None:
                return inside
            if child.isClickable() or child.isLongClickable() or any(part in name for part in OWN_TOUCHES):
                return OWN
        # nothing here took it, but a view Python cannot hold may lie under the finger: a tap then closes nothing
        return OWN if unknown else None
