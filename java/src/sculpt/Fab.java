// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.ValueAnimator;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Outline;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PathMeasure;
import android.graphics.RectF;
import android.os.SystemClock;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.view.ViewTreeObserver;
import android.view.animation.PathInterpolator;
import android.widget.FrameLayout;

import de.robv.android.xposed.XC_MethodHook;
import de.robv.android.xposed.XposedBridge;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.Set;
import java.util.WeakHashMap;

import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.BackupImageView;

/**
 * The closed player as a floating button on the chat list (P-166). While a song is on, Telegram's bar over the chats
 * shows it and the button is not here; once the bar is closed the song waits in the button. It stands by the client's
 * own button or under it, level with the bottom tabs, and leaves with it: while the list scrolls down, in the search.
 * A tap brings the song back and opens the player out of the button, a long press opens a menu.
 * Everything runs on the UI thread; the chat list's fields are read when the client itself moves its button.
 */
public final class Fab extends FrameLayout {
    // where it stands; the numbers are kept in the settings ("chat_fab")
    private static final int OFF = 0, CORNER = 1, BESIDE = 2, UNDER = 3, INSTEAD = 4;
    private static final int ROUND = 0, SOFT = 1, NATIVE = 2;  // "chat_fab_style"
    private static final float GAP = 12f, AWAY = 10000f;
    private static final long LOOK_MS = 150, ROLL_MS = 6000;  // a thrown list may still roll when the player is closed

    private static final Set<Fab> ALL = Collections.newSetFromMap(new WeakHashMap<Fab, Boolean>());
    private static final List<XC_MethodHook.Unhook> HOOKS = new ArrayList<>();
    private static Class<?> listClass;
    private static Field nativeField, additional, onlySelect, folder, community, preview, searching, scrolled, barOwner;
    private static Method offsets, scrollAway, scrollState;
    private static Field pages, pageList;
    private static int place, style;
    private static boolean ring = true;
    private static Runnable back, dress, open, picture, menu;
    private static boolean waits;  // a closed song is kept
    private static float played;
    private static WeakReference<Fab> asking = new WeakReference<>(null);
    private static long openedAt;

    private final WeakReference<Object> list;
    private final BackupImageView cover;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path(), part = new Path();
    private final PathMeasure measure = new PathMeasure();
    private final RectF box = new RectF();
    private final float density;
    private int seenSong = -1;
    private static int songs;  // grows with every closed song
    private WeakReference<View> tabs = new WeakReference<>(null);
    private long looked = System.nanoTime() - 2000000000L;
    private ValueAnimator hereRun, upRun, pressRun;
    private boolean here, up;  // the player is closed, its song waits; the list lets its buttons be seen
    private float hereNow, upNow, press;
    private final WeakReference<FrameLayout> home;  // the chat list's own view, where the client's button is
    private final int[] spot = new int[2];
    private int aside;  // how far the list's page is from its place, when the button stands over the pages
    private boolean gone;  // the list's page is not there at all

    /** Level with the tabs the button stands over the pages, so it has to follow its own. */
    private final ViewTreeObserver.OnPreDrawListener follow = new ViewTreeObserver.OnPreDrawListener() {
        @Override
        public boolean onPreDraw() {
            FrameLayout own = home.get();
            if (own != null && getParent() instanceof View && getParent() != own && hereNow > 0f) {
                own.getLocationInWindow(spot);
                int x = spot[0];
                ((View) getParent()).getLocationInWindow(spot);
                boolean away = !own.isShown();
                if (x - spot[0] != aside || away != gone) {
                    aside = x - spot[0];
                    gone = away;
                    put();
                }
            }
            return true;
        }
    };

