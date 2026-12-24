# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Touches of the whole player: a sideways drag pages between the tabs the way Telegram's chat folders do, the
tab following the finger with the next one coming in beside it; a tap on an empty place closes the lyrics.

A drag may start anywhere except on what is dragged itself: the seek bar, the cover's picture (a swipe on it
changes the song; the bars around it page the tabs), a strip that scrolls sideways, a slider and the queue's drag handles.
The finger is followed in Java (sculpt.Touch, P-208): here is only what it asks where a drag begins and ends."""

from android_utils import run_on_ui_thread
from java import dynamic_proxy, jarray, jclass, jfloat, jint
from java.lang import Boolean as JBoolean, Float as JFloat, Integer as JInteger

from .common import MODE_LYRICS, MODE_PLAYER, PANEL_ACTIVE, _dp, _log, fenced, sculpt_method
from .i18n import tr

# what sculpt.Touch asks; the same numbers stand there
WAKE, SIDE, NEXT, UPRIGHT, TAP, PAGED, FOLDED, RISEN = range(1, 9)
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


class Asked(dynamic_proxy(jclass("android.os.Handler$Callback"))):
    """What sculpt.Touch and sculpt.CoverTouch ask, answered with yes or no; an error is a no."""

    def __init__(self, answer, report):
        super().__init__()
        self.answer = answer
        self.report = report

    def let_go(self):
        """The player closed. Both go: Java may keep this object for good, and through one of them left here it kept the
        whole closed player with its views (P-219)."""
        self.answer = self.report = None

    def handleMessage(self, message):
        answer = self.answer
        if answer is None:
            return False
        try:
            return bool(answer(int(message.what), int(message.arg1), message.obj))
        except Exception as e:
            self.report(e)
            return False


def touch(name, *args):
    """A call to sculpt.Touch; None too when the DEX did not load: a tab then opens by its button only."""
    method = sculpt_method("sculpt.Touch", name)
    return method.invoke(None, *args) if method is not None else None


def views(found):
    return jarray(jclass("android.view.View"))(found)


class TabPager:
    """What sculpt.Touch, which follows the finger, asks: whose drag it is, which tab comes, what to do at its end."""

    def __init__(self, player):
        self.player = player
        self.where = jarray(jint)(2)
        self.neighbor = None  # the tab that comes from the side, under a finger that pages
        self.skip = None  # hashCode of a view the finger's lookup passes over: the tab bar's glass
        self._hit_scan = None
        self._bulletin_cls = None
        self._handle_desc = tr("Перетащить")
        self._dp16 = JFloat(float(_dp(16)))
        self._dp24 = JFloat(float(_dp(24)))
        self._dp4 = JFloat(float(_dp(4)))
        self._view_cls = jclass("android.view.View")
        self._group_cls = jclass("java.lang.Class").forName("android.view.ViewGroup")
        self.asked = Asked(self.answer, lambda e: player.plugin.report("gestures", e))
        slop = jclass("android.view.ViewConfiguration").get(player.context).getScaledTouchSlop()
        touch("attach", player.sheet, player.layout, player.coverView, JInteger(int(slop)), self.asked)
        player.fold.tell()

    def answer(self, what, arg, event):
        player = self.player
        if what == WAKE:
            return player.immersive is not None and player.immersive.touch(event)
        if what == SIDE:
            return self.page(arg, event)
        if what == NEXT:
            self.bring(arg)
        elif what == UPRIGHT:
            return player.fold.upright(self, event)
        elif what == TAP:
            if self.lyrics_open() and self.under(*self.began()) in (None, STOP):
                run_on_ui_thread(lambda: player.plugin.player is player and self.close_lyrics())
        elif what == PAGED:
            self.paged(arg == 1)
        elif what == FOLDED:
            player.fold.folded(arg == 1)
        elif what == RISEN:
            player.fold.risen()
        return True

    @staticmethod
    def began():
        """Where the finger went down, on the screen."""
        x, y = touch("began")
        return float(x), float(y)

    # -- a page

    def page(self, side, event):
        """A drag sideways: whether it is ours. side 1: the finger goes left, the tab on the right comes."""
        player = self.player
        x, y = self.began()
        if self.under(x, y) == DRAG:
            return False  # it started on something dragged by itself: that one moves
        leaving = side < 0 and player.leaving.wanted()
        touch("cancel")
        if leaving:
            player.leaving.begin(event, x)
            return True
        # a page is as wide as the tabs' screens (the pane), not the whole sheet: paged a sheet's width apart, two
        # screens left the sheet's side paddings between them, a strip of the bare player
        width = player.tab_frame()[1]
        line, pill, marks = player.marker()
        self.neighbor = None
        touch("page", views(player.tab_views(player.active_tab)), JBoolean(player.active_tab == PANEL_ACTIVE),
              JFloat(float(width if width > 0 else player.layout.getWidth())), line, pill, jarray(jfloat)(marks))
        self.bring(side)
        return True

    def bring(self, side):
        """The tab from this side is drawn beside the open one; the one from the other side goes away."""
        player = self.player
        was, self.neighbor = self.neighbor, player.dock_neighbor(player.active_tab, side)  # by the panel's order
        if was is not None:
            player.end_peek(was)
        if self.neighbor is not None:
            player.peek(self.neighbor)
            touch("next", views(player.tab_views(self.neighbor)), JBoolean(self.neighbor == PANEL_ACTIVE))

    def paged(self, going):
        """The page stands: on the next tab, or back on the open one."""
        neighbor, self.neighbor = self.neighbor, None
        if neighbor is not None:
            if going:
                self.player.show_tab(neighbor, swiped=True)
            else:
                self.player.end_peek(neighbor)

    def dispose(self):
        touch("detach", self.player.sheet)
        self.asked.let_go()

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

    @staticmethod
    def sideways(view):
        """Backdrop.scrollsSideways: a line of text says it scrolls, but no finger moves it."""
        still = isinstance(view, jclass("android.widget.TextView")) and not isinstance(view, jclass("android.widget.EditText"))
        return not still and (view.canScrollHorizontally(1) or view.canScrollHorizontally(-1))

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
            is_cover = cover is not None and child.equals(cover)
            # the cover is swiped in its place also when a Canvas is seen through it (P-251)
            if not (is_cover and child.getVisibility() == 0 or self.shown(child)) or child.hashCode() == self.skip:
                continue
            left, top, right, bottom = self.bounds(child)
            if not (left <= x < right and top <= y < bottom):
                continue
            name = str(child.getClass().getSimpleName())
            if self.passes(child, name, x, y):
                continue  # the view lets this place through to what is under it
            if ((is_cover and self.on_cover(child, x, y)) or self.sideways(child)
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


def install(sheet_class, floats):
    """Hooks the sheet's touches in Java; without it the tabs open by their buttons and the player closes by its arrow."""
    hook = sculpt_method("sculpt.Touch", "install")
    if hook is None:
        return
    why = str(hook.invoke(None, sheet_class.getDeclaredMethod("dispatchTouchEvent", jclass("android.view.MotionEvent")),
                          sheet_class.getDeclaredMethod("isSwipeDismissArea", floats, floats)))
    if why:
        _log("touch: not hooked (%s)" % why)
