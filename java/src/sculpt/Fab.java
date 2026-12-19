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
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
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

import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.BackupImageView;

/**
 * The closed player as a floating button on the chat list (P-166), in place of Telegram's bar over the chats there
 * (ChatBar puts that one away). It stands by the client's own button and leaves with it: while the list scrolls down,
 * in the search, under the bottom tabs. A tap opens the player out of it, a long press opens a menu.
 * Everything runs on the UI thread; the chat list's fields are read when the client itself moves its button.
 */
public final class Fab extends FrameLayout {
    // where it stands; the numbers are kept in the settings ("chat_fab")
    private static final int OFF = 0, CORNER = 1, BESIDE = 2, UNDER = 3, INSTEAD = 4;
    private static final int ROUND = 0, SOFT = 1, NATIVE = 2;  // "chat_fab_style"
    private static final float GAP = 12f, AWAY = 10000f;

    private static final Set<Fab> ALL = Collections.newSetFromMap(new WeakHashMap<Fab, Boolean>());
    private static final List<XC_MethodHook.Unhook> HOOKS = new ArrayList<>();
    private static Class<?> listClass;
    private static Field nativeField, additional, onlySelect, folder, community, preview, searching, scrolled, barOwner;
    private static Method offsets;
    private static int place, style;
    private static boolean ring = true;
    private static Runnable dress, open, picture, menu;
    private static WeakReference<Fab> asking = new WeakReference<>(null);
    private static long openedAt;

    private final WeakReference<Object> list;
    private final BackupImageView cover;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path(), part = new Path();
    private final PathMeasure measure = new PathMeasure();
    private final RectF box = new RectF();
    private final float density;
    private WeakReference<MessageObject> song = new WeakReference<>(null);
    private ValueAnimator hereRun, upRun, pressRun;
    private boolean here, up;  // a song is on; the list lets its buttons be seen
    private float hereNow, upNow, press;
    private float base;  // the client's button, without what this one adds to it

    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            if (isAttachedToWindow() && here && up && ring && isShown() && !MediaController.getInstance().isMessagePaused()) {
                invalidate();
                postDelayed(this, 500);
            }
        }
    };

    private Fab(Context context, Object list) {
        super(context);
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
        dress = open = picture = menu = null;
    }

    /** dressing: Morph.dress before it grows (null: no motion); opening: the player; covers: the song's cover into
     *  cover(); menus: the menu of button(). */
    public static void listen(Runnable dressing, Runnable opening, Runnable covers, Runnable menus) {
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
            if (button == null || !(button.getParent() instanceof ViewGroup)) {
                return;
            }
            ViewGroup parent = (ViewGroup) button.getParent();
            Fab fab = of(list);
            if (fab != null && fab.getParent() == parent) {
                return;
            }
            if (fab != null) {  // the list made its views again
                ALL.remove(fab);
            }
            fab = new Fab(button.getContext(), list);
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
        removeCallbacks(tick);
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

    /** Whether this bar over the chats gives its place to a button. */
    static boolean covers(Object bar) {
        if (place == OFF || ALL.isEmpty() || !barOwner.getDeclaringClass().isInstance(bar)) {
            return false;
        }
        try {
            Object owner = barOwner.get(bar);
            return owner != null && of(owner) != null;
        } catch (Throwable e) {
            return false;
        }
    }

    /** The song, its state or the popup changed. */
    static void changed() {
        for (Fab fab : new ArrayList<>(ALL)) {
            fab.sync(true);
        }
    }

    public static BackupImageView cover() {
        Fab fab = asking.get();
        return fab != null ? fab.cover : null;
    }

    /** The button whose menu is asked for, and its chat list. */
    public static View button() {
        return asking.get();
    }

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
        MessageObject now = ChatBar.away() ? null : ChatBar.song();
        boolean on = now != null && now.isMusic(), seen = false;
        try {
            seen = !(yes(searching, owner) || yes(scrolled, owner) || yes(preview, owner));
        } catch (Throwable e) {
            Log.w("SculptPlayer", "chat fab: " + e);
        }
        if (on && song.get() != now) {
            song = new WeakReference<>(now);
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
        removeCallbacks(tick);
        postDelayed(tick, 500);
    }

    /** The client's button goes up by this one's height while this one stands under it. */
    private void lift(Object owner, float way) {
        if (place != UNDER && way > 0f || lifted == 0f && way < 0f) {
            return;
        }
        try {
            if (way > 0f) {
                lifted = hereNow * (height() + GAP * density);
            }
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
                if (place != UNDER) {
                    lifted = 0f;
                }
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
        float shown = hereNow * upNow;
        base = button.getTranslationY() + (place == UNDER ? lifted : 0f);
        setTranslationX(left ? x : -x);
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
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        sync(false);
    }

    @Override
    protected void onDetachedFromWindow() {
        super.onDetachedFromWindow();
        removeCallbacks(tick);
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
        if (open == null || now - openedAt < 1200 && now >= openedAt) {
            return;
        }
        openedAt = now;
        if (dress != null) {
            dress.run();
            Morph.begin((ViewGroup) getRootView(), this, cover, radius(), false);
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
        MessageObject now = song.get();
        float done = now != null ? Math.max(0f, Math.min(1f, now.audioProgress)) : 0f;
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