    private Fab(Context context, Object list, FrameLayout home) {
        super(context);
        this.home = new WeakReference<>(home);
        this.list = new WeakReference<>(list);
        density = getResources().getDisplayMetrics().density;
        setWillNotDraw(false);
        cover = new BackupImageView(context);
        addView(cover, new LayoutParams(LayoutParams.MATCH_PARENT, LayoutParams.MATCH_PARENT));
        setOutlineProvider(new ViewOutlineProvider() {
            @Override
            public void getOutline(View view, Outline outline) {
                outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), radius());
                outline.setAlpha(1f);
            }
        });
        setVisibility(GONE);
        setOnClickListener(new OnClickListener() {
            @Override
            public void onClick(View view) {
                tap();
            }
        });
        setOnLongClickListener(new OnLongClickListener() {
            @Override
            public boolean onLongClick(View view) {
                if (menu == null) {
                    return false;
                }
                asking = new WeakReference<>(Fab.this);
                menu.run();
                return true;
            }
        });
    }

    // -- in and out

    /** lists: DialogsActivity; bar: FragmentContextView. "" when the hooks went in, else why not. */
    public static String install(Class<?> lists, Class<?> bar) {
        uninstall();
        try {
            listClass = lists;
            nativeField = field(lists, "floatingButton3");
            additional = field(lists, "additionalFloatingTranslation");
            onlySelect = field(lists, "onlySelect");
            folder = field(lists, "folderId");
            searching = field(lists, "searching");
            scrolled = field(lists, "floatingButtonHidden");
            barOwner = field(bar, "fragment");
            community = maybe(lists, "communityId");
            preview = maybe(lists, "inPreviewMode");
            offsets = lists.getDeclaredMethod("updateFloatingButtonOffset");
            offsets.setAccessible(true);
            try {
                scrollAway = lists.getDeclaredMethod("hideFloatingButton", boolean.class);
                scrollAway.setAccessible(true);
                pages = field(lists, "viewPages");
                pageList = field(pages.getType().getComponentType(), "listView");
                scrollState = pageList.getType().getMethod("getScrollState");
            } catch (NoSuchMethodException | NoSuchFieldException e) {
                Log.w("SculptPlayer", "chat fab: " + e);
            }
            HOOKS.add(XposedBridge.hookMethod(lists.getDeclaredMethod("createView", Context.class), new XC_MethodHook() {
                @Override
                public void afterHookedMethod(MethodHookParam param) {
                    if (place != OFF) {
                        attach(param.thisObject);
                    }
                }
            }));
            HOOKS.add(XposedBridge.hookMethod(lists.getDeclaredMethod("updateFloatingButtonVisibility", boolean.class), new XC_MethodHook() {
                @Override
                public void afterHookedMethod(MethodHookParam param) {
                    Fab fab = of(param.thisObject);
                    if (fab != null) {
                        fab.sync(Boolean.TRUE.equals(param.args[0]));
                    }
                }
            }));
            HOOKS.add(XposedBridge.hookMethod(offsets, new XC_MethodHook() {
                @Override
                public void beforeHookedMethod(MethodHookParam param) {
                    Fab fab = of(param.thisObject);
                    if (fab != null) {
                        fab.lift(param.thisObject, 1f);
                    }
                }

                @Override
                public void afterHookedMethod(MethodHookParam param) {
                    Fab fab = of(param.thisObject);
                    if (fab != null) {
                        fab.lift(param.thisObject, -1f);
                        fab.put();
                    }
                }
            }));
            return "";
        } catch (Throwable e) {
            uninstall();
            return String.valueOf(e);
        }
    }

    public static void uninstall() {
        place = OFF;
        for (Fab fab : new ArrayList<>(ALL)) {
            fab.leave();
        }
        for (XC_MethodHook.Unhook hook : HOOKS) {
            try {
                hook.unhook();
            } catch (Throwable ignored) {
            }
        }
        HOOKS.clear();
        ALL.clear();
        back = dress = open = picture = menu = null;
        waits = false;
    }

    /** backs: the song comes back, then grow() or nothing; dressing: Morph.dress before it grows (null: no motion);
     *  opening: the player; covers: the song's cover into cover(); menus: the menu of button(). */
    public static void listen(Runnable backs, Runnable dressing, Runnable opening, Runnable covers, Runnable menus) {
        back = backs;
        dress = dressing;
        open = opening;
        picture = covers;
        menu = menus;
    }

    /** root: Telegram's window, for the chat lists made before the hooks. */
    public static void configure(int where, int look, boolean progress, View root) {
        if (HOOKS.isEmpty()) {
            return;
        }
        place = where;
        style = look;
        ring = progress;
        if (where == OFF) {
            for (Fab fab : new ArrayList<>(ALL)) {
                fab.leave();
            }
            ALL.clear();
            return;
        }
        if (root != null) {
            find(root);
        }
        for (Fab fab : new ArrayList<>(ALL)) {
            fab.restyle();
        }
    }

    private static void find(View view) {
        if (barOwner.getDeclaringClass().isInstance(view)) {
            try {
                attach(barOwner.get(view));
            } catch (Throwable ignored) {
            }
        } else if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = group.getChildCount() - 1; i >= 0; i--) {
                if (group.getChildAt(i) != null) {
                    find(group.getChildAt(i));
                }
            }
        }
    }

    private static void attach(Object list) {
        try {
            if (!listClass.isInstance(list) || onlySelect.getBoolean(list) || number(folder, list) != 0 || number(community, list) != 0) {
                return;
            }
            View button = (View) nativeField.get(list);
            if (button == null || !(button.getParent() instanceof FrameLayout)) {
                return;
            }
            FrameLayout parent = (FrameLayout) button.getParent();
            Fab fab = of(list);
            if (fab != null && fab.home.get() == parent && fab.getParent() != null) {
                return;
            }
            if (fab != null) {  // the list made its views again
                fab.leave();
            }
            fab = new Fab(button.getContext(), list, parent);
            ALL.add(fab);
            parent.addView(fab, parent.indexOfChild(button) + 1, new LayoutParams((MarginLayoutParams) button.getLayoutParams()));
            ((LayoutParams) fab.getLayoutParams()).gravity = ((LayoutParams) button.getLayoutParams()).gravity;
            fab.setTranslationZ(Math.max(button.getTranslationZ(), fab.density));
            fab.restyle();
        } catch (Throwable e) {
            Log.w("SculptPlayer", "chat fab: " + e);
        }
    }

    private void leave() {
        ViewGroup parent = getParent() instanceof ViewGroup ? (ViewGroup) getParent() : null;
        here = up = false;
        stop(hereRun);
        stop(upRun);
        stop(pressRun);
        hereNow = upNow = 0f;
        View button = button(list.get());
        if (button != null) {
            button.setTranslationX(0f);
        }
        ALL.remove(this);
        offset();
        if (parent != null) {
            parent.removeView(this);
        }
    }

    private static Fab of(Object list) {
        for (Fab fab : ALL) {
            if (fab != null && fab.list.get() == list) {
                return fab;
            }
        }
        return null;
    }

    // -- for ChatBar and Python

    /** A closed song waits (or not any more), heard up to done. fresh: another song than the last time. */
    public static void keep(boolean waiting, float done, boolean fresh) {
        waits = waiting;
        played = Math.max(0f, Math.min(1f, done));
        if (fresh) {
            songs++;
        }
        changed();
    }

    /** A song came or went. */
    static void changed() {
        for (Fab fab : new ArrayList<>(ALL)) {
            fab.sync(true);
        }
    }

    public static BackupImageView cover() {
        Fab fab = asking.get();
        return fab != null ? fab.cover : null;
    }

    /** An empty ItemOptions at the button whose menu is asked for: after a hot reload Python cannot hold the button. */
    public static Object options() {
        Fab fab = asking.get();
        Object owner = list();
        if (fab == null || owner == null) {
            return null;
        }
        try {
            Class<?> options = Class.forName("org.telegram.ui.Components.ItemOptions", true, listClass.getClassLoader());
            for (Method method : options.getMethods()) {
                Class<?>[] types = method.getParameterTypes();
                if (method.getName().equals("makeOptions") && types.length == 2 && types[0].isInstance(owner) && types[1] == View.class) {
                    return method.invoke(null, owner, fab);
                }
            }
        } catch (Throwable e) {
            Log.w("SculptPlayer", "chat fab: " + e);
        }
        return null;
    }

    /** The chat list whose button asks. */

    public static Object list() {
        Fab fab = asking.get();
        return fab != null ? fab.list.get() : null;
    }

    static float coverRadius(View bar) {
        return bar instanceof Fab && style == ROUND ? ((Fab) bar).cover.getWidth() / 2f : -1f;
    }

    // -- the state

    private static boolean yes(Field field, Object of) throws IllegalAccessException {
        return field != null && field.getBoolean(of);
    }

    private static long number(Field field, Object of) throws IllegalAccessException {
        return field != null ? ((Number) field.get(of)).longValue() : 0;
    }

    private static Field field(Class<?> owner, String name) throws NoSuchFieldException {
        for (Class<?> c = owner; c != null; c = c.getSuperclass()) {
            try {
                Field found = c.getDeclaredField(name);
                found.setAccessible(true);
                return found;
            } catch (NoSuchFieldException ignored) {
            }
        }
        throw new NoSuchFieldException(name);
    }

    private static Field maybe(Class<?> owner, String name) {
        try {
            return field(owner, name);
        } catch (NoSuchFieldException e) {
            return null;
        }
    }

    private static View button(Object list) {
        try {
            return list != null ? (View) nativeField.get(list) : null;
        } catch (Throwable e) {
            return null;
        }
    }

    private void sync(boolean animated) {
        Object owner = list.get();
        if (owner == null || place == OFF) {
            return;
        }
        boolean on = waits && ChatBar.song() == null, seen = false;
        if (on && !here) {
            closedAt = SystemClock.uptimeMillis();
            rolling = true;
            reveal(owner);
            removeCallbacks(rolled);
            postDelayed(rolled, LOOK_MS);
        }
        try {
            seen = !(yes(searching, owner) || yes(scrolled, owner) && !rolling || yes(preview, owner));
        } catch (Throwable e) {
            Log.w("SculptPlayer", "chat fab: " + e);
        }
        if (on && seenSong != songs) {
            seenSong = songs;
            if (picture != null) {
                asking = new WeakReference<>(this);
                picture.run();
            }
        }
        animated = animated && isAttachedToWindow();
        if (on != here) {
            here = on;
            stop(hereRun);
            hereRun = run(hereNow, on ? 1f : 0f, animated, 380, new Step() {
                @Override
                public void at(float value) {
                    hereNow = value;
                    offset();
                }
            });
        }
        if (seen != up) {
            up = seen;
            stop(upRun);
            upRun = run(upNow, seen ? 1f : 0f, animated, 380, new Step() {
                @Override
                public void at(float value) {
                    upNow = value;
                    put();
                }
            });
        }
        invalidate();
    }

    private static boolean revealing;
    private long closedAt;
    private boolean rolling;  // the player was closed and the list has not stood still since
    private final Runnable rolled = new Runnable() {
        @Override
        public void run() {
            Object owner = list.get();
            int state = owner != null ? state(owner) : IDLE;
            if (here && state == THROWN && SystemClock.uptimeMillis() - closedAt < ROLL_MS) {
                postDelayed(this, LOOK_MS);
                return;
            }
            rolling = false;
            if (here && owner != null) {
                if (state != BY_HAND) {
                    reveal(owner);
                }
                sync(true);
            }
        }
    };
    private static final int IDLE = 0, BY_HAND = 1, THROWN = 2;  // RecyclerView.SCROLL_STATE_*

    private static int state(Object owner) {
        try {
            return (Integer) scrollState.invoke(pageList.get(((Object[]) pages.get(owner))[0]));
        } catch (Throwable e) {
            return IDLE;
        }
    }

    /**
     * The player was closed over a list scrolled down: the client keeps its button hidden there until the list goes up by
     * 48 dp, also after a visit to the player, and the closed song was nowhere to be seen. Both buttons come out, the next
     * scroll down hides them as always. A list still rolling down would do it at once: this one stays till it stops.
     */
    private static void reveal(Object owner) {
        if (revealing || scrollAway == null) {
            return;
        }
        revealing = true;  // it calls the hook that called this
        try {
            if (yes(scrolled, owner)) {
                scrollAway.invoke(owner, false);
            }
        } catch (Throwable e) {
            Log.w("SculptPlayer", "chat fab: " + e);
        } finally {
            revealing = false;
        }
    }

    /** How far down from the client's button this one stands to be level with the bottom tabs. 0: no room beside them
     *  (tabs over the whole width, a narrow screen) or no tabs, so the client's button goes up instead. */
    private float level() {
        View button = button(list.get()), own = home.get();
        if (place != UNDER || button == null || own == null || button.getWidth() <= 0) {
            return 0f;
        }
        View bar = tabs.get();
        long now = System.nanoTime();
        if ((bar == null || !bar.isAttachedToWindow()) && now - looked > 1000000000L) {  // a walk over the whole window
            looked = now;
            bar = tabsIn(getRootView());
            tabs = new WeakReference<>(bar);
        }
        if (bar == null || !bar.isAttachedToWindow() || bar.getWidth() <= 0) {
            return 0f;
        }
        int from = edge(bar, true), top = edge(bar, false);
        int left = from + bar.getPaddingLeft(), right = from + bar.getWidth() - bar.getPaddingRight();
        int mine = edge(button, true) - edge(own, true);  // its page may be aside
        if (mine < right + 4f * density && mine + button.getWidth() > left - 4f * density || over(bar) == null) {
            return 0f;
        }
        View at = getParent() != own && getHeight() > 0 ? this : button;
        return top + (bar.getPaddingTop() + bar.getHeight() - bar.getPaddingBottom()) / 2f - edge(at, false) - button.getHeight() / 2f;
    }

    /** What the tabs lie in, over the pages: the shade at the bottom of the list does not reach the button there. */
    private static FrameLayout over(View bar) {
        View holder = bar != null && bar.getParent() instanceof View ? (View) bar.getParent() : null;
        return holder != null && holder.getParent() instanceof FrameLayout ? (FrameLayout) holder.getParent() : null;
    }

    /** Into the list or over the pages. */
    private void move() {
        FrameLayout own = home.get(), now = getParent() instanceof FrameLayout ? (FrameLayout) getParent() : null;
        View bar = tabs.get(), button = button(list.get());
        FrameLayout to = level() != 0f ? over(bar) : own;
        if (now == null || to == null || now == to || button == null) {
            return;
        }
        aside = 0;
        gone = false;
        now.removeView(this);
        to.addView(this, to == own ? to.indexOfChild(button) + 1 : to.indexOfChild((View) bar.getParent()));
    }

    /** Where a view is laid out in its window, without the motions it is in. */
    private static int edge(View view, boolean across) {
        int at = 0;
        for (View v = view; v != null; v = v.getParent() instanceof View ? (View) v.getParent() : null) {
            at += across ? v.getLeft() : v.getTop();
        }
        return at;
    }

    private static View tabsIn(View view) {
        if (view.getClass().getSimpleName().startsWith("MainTabsLayout")) {
            return view;
        }
        if (view instanceof ViewGroup) {
            ViewGroup group = (ViewGroup) view;
            for (int i = group.getChildCount() - 1; i >= 0; i--) {
                View found = group.getChildAt(i) != null ? tabsIn(group.getChildAt(i)) : null;
                if (found != null) {
                    return found;
                }
            }
        }
        return null;
    }

    /** The client's button goes up by this one's height while this one stands under it. */
    private void lift(Object owner, float way) {
        if (way > 0f) {
            lifted = place == UNDER && level() == 0f ? hereNow * (height() + GAP * density) : 0f;
        }
        if (lifted == 0f) {
            return;
        }
        try {
            additional.setFloat(owner, additional.getFloat(owner) + way * lifted);
        } catch (Throwable ignored) {
        }
    }

    private float lifted;

    private float height() {
        return getLayoutParams() != null ? getLayoutParams().height : 0f;
    }

    private void offset() {
        Object owner = list.get();
        if (owner != null && !HOOKS.isEmpty()) {
            try {
                offsets.invoke(owner);  // put() comes from its hook
            } catch (Throwable e) {
                Log.w("SculptPlayer", "chat fab: " + e);
            }
        }
        put();
    }

    private void put() {
        Object owner = list.get();
        View button = button(owner);
        LayoutParams params = (LayoutParams) getLayoutParams();
        if (button == null || params == null) {
            return;
        }
        boolean left = (Gravity.getAbsoluteGravity(params.gravity, getLayoutDirection()) & Gravity.HORIZONTAL_GRAVITY_MASK) == Gravity.LEFT;
        float x = 0f;
        ViewGroup parent = (ViewGroup) getParent();
        if (place == CORNER && parent != null && parent.getWidth() > 0) {
            x = parent.getWidth() - params.width - params.leftMargin - params.rightMargin;
        } else if (place == BESIDE && button.getVisibility() == VISIBLE) {
            x = params.width + GAP * density;
        }
        float shown = gone ? 0f : hereNow * upNow;
        float low = level();
        float base = low != 0f ? low : button.getTranslationY() + lifted;
        setTranslationX((left ? x : -x) + aside);
        setTranslationY(base + 40f * density * (1f - shown));
        float scale = (0.4f + 0.6f * shown) * (1f - 0.07f * press);
        setScaleX(scale);
        setScaleY(scale);
        setAlpha(shown);
        setVisibility(shown > 0f ? VISIBLE : GONE);
        // moved aside, not hidden: the client goes on showing and hiding it as if nothing was there
        button.setTranslationX(place == INSTEAD && hereNow >= 1f ? AWAY : 0f);
    }

    @Override
    protected void onLayout(boolean changed, int left, int top, int right, int bottom) {
        super.onLayout(changed, left, top, right, bottom);
        put();
        removeCallbacks(stand);
        post(stand);  // the tabs are laid out after the list
    }

    private final Runnable stand = new Runnable() {
        @Override
        public void run() {
            if (isAttachedToWindow()) {
                move();
                offset();
            }
        }
    };

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        getViewTreeObserver().addOnPreDrawListener(follow);
        sync(false);
    }

    @Override
    protected void onDetachedFromWindow() {
        getViewTreeObserver().removeOnPreDrawListener(follow);
        super.onDetachedFromWindow();
    }

    @Override
    public void setPressed(boolean pressed) {
        boolean was = isPressed();
        super.setPressed(pressed);
        if (was != pressed) {
            stop(pressRun);
            pressRun = run(press, pressed ? 1f : 0f, true, pressed ? 120 : 260, new Step() {
                @Override
                public void at(float value) {
                    press = value;
                    put();
                }
            });
        }
    }

    private interface Step {
        void at(float value);
    }

    private static ValueAnimator run(float from, float to, boolean animated, int ms, final Step step) {
        if (!animated) {
            step.at(to);
            return null;
        }
        ValueAnimator run = ValueAnimator.ofFloat(from, to);
        run.setDuration(ms);
        run.setInterpolator(new PathInterpolator(0.23f, 1f, 0.32f, 1f));
        run.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animation) {
                step.at((Float) animation.getAnimatedValue());
            }
        });
        run.start();
        return run;
    }

    private static void stop(ValueAnimator run) {
        if (run != null) {
            run.cancel();
        }
    }

    private void tap() {
        long now = System.currentTimeMillis();
        if (back == null || now - openedAt < 1200 && now >= openedAt) {
            return;
        }
        openedAt = now;
        asking = new WeakReference<>(this);
        back.run();
    }

    /** The player opens out of the button that was tapped. */
    public static void grow() {
        Fab fab = asking.get();
        if (fab != null && fab.isAttachedToWindow() && dress != null) {
            dress.run();
            Morph.begin((ViewGroup) fab.getRootView(), fab, fab.cover, fab.radius(), false);
        }
        Morph.settle(true, open);
    }

    // -- the look

    private void restyle() {
        LayoutParams params = (LayoutParams) cover.getLayoutParams();
        int inset = style == NATIVE ? Math.round(height() * 0.25f) : ring ? Math.round(4.5f * density) : 0;
        params.setMargins(inset, inset, inset, inset);
        cover.setLayoutParams(params);
        cover.setVisibility(style == NATIVE ? INVISIBLE : VISIBLE);
        cover.setRoundRadius(Math.round(Math.max(0f, radius() - inset)));
        invalidateOutline();
        sync(false);
        move();
        offset();
        invalidate();
    }

    float radius() {
        if (style == ROUND) {
            return height() / 2f;
        }
        float soft = height() * 0.3f;
        if (style == NATIVE) {
            View button = button(list.get());
            if (button != null && button.getWidth() > 0 && button.getOutlineProvider() != null) {
                Outline outline = new Outline();
                button.getOutlineProvider().getOutline(button, outline);
                return outline.getRadius() > 0f ? outline.getRadius() : soft;
            }
            return height() / 2f;
        }
        return soft;
    }

    @Override
    protected void dispatchDraw(Canvas canvas) {
        float w = getWidth(), h = getHeight(), round = radius();
        int accent = Theme.getColor(Theme.key_featuredStickers_addButton) | 0xFF000000;
        int icon = Theme.getColor(Theme.key_chats_actionIcon) | 0xFF000000;
        boolean plain = style == NATIVE;
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(plain ? accent : Theme.getColor(Theme.key_windowBackgroundWhite) | 0xFF000000);
        box.set(0f, 0f, w, h);
        canvas.drawRoundRect(box, round, round, paint);
        if (!plain && cover.getImageReceiver().getBitmap() == null) {
            paint.setColor(accent);
            box.set(cover.getLeft(), cover.getTop(), cover.getRight(), cover.getBottom());
            float inner = Math.max(0f, round - cover.getLeft());
            canvas.drawRoundRect(box, inner, inner, paint);
        }
        if (plain || cover.getImageReceiver().getBitmap() == null) {
            paint.setColor(icon);
            note(canvas, w / 2f, h / 2f, h * 0.5f);
        }
        super.dispatchDraw(canvas);
        if (ring) {
            drawRing(canvas, w, h, round, plain ? icon : accent);
        }
    }

    private void note(Canvas canvas, float x, float y, float side) {
        float u = side / 24f;
        path.rewind();
        path.addCircle(x - 2f * u, y + 5f * u, 4f * u, Path.Direction.CW);
        path.addRect(x, y - 9f * u, x + 2f * u, y + 5f * u, Path.Direction.CW);
        path.addRect(x, y - 9f * u, x + 6f * u, y - 5f * u, Path.Direction.CW);
        canvas.drawPath(path, paint);
    }

    private void drawRing(Canvas canvas, float w, float h, float round, int color) {
        float done = played;
        float stroke = 2.5f * density, in = stroke / 2f + (style == NATIVE ? 2f * density : 0f);
        float r = Math.max(0f, Math.min(round, h / 2f) - in);
        path.rewind();  // from the middle of the top, the way a clock goes
        path.moveTo(w / 2f, in);
        path.lineTo(w - in - r, in);
        path.arcTo(w - in - 2f * r, in, w - in, in + 2f * r, -90f, 90f, false);
        path.arcTo(w - in - 2f * r, h - in - 2f * r, w - in, h - in, 0f, 90f, false);
        path.arcTo(in, h - in - 2f * r, in + 2f * r, h - in, 90f, 90f, false);
        path.arcTo(in, in, in + 2f * r, in + 2f * r, 180f, 90f, false);
        path.close();
        paint.setStyle(Paint.Style.STROKE);
        paint.setStrokeWidth(stroke);
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setColor(color & 0xFFFFFF | 0x38000000);
        canvas.drawPath(path, paint);
        if (done > 0.002f) {
            measure.setPath(path, false);
            part.rewind();
            measure.getSegment(0f, measure.getLength() * done, part, true);
            paint.setColor(color);
            canvas.drawPath(part, paint);
        }
        paint.setStyle(Paint.Style.FILL);
    }
}
