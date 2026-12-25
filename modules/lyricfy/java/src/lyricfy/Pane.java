// LyricFy for Succubus Player. The lyrics view, rewritten from LyricFy's add-ons (AnimFeatures, OnlySweep) with the
// author's leave: what they did in Python on every frame happens here, in one View.
package lyricfy;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.RecordingCanvas;
import android.graphics.RenderEffect;
import android.graphics.RenderNode;
import android.graphics.Shader;
import android.graphics.Typeface;
import android.os.Build;
import android.os.SystemClock;
import android.text.Layout;
import android.text.StaticLayout;
import android.text.TextPaint;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.OverScroller;

import com.exteragram.messenger.player.lyrics.Lyrics;

import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;

import java.util.ArrayList;

/**
 * Every line is recorded once into a RenderNode; a frame only moves, scales, fades and blurs those nodes, and draws
 * the lit part of the current line over its own node. Python hands a song's Lyrics over once (show) and the settings
 * when they change (configure); the song's position is read here, every frame, from MediaController.
 */
public final class Pane extends View {

    // -- settings (configure): indices into the float[] Python sends; defaults are LyricFy's
    public static final int P_BRIGHTNESS = 0;      // 0 fade, 1 sweep, 2 none
    public static final int P_ANCHOR = 1;          // 0 window centred on the line's start, 1 window starting there
    public static final int P_HOLD = 2;            // % of a line's life spent in the full state
    public static final int P_CURVE = 3;           // morph curve 0..6 (linear, sine, smoothstep, quad, cubic, quart, circ)
    public static final int P_FADE_OUT_MS = 4;     // the line dims this long after its last word
    public static final int P_WORD_FADE = 5;       // words light up by their own timings
    public static final int P_CHAR_RAMP = 6;       // ... letter by letter
    public static final int P_CHAR_RAMP_PCT = 7;   // % of a word's window one letter takes
    public static final int P_SCROLL = 8;          // 0 kinetic, 1 morph, 2 none
    public static final int P_SLIDE_MS = 9;
    public static final int P_DECELERATE = 10;
    public static final int P_OFFSET = 11;         // seconds added to the position for the animations
    public static final int P_WHEEL = 12;          // lyrics without timings: 0 mill, 1 barrel, 2 flat
    public static final int P_WHEEL_RADIUS = 13;   // % of the view's height
    public static final int P_WHEEL_DRIFT = 14;    // % drift across a line during untimed wheel scroll (5..100)
    public static final int P_SWEEP_OUT = 15;      // % of the line after which the sweep dims what was sung
    public static final int P_SWEEP_EARLY = 16;    // % of the line the lighting edge finishes early
    public static final int P_SWEEP_REVERSE = 17;  // dim back by the words' timings
    public static final int P_SWEEP_SOFT = 18;     // soft edges
    public static final int P_SWEEP_SOFT_DP = 19;
    public static final int P_SWEEP_CURVE = 20;    // 0 circ, 1 quad, 2 cubic, 3 quart, 4 expo, 5 sine, 6 linear
    public static final int P_SWEEP_WORD_CURVE = 21; // 0 vocal, 1 linear, 2 smootherstep, 3 ease-out
    public static final int P_INACTIVE_SCALE = 22;
    public static final int P_INACTIVE_ALPHA = 23;
    public static final int P_BLUR = 24;           // depth blur by distance from the current line
    public static final int P_BLUR_DP = 25;        // the blur at three lines away
    public static final int P_ALIGN = 26;          // 0 start, 1 centre, 2 end
    public static final int P_DUET = 27;           // the second voice on the other side
    public static final int P_BACKING_ALPHA = 28;
    public static final int P_FOCUS = 29;          // where the current line stands, a fraction of the height
    public static final int P_GAP_DP = 30;
    public static final int P_GLOW = 31;           // the lit text glows
    public static final int P_TEXT_SCALE = 32;     // the player's text size times this
    public static final int P_UNFILLED_ALPHA = 33; // the current line's words before they are sung
    // LFy Predict
    public static final int P_PREDICT = 34;        // guess the words of lines that only have a start
    public static final int P_SOUNDS = 35;         // light syllables, not whole words
    // LFy MoreVoices
    public static final int P_BACKING_SCALE = 36;  // the backing line's size, a fraction of the line's
    // LFy Gestures
    public static final int P_DOUBLE_SEEK = 37;    // a line is reached by a double tap only
    public static final int P_TAP_PAUSE = 38;      // a double tap on the current line pauses
    public static final int P_SWIPE = 39;          // left: next song, right: from the start or the one before
    public static final int P_SCRUB = 40;          // hold the current line, then drag: line by line through the song
    public static final int P_SCRUB_HOLD_MS = 41;
    public static final int P_SCRUB_SPEED = 42;
    public static final int P_HAPTIC = 43;
    public static final int P_SCRUB_FLAT = 44;     // every line at full size while scrubbing
    public static final int P_PILL_OUTLINE = 45;   // the scrub's mark is an outline, not a fill
    public static final int P_PILL_ALPHA = 46;
    public static final int P_WIDE_TAP = 47;       // a tap between lines takes the nearest one
    // LFy VisualFeatures
    public static final int P_VIGNETTE = 48;       // 0..100, the full-screen viewer only
    public static final int P_DIM = 49;            // 0..230 of black over the cover, the viewer only
    public static final int P_GRAIN = 50;          // 0..100, the viewer only
    public static final int P_SHADOW = 51;         // radius of the shadow under the text, 0: none
    // Phase 2: text case, auto music-gap pauses, scroll timings, pause glyph timeline, scrub pill tuning
    public static final int P_CAP_FIRST = 52;      // capitalize first letter of each lyric line
    public static final int P_ALL_CAPS = 53;       // render lyric lines in ALL CAPS
    public static final int P_ALL_CAPS_NO_BG = 54; // exclude backing vocals from ALL CAPS
    public static final int P_AUTO_PAUSE = 55;     // insert synthetic pause rows on music gaps >= 5 s
    public static final int P_FREE_SCROLL_SEC = 56;// seconds before auto-scroll returns after touch (0..15)
    public static final int P_SCROLL_OFFSET = 57;  // early scroll lead in seconds (-2..2)
    public static final int P_PAUSE_LIT_MS = 58;   // pause glyph fade-in duration ms (0 = auto)
    public static final int P_PAUSE_DIM_MS = 59;   // pause glyph fade-out duration ms (0 = auto)
    public static final int P_PAUSE_LIT_CURVE = 60;// 0 smoothstep, 1 linear, 2 ease-in, 3 ease-out
    public static final int P_PAUSE_DIM_CURVE = 61;// 0 smoothstep, 1 linear, 2 ease-in, 3 ease-out
    public static final int P_PILL_PAD_DP = 62;    // scrub pill horizontal padding dp (vertical = 2/3)
    public static final int P_PILL_RADIUS_PCT = 63;// scrub pill corner roundness % (0..100)
    public static final int COUNT = 64;

    private static final float[] DEFAULTS = {
            0, 0, 30, 1, 350, 1, 1, 60, 0, 1500, 2.6f, 0, 0, 150, 35, 60, 10, 1, 0, 40, 0, 0,
            0.92f, 0.38f, 1, 4.8f, 0, 1, 0.6f, 0.4f, 16, 1, 1, 0.45f,
            0, 0, 0.8f,
            0, 1, 1, 1, 400, 1, 1, 1, 0, 0.1f, 1,
            52, 0, 35, 4,
            0, 0, 1, 1, 3, 0, 0, 0, 0, 0, 12, 80};
    private static final float[] SETTINGS = DEFAULTS.clone();
    private static final ArrayList<Pane> LIVE = new ArrayList<>();

    private static final int TAG = 0x4c794679;  // "LyFy": the pane on a host view
    private static final double MUSIC_GAP = 5.0;  // seconds of silence before inserting an automatic pause row
    private static final float TARGET_JUMP_PX = 40f;  // more than the sung line drifts in a frame
    private static final long SAMPLE_MS = 40;
    private static final int WINDOW_BACK = 8;
    private static final int WINDOW_FORWARD = 14;
    private static final float GLOW_DP = 10f;  // radius of the sung words' glow
    private float clipPad;  // how far a lit line's clip reaches past its edges: the text shadow's glow, when one is used

    /** The pane on host, or null. A pane left by an earlier load of the module is another class: it goes. */
    private static Pane find(ViewGroup host) {
        final Object tagged = host.getTag(TAG);
        if (tagged instanceof Pane) {
            return (Pane) tagged;
        }
        if (tagged instanceof android.view.View) {
            host.removeView((android.view.View) tagged);
        }
        if (tagged != null) {
            host.setTag(TAG, null);
        }
        return null;
    }

    /** Where the playing song's text came from, under it (HTML, its links open by a tap; null: the client's own line
     *  again), and the last song's, whose lines an endless text still shows over it. */
    public static void credit(ViewGroup host, String own, String past) {
        final Pane pane = find(host);
        if (pane == null) {
            return;
        }
        pane.linked = html(own);
        pane.pastLinked = html(past);
        if (pane.laidWidth > 0 && !pane.rows.isEmpty()) {
            pane.layCredit(Math.max(1, pane.laidWidth - pane.pad() * 2));
        }
        pane.invalidate();
    }

    private static CharSequence html(String text) {
        return text == null || text.isEmpty() ? null : android.text.Html.fromHtml(text, android.text.Html.FROM_HTML_MODE_LEGACY);
    }

    /**
     * The endless text goes on: the next song's lines came under the shown ones, or the last song's went from the top.
     * Only the pane takes it, the client keeps the lines it has: made anew under the pane they took several frames, and
     * the lines on the screen stopped for them (P-256). False: the text is another one, or nothing is shown: show().
     */
    public static boolean goOn(ViewGroup host, Object lyrics) {
        final Pane pane = find(host);
        if (pane == null || pane.getVisibility() != VISIBLE || pane.leaving != null || pane.textFade < 0.999f
                || pane.rows.isEmpty() || pane.laidWidth <= 0) {
            return false;
        }
        final Lyrics next = (Lyrics) lyrics;
        if (next == pane.lyrics) {
            return true;
        }
        if (next.lines == null || next.synced != pane.synced
                || !pane.sameLines(next.lines, pane.active) && pane.droppedAbove(next.lines, pane.active) <= 0) {
            return false;
        }
        pane.set(next, pane.credit, pane.face, pane.textPx, pane.color);
        return true;
    }

    /** Shows lyrics over host (the client's LyricsView); the client's own lines stay below, hidden by the caller. */
    public static void show(ViewGroup host, Object lyrics, String credit, Typeface face, float textPx, int color) {
        Pane pane = find(host);
        if (pane == null) {
            pane = new Pane(host.getContext());
            host.setTag(TAG, pane);
            host.addView(pane, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.MATCH_PARENT));
        }
        pane.stopLeaving(true);
        final boolean comesIn = pane.getVisibility() != VISIBLE && host.isShown();
        pane.setVisibility(VISIBLE);
        // over the client's own lines, but under the buttons laid over the text (the player's full screen button and
        // the like), whenever they came: a tap on such a button is the button's, not a seek to the line under it
        final java.util.List<View> above = new java.util.ArrayList<>();
        for (int i = 0; i < host.getChildCount(); i++) {
            final View view = host.getChildAt(i);
            if (view != pane && view.isClickable()) {
                above.add(view);
            }
        }
        pane.bringToFront();
        for (View view : above) {
            view.bringToFront();
        }
        pane.set((Lyrics) lyrics, credit, face, textPx, color);
        if (comesIn) {
            // the text takes the place of the client's state on the open screen ("not found", a spinner): it shows in
            // softly, not at once
            pane.setAlpha(0f);
            pane.animate().alpha(1f).setDuration(COME_IN_MS).start();
        }
    }

    /**
     * The lines drift up by rise of the host's height and fade over ms, then the pane stands quiet: the full screen
     * viewer does what the player's endless text does on its own screen when the next song has no text (Succubus
     * Player's sculpt.LyricsJoin.leave). Only the lines move: the backdrop the pane draws stays. New lyrics shown
     * meanwhile stop it and come in softly.
     */
    public static void leave(ViewGroup host, int ms, float rise) {
        final Pane pane = find(host);
        if (pane == null || pane.getVisibility() != VISIBLE || pane.leaving != null) {
            return;
        }
        pane.cancelComingIn();
        final float way = host.getHeight() * rise;
        final android.animation.ValueAnimator animator = android.animation.ValueAnimator.ofFloat(0f, 1f);
        animator.setDuration(ms);
        animator.setInterpolator(ms < 8000 ? new android.view.animation.AccelerateInterpolator(1.5f)  // a quick leave
                : new android.view.animation.LinearInterpolator());
        animator.addUpdateListener(a -> {
            final float f = (float) a.getAnimatedValue();
            pane.lift = way * f;
            pane.textFade = 1f - f * f;  // clear at first, gone at the end
            pane.invalidate();
        });
        animator.addListener(new android.animation.AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(android.animation.Animator animation) {
                if (pane.leaving == animation) {
                    pane.leaving = null;
                    pane.lift = 0f;
                    pane.textFade = 0f;  // quiet: the backdrop without lines, until a text comes
                    pane.invalidate();
                }
            }
        });
        pane.leaving = animator;
        animator.start();
    }

    /** No lines, the backdrop stays: the viewer while the player says there is no text. */
    /**
     * The last song's lines are all the pane shows (the playing song has none of its own): a finger stops their leave
     * and scrolls them as always; once looked at they stay where the finger left them, no going back to the sung line,
     * and the player lets them go fast once the look is over (busy() false) (BroNik 2026-12-13).
     */
    public static void past(ViewGroup host, boolean on) {
        final Pane pane = find(host);
        if (pane == null || pane.past == on) {
            return;
        }
        pane.past = on;
        if (!on) {
            pane.fingerDown = false;
            pane.browsed = false;
            pane.invalidate();  // a text of its own came: the lines go back to the sung one
        }
    }

    /** The lines are being looked at: a finger on them, their fling, or the usual wait after it. */
    public static boolean busy(ViewGroup host) {
        final Pane pane = find(host);
        return pane != null && (pane.fingerDown || !pane.flinger.isFinished()
                || SystemClock.elapsedRealtime() < pane.userUntil);
    }

    public static void quiet(ViewGroup host) {
        final Pane pane = find(host);
        if (pane == null || pane.leaving != null) {
            return;  // a leaving text ends quiet by itself
        }
        pane.lift = 0f;
        pane.textFade = 0f;
        pane.invalidate();
    }

    private static final long HOST_COLOR_MS = 250;
    private static final int BLUR_CACHE_STEPS = 80;  // 0.5 px steps up to 40 px radius
    private static final RenderEffect[] BLUR_CACHE =
            Build.VERSION.SDK_INT >= 31 ? new RenderEffect[BLUR_CACHE_STEPS] : null;

    private static RenderEffect blurEffect(float radius) {
        if (Build.VERSION.SDK_INT < 31 || radius <= 0.25f) {
            return null;
        }
        final int idx = Math.round(radius * 2f);
        if (idx > 0 && idx < BLUR_CACHE_STEPS) {
            RenderEffect cached = BLUR_CACHE[idx];
            if (cached == null) {
                final float r = idx * 0.5f;
                cached = RenderEffect.createBlurEffect(r, r, Shader.TileMode.DECAL);
                BLUR_CACHE[idx] = cached;
            }
            return cached;
        }
        return RenderEffect.createBlurEffect(radius, radius, Shader.TileMode.DECAL);
    }

    private android.animation.ValueAnimator leaving;
    private android.animation.ValueAnimator comingIn;
    private boolean past;           // the last song's lines only (past())
    private boolean fingerDown;
    private boolean browsed;        // a finger moved the last song's lines: they stay where it left them
    private float lift;             // px the lines stand higher (a leaving text)
    private float textFade = 1f;    // the lines' opacity over the backdrop

    private void cancelComingIn() {
        final android.animation.ValueAnimator anim = comingIn;
        comingIn = null;
        if (anim != null) {
            anim.cancel();
        }
    }

    /** Lines shown again after a leave or a quiet spell: they come in softly where they belong. */
    private void stopLeaving(boolean soft) {
        final android.animation.ValueAnimator was = leaving;
        leaving = null;
        if (was != null) {
            was.cancel();
        }
        cancelComingIn();
        if (textFade >= 0.999f && lift == 0f) {
            return;
        }
        if (!soft) {
            lift = 0f;
            textFade = 1f;
            return;
        }
        final float liftFrom = lift;
        final float fadeFrom = textFade;
        final android.animation.ValueAnimator in = android.animation.ValueAnimator.ofFloat(0f, 1f);
        in.setDuration(COME_IN_MS);
        in.setInterpolator(new android.view.animation.DecelerateInterpolator());
        in.addUpdateListener(a -> {
            if (leaving == null && comingIn == a) {
                final float f = (float) a.getAnimatedValue();
                lift = liftFrom * (1f - f);
                textFade = fadeFrom + (1f - fadeFrom) * f;
                invalidate();
            }
        });
        in.addListener(new android.animation.AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(android.animation.Animator animation) {
                if (comingIn == animation) {
                    comingIn = null;
                }
            }
        });
        comingIn = in;
        in.start();
    }

    public static void hide(ViewGroup host) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.stopLeaving(false);
            pane.animate().cancel();
            pane.setAlpha(1f);
            pane.setVisibility(GONE);
            pane.clear();
        }
    }

    public static void remove(ViewGroup host) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.clear();
            host.removeView(pane);
            host.setTag(TAG, null);
        }
    }

    /** Whether the first line between songs is out of sight above: the player's endless text then lets the last
     *  song's lines go (Succubus Player's lyrics_next.py). */
    public static boolean dividerGone(ViewGroup host) {
        final Pane pane = find(host);
        if (pane == null) {
            return false;
        }
        for (Row row : pane.rows) {
            if (row.divider) {
                return row.y + row.height * row.scale - pane.scrollPx <= 0;
            }
        }
        return false;
    }

    public static boolean showing(ViewGroup host) {
        final Pane pane = find(host);
        return pane != null && pane.getVisibility() == VISIBLE && pane.rows.size() > 0;
    }

    /** For checks from Python (a pane cannot be handed to it): the lines, how many have words, and the first ones. */
    public static String describe(ViewGroup host, int limit) {
        final Pane pane = find(host);
        if (pane == null) {
            return "no pane";
        }
        int words = 0;
        int guessed = 0;
        final StringBuilder out = new StringBuilder();
        for (int i = 0; i < pane.rows.size(); i++) {
            final Row row = pane.rows.get(i);
            words += row.wordStart != null ? 1 : 0;
            guessed += row.predicted ? 1 : 0;
            if (i < limit && row.wordStart != null) {
                out.append((char) 10).append(row.text).append(" |");
                for (int w = 0; w < row.wordStart.length; w++) {
                    out.append(' ').append(row.text, row.wordFrom[w], row.wordTo[w])
                            .append(String.format(java.util.Locale.ROOT, "@%.2f", row.wordStart[w]));
                }
            }
        }
        return "rows " + pane.rows.size() + ", with words " + words + ", guessed " + guessed + ", full " + pane.full + out;
    }

    public static void color(ViewGroup host, int color) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.recolor(color);
        }
    }

    /**
     * The popup player's card (sculpt.Popup finds this by name): the same lines in a small size. px: the letters, or
     * with exact the height one line has with the gap under it, whatever P_TEXT_SCALE says; align: 0..2, -1 as in the
     * settings; pace: ms between the frames, 0 the screen's rate.
     */
    public void fit(float px, boolean exact, int align, int pace) {
        this.pace = pace;
        if (exact) {
            px = clamp(px / (1.18f + s(P_GAP_DP) / FULL_SP), 8f * touch, 34f * touch);
        }
        if (px != smallPx || exact != smallExact || align != ownAlign) {
            smallPx = px;
            smallExact = exact;
            ownAlign = align;
            density = px / FULL_SP;
            laidWidth = 0;
            placed = false;
        }
        invalidate();
    }

    /** px of a timed line's letters, or of a text's without timings. */
    private float letters() {
        return smallPx <= 0 ? textPx * s(P_TEXT_SCALE)
                : smallPx * (synced ? 1f : PLAIN_RATIO) * (smallExact ? 1f : s(P_TEXT_SCALE));
    }

    /** px beside the lines; a small card has none to spare. */
    private int pad() {
        return Math.round(smallPx > 0 ? Math.min(24 * density, 12 * touch) : 24 * density);
    }

    private int align() {
        return ownAlign >= 0 ? ownAlign : (int) s(P_ALIGN);
    }

    /** The card grows and shrinks: the sung line keeps its place in it, without a glide after every frame. */
    @Override
    protected void onSizeChanged(int w, int h, int oldW, int oldH) {
        super.onSizeChanged(w, h, oldW, oldH);
        if (smallPx > 0 && !dragging && SystemClock.elapsedRealtime() >= userUntil) {
            placed = false;
        }
    }

    private final Runnable paced = this::invalidate;

    private static java.lang.reflect.Field hostColor;
    private static boolean hostColorLooked;
    private long hostColorCheckedAt;

    /** Over the client's LyricsView the text takes its colour (it follows the cover); elsewhere the one given. */
    private void followHost(long now) {
        if (hostColorCheckedAt != 0 && now - hostColorCheckedAt < HOST_COLOR_MS) {
            return;
        }
        hostColorCheckedAt = now;
        final android.view.ViewParent parent = getParent();
        if (parent == null) {
            return;
        }
        try {
            if (!hostColorLooked) {
                hostColorLooked = true;
                final java.lang.reflect.Field field = Class.forName("com.exteragram.messenger.player.ui.LyricsView",
                        false, parent.getClass().getClassLoader()).getDeclaredField("textColor");
                field.setAccessible(true);
                hostColor = field;
            }
            if (hostColor != null && hostColor.getDeclaringClass().isInstance(parent)) {
                recolor(hostColor.getInt(parent));
            }
        } catch (Throwable ignored) {
            hostColor = null;
        }
    }

    private void recolor(int value) {
        if (value == color) {
            return;
        }
        color = value;
        for (Row row : rows) {
            row.recorded = false;
        }
        invalidate();
    }

    /** New settings for every pane; null or short arrays keep the defaults for what they leave out. */
    /** LyricFy's own cuts of one line (start, end, word; three ints a sound), used by Predict for that text. */

    public static void syllables(String text, int[] spans) {
        Predict.give(text, spans);
    }

    public static void configure(float[] values) {
        for (int i = 0; i < COUNT; i++) {
            SETTINGS[i] = values != null && i < values.length ? values[i] : DEFAULTS[i];
        }
        for (Pane pane : new ArrayList<>(LIVE)) {
            pane.rebuild();
        }
    }

    private static float s(int index) {
        return SETTINGS[index];
    }

    private static boolean on(int index) {
        return SETTINGS[index] != 0;
    }

    private static long userScrollMs() {
        return Math.round(clamp(s(P_FREE_SCROLL_SEC), 0f, 15f) * 1000f);
    }

    // -- one line of the lyrics

    private static final class Row {
        String text;
        boolean blank;
        boolean synthetic; // auto-inserted music-gap pause row (not present in lyrics.lines)
        boolean divider;   // the line between two songs of an endless text (Succubus Player's lyrics_next.py)
        boolean plain;     // a line of a text without timings in an endless text: spread over its song, never lit
        boolean past;      // a line of the last song in an endless text: a tap does not go back to it
        boolean group;     // ensemble / chorus voice (aligned centered when duet alignment is enabled)
        float drum = 1f;   // a plain line's brightness on the drum, as frameWheel gives a text without timings
        float laidY;       // where the frame laid it, before the drum moved a plain line
        double start;      // seconds
        double end;        // when the line ends (next line's start, or later if words/TTML overlap)
        double ownEnd;     // explicit end from TTML/extras when available
        double vocalEnd;   // the last word/backing end, or end
        double[] wordStart;
        double[] wordEnd;
        int[] wordFrom;
        int[] wordTo;
        int voice;
        boolean predicted;  // the words are guessed (Predict), not the song's own
        String backing;
        double[] bgStart;   // the backing line's own words, when it has them
        double[] bgEnd;
        int[] bgFrom;
        int[] bgTo;
        String sub;
        StaticLayout layout;
        StaticLayout backingLayout;
        StaticLayout subLayout;
        RenderNode node;
        RenderNode lit;    // the lit part, recorded every frame it is lit, and its blurred copy: the glow
        RenderNode glow;
        boolean recorded;
        float height;      // unscaled
        float x;           // left edge of the layouts
        float pivot;
        int align;         // 0 start, 1 centre, 2 end
        // cached OnlySweep word maps (rebuilt only when row/reveal changes, never per frame)
        float[][] sweepPts;
        double sweepPtsReveal = -1;
        boolean sweepPtsReady;
        float[][] bgSweepPts;
        double bgSweepPtsReveal = -1;
        boolean bgSweepPtsReady;
        // this frame
        float v;
        float y;
        float scale = 1f;
        float scaleX = 1f;
        float blur = -1f;
        // an endless text that goes on (P-256)
        boolean kept;      // shown before the text changed: its layouts and picture are the old ones, still good
        float laidSize;    // the letters it was laid with
        long came;         // it was added under the shown lines at this time: it comes in softly; 0 stands
    }

    private final ArrayList<Row> rows = new ArrayList<>();
    private final TextPaint paint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint smallPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint dividerPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint plainPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint backingPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint subPaint = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final Paint rulePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint dots = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final int[] sweepGradColors = new int[4];
    private final float[] sweepGradStops = new float[4];
    private Typeface normalFace;
    private Typeface normalFaceFor;
    private float density;  // of the drawing: in a small card every dp shrinks with the letters (fit)
    private final float touch;  // the screen's own, for the finger
    private float smallPx;  // the letters' size the popup player gives, 0 elsewhere
    private boolean smallExact;  // ... with P_TEXT_SCALE left out: the rows were counted
    private int ownAlign = -1;  // the popup's own alignment, -1: P_ALIGN
    private int pace;  // ms between the frames of a song that only goes on, 0: the screen's rate
    private static final float FULL_SP = 22f;  // the module's size of a timed line, what the dp settings are made for
    private Lyrics lyrics;
    private String credit;
    private StaticLayout creditLayout;
    private CharSequence linked;       // the playing song's credit (credit()): instead of the client's plain one
    private float creditTop = Float.NaN;  // where it was drawn last, without the lift; NaN: not on the screen
    private CharSequence pastLinked;   // the last song's, whose lines stand over the playing one's
    private StaticLayout pastLayout;
    private float pastTop = Float.NaN;
    private int ownEnd = -1, pastEnd = -1;  // the rows with the next song's name, after the playing song's lines and the last one's
    // "Save the lyrics into the song" under the last line (BroNik 2026-12-11): the label and what a tap on it runs
    private Typeface face;
    private float textPx;
    private int color = 0xFFFFFFFF;
    private boolean synced;
    private int laidWidth = -1;

    // the song's clock
    private double clockBase = -1;   // ms
    private long clockAt;
    private long sampledAt;
    private boolean playing;
    private float speed = 1f;
    private MessageObject message;

    // scrolling
    private float scrollPx;
    private int active = -1;
    // a line of the player's endless text that starts with this marks where the next song begins; the client's own
    // lyrics screen shows the same line as plain text ("──── Title · Artist ────"), so the marker is invisible
    private static final String DIVIDER = "\u2063";
    private static final String PLAIN = "\u2064";
    private static final String PAST = "\u2062";  // kept in the text: zero width, and the words' places count it
    private static final float PLAIN_RATIO = 18f / 22f;  // the module's sizes: a text without timings to a timed one
    private static final float DIVIDER_RULE_DP = 40;  // the least each rule beside the song's name is long
    private static final float DIVIDER_PAD_DP = 18;   // room above and below it
    private float glideFrom;
    private long glideAt = -1;
    private float glideMs;          // how long the running glide takes: longer for a longer way
    private boolean glideSoft;
    private float lastTarget = Float.NaN;  // the sung line's place last frame: a jump of it is glided, not shown
    private boolean placed;         // the lines of this text stood at the sung one once: until then they go there at once
    private float topSlack;         // how far above the top the scroll may stand after the past song went (it shrinks)      // the running glide starts slowly too (a long way: several lines at once)
    private float blurMix = 1f;  // the depth blur, eased: none while a text without timings plays
    private long textSong = Long.MIN_VALUE;  // the playing message (id) the text was given for
    // a frame-by-frame log of the scroll for tuning, off unless asked: adb shell setprop log.tag.LyricFyPane DEBUG
    private static long traceCheckedAt;
    private static final long COME_IN_MS = 400;
    private static boolean tracing;

    private static boolean tracing() {
        final long now = SystemClock.uptimeMillis();
        if (now - traceCheckedAt > 1000) {
            traceCheckedAt = now;
            tracing = android.util.Log.isLoggable("LyricFyPane", android.util.Log.DEBUG);
        }
        return tracing;
    }

    private double heldP = Double.NaN;  // the last position while the text was its song's: held after the song changes
    private boolean blurMoving;
    private long userUntil;
    private final OverScroller flinger;
    private VelocityTracker tracker;
    private float downX;
    private float downY;
    private float lastY;
    private boolean dragging;
    private final int slop;
    private float wheelVelocity;
    private long lastFrame;

    private Pane(Context context) {
        super(context);
        density = touch = context.getResources().getDisplayMetrics().density;
        flinger = new OverScroller(context);
        slop = ViewConfiguration.get(context).getScaledTouchSlop();
        dots.setStyle(Paint.Style.FILL);
    }

    @Override
    protected void onAttachedToWindow() {
        super.onAttachedToWindow();
        if (!LIVE.contains(this)) {
            LIVE.add(this);
        }
    }

    @Override
    protected void onDetachedFromWindow() {
        super.onDetachedFromWindow();
        LIVE.remove(this);
        stopTransient(true);
    }

    private void stopTransient(boolean releaseNodes) {
        final android.animation.ValueAnimator was = leaving;
        leaving = null;
        if (was != null) {
            was.cancel();
        }
        cancelComingIn();
        animate().cancel();
        removeCallbacks(watch);
        removeCallbacks(paced);
        removeCallbacks(singleTap);
        removeCallbacks(scrubTick);
        holdGeneration++;
        if (scrubbing) {
            scrubbing = false;
            timed = null;
            if (pausedByScrub && message != null) {
                MediaController.getInstance().playMessage(message);
            }
            pausedByScrub = false;
        }
        dragging = false;
        horizontal = false;
        fingerDown = false;
        if (tracker != null) {
            tracker.recycle();
            tracker = null;
        }
        if (releaseNodes) {
            discardAll();
        }
    }

    private void discardAll() {
        for (Row row : rows) {
            discard(row);
        }
    }

    private static void discard(Row row) {
        for (RenderNode node : new RenderNode[]{row.node, row.lit, row.glow}) {
            if (node != null) {
                node.discardDisplayList();
            }
        }
        row.recorded = false;
    }

    private void clear() {
        stopTransient(true);
        rows.clear();
        lyrics = null;
        message = null;
        creditLayout = pastLayout = null;
        linked = pastLinked = null;
        active = -1;
        placed = false;
        lift = 0f;
        textFade = 1f;
    }

    private void set(Lyrics lyrics, String credit, Typeface face, float textPx, int color) {
        final boolean same = lyrics == this.lyrics;
        // the player's endless text drops the oldest song at the top when the song changes: the lines under it stay
        // where they are on the screen (the scroll moves up by what went), instead of gliding through them
        float dropped = 0;
        int k = 0;
        boolean retimed = false;
        if (!same && lyrics != null && lyrics.lines != null && laidWidth > 0) {
            // lines kept from the top come first: a song whose chorus repeats its first lines matched a drop further
            // down, and the scroll jumped by a whole verse when the next song's lines were added (BroNik 2026-12-14)
            retimed = sameLines(lyrics.lines, active);
            if (!retimed) {
                k = droppedAbove(lyrics.lines, active);
                if (k > 0) {
                    dropped = rows.get(k).laidY;  // not where the drum moved it
                }
            }
        }
        // the same lines on another clock (the song changed under an endless text) or the same lines less the top
        // ones: the scroll goes on as it went, a glide included, instead of starting over
        final boolean goOn = k > 0 || retimed;
        final int activeRaw = active >= 0 && active < rows.size() ? countRawBefore(active) : -1;
        final boolean activeWasSynth = active >= 0 && active < rows.size() && rows.get(active).synthetic;
        final int droppedRaw = k > 0 ? countRawBefore(k) : 0;
        final long keptGlideAt = glideAt;
        final float keptTarget = lastTarget;
        final float keptGlideFrom = glideFrom - dropped;
        // another text of the same song while one is shown (a better one found late): the scroll glides from where it
        // stood to the sung line of the new one, instead of jumping there
        final long keptUserUntil = userUntil;
        final boolean keptLook = laidWidth > 0 && this.face == face && this.textPx == textPx && this.color == color;
        // where the playing song's credit stands: it moves to its new place with the next song's name under it
        final float creditAt = goOn && !Float.isNaN(creditTop) ? creditTop + scrollPx - dropped : Float.NaN;
        final boolean swap = !goOn && !same && placed && laidWidth > 0 && !rows.isEmpty() && lyrics != null
                && textSong != Long.MIN_VALUE && textSong == songId(MediaController.getInstance());
        this.lyrics = lyrics;
        this.credit = credit;
        this.face = face;
        this.textPx = textPx;
        this.color = color;
        hostColorCheckedAt = 0;
        if (!same) {
            lastTarget = Float.NaN;
            active = -1;
            glideAt = -1;
            topSlack = 0;
            placed = false;
            userUntil = 0;
            clockBase = -1;
            wheelVelocity = 0;
            textSong = songId(MediaController.getInstance());
        }
        final int before = rows.size();
        final float scrollBefore = scrollPx;
        final long t0 = SystemClock.elapsedRealtimeNanos();
        if (goOn) {
            carryFrom = new ArrayList<>(rows);
            carryShift = k;
            carryLook = keptLook;
        }
        try {
            rebuild();
        } finally {
            carryFrom = null;
        }
        final long rebuildUs = (SystemClock.elapsedRealtimeNanos() - t0) / 1000;
        if (goOn) {
            // not clamped at 0: a line that stood a bit below the top stays there, the glide takes it on
            scrollPx -= dropped;
            lastTarget = keptTarget - dropped;  // the lines moved up with the scroll: no jump to glide
            topSlack = Math.max(0, -scrollPx);
            active = activeRaw >= droppedRaw ? rowIndexForRaw(activeRaw - droppedRaw, activeWasSynth) : -1;
            glideAt = keptGlideAt;
            glideFrom = keptGlideFrom;
            placed = true;
            userUntil = keptUserUntil;  // someone reads another place of the text: it stays there
            if (dropped != 0 && !flinger.isFinished()) {
                flinger.forceFinished(true);  // it counts from the old top
            }
            creditFrom = creditAt;
            creditMoveAt = Float.isNaN(creditAt) ? 0 : SystemClock.elapsedRealtime();
        } else if (swap) {
            placed = true;  // active stays -1: the next frame starts a glide from here to the sung line
        }
        if (tracing()) {
            android.util.Log.d("LyricFyPane", "set rebuild " + rebuildUs / 1000 + " ms same=" + same + " rows " + before + "->" + rows.size() + " dropped=" + dropped
                    + " scroll " + scrollBefore + "->" + scrollPx + " synced=" + synced + " song=" + textSong);
        }
    }

    private int countRawBefore(int rowIndex) {
        int raw = 0;
        final int limit = Math.min(rowIndex, rows.size());
        for (int i = 0; i < limit; i++) {
            if (!rows.get(i).synthetic) {
                raw++;
            }
        }
        return raw;
    }

    private int rowIndexForRaw(int rawIndex, boolean preferSynthBefore) {
        if (rawIndex < 0) {
            return -1;
        }
        int seen = 0;
        for (int i = 0; i < rows.size(); i++) {
            if (rows.get(i).synthetic) {
                continue;
            }
            if (seen == rawIndex) {
                return preferSynthBefore && i > 0 && rows.get(i - 1).synthetic ? i - 1 : i;
            }
            seen++;
        }
        return -1;
    }

    /** True when the new text starts with the shown lines (other times, the past song's mark, the next song's lines
     *  added below are all right), or with them down to the lit one and a little past it: what changed lies below the
     *  sung line (the player's endless text, the next song's lines or the change into it made anew when AutoMix plans
     *  the change), and the scroll goes on instead of jumping to the line (BroNik 2026-12-14). */
    private boolean sameLines(ArrayList<Lyrics.Line> lines, int lit) {
        if (rows.isEmpty()) {
            return false;
        }
        int same = 0;
        int rawLit = -1;
        int totalRaw = 0;
        boolean matched = true;
        for (int r = 0; r < rows.size(); r++) {
            if (r == lit) {
                rawLit = totalRaw;
            }
            final Row row = rows.get(r);
            if (row.synthetic) {
                continue;
            }
            totalRaw++;
            if (matched) {
                if (same < lines.size() && unpast(shownText(lines.get(same).text)).equals(unpast(row.text))) {
                    same++;
                } else {
                    matched = false;
                }
            }
        }
        return totalRaw > 0 && (same == totalRaw || (rawLit >= 0 && same > rawLit + 1));
    }

    private static String unpast(String text) {
        return text.startsWith(PAST) ? text.substring(PAST.length()) : text;
    }

    /** How many rows at the top of the shown text the new one starts without (it goes on with the rest), else 0.
     *  Skips synthetic pause rows when comparing against lyrics.lines so endless scroll stays exact. */
    private int droppedAbove(ArrayList<Lyrics.Line> lines, int lit) {
        if (lines.isEmpty() || rows.size() < 2) {
            return 0;
        }
        final int[] rawIdx = new int[rows.size()];
        int rawCount = 0;
        int rawLit = -1;
        for (int i = 0; i < rows.size(); i++) {
            if (i == lit) {
                rawLit = rawCount;
            }
            if (!rows.get(i).synthetic) {
                rawIdx[rawCount++] = i;
            }
        }
        if (rawCount < 2) {
            return 0;
        }
        final int window = Math.min(4, lines.size());
        for (int rk = 1; rk + window <= rawCount; rk++) {
            final int need = Math.min(Math.min(rawCount - rk, lines.size()), Math.max(window, rawLit - rk + 2));
            boolean match = true;
            boolean words = false;
            for (int m = 0; m < need && match; m++) {
                final String text = unpast(shownText(lines.get(m).text));
                match = text.equals(unpast(rows.get(rawIdx[rk + m]).text));
                words |= !text.trim().isEmpty();
            }
            if (match && words) {
                return rawIdx[rk];
            }
        }
        return 0;
    }

    private static String shownText(String text) {
        if (text == null) {
            return "";
        }
        if (text.startsWith(PAST + PLAIN)) {
            return PAST + text.substring(PAST.length() + PLAIN.length());
        }
        if (text.startsWith(PLAIN)) {
            return text.substring(PLAIN.length());
        }
        return text.startsWith(DIVIDER) ? text.substring(DIVIDER.length()).replace("\u2500", "").trim() : text;
    }

    /** Voices, backing line, translation and word timings: lyrics lines of exteraGram 13.2 on. */
    private static final boolean RICH = hasField(Lyrics.Line.class, "voice");
    private static final boolean HAS_GET_END = hasMethod(Lyrics.Line.class, "getEnd");
    // exteraGram 13.1 (AyuGram) words/voices/backing, plus 3rd voice / ensemble metadata on 13.2 (succubus.py)
    private static final java.util.WeakHashMap<Object, String> EXTRAS = new java.util.WeakHashMap<>();
    private ArrayList<Row> carryFrom;  // the lines shown before, while a text that goes on from them is laid (set)
    private int carryShift;            // how many of them the new text starts without
    private boolean carryLook;         // the letters are the same too: what was laid and drawn for them stays
    private static final long COME_MS = 450;  // the lines added under a text, and its credit's way to its new place
    private float creditFrom = Float.NaN;     // in the text, not on the screen
    private long creditMoveAt;                // 0: the credit stands

    /**
     * Per line of these lyrics: [voice, [[start ms, end ms, from, to]...], backing text or null,
     * [[...] the backing's words], end ms or null, group (0|1)] or null, as JSON, one entry per line of lyrics.lines.
     */
    public static void extras(Object lyrics, String json) {
        if (lyrics == null) {
            return;
        }
        synchronized (EXTRAS) {
            if (json == null) {
                EXTRAS.remove(lyrics);
            } else {
                EXTRAS.put(lyrics, json);
            }
        }
        // When extras arrive asynchronously (off the UI thread in AyuGram 13.1), refresh any live pane showing them.
        if (json != null && android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) {
            for (Pane pane : new ArrayList<>(LIVE)) {
                if (pane.lyrics == lyrics && !pane.rows.isEmpty()) {
                    pane.refreshExtras();
                }
            }
        }
    }

    /** [[start ms, text]...] of the client's lines as JSON: from Python each line is several calls, on the UI thread. */
    public static String texts(Object lyrics) {
        final org.json.JSONArray all = new org.json.JSONArray();
        for (Lyrics.Line line : ((Lyrics) lyrics).lines) {
            all.put(new org.json.JSONArray().put(line.time).put(line.text == null ? "" : line.text));
        }
        return all.toString();
    }

    private void refreshExtras() {
        final float keptScroll = scrollPx;
        final float keptTarget = lastTarget;
        final float keptSlack = topSlack;
        final int activeRaw = active >= 0 && active < rows.size() ? countRawBefore(active) : -1;
        final boolean activeWasSynth = active >= 0 && active < rows.size() && rows.get(active).synthetic;
        final boolean keptPlaced = placed;
        final long keptGlideAt = glideAt;
        final float keptGlideFrom = glideFrom;
        carryFrom = new ArrayList<>(rows);
        carryShift = 0;
        carryLook = laidWidth > 0;
        try {
            rebuild();
        } finally {
            carryFrom = null;
        }
        scrollPx = keptScroll;
        lastTarget = keptTarget;
        topSlack = keptSlack;
        active = activeRaw >= 0 ? rowIndexForRaw(activeRaw, activeWasSynth) : -1;
        placed = keptPlaced;
        glideAt = keptGlideAt;
        glideFrom = keptGlideFrom;
        invalidate();
    }

    private void applyExtras() {
        final String json;
        synchronized (EXTRAS) {
            json = EXTRAS.get(lyrics);
        }
        if (json == null) {
            return;
        }
        try {
            final org.json.JSONArray all = new org.json.JSONArray(json);
            if (all.length() != rows.size()) {
                return;
            }
            for (int i = 0; i < rows.size(); i++) {
                final org.json.JSONArray entry = all.optJSONArray(i);
                if (entry == null) {
                    continue;
                }
                final Row row = rows.get(i);
                final int voice = entry.optInt(0, 0);
                final boolean group = entry.length() > 5 && entry.optInt(5, 0) != 0;
                if (RICH) {
                    // exteraGram 13.2 already supplies words/backing/translation; enrich only 3rd+ voice, ensemble & end.
                    if (voice >= 2) {
                        row.voice = voice;
                    }
                    if (group) {
                        row.group = true;
                    }
                    if (row.ownEnd <= row.start && entry.length() > 4 && !entry.isNull(4)) {
                        final double endSec = entry.optDouble(4, 0) / 1000.0;
                        if (endSec > row.start) {
                            row.ownEnd = endSec;
                        }
                    }
                    continue;
                }
                row.voice = voice;
                row.group = group;
                final org.json.JSONArray words = entry.optJSONArray(1);
                if (words != null && words.length() > 0) {
                    final int n = words.length();
                    row.wordStart = new double[n];
                    row.wordEnd = new double[n];
                    row.wordFrom = new int[n];
                    row.wordTo = new int[n];
                    fill(words, row.text.length(), row.wordStart, row.wordEnd, row.wordFrom, row.wordTo);
                }
                final String backing = entry.isNull(2) ? null : entry.optString(2, null);
                if (backing != null && !backing.trim().isEmpty()) {
                    row.backing = backing;
                    final org.json.JSONArray bw = entry.optJSONArray(3);
                    if (bw != null && bw.length() > 0) {
                        final int n = bw.length();
                        row.bgStart = new double[n];
                        row.bgEnd = new double[n];
                        row.bgFrom = new int[n];
                        row.bgTo = new int[n];
                        fill(bw, backing.length(), row.bgStart, row.bgEnd, row.bgFrom, row.bgTo);
                    }
                }
                if (entry.length() > 4 && !entry.isNull(4)) {
                    final double endSec = entry.optDouble(4, 0) / 1000.0;
                    if (endSec > row.start) {
                        row.ownEnd = endSec;
                    }
                }
            }
        } catch (Throwable ignored) {
            // a malformed entry: the lines stay as the client gave them
        }
    }

    /** 13.1: the extras cover only the playing song's lines, so in the player's endless text the lines kept on the
     *  screen when the song changes (the last song's, on the new clock) keep the words they were sung with: without
     *  them the lines went from a sweep word by word to whole lines lit at once (BroNik 2026-12-16). */
    private void carryWords() {
        final ArrayList<Row> old = carryFrom;
        if (old == null) {
            return;
        }
        int oldIdx = carryShift;
        for (int i = 0; i < rows.size(); i++) {
            while (oldIdx < old.size() && old.get(oldIdx).synthetic) {
                oldIdx++;
            }
            if (oldIdx >= old.size()) {
                break;
            }
            final Row row = rows.get(i);
            final Row was = old.get(oldIdx++);
            if (row.divider || was.divider || row.wordStart != null || row.backing != null
                    || (was.wordStart == null && was.backing == null && !was.group && was.voice < 2)
                    || !unpast(row.text).equals(unpast(was.text))) {
                continue;
            }
            final double dt = row.start - was.start;
            final int dc = row.text.length() - was.text.length();  // the last song's mark came before the words
            row.voice = was.voice;
            row.group = was.group;
            if (was.wordStart != null) {
                row.wordStart = moved(was.wordStart, dt);
                row.wordEnd = moved(was.wordEnd, dt);
                row.wordFrom = moved(was.wordFrom, dc, row.text.length());
                row.wordTo = moved(was.wordTo, dc, row.text.length());
            }
            if (was.backing != null) {
                row.backing = was.backing;
                row.bgStart = was.bgStart != null ? moved(was.bgStart, dt) : null;
                row.bgEnd = was.bgEnd != null ? moved(was.bgEnd, dt) : null;
                row.bgFrom = was.bgFrom;
                row.bgTo = was.bgTo;
            }
            if (was.ownEnd > was.start) {
                row.ownEnd = was.ownEnd + dt;
            }
        }
    }

    private static double[] moved(double[] times, double dt) {
        final double[] out = new double[times.length];
        for (int i = 0; i < times.length; i++) {
            out[i] = times[i] + dt;
        }
        return out;
    }

    private static int[] moved(int[] places, int dc, int length) {
        final int[] out = new int[places.length];
        for (int i = 0; i < places.length; i++) {
            out[i] = Math.max(0, Math.min(length, places[i] + dc));
        }
        return out;
    }

    private static void fill(org.json.JSONArray words, int length, double[] start, double[] end, int[] from, int[] to)
            throws org.json.JSONException {
        for (int w = 0; w < words.length(); w++) {
            final org.json.JSONArray word = words.getJSONArray(w);
            start[w] = word.getDouble(0) / 1000.0;
            end[w] = word.getDouble(1) / 1000.0;
            from[w] = Math.max(0, Math.min(length, word.getInt(2)));
            to[w] = Math.max(from[w], Math.min(length, word.getInt(3)));
        }
    }

    private static boolean hasField(Class<?> type, String name) {
        try {
            type.getField(name);
            return true;
        } catch (Throwable e) {
            return false;
        }
    }

    private static boolean hasMethod(Class<?> type, String name) {
        try {
            type.getMethod(name);
            return true;
        } catch (Throwable e) {
            return false;
        }
    }

    private static void rich(Row row, Lyrics.Line line) {
        row.voice = line.voice;
        if (HAS_GET_END) {
            try {
                final long endMs = line.getEnd();
                if (endMs > line.time) {
                    row.ownEnd = endMs / 1000.0;
                }
            } catch (Throwable ignored) {
            }
        }
        row.backing = line.background != null && line.background.text != null && !line.background.text.isEmpty() ? line.background.text : null;
        row.sub = line.translation != null ? line.translation : line.romanization;
        if (row.backing != null && line.background.words != null && line.background.words.length > 0) {
            final Lyrics.Word[] bw = line.background.words;
            row.bgStart = new double[bw.length];
            row.bgEnd = new double[bw.length];
            row.bgFrom = new int[bw.length];
            row.bgTo = new int[bw.length];
            for (int w = 0; w < bw.length; w++) {
                row.bgStart[w] = bw[w].start / 1000.0;
                row.bgEnd[w] = bw[w].end / 1000.0;
                row.bgFrom[w] = Math.max(0, Math.min(row.backing.length(), bw[w].from));
                row.bgTo[w] = Math.max(row.bgFrom[w], Math.min(row.backing.length(), bw[w].to));
            }
        }
        final Lyrics.Word[] words = line.words;
        if (words != null && words.length > 0) {
            final int n = words.length;
            row.wordStart = new double[n];
            row.wordEnd = new double[n];
            row.wordFrom = new int[n];
            row.wordTo = new int[n];
            for (int w = 0; w < n; w++) {
                row.wordStart[w] = words[w].start / 1000.0;
                row.wordEnd[w] = words[w].end / 1000.0;
                row.wordFrom[w] = Math.max(0, Math.min(row.text.length(), words[w].from));
                row.wordTo[w] = Math.max(row.wordFrom[w], Math.min(row.text.length(), words[w].to));
            }
        }
    }

    /** What the shown lines were laid and drawn as goes on with them, so a frame lays only the lines that are new; those
     *  come in softly. */
    private void keepLaid() {
        final ArrayList<Row> old = carryFrom;
        final long now = SystemClock.elapsedRealtime();
        int at = carryShift;
        int i = 0;
        for (; i < rows.size(); i++) {
            final Row row = rows.get(i);
            if (row.synthetic) {
                continue;
            }
            while (at < old.size() && old.get(at).synthetic) {
                at++;
            }
            if (at >= old.size() || !unpast(row.text).equals(unpast(old.get(at).text))) {
                break;
            }
            final Row was = old.get(at++);
            row.came = was.came;
            if (!carryLook || was.layout == null || row.blank || row.divider != was.divider || row.plain != was.plain
                    || !row.text.equals(was.text) || !java.util.Objects.equals(row.backing, was.backing)
                    || !java.util.Objects.equals(row.sub, was.sub)) {
                continue;
            }
            row.kept = true;
            row.layout = was.layout;
            row.backingLayout = was.backingLayout;
            row.subLayout = was.subLayout;
            row.height = was.height;
            row.align = was.align;
            row.laidSize = was.laidSize;
            row.node = was.node;
            row.lit = was.lit;
            row.glow = was.glow;
            row.recorded = was.recorded;
            row.blur = was.blur;
            row.drum = was.drum;
            was.node = was.lit = was.glow = null;
        }
        for (; i < rows.size(); i++) {
            rows.get(i).came = now;
        }
        for (Row was : old) {
            discard(was);
        }
    }

    private void rebuild() {
        if (carryFrom == null) {
            discardAll();
        }
        final int width = laidWidth;
        rows.clear();
        laidWidth = -1;
        if (lyrics == null || lyrics.lines == null) {
            invalidate();
            return;
        }
        synced = lyrics.synced;
        final ArrayList<Lyrics.Line> lines = lyrics.lines;
        for (int i = 0; i < lines.size(); i++) {
            final Lyrics.Line line = lines.get(i);
            final Row row = new Row();
            row.text = shownText(line.text);
            row.divider = line.text != null && line.text.startsWith(DIVIDER);
            row.past = line.text != null && line.text.startsWith(PAST);
            row.plain = line.text != null && line.text.startsWith(row.past ? PAST + PLAIN : PLAIN);
            row.blank = !row.divider && row.text.trim().isEmpty();
            row.start = line.time / 1000.0;
            if (RICH) {
                rich(row, line);  // exteraGram 13.1 (AyuGram) has text and time only
            }
            rows.add(row);
        }
        applyExtras();
        if (!RICH) {
            carryWords();
        }
        // a line lives at least until the next one that starts later, and stays alive through its own words/backing/TTML end
        // so overlapping lines (duets, sustained notes, JOIN chains) can play simultaneously
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            double next = Double.NaN;  // times may be below 0: the last song's lines in an endless text
            for (int j = i + 1; j < rows.size(); j++) {
                if (rows.get(j).start > row.start + 1e-6) {
                    next = rows.get(j).start;
                    break;
                }
                if (rows.get(j).divider) {
                    break;  // the next song's lines may start before this one ends: they do not end it
                }
            }
            double end = !Double.isNaN(next) ? next : row.start + 5.0;
            if (row.ownEnd > end) {
                end = row.ownEnd;
            }
            if (row.wordEnd != null) {
                for (double e : row.wordEnd) {
                    if (e > end) {
                        end = e;
                    }
                }
            }
            if (row.bgEnd != null) {
                for (double e : row.bgEnd) {
                    if (e > end) {
                        end = e;
                    }
                }
            }
            row.end = end;
        }
        if (synced && on(P_AUTO_PAUSE)) {
            insertAutoPauses();
        }
        if (synced) {
            predict();
        }
        for (Row row : rows) {
            double vocal = row.start;
            boolean hasTimed = false;
            if (row.wordEnd != null) {
                hasTimed = true;
                for (double e : row.wordEnd) {
                    vocal = Math.max(vocal, e);
                }
            }
            if (row.bgEnd != null) {
                hasTimed = true;
                for (double e : row.bgEnd) {
                    vocal = Math.max(vocal, e);
                }
            }
            if (row.ownEnd > vocal) {
                vocal = row.ownEnd;
                hasTimed = true;
            }
            row.vocalEnd = hasTimed && vocal > row.start ? vocal : row.end;
            if (row.vocalEnd > row.end) {
                row.end = row.vocalEnd;
            }
        }
        if (carryFrom != null) {
            keepLaid();
        }
        if (carryFrom == null || width <= 0) {
            requestLayout();  // a text that goes on changes nothing for the views around it
        }
        invalidate();
    }

    /** Inserts synthetic music-gap pause rows when an intro or inter-line silence is >= MUSIC_GAP (5 s). */
    private void insertAutoPauses() {
        if (rows.isEmpty()) {
            return;
        }
        final ArrayList<Row> out = new ArrayList<>(rows.size() + 8);
        final Row first = rows.get(0);
        if (!first.blank && !first.divider && !first.plain && !first.past && first.start >= MUSIC_GAP) {
            final Row intro = new Row();
            intro.text = "";
            intro.blank = true;
            intro.synthetic = true;
            intro.start = 0.0;
            intro.end = first.start;
            intro.vocalEnd = first.start;
            out.add(intro);
        }
        double sangUntil = -1e9;
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            out.add(row);
            if (row.divider || row.plain) {
                sangUntil = -1e9;
                continue;
            }
            if (row.blank) {
                sangUntil = Math.max(sangUntil, row.end);
                continue;
            }
            double explicitEnd = row.ownEnd > row.start ? row.ownEnd : -1.0;
            if (row.wordEnd != null) {
                for (double e : row.wordEnd) {
                    if (e > explicitEnd) {
                        explicitEnd = e;
                    }
                }
            }
            if (row.bgEnd != null) {
                for (double e : row.bgEnd) {
                    if (e > explicitEnd) {
                        explicitEnd = e;
                    }
                }
            }
            final double estEnd = explicitEnd > row.start
                    ? explicitEnd
                    : row.start + Math.min(10.0, Math.max(2.0, unpast(row.text).length() / 7.0));
            sangUntil = Math.max(sangUntil, estEnd);
            if (i + 1 >= rows.size()) {
                continue;
            }
            final Row next = rows.get(i + 1);
            if (next.blank || next.divider || next.plain || next.start <= row.start + 0.01) {
                continue;
            }
            if (next.start - sangUntil >= MUSIC_GAP) {
                // Trim preceding row end so it dims cleanly when singing ends and the pause dots take over.
                if (sangUntil > row.start && sangUntil < row.end) {
                    row.end = sangUntil;
                }
                final Row pause = new Row();
                pause.text = "";
                pause.blank = true;
                pause.synthetic = true;
                pause.past = row.past && next.past;
                pause.start = sangUntil;
                pause.end = next.start;
                pause.vocalEnd = next.start;
                out.add(pause);
            }
        }
        if (out.size() != rows.size()) {
            rows.clear();
            rows.addAll(out);
        }
    }

    // -- LFy Predict: words guessed for lines that only have a start; syllables for every line when asked

    private void predict() {
        final boolean guess = on(P_PREDICT);
        final boolean sounds = on(P_SOUNDS);
        if (!guess && !sounds) {
            return;
        }
        final int count = rows.size();
        final double lastStart = count > 0 ? rows.get(count - 1).start : 0;
        final int[][][] syl = new int[count][][];
        final double[] window = new double[count];
        final boolean[] want = new boolean[count];
        final String[] keys = new String[count];
        final ArrayList<Double> trackRates = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            final Row row = rows.get(i);
            if (row.blank || row.divider || row.plain) {
                continue;
            }
            keys[i] = Predict.repeatKey(row.text);
            window[i] = lastStart > row.start + 1e-6 ? Math.max(0.05, row.end - row.start) : Predict.LAST_WINDOW;
            if (guess && row.wordStart == null) {
                syl[i] = Predict.syllables(row.text);
                want[i] = syl[i].length > 0;
                if (want[i] && !Predict.cjk(row.text)) {
                    trackRates.add(window[i] / syl[i].length);
                }
            }
        }
        // the shortest sound: from the block's own lines when it has enough, else from the whole song
        final double trackMin = Math.max(Predict.MIN_SOUND, Predict.percentile(trackRates, 0.15, 0.28));
        final double[] minSound = new double[count];
        int blockStart = 0;
        for (int i = 0; i <= count; i++) {
            final boolean cut = i == count || rows.get(i).blank || rows.get(i).divider
                    || i > blockStart && rows.get(i).start - rows.get(i - 1).start > Predict.BLOCK_GAP;
            if (!cut) {
                continue;
            }
            final ArrayList<Double> rates = new ArrayList<>();
            for (int k = blockStart; k < i; k++) {
                if (want[k] && !Predict.cjk(rows.get(k).text)) {
                    rates.add(window[k] / syl[k].length);
                }
            }
            final double m = rates.size() >= Predict.MIN_BLOCK_LINES
                    ? Math.max(Predict.MIN_SOUND, Predict.percentile(rates, 0.10, trackMin)) : trackMin;
            for (int k = blockStart; k < i; k++) {
                minSound[k] = m;
            }
            blockStart = i < count && rows.get(i).blank ? i + 1 : i;
        }
        final double[] sing = new double[count];
        for (int i = 0; i < count; i++) {
            if (want[i]) {
                sing[i] = Predict.singing(syl[i].length, window[i], minSound[i]);
            }
        }
        // repeats: a line sung again is sung the same way, after the repeat that has real words when there is one
        final Row[] anchorOf = new Row[count];
        for (ArrayList<Integer> group : Predict.repeats(keys).values()) {
            final ArrayList<Double> spans = new ArrayList<>();
            Row anchor = null;
            for (int i : group) {
                final Row r = rows.get(i);
                if (r.wordStart != null && !r.predicted && r.wordStart.length >= 2) {
                    final double span = r.wordStart[r.wordStart.length - 1] - r.wordStart[0];
                    if (span > 0.05) {
                        spans.add(span);
                        anchor = anchor == null ? r : anchor;
                    }
                }
            }
            if (spans.isEmpty()) {
                for (int i : group) {
                    if (want[i] && window[i] >= syl[i].length * minSound[i]) {
                        spans.add(sing[i]);
                    }
                }
            }
            final double S = Predict.median(spans);
            if (S <= 0) {
                continue;
            }
            for (int i : group) {
                if (want[i]) {
                    sing[i] = Math.min(S, window[i]);
                    anchorOf[i] = anchor;
                }
            }
        }
        for (int i = 0; i < count; i++) {
            final Row row = rows.get(i);
            if (want[i]) {
                final int[][] s = syl[i];
                double[][] timing = anchorOf[i] != null ? transfer(anchorOf[i], row, s, sing[i], window[i]) : null;
                if (timing == null) {
                    timing = Predict.curve(s.length, sing[i]);
                }
                emit(row, s, timing[0], timing[1], sounds);
                row.predicted = true;
            } else if (sounds && row.wordStart != null && !row.blank) {
                splitWords(row);
            }
            if (guess && row.backing != null && row.bgStart == null && !row.blank) {
                final int[][] bgSyl = Predict.syllables(row.backing);
                if (bgSyl.length > 0) {
                    final double bgSing = Predict.singing(bgSyl.length, window[i], minSound[i]);
                    final double[][] bgTiming = Predict.curve(bgSyl.length, bgSing);
                    emitBacking(row, bgSyl, bgTiming[0], bgTiming[1], sounds);
                }
            } else if (sounds && row.backing != null && row.bgStart != null && !row.blank) {
                splitBacking(row);
            }
        }
    }

    /** The onsets of a repeat with real words, as fractions of its span, laid on this line's words (same count). */
    private static double[][] transfer(Row anchor, Row row, int[][] syl, double sing, double window) {
        final int words = syl[syl.length - 1][2] + 1;
        final int n = anchor.wordStart.length;
        if (words != n || n < 2) {
            return null;
        }
        final double t0 = anchor.wordStart[0];
        final double span = anchor.wordStart[n - 1] - t0;
        final double[] f = new double[n + 1];
        for (int w = 0; w < n; w++) {
            f[w] = Math.max(w > 0 ? f[w - 1] : 0, (anchor.wordStart[w] - t0) / span);
        }
        f[n] = 1.0 + 1.0 / n;
        final int[] wordFrom = new int[n];
        final int[] wordTo = new int[n];
        java.util.Arrays.fill(wordFrom, Integer.MAX_VALUE);
        for (int[] s : syl) {
            wordFrom[s[2]] = Math.min(wordFrom[s[2]], s[0]);
            wordTo[s[2]] = Math.max(wordTo[s[2]], s[1]);
        }
        final double[] onset = new double[syl.length];
        final double[] shown = new double[syl.length];
        final double limit = Math.max(0, window - Predict.MIN_SOUND);
        for (int k = 0; k < syl.length; k++) {
            final int w = syl[k][2];
            final double within = wordTo[w] > wordFrom[w] ? clamp((syl[k][0] - wordFrom[w]) / (float) (wordTo[w] - wordFrom[w]), 0, 1) : 0;
            onset[k] = Math.min(limit, (f[w] + (f[w + 1] - f[w]) * within) * sing);
            if (k > 0) {
                onset[k] = Math.max(onset[k], onset[k - 1]);
            }
        }
        for (int k = 0; k < syl.length; k++) {
            final double next = k + 1 < syl.length ? onset[k + 1] : Math.min(window, onset[k] + 0.4);
            shown[k] = Math.max(Predict.MIN_SOUND, (next - onset[k]) * (k + 1 < syl.length ? 1 - Predict.SOUND_GAP_SHARE : 1));
        }
        return new double[][]{onset, shown};
    }

    /** Sounds into the row's words: each syllable its own (sounds), or merged back into words. */
    private static void emit(Row row, int[][] syl, double[] onset, double[] shown, boolean sounds) {
        final int n = sounds ? syl.length : syl[syl.length - 1][2] + 1;
        row.wordStart = new double[n];
        row.wordEnd = new double[n];
        row.wordFrom = new int[n];
        row.wordTo = new int[n];
        fillEmit(row.start, syl, onset, shown, sounds, row.wordStart, row.wordEnd, row.wordFrom, row.wordTo);
    }

    private static void emitBacking(Row row, int[][] syl, double[] onset, double[] shown, boolean sounds) {
        final int n = sounds ? syl.length : syl[syl.length - 1][2] + 1;
        row.bgStart = new double[n];
        row.bgEnd = new double[n];
        row.bgFrom = new int[n];
        row.bgTo = new int[n];
        fillEmit(row.start, syl, onset, shown, sounds, row.bgStart, row.bgEnd, row.bgFrom, row.bgTo);
    }

    private static void fillEmit(double rowStart, int[][] syl, double[] onset, double[] shown, boolean sounds,
                                 double[] wordStart, double[] wordEnd, int[] wordFrom, int[] wordTo) {
        final int n = wordStart.length;
        if (sounds) {
            for (int k = 0; k < n; k++) {
                wordStart[k] = rowStart + onset[k];
                wordEnd[k] = rowStart + onset[k] + shown[k];
                wordFrom[k] = syl[k][0];
                wordTo[k] = syl[k][1];
            }
            return;
        }
        java.util.Arrays.fill(wordStart, -1);
        for (int k = 0; k < syl.length; k++) {
            final int w = syl[k][2];
            if (wordStart[w] < 0) {
                wordStart[w] = rowStart + onset[k];
                wordFrom[w] = syl[k][0];
            }
            wordEnd[w] = rowStart + onset[k] + shown[k];
            wordTo[w] = syl[k][1];
        }
    }

    /** Real word timings cut into syllables, each a share of its word's time by its letters. */
    private static void splitWords(Row row) {
        final ArrayList<double[]> out = splitArrays(row.text, row.wordStart, row.wordEnd, row.wordFrom, row.wordTo);
        row.wordStart = new double[out.size()];
        row.wordEnd = new double[out.size()];
        row.wordFrom = new int[out.size()];
        row.wordTo = new int[out.size()];
        writeSplit(out, row.wordStart, row.wordEnd, row.wordFrom, row.wordTo);
    }

    private static void splitBacking(Row row) {
        final ArrayList<double[]> out = splitArrays(row.backing, row.bgStart, row.bgEnd, row.bgFrom, row.bgTo);
        row.bgStart = new double[out.size()];
        row.bgEnd = new double[out.size()];
        row.bgFrom = new int[out.size()];
        row.bgTo = new int[out.size()];
        writeSplit(out, row.bgStart, row.bgEnd, row.bgFrom, row.bgTo);
    }

    private static ArrayList<double[]> splitArrays(String text, double[] wordStart, double[] wordEnd,
                                                 int[] wordFrom, int[] wordTo) {
        final ArrayList<double[]> out = new ArrayList<>();  // start, end, from, to
        final int[][] lineGiven = Predict.given(text);
        final int n = wordStart.length;
        for (int w = 0; w < n; w++) {
            final int a = wordFrom[w];
            final int b = wordTo[w];
            final double start = wordStart[w];
            final double next = w + 1 < n ? wordStart[w + 1] : start + 0.3;
            final double end = wordEnd[w] > start ? wordEnd[w] : Math.max(start + 0.1, next);
            final int[][] syl = syllablesForRange(text, lineGiven, a, b);
            if (syl.length <= 1) {
                out.add(new double[]{start, end, a, b});
                continue;
            }
            double t = start;
            for (int k = 0; k < syl.length; k++) {
                final int from = k == 0 ? a : a + syl[k][0];
                final int to = k == syl.length - 1 ? b : a + syl[k + 1][0];
                final double d = (end - start) * (to - from) / (double) (b - a);
                out.add(new double[]{t, t + d, from, to});
                t += d;
            }
        }
        return out;
    }

    private static int[][] syllablesForRange(String text, int[][] lineGiven, int a, int b) {
        if (b <= a) {
            return new int[0][];
        }
        if (lineGiven != null) {
            final ArrayList<int[]> sliced = new ArrayList<>();
            for (int[] s : lineGiven) {
                if (s[0] >= a && s[1] <= b) {
                    sliced.add(new int[]{s[0] - a, s[1] - a, 0});
                }
            }
            if (!sliced.isEmpty()) {
                return sliced.toArray(new int[0][]);
            }
        }
        return Predict.syllables(text.substring(a, b));
    }

    private static void writeSplit(ArrayList<double[]> out, double[] wordStart, double[] wordEnd,
                                   int[] wordFrom, int[] wordTo) {
        for (int k = 0; k < out.size(); k++) {
            final double[] s = out.get(k);
            wordStart[k] = s[0];
            wordEnd[k] = s[1];
            wordFrom[k] = (int) s[2];
            wordTo[k] = (int) s[3];
        }
    }

    // -- layout

    private void layoutRows(int width) {
        final long t0 = SystemClock.elapsedRealtimeNanos();
        layoutRowsTimed(width);
        if (tracing()) {
            android.util.Log.d("LyricFyPane", "layout " + (SystemClock.elapsedRealtimeNanos() - t0) / 1000000 + " ms rows " + rows.size());
        }
    }

    private void layoutRowsTimed(int width) {
        laidWidth = width;
        final float size = letters();
        paint.setTypeface(face);
        paint.setTextSize(size);
        paint.setColor(color);
        smallPaint.setTypeface(face);
        if (normalFaceFor != face) {
            normalFaceFor = face;
            normalFace = Typeface.create(face, Typeface.NORMAL);
        }
        dividerPaint.set(paint);
        dividerPaint.setTypeface(normalFace);
        dividerPaint.setTextSize(size * 0.5f);
        plainPaint.set(paint);
        plainPaint.setTextSize(size * PLAIN_RATIO);
        backingPaint.set(paint);
        backingPaint.setTextSize(size * clamp(s(P_BACKING_SCALE), 0.5f, 1.2f));
        subPaint.set(paint);
        subPaint.setTypeface(normalFace);
        subPaint.setTextSize(size * 0.62f);
        final int pad = pad();
        final int inner = Math.max(1, width - pad * 2);
        // MoreVoices: 1st voice left, 2nd voice right (when >= 2 solo lines), 3rd+ / ensemble centered. Each song of an
        // endless text by its own voices: the next song's second voice moved the lines of the one that sings (P-256)
        int first = 0;
        boolean duet = false;
        for (int at = 0; at < rows.size(); at++) {
            final Row row = rows.get(at);
            if (at == 0 || row.divider) {
                first = 0;
                int second = 0;
                for (int i = row.divider ? at + 1 : at; i < rows.size() && !rows.get(i).divider; i++) {
                    final Row one = rows.get(i);
                    if (one.blank || one.group || one.voice >= 2) {
                        continue;  // ensemble / 3rd+ voice does not count as solo 1st or 2nd
                    }
                    if (one.voice == Lyrics.VOICE_SECOND) {
                        second++;
                    } else {
                        first++;
                    }
                }
                duet = on(P_DUET) && first >= 2 && second >= 2;
            }
            int align = align();
            if (synced && on(P_DUET)) {
                if (row.group || row.voice >= 2) {
                    if (duet || first >= 2) {
                        align = 1;
                    }
                } else if (duet) {
                    align = row.voice == Lyrics.VOICE_SECOND ? 2 : 0;
                }
            }
            if (!synced) {
                align = align();
            }
            if (row.kept && row.laidSize == size && row.align == (row.divider ? 1 : align)) {
                row.kept = false;
                row.x = pad;
                row.pivot = row.align == 1 ? inner / 2f : row.align == 2 ? inner : 0;
                continue;
            }
            row.kept = false;
            row.laidSize = size;
            row.align = align;
            final Layout.Alignment alignment = align == 1 ? Layout.Alignment.ALIGN_CENTER
                    : align == 2 ? Layout.Alignment.ALIGN_OPPOSITE : Layout.Alignment.ALIGN_NORMAL;
            row.x = pad;
            row.pivot = align == 1 ? inner / 2f : align == 2 ? inner : 0;
            if (row.divider) {
                final int room = Math.max(1, inner - Math.round(2 * DIVIDER_RULE_DP * density));
                final int wanted = (int) Math.ceil(Layout.getDesiredWidth(row.text, dividerPaint));
                row.align = 1;
                row.pivot = inner / 2f;
                row.layout = StaticLayout.Builder.obtain(row.text, 0, row.text.length(), dividerPaint, Math.max(1, Math.min(wanted, room)))
                        .setAlignment(Layout.Alignment.ALIGN_CENTER).setIncludePad(false).setMaxLines(1)
                        .setEllipsize(android.text.TextUtils.TruncateAt.END).build();
                row.height = row.layout.getHeight() + 2 * DIVIDER_PAD_DP * density;
            } else if (row.blank) {
                row.layout = null;
                row.height = 24 * density;
            } else if (row.plain) {
                // a text without timings in an endless text looks as LyricFy draws such a text (BroNik 2026-12-13)
                final String shown = applyCase(row.text, false);
                row.layout = StaticLayout.Builder.obtain(shown, 0, shown.length(), plainPaint, inner)
                        .setAlignment(alignment).setIncludePad(false).build();
                row.height = row.layout.getHeight();
            } else {
                final String shown = applyCase(row.text, false);
                row.layout = StaticLayout.Builder.obtain(shown, 0, shown.length(), paint, inner)
                        .setAlignment(alignment).setIncludePad(false).build();
                row.height = row.layout.getHeight();
            }
            row.backingLayout = null;
            row.subLayout = null;
            if (row.backing != null) {
                final String shownBg = applyCase(row.backing, true);
                row.backingLayout = StaticLayout.Builder.obtain(shownBg, 0, shownBg.length(), backingPaint, inner)
                        .setAlignment(alignment).setIncludePad(false).build();
                row.height += row.backingLayout.getHeight() + 2 * density;
            }
            if (row.sub != null && !row.sub.isEmpty()) {
                row.subLayout = StaticLayout.Builder.obtain(row.sub, 0, row.sub.length(), subPaint, inner)
                        .setAlignment(alignment).setIncludePad(false).build();
                row.height += row.subLayout.getHeight() + 3 * density;
            }
            row.recorded = false;
            row.blur = -1f;
        }
        layCredit(inner);
    }

    private void layCredit(int inner) {
        creditTop = pastTop = Float.NaN;
        creditLayout = creditLayout(linked != null ? linked : credit, inner);
        ownEnd = pastEnd = -1;
        boolean own = false;
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            if (row.divider && own) {
                ownEnd = i;
                break;
            }
            if (row.divider && i > 0) {
                pastEnd = i;
            }
            own |= !row.divider && !row.past && !row.blank;
        }
        pastLayout = pastEnd > 0 ? creditLayout(pastLinked, inner) : null;
    }

    private StaticLayout creditLayout(CharSequence text, int inner) {
        if (text == null || text.length() == 0) {
            return null;
        }
        smallPaint.setTextSize(13 * density);
        smallPaint.setColor(color);
        return StaticLayout.Builder.obtain(text, 0, text.length(), smallPaint, inner)
                .setAlignment(align() == 1 ? Layout.Alignment.ALIGN_CENTER : Layout.Alignment.ALIGN_NORMAL).build();
    }

    /** The top of a song's credit in the text: in an endless text it stands in the room over the next song's name
     *  (end: that row), else under the last line. */
    private float creditY(StaticLayout layout, int end) {
        if (end > 0 && end < rows.size()) {
            final Row above = rows.get(end - 1);
            final float from = above.y + above.height * above.scale;
            // nearer to its own text than to the next song's name
            return from + Math.max(0f, (rows.get(end).y + DIVIDER_PAD_DP * density - from - layout.getHeight()) * 0.3f);
        }
        final Row last = rows.get(rows.size() - 1);
        return last.y + last.height * last.scale + 28 * density;
    }

    private static final float CREDIT_ALPHA = 0.3f;  // quieter than the next song's name (BroNik 2026-12-25)

    /** Draws a credit; where its top is, NaN off the screen. */
    private float drawCredit(Canvas canvas, StaticLayout layout, int end, float height) {
        if (layout == null || rows.isEmpty()) {
            return Float.NaN;
        }
        float at = creditY(layout, end);
        if (layout == creditLayout && creditMoveAt > 0) {
            final float left = 1f - come(creditMoveAt);
            at += (creditFrom - at) * left;
            if (left <= 0f) {
                creditMoveAt = 0;
            }
        }
        final float top = at - scrollPx;
        if (top >= height || top <= -layout.getHeight()) {
            return Float.NaN;
        }
        canvas.save();
        canvas.translate(pad(), top);
        layout.getPaint().setColor(withAlpha(color, CREDIT_ALPHA));
        layout.getPaint().linkColor = withAlpha(color, CREDIT_ALPHA);
        layout.draw(canvas);
        canvas.restore();
        return top;
    }

    /** A tap on a link of a credit opens it; false: the tap was elsewhere. */
    private boolean creditTap(float x, float y) {
        return linkTap(linked, creditLayout, creditTop, x, y) || linkTap(pastLinked, pastLayout, pastTop, x, y);
    }

    private boolean linkTap(CharSequence linked, StaticLayout creditLayout, float creditTop, float x, float y) {
        if (linked == null || creditLayout == null || Float.isNaN(creditTop)) {
            return false;
        }
        final float slack = 10 * density;
        final float in = y - creditTop;
        if (in < -slack || in > creditLayout.getHeight() + slack) {
            return false;
        }
        final int line = creditLayout.getLineForVertical(Math.round(clamp(in, 0, creditLayout.getHeight() - 1)));
        final float at = x - pad();
        if (at < creditLayout.getLineLeft(line) - slack || at > creditLayout.getLineRight(line) + slack) {
            return false;
        }
        final int offset = creditLayout.getOffsetForHorizontal(line, at);
        final android.text.Spanned text = (android.text.Spanned) linked;
        final android.text.style.URLSpan[] links = text.getSpans(offset, offset, android.text.style.URLSpan.class);
        if (links.length == 0) {
            return false;
        }
        try {
            getContext().startActivity(new android.content.Intent(android.content.Intent.ACTION_VIEW,
                    android.net.Uri.parse(links[0].getURL())).addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK));
        } catch (Exception e) {
            android.util.Log.d("LyricFyPane", "credit link: " + e);
        }
        return true;
    }

    /** 1:1 char-preserving text case transform so wordFrom/wordTo offsets never shift. */
    private static String applyCase(String text, boolean isBacking) {
        if (text == null || text.isEmpty()) {
            return text;
        }
        final boolean allCaps = on(P_ALL_CAPS) && !(isBacking && on(P_ALL_CAPS_NO_BG));
        final boolean capFirst = on(P_CAP_FIRST);
        if (!allCaps && !capFirst) {
            return text;
        }
        final int len = text.length();
        char[] buf = null;
        if (allCaps) {
            for (int i = 0; i < len; i++) {
                final char ch = text.charAt(i);
                final char up = Character.toUpperCase(ch);
                if (up != ch) {
                    if (buf == null) {
                        buf = text.toCharArray();
                    }
                    buf[i] = up;
                }
            }
            return buf != null ? new String(buf) : text;
        }
        for (int i = 0; i < len; i++) {
            final char ch = text.charAt(i);
            if (Character.isLetter(ch)) {
                final char up = Character.toUpperCase(ch);
                if (up != ch) {
                    buf = text.toCharArray();
                    buf[i] = up;
                    return new String(buf);
                }
                break;
            }
        }
        return text;
    }

    private void record(Row row) {
        if (row.node == null) {
            row.node = new RenderNode("lyricfy");
            row.node.setClipToBounds(false);  // the text's shadow reaches a little past the line
        }
        final int width = Math.max(1, laidWidth);
        row.node.setPosition(0, 0, width, Math.max(1, (int) Math.ceil(row.height)));
        final RecordingCanvas canvas = row.node.beginRecording();
        try {
            drawStill(canvas, row);
        } finally {
            row.node.endRecording();
        }
        row.recorded = true;
    }

    /** The parts of a line that do not change while it plays: the text, the backing vocals, the translation. */
    private void drawStill(Canvas canvas, Row row) {
        if (row.divider) {
            drawDivider(canvas, row);
            return;
        }
        canvas.save();
        canvas.translate(row.x, 0);
        float y = 0;
        if (row.layout != null) {
            row.layout.getPaint().setShader(null);
            row.layout.getPaint().setColor(color);
            shadow(row.layout.getPaint());
            row.layout.draw(canvas);
            row.layout.getPaint().clearShadowLayer();
            y += row.layout.getHeight();
        } else if (row.blank) {
            y += row.height;
        }
        if (row.backingLayout != null) {
            y += 2 * density;
            canvas.save();
            canvas.translate(0, y);
            final float ba = clamp(s(P_BACKING_ALPHA), 0f, 1f);
            final TextPaint bp = row.backingLayout.getPaint();
            bp.setShader(null);
            if (s(P_SHADOW) > 0.01f && ba < 0.99f) {
                // PIT-10: draw at full alpha inside a layer so shadow does not bleed through translucent glyphs
                final float padShadow = Math.max(4f, s(P_SHADOW)) * density;
                canvas.saveLayerAlpha(-padShadow, -padShadow, row.backingLayout.getWidth() + padShadow,
                        row.backingLayout.getHeight() + padShadow, Math.round(ba * 255));
                bp.setColor(color);
                shadow(bp);
                row.backingLayout.draw(canvas);
                bp.clearShadowLayer();
                canvas.restore();
            } else {
                bp.setColor(withAlpha(color, ba));
                shadow(bp);
                row.backingLayout.draw(canvas);
                bp.clearShadowLayer();
            }
            canvas.restore();
            y += row.backingLayout.getHeight();
        }
        if (row.subLayout != null) {
            y += 3 * density;
            canvas.save();
            canvas.translate(0, y);
            row.subLayout.getPaint().setColor(withAlpha(color, 0.6f));
            row.subLayout.draw(canvas);
            canvas.restore();
        }
        canvas.restore();
    }

    /** The line between two songs: their names in the middle of a thin rule across the lines' width. */
    private void drawDivider(Canvas canvas, Row row) {
        final int width = Math.max(1, laidWidth);
        final int pad = pad();
        final float inner = width - pad * 2f;
        final float textWidth = row.layout.getWidth();
        final float left = pad + (inner - textWidth) / 2f;
        final float mid = row.height / 2f;
        final float gap = 10 * density;
        rulePaint.setColor(withAlpha(color, 0.45f));
        rulePaint.setStrokeWidth(Math.max(1f, density));
        canvas.drawLine(pad, mid, left - gap, mid, rulePaint);
        canvas.drawLine(left + textWidth + gap, mid, pad + inner, mid, rulePaint);
        canvas.save();
        canvas.translate(left, mid - row.layout.getHeight() / 2f);
        row.layout.getPaint().setShader(null);
        row.layout.getPaint().setColor(withAlpha(color, 0.75f));
        row.layout.draw(canvas);
        canvas.restore();
    }

    /** VisualFeatures: a soft dark shadow under the still text, so it reads on a light cover. */
    private void shadow(TextPaint p) {
        final float radius = s(P_SHADOW);
        if (radius > 0.01f) {
            p.setShadowLayer(radius * density * 0.5f, 0.5f * density, density, 0x6E000000);
        } else {
            p.clearShadowLayer();
        }
    }

    /** The height the lines have: the view's, less its padding (the full-screen viewer keeps clear of the edges). */
    private float area() {
        return Math.max(1, getHeight() - getPaddingTop() - getPaddingBottom());
    }

    // -- VisualFeatures in the full-screen viewer: black over the cover, a vignette, grain

    private static android.graphics.Bitmap grainTile;
    private final Paint backdropPaint = new Paint();
    private final Paint grainPaint = new Paint();
    private int vignetteFor = -1;
    private boolean full;  // shown in the full-screen viewer, not over the player's lyrics

    private void drawBackdrop(Canvas canvas) {
        final int w = getWidth();
        final int h = getHeight();
        final int base = Math.round(clamp(s(P_DIM), 0, 230));
        final float strength = clamp(s(P_VIGNETTE), 0, 100);
        final int key = h * 1000003 + base * 1009 + Math.round(strength);
        if (strength > 0.5f) {
            if (vignetteFor != key) {
                vignetteFor = key;
                final int edge = Math.min(245, base + Math.round(strength * 0.78f));
                final int center = Math.max(0, base - Math.round(strength * 0.22f));
                final int[] colors = new int[9];
                for (int k = 0; k < 9; k++) {
                    final double t = Math.abs(k - 4) / 4.0;
                    final int a = (int) Math.round(center + (edge - center) * (0.5 - 0.5 * Math.cos(Math.PI * t)));
                    colors[k] = a << 24;
                }
                backdropPaint.setShader(new LinearGradient(0, 0, 0, h, colors, null, Shader.TileMode.CLAMP));
            }
            canvas.drawRect(0, 0, w, h, backdropPaint);
        } else if (base > 0) {
            backdropPaint.setShader(null);
            backdropPaint.setColor(base << 24);
            vignetteFor = -1;
            canvas.drawRect(0, 0, w, h, backdropPaint);
        }
        final float grain = clamp(s(P_GRAIN), 0, 100);
        if (grain > 0.5f) {
            if (grainTile == null) {
                grainTile = makeGrain(256);
            }
            if (grainPaint.getShader() == null) {
                grainPaint.setShader(new android.graphics.BitmapShader(grainTile, Shader.TileMode.REPEAT, Shader.TileMode.REPEAT));
            }
            grainPaint.setAlpha(Math.round(255 * Math.min(0.45f, grain / 100f * 0.45f)));
            canvas.drawRect(0, 0, w, h, grainPaint);
        }
    }

    /** Monochrome noise: half the pixels light, half dark, each at its own strength. */
    private static android.graphics.Bitmap makeGrain(int size) {
        final int[] pixels = new int[size * size];
        final java.util.Random random = new java.util.Random(0x4c794679L);
        for (int k = 0; k < pixels.length; k++) {
            final int a = random.nextInt(256);
            pixels[k] = (a << 24) | (random.nextBoolean() ? 0xFFFFFF : 0);
        }
        return android.graphics.Bitmap.createBitmap(pixels, size, size, android.graphics.Bitmap.Config.ARGB_8888);
    }

    /** The viewer: the lines keep clear of the screen's top and bottom; the backdrop effects cover all of it. */
    public static void inset(ViewGroup host, int top, int bottom) {
        final Pane pane = find(host);
        if (pane != null) {
            pane.setPadding(0, top, 0, bottom);
            pane.full = true;
            pane.invalidate();
        }
    }

    // -- the clock

    private static long songId(MediaController controller) {
        final MessageObject playing = controller != null ? controller.getPlayingMessageObject() : null;
        return playing != null ? playing.getDialogId() * 31 + playing.getId() : Long.MIN_VALUE;
    }

    /** The song's position for the lines, s. Once the song changes, the old text holds still where it was until the
     *  new song's text comes: on the new song's clock its lines would rush back to the top for a moment, and in the
     *  player's endless text the same lines come back on the new clock right after (BroNik 2026-12-13). */
    private double position() {
        final double p = clockPosition();
        if (textSong != Long.MIN_VALUE && !Double.isNaN(heldP) && songId(MediaController.getInstance()) != textSong) {
            return heldP;
        }
        heldP = p;
        return p;
    }

    private double clockPosition() {
        final long now = SystemClock.elapsedRealtime();
        if (clockBase < 0 || now - sampledAt >= SAMPLE_MS) {
            sampledAt = now;
            final MediaController controller = MediaController.getInstance();
            final MessageObject playingMessage = controller != null ? controller.getPlayingMessageObject() : null;
            message = playingMessage;
            if (playingMessage != null) {
                long ms = controller.getProgressMs(playingMessage);
                if (ms < 0) {
                    ms = playingMessage.audioProgressMs > 0 ? playingMessage.audioProgressMs
                            : (long) (playingMessage.audioProgress * playingMessage.getDuration() * 1000);
                }
                final boolean nowPlaying = !controller.isMessagePaused();
                speed = controller.getPlaybackSpeed(true);
                final double predicted = clockBase < 0 ? -1 : clockBase + (playing ? (now - clockAt) * speed : 0);
                final double drift = ms - predicted;
                if (predicted >= 0 && nowPlaying && playing && Math.abs(drift) < 250) {
                    clockBase = predicted + drift * 0.15;  // smooth: the player's position comes in steps
                } else {
                    clockBase = ms;
                }
                clockAt = now;
                playing = nowPlaying;
            }
        }
        final double ms = clockBase < 0 ? 0 : clockBase + (playing ? (now - clockAt) * speed : 0);
        return ms / 1000.0 + s(P_OFFSET);
    }

    // -- the morph field (LyricFy AnimFeatures: one curve drives scale, alpha, colour and scroll)

    static float shape(float u, int mode) {
        if (u <= 0f) {
            return 0f;
        }
        if (u >= 1f) {
            return 1f;
        }
        float m;
        switch (mode) {
            case 0:
                return u;
            case 2:
                return u * u * (3f - 2f * u);
            case 3:
                if (u < 0.5f) return 2f * u * u;
                m = -2f * u + 2f;
                return 1f - m * m / 2f;
            case 4:
                if (u < 0.5f) return 4f * u * u * u;
                m = -2f * u + 2f;
                return 1f - m * m * m / 2f;
            case 5:
                if (u < 0.5f) return 8f * u * u * u * u;
                m = -2f * u + 2f;
                return 1f - m * m * m * m / 2f;
            case 6:
                if (u < 0.5f) return (1f - (float) Math.sqrt(Math.max(0f, 1f - 4f * u * u))) / 2f;
                m = -2f * u + 2f;
                return ((float) Math.sqrt(Math.max(0f, 1f - m * m)) + 1f) / 2f;
            default:
                return (1f - (float) Math.cos(Math.PI * u)) / 2f;
        }
    }

    private static float g(double u) {
        if (u <= 0) {
            return 0f;
        }
        if (u >= 1) {
            return 1f;
        }
        final int curve = (int) s(P_CURVE);
        if (s(P_ANCHOR) == 1) {
            return 2f * shape(0.5f + 0.5f * (float) u, curve) - 1f;
        }
        return shape((float) u, curve);
    }

    private static double half(Row row) {
        return Math.max(0.001, Math.max(0.0, row.end - row.start) * (100.0 - s(P_HOLD)) / 200.0);
    }

    private double boundaryHalf(int index) {
        final Row row = rows.get(index);
        double h = half(row);
        for (int j = index - 1; j >= 0; j--) {
            final Row previous = rows.get(j);
            if (previous.start < row.start - 1e-6) {
                if (Math.abs(previous.end - row.start) < 0.02) {
                    h = Math.min(h, half(previous));
                }
                break;
            }
        }
        return h;
    }

    private static double windowU(double p, double t, double h) {
        final double open = s(P_ANCHOR) == 1 ? t : t - h;
        final double close = s(P_ANCHOR) == 1 ? t + 2 * h : t + h;
        return (p - open) / Math.max(1e-6, close - open);
    }

    private float morph(int index, double p) {
        final Row row = rows.get(index);
        final float rise = g(windowU(p, row.start, boundaryHalf(index)));
        if (rise <= 0f) {
            return 0f;
        }
        final float fall;
        if (s(P_BRIGHTNESS) == 0 && !row.blank) {
            final double open = row.vocalEnd;
            final double close = open + Math.max(0.05, s(P_FADE_OUT_MS) / 1000.0);
            fall = g((p - open) / (close - open));
        } else {
            int next = -1;
            for (int j = index + 1; j < rows.size(); j++) {
                if (rows.get(j).start > row.start + 1e-6) {
                    next = j;
                    break;
                }
            }
            final double h = next >= 0 && Math.abs(row.end - rows.get(next).start) < 0.02 ? boundaryHalf(next) : half(row);
            fall = g(windowU(p, row.end, h));
        }
        return rise * (1f - fall);
    }

    /** The last line in the list that has started. Not a binary search: in the player's endless text the next song's
     *  lines may start before the old song's last ones end, and the list scrolls on to the next song once it sings. */
    private int indexAt(double p) {
        for (int i = rows.size() - 1; i >= 0; i--) {
            if (rows.get(i).start <= p) {
                return i;
            }
        }
        return -1;
    }

    // -- drawing

    @Override
    protected void onDraw(Canvas canvas) {
        if (rows.isEmpty() || getWidth() <= 0) {
            return;
        }
        final long now = SystemClock.elapsedRealtime();
        followHost(now);
        if (laidWidth != getWidth()) {
            layoutRows(getWidth());
        }
        final float dt = lastFrame > 0 ? Math.min(0.1f, Math.max(0.001f, (now - lastFrame) / 1000f)) : 0.016f;
        lastFrame = now;
        final double p = position();
        final boolean animating = synced ? frameSynced(p, now) : frameWheel(p, dt);
        if (synced) {
            drumPlain();
        }
        if (tracing()) {
            android.util.Log.d("LyricFyPane", "f t=" + now + " p=" + Math.round(p * 1000) + " act=" + active + " scroll=" + Math.round(scrollPx)
                    + " glide=" + (glideAt >= 0) + " held=" + (songId(MediaController.getInstance()) != textSong) + " blur=" + blurMix);
        }
        final boolean hardware = Build.VERSION.SDK_INT >= 29 && canvas.isHardwareAccelerated();
        if (full) {
            drawBackdrop(canvas);
        }
        if (textFade < 0.999f) {
            // a leaving or quiet text: the lines fade over the backdrop, which stays
            canvas.saveLayerAlpha(0, 0, getWidth(), getHeight(), Math.round(Math.max(0f, textFade) * 255));
        } else {
            canvas.save();
        }
        canvas.translate(0, getPaddingTop() - lift);
        drawPill(canvas);
        final float height = area();
        final float focusY = s(P_FOCUS) * height;
        final float depthPx = on(P_BLUR) && Build.VERSION.SDK_INT >= 31 ? s(P_BLUR_DP) * density : 0f;
        float center = active >= 0 ? active : 0;
        // a text without timings is read as a page: no depth blur while one plays, eased in and out (BroNik 2026-12-13)
        boolean page = false;
        if (active >= 0 && active < rows.size()) {
            final Row sung = rows.get(active);
            page = sung.plain || sung.divider && active + 1 < rows.size() && rows.get(active + 1).plain;
        }
        final float wantedMix = (page || now < userUntil || dragging || !flinger.isFinished() || scrubbing) ? 0f : 1f;
        blurMix += (wantedMix - blurMix) * (1f - (float) Math.exp(-dt / 0.25f));
        blurMoving = Math.abs(wantedMix - blurMix) > 0.01f;
        if (!blurMoving) {
            blurMix = wantedMix;
        }
        final float blurPx = depthPx * blurMix;
        boolean coming = false;
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            final float top = row.y - scrollPx;
            final float bottom = top + row.height * row.scale;
            if (bottom < -height * 0.25f || top > height * 1.25f) {
                continue;
            }
            if (row.blank) {
                drawPause(canvas, row, top, p);
                continue;
            }
            float alpha = alphaOf(row, i);
            if (row.came > 0) {
                final float come = come(row.came);
                alpha *= come;
                if (come >= 1f) {
                    row.came = 0;
                } else {
                    coming = true;
                }
            }
            if (alpha <= 0.003f) {
                continue;
            }
            if (hardware) {
                // the renderer may drop a node's display list (the sheet hidden, memory trimmed): record it again
                if (!row.recorded || !row.node.hasDisplayList()) {
                    record(row);
                }
                final RenderNode node = row.node;
                node.setTranslationX(0);
                node.setTranslationY(top);
                node.setPivotX(row.x + row.pivot);
                node.setPivotY(0);
                node.setScaleX(row.scaleX);
                node.setScaleY(row.scale);
                node.setAlpha(alpha);
                if (Build.VERSION.SDK_INT >= 31) {
                    final float distance = synced ? Math.abs(i - center) : Math.abs((top + row.height * row.scale / 2f) - focusY) / Math.max(1f, row.height);
                    final float blurDist = row.v > 0.1f ? 0f : Math.max(0f, distance - 1f);
                    // the next song's name is read at any distance, as the credit over it (P-256)
                    float radius = blurPx > 0 && !row.divider ? blurPx * Math.min(1f, blurDist / 3f) : 0f;
                    radius = Math.round(radius * 2f) / 2f;
                    if (radius != row.blur) {
                        row.blur = radius;
                        node.setRenderEffect(blurEffect(radius));
                    }
                }
                canvas.drawRenderNode(node);
            } else {
                canvas.save();
                canvas.translate(0, top);
                canvas.scale(row.scaleX, row.scale, row.x + row.pivot, 0);
                canvas.saveLayerAlpha(0, 0, getWidth(), row.height, Math.round(alpha * 255));
                drawStill(canvas, row);
                canvas.restore();
                canvas.restore();
            }
            if (rowHasLit(row)) {
                drawLit(canvas, row, top, p);
            }
        }
        creditTop = drawCredit(canvas, creditLayout, linked != null ? ownEnd : -1, height);
        pastTop = drawCredit(canvas, pastLayout, pastEnd, height);
        canvas.restore();
        removeCallbacks(watch);
        final boolean hiddenLines = textFade <= 0.001f && leaving == null && comingIn == null;
        final boolean frozenPast = past && browsed && leaving == null && comingIn == null;
        final int litActive = synced ? indexAt(p) : -1;
        final boolean pausePlaying = (active >= 0 && active < rows.size() && rows.get(active).blank)
                || (litActive >= 0 && litActive < rows.size() && rows.get(litActive).blank);
        final boolean staticSynced = synced && s(P_BRIGHTNESS) == 2 && !pausePlaying;
        removeCallbacks(paced);
        if (animating || blurMoving || coming || creditMoveAt > 0 || dragging || scrubbing || !flinger.isFinished()) {
            postInvalidateOnAnimation();
        } else if (playing && !hiddenLines && !frozenPast && !staticSynced) {
            if (pace > 0) {
                postDelayed(paced, pace);
            } else {
                postInvalidateOnAnimation();
            }
        } else if (playing && staticSynced && !hiddenLines && !frozenPast) {
            long delay = WATCH_MS;
            final double rate = Math.max(0.25, speed);
            if (litActive + 1 < rows.size()) {
                final double untilLit = (rows.get(litActive + 1).start - p) * 1000.0 / rate;
                if (untilLit > 0 && untilLit < delay) {
                    delay = Math.max(16L, (long) Math.floor(untilLit));
                }
            }
            if (active + 1 < rows.size()) {
                final double untilScroll = (rows.get(active + 1).start - (p + s(P_SCROLL_OFFSET))) * 1000.0 / rate;
                if (untilScroll > 0 && untilScroll < delay) {
                    delay = Math.max(16L, (long) Math.floor(untilScroll));
                }
            }
            postDelayed(paced, delay);  // watch draws only after a jump: the next line would light up late
        } else {
            postDelayed(watch, WATCH_MS);  // still: only a look at the player now and then
        }
    }

    private boolean rowHasLit(Row row) {
        if (!synced || row.v <= 0.001f || s(P_BRIGHTNESS) == 2 || row.blank || row.divider || row.plain || row.layout == null) {
            return false;
        }
        if (s(P_BRIGHTNESS) == 1) {
            return true;
        }
        return on(P_WORD_FADE) && (row.wordStart != null || (row.backingLayout != null && row.bgStart != null));
    }

    private static final long WATCH_MS = 200;

    /** While nothing moves the pane does not draw; this wakes it when the song plays again, changes or jumps. */
    private final Runnable watch = new Runnable() {
        @Override
        public void run() {
            if (!isAttachedToWindow() || getVisibility() != VISIBLE || rows.isEmpty()) {
                return;
            }
            final MediaController controller = MediaController.getInstance();
            final MessageObject now = controller != null ? controller.getPlayingMessageObject() : null;
            final boolean nowPlaying = now != null && !controller.isMessagePaused();
            final long ms = now != null ? controller.getProgressMs(now) : -1;
            if (nowPlaying != playing || now != message || ms >= 0 && clockBase >= 0 && Math.abs(ms - clockBase) > 300) {
                clockBase = -1;
                invalidate();
            } else {
                postDelayed(this, WATCH_MS);
            }
        }
    };

    /** 0..1: how far what came at this time is in. */
    private static float come(long at) {
        final float u = clamp((SystemClock.elapsedRealtime() - at) / (float) COME_MS, 0f, 1f);
        return 1f - (1f - u) * (1f - u);
    }

    private float alphaOf(Row row, int index) {
        if (row.divider) {
            return 1f;  // drawn dim by itself, and never lit
        }
        if (row.plain) {
            return row.drum;  // never lit: bright in the drum's middle, as frameWheel draws a text without timings
        }
        final float inactive = s(P_INACTIVE_ALPHA);
        if (!synced) {
            return row.v;
        }
        final boolean lit = s(P_BRIGHTNESS) != 2 && row.v > 0.001f && !row.blank
                && (s(P_BRIGHTNESS) == 1 || on(P_WORD_FADE) && row.wordStart != null);
        if (s(P_BRIGHTNESS) == 2) {
            return row.v >= 0.5f ? 1f : inactive;
        }
        final float full = lit ? s(P_UNFILLED_ALPHA) : 1f;
        return inactive + (Math.max(full, inactive) - inactive) * row.v;
    }

    /** Places the lines for this frame and scrolls; true while something still moves without the song moving. */
    private boolean frameSynced(double p, long now) {
        final float inactiveScale = s(P_INACTIVE_SCALE);
        final double scrollOffset = s(P_SCROLL_OFFSET);
        final boolean offsetScroll = Math.abs(scrollOffset) > 1e-4;
        final double pScroll = p + scrollOffset;
        final int litCurrent = indexAt(p);
        final int current = offsetScroll ? indexAt(pScroll) : litCurrent;
        final int lo = litCurrent < 0 ? (current < 0 ? 0 : current)
                : (current < 0 ? litCurrent : Math.min(litCurrent, current));
        final int hi = Math.max(0, Math.max(litCurrent, current));
        final int from = Math.max(0, lo - WINDOW_BACK);
        final int to = Math.min(rows.size(), hi + WINDOW_FORWARD);
        final int style = (int) s(P_SCROLL);
        float y = 0;
        final float gap = s(P_GAP_DP) * density;
        float weight = 0;
        float weighted = 0;
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            final boolean inWin = i >= from && i < to && !row.divider && !row.plain;
            row.v = inWin ? morph(i, p) : 0f;
            final float scaleV = s(P_BRIGHTNESS) == 2 ? (row.v >= 0.5f ? 1f : 0f) : row.v;
            row.scale = scrubbing && on(P_SCRUB_FLAT) || row.divider || row.plain ? 1f : inactiveScale + (1f - inactiveScale) * scaleV;
            row.scaleX = row.scale;
            row.y = y;
            row.laidY = y;
            y += row.height * row.scale + gap;
            final float sv = style == 1 && offsetScroll ? (inWin ? morph(i, pScroll) : 0f) : row.v;
            if (sv > 0.001f) {
                weight += sv;
                weighted += sv * (row.y + row.height * row.scale / 2f);
            }
        }
        final float content = y;
        final float focusY = s(P_FOCUS) * area();
        final float maxScroll = Math.max(0, content - area() * 0.5f);
        int target = current;
        if (target < 0) {
            target = 0;
        }
        final Row anchorRow = rows.get(Math.min(rows.size() - 1, target));
        float anchorY = anchorRow.y + anchorRow.height * anchorRow.scale / 2f;
        if (anchorRow.plain && current >= 0 && current + 1 < rows.size()) {
            // a text without timings flows on evenly between its lines, as LyricFy scrolls such a text, not line by line
            final Row next = rows.get(current + 1);
            final double span = next.start - anchorRow.start;
            if (span > 1e-3) {
                final float f = (float) Math.max(0, Math.min(1, (pScroll - anchorRow.start) / span));
                anchorY += (next.y + next.height * next.scale / 2f - anchorY) * f;
            }
        }
        // after the past song went, the lines may stand lower than the top allows, until the song brings them there
        topSlack = Math.min(topSlack, Math.max(0, focusY - anchorY));
        final float kineticTarget = clamp(anchorY - focusY, -topSlack, maxScroll);
        final boolean flinging = !flinger.isFinished();
        if (flinging) {
            flinger.computeScrollOffset();
            final int flung = flinger.getCurrY();
            scrollPx = clamp(flung, 0, maxScroll);
            // past an end the lines stand still: the fling is over, or the next tap (the save line) would only stop it
            if (flung >= maxScroll || flung <= 0) {
                flinger.forceFinished(true);
            }
            userUntil = Math.max(userUntil, now + userScrollMs());  // the lines go back to the sung one after it stops
        }
        if (dragging || flinging || now < userUntil || (past && browsed)) {
            active = current;
            placed = true;
            return true;
        }
        if (style == 2) {
            scrollPx = kineticTarget;
            active = current;
            return false;
        }
        if (style == 1) {
            if (weight > 0.001f) {
                scrollPx = clamp(weighted / weight - focusY, 0, maxScroll);
            }
            active = current;
            return false;
        }
        if (!placed) {
            // a text just opened stands at the sung line at once, not gliding down from its top
            placed = true;
            active = current;
            glideAt = -1;
            scrollPx = kineticTarget;
            lastTarget = kineticTarget;
            return false;
        }
        final float moved = Float.isNaN(lastTarget) ? 0f : kineticTarget - lastTarget;
        lastTarget = kineticTarget;
        if (current == active && Math.abs(moved) > TARGET_JUMP_PX) {
            // the same line stands elsewhere now (lines came under the last one, the text was laid out again): the
            // scroll goes there smoothly instead of jumping (BroNik 2026-12-14). A running glide keeps its pace: its
            // start moves so that it goes on from where it is.
            if (glideAt >= 0) {
                final float u = Math.min(1f, (now - glideAt) / Math.max(1f, glideMs > 0 ? glideMs : s(P_SLIDE_MS)));
                final float e = glideSoft ? (float) (0.5 - 0.5 * Math.cos(Math.PI * u))
                        : 1f - (float) Math.pow(1f - u, 2 * s(P_DECELERATE));
                if (e < 0.9f) {
                    glideFrom = (scrollPx - kineticTarget * e) / (1f - e);
                } else {
                    glideAt = -1;
                }
            }
            if (glideAt < 0) {
                glideFrom = scrollPx;
                glideAt = now;
                glideSoft = false;
                glideMs = s(P_SLIDE_MS);
            }
        }
        if (current != active) {
            // plain lines flow on without a glide, but not over the next song's name line: from the last plain line of
            // one song to the first of the next the scroll jumped by the whole gap (BroNik 2026-12-14)
            final boolean flowing = anchorRow.plain && active >= 0 && active < rows.size() && rows.get(active).plain
                    && !overDivider(active, current);
            final int was = active;
            active = current;
            if (!flowing) {
                glideFrom = scrollPx;
                glideAt = now;
                // a way of several lines at once into the next song's text (over its name line) takes longer and
                // starts softly, so the lines do not fly; a seek within the song glides as always
                final float line = (smallPx > 0 ? smallPx : textPx) * 1.6f + gap;
                final float lines = Math.abs(kineticTarget - glideFrom) / Math.max(1f, line);
                glideSoft = lines > 1.6f && overDivider(was, current);
                glideMs = s(P_SLIDE_MS) * (glideSoft ? Math.min(3f, (float) Math.sqrt(lines)) : 1f);
            }
        }
        if (glideAt < 0) {
            scrollPx = kineticTarget;
            return false;
        }
        final float u = (now - glideAt) / Math.max(1f, glideMs > 0 ? glideMs : s(P_SLIDE_MS));
        if (u >= 1f) {
            scrollPx = kineticTarget;
            glideAt = -1;
            return false;
        }
        final float eased = glideSoft
                ? (float) (0.5 - 0.5 * Math.cos(Math.PI * u))  // in and out
                : 1f - (float) Math.pow(1f - u, 2 * s(P_DECELERATE));  // DecelerateInterpolator(factor)
        scrollPx = glideFrom + (kineticTarget - glideFrom) * eased;
        return true;
    }

    /** Whether the way between two lines passes the name line of the next song (an endless text). */
    private boolean overDivider(int a, int b) {
        if (a < 0 || b < 0) {
            return false;
        }
        for (int i = Math.min(a, b); i <= Math.max(a, b) && i < rows.size(); i++) {
            if (rows.get(i).divider) {
                return true;
            }
        }
        return false;
    }

    /** The plain lines of an endless text (a text without timings, spread over its song) turn on the drum as in
     *  frameWheel, once the frame's scroll is known: they look as LyricFy draws such a text. */
    private void drumPlain() {
        final int mode = (int) s(P_WHEEL);
        final float height = area();
        final float radius = Math.max(0.05f * height, height * s(P_WHEEL_RADIUS) / 100f);
        final float middle = height * 0.5f;
        for (Row row : rows) {
            if (!row.plain) {
                continue;
            }
            final float d = row.y + row.height / 2f - scrollPx - middle;
            if (mode == 2) {
                row.scale = 1f;
                row.scaleX = 1f;
                row.drum = 1f - 0.65f * Math.min(1f, Math.abs(d) / (middle * 1.2f));
                continue;
            }
            final float theta = clamp(d / radius, -1.45f, 1.45f);
            final float sc = 2f / (3f - (float) Math.cos(theta));
            row.y += radius * (float) Math.sin(theta) * sc - d;
            row.scaleX = sc;
            row.scale = mode == 1 ? Math.max(0.35f, sc * (float) Math.cos(theta)) : sc;
            row.drum = 1f - 0.65f * Math.min(1f, Math.abs(theta) / 1.2f);
        }
    }

    /** Lyrics without timings: the "mill" scrolls with the song's progress, lines turn on a drum (AnimFeatures). */
    private boolean frameWheel(double p, float dt) {
        float y = 0;
        final float gap = s(P_GAP_DP) * density;
        float totalWeight = 0f;
        for (Row row : rows) {
            row.y = y;
            y += row.height + gap;
            totalWeight += row.text != null ? Math.max(4, row.text.length()) : 4;
        }
        final float content = y;
        final float height = area();
        final double duration = message != null ? message.getDuration() : 0;
        final float fraction = duration > 0 ? (float) Math.max(0, Math.min(1, p / duration)) : 0f;
        // drift share (P_WHEEL_DRIFT): holds each line calmly near focus while read, then glides to the next
        final float drift = clamp(s(P_WHEEL_DRIFT), 5, 100) / 100f;
        final float targetPos = fraction * Math.max(1f, totalWeight);
        float acc = 0f;
        float focusRowY = rows.get(0).y + rows.get(0).height / 2f;
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            final float w = row.text != null ? Math.max(4, row.text.length()) : 4;
            if (targetPos <= acc + w || i == rows.size() - 1) {
                final float curCenter = row.y + row.height / 2f;
                if (i + 1 < rows.size()) {
                    final float u = clamp((targetPos - acc) / Math.max(1f, w), 0f, 1f);
                    final float seg = u < 0.75f
                            ? (u / 0.75f) * drift
                            : drift + (1f - drift) * ((u - 0.75f) / 0.25f);
                    final Row next = rows.get(i + 1);
                    final float nextCenter = next.y + next.height / 2f;
                    focusRowY = curCenter + (nextCenter - curCenter) * seg;
                } else {
                    focusRowY = curCenter;
                }
                break;
            }
            acc += w;
        }
        final float target = clamp(focusRowY - height * 0.5f, -height * 0.4f, Math.max(0, content - height * 0.5f));
        final boolean flinging = !flinger.isFinished();
        if (flinging) {
            flinger.computeScrollOffset();
            final float end = Math.max(0, content - height * 0.5f);
            final int flung = flinger.getCurrY();
            scrollPx = clamp(flung, 0, end);
            if (flung >= end || flung <= 0) {
                flinger.forceFinished(true);  // as in frameSynced: a tap after it must not only stop it
            }
            userUntil = Math.max(userUntil, SystemClock.elapsedRealtime() + userScrollMs());
        }
        boolean moving = false;
        if (!dragging && !flinging && SystemClock.elapsedRealtime() >= userUntil && !(past && browsed)) {
            final float err = target - scrollPx;
            if (err > 1f) {
                final float desired = Math.min(err / 0.6f, Math.max(0.9f * height, err));
                final float aMax = Math.max(2f * height, desired / 0.5f);
                wheelVelocity = Math.max(0, wheelVelocity + clamp(desired - wheelVelocity, -aMax * dt, aMax * dt));
                moving = true;
            } else {
                final float decay = Math.max(4f * height, Math.abs(wheelVelocity) / 0.3f) * dt;
                wheelVelocity = err < -1f ? 0 : Math.max(0, wheelVelocity - decay);
                if (err < -height) {
                    scrollPx = target;  // a seek back
                }
            }
            scrollPx += wheelVelocity * dt;
        }
        final int mode = (int) s(P_WHEEL);
        final float radius = Math.max(0.05f * height, height * s(P_WHEEL_RADIUS) / 100f);
        final float middle = height * 0.5f;
        for (Row row : rows) {
            final float centre = row.y + row.height / 2f - scrollPx;
            final float d = centre - middle;
            if (mode == 2) {
                row.scale = 1f;
                row.scaleX = 1f;
                row.v = 1f - 0.65f * Math.min(1f, Math.abs(d) / (middle * 1.2f));
                continue;
            }
            final float theta = clamp(d / radius, -1.45f, 1.45f);
            final float sc = 2f / (3f - (float) Math.cos(theta));
            final float ty = radius * (float) Math.sin(theta) * sc - d;
            row.y += ty;
            row.scaleX = sc;
            row.scale = mode == 1 ? Math.max(0.35f, sc * (float) Math.cos(theta)) : sc;
            row.v = 1f - 0.65f * Math.min(1f, Math.abs(theta) / 1.2f);
        }
        return moving || wheelVelocity > 0.5f;
    }

    /** A pause between lines: three dots that light up and dim over the full pause (AnimFeatures' glyph timeline). */
    private void drawPause(Canvas canvas, Row row, float top, double p) {
        final double dur = Math.max(0.1, row.end - row.start);
        final double auto = Math.max(0.06, Math.min(8.0, dur) * (1.0 - s(P_SWEEP_OUT) / 100.0));
        final float litCfg = s(P_PAUSE_LIT_MS);
        final float dimCfg = s(P_PAUSE_DIM_MS);
        final double litDur = litCfg > 0 ? clamp(litCfg, 60f, 8000f) / 1000.0 : auto;
        final double dimDur = dimCfg > 0 ? clamp(dimCfg, 60f, 8000f) / 1000.0 : auto;
        final double dimStart = Math.max(litDur, dur - dimDur);
        final double t = p - row.start;
        float lit;
        if (t < 0 || t > dur) {
            lit = 0f;
        } else if (t < litDur) {
            lit = pauseCurve((float) (t / Math.max(0.01, litDur)), (int) s(P_PAUSE_LIT_CURVE));
        } else if (t > dimStart) {
            lit = pauseCurve((float) ((dur - t) / Math.max(0.01, dur - dimStart)), (int) s(P_PAUSE_DIM_CURVE));
        } else {
            lit = 1f;
        }
        final float dim = s(P_INACTIVE_ALPHA);
        final float alpha = dim + (1f - dim) * lit;
        if (alpha <= 0.003f) {
            return;
        }
        final float r = 4.5f * density * (0.8f + 0.25f * lit);
        final float spacing = 16 * density;
        final float cy = top + row.height / 2f;
        final float width = spacing * 2;
        float x0 = row.align == 1 ? row.x + row.pivot - width / 2f : row.align == 2 ? row.x + row.pivot - width : row.x + r;
        dots.setColor(withAlpha(color, alpha));
        for (int k = 0; k < 3; k++) {
            canvas.drawCircle(x0 + k * spacing, cy, r, dots);
        }
    }

    private static float pauseCurve(float t, int mode) {
        t = clamp(t, 0, 1);
        switch (mode) {
            case 1:
                return t;
            case 2:
                return t * t;
            case 3:
                return 1f - (1f - t) * (1f - t);
            default:
                return t * t * (3f - 2f * t);
        }
    }

    private static float smooth(float t) {
        t = clamp(t, 0, 1);
        return t * t * (3 - 2 * t);
    }

    // -- the lit part of the current line: words by their timings (fade) or a sweep

    private void drawLit(Canvas canvas, Row row, float top, double p) {
        if (row.layout == null) {
            return;
        }
        final Layout layout = row.layout;
        final TextPaint lit = layout.getPaint();
        // the glow is a blurred copy of what is lit, so it takes the shape of the lit letters; a text shadow would be
        // cut by the clips into a box
        final boolean nodes = on(P_GLOW) && Build.VERSION.SDK_INT >= 31 && canvas.isHardwareAccelerated();
        final int pad = nodes ? (int) Math.ceil(GLOW_DP * 2 * density) : 0;
        canvas.save();
        canvas.translate(0, top);
        canvas.scale(row.scale, row.scale, row.x + row.pivot, 0);
        canvas.translate(row.x, 0);
        Canvas target = canvas;
        RecordingCanvas recording = null;
        if (nodes) {
            if (row.lit == null) {
                row.lit = new RenderNode("lyricfy-lit");
                row.glow = new RenderNode("lyricfy-glow");
                final float radius = GLOW_DP * density * 0.7f;
                row.glow.setRenderEffect(RenderEffect.createBlurEffect(radius, radius, Shader.TileMode.DECAL));
            }
            row.lit.setPosition(0, 0, layout.getWidth() + 2 * pad, (int) Math.ceil(row.height) + 2 * pad);
            recording = row.lit.beginRecording();
            recording.translate(pad, pad);
            target = recording;
            clipPad = 0f;
        } else {
            if (on(P_GLOW)) {
                lit.setShadowLayer(GLOW_DP * density, 0, 0, withAlpha(color, 0.55f * row.v));
            }
            clipPad = on(P_GLOW) ? GLOW_DP * 1.5f * density : 0f;
        }
        try {
            if (s(P_BRIGHTNESS) == 1) {
                drawSweep(target, row, layout, lit, p);
            } else if (on(P_WORD_FADE) && row.wordStart != null) {
                drawWords(target, layout, lit, p, row.wordStart, row.wordEnd, row.wordFrom, row.wordTo, row.vocalEnd, row.v);
            }
            // MoreVoices: the backing line lights up by its own words under the line's
            if (row.backingLayout != null && s(P_BRIGHTNESS) != 2) {
                final float backAlpha = row.v * s(P_BACKING_ALPHA);
                if (s(P_BRIGHTNESS) == 1) {
                    final StaticLayout back = row.backingLayout;
                    final TextPaint paint = back.getPaint();
                    final int saved = target.save();
                    try {
                        target.translate(0, layout.getHeight() + 2 * density);
                        drawSweepBacking(target, row, back, paint, p, backAlpha);
                    } finally {
                        target.restoreToCount(saved);
                        paint.setShader(null);
                        paint.setColor(withAlpha(color, s(P_BACKING_ALPHA)));
                    }
                } else if (row.bgStart != null && on(P_WORD_FADE)) {
                    final StaticLayout back = row.backingLayout;
                    final TextPaint paint = back.getPaint();
                    final int saved = target.save();
                    try {
                        target.translate(0, layout.getHeight() + 2 * density);
                        double end = row.start;
                        for (double e : row.bgEnd) {
                            end = Math.max(end, e);
                        }
                        drawWords(target, back, paint, p, row.bgStart, row.bgEnd, row.bgFrom, row.bgTo, end, backAlpha);
                    } finally {
                        target.restoreToCount(saved);
                        paint.setShader(null);
                        paint.setColor(withAlpha(color, s(P_BACKING_ALPHA)));
                    }
                }
            }
        } finally {
            if (recording != null) {
                row.lit.endRecording();
            }
            lit.setShader(null);
            lit.clearShadowLayer();
            lit.setColor(color);
        }
        if (nodes) {
            row.glow.setPosition(0, 0, layout.getWidth() + 2 * pad, (int) Math.ceil(row.height) + 2 * pad);
            final RecordingCanvas glow = row.glow.beginRecording();
            try {
                glow.drawRenderNode(row.lit);
            } finally {
                row.glow.endRecording();
            }
            row.glow.setAlpha(0.8f * row.v);
            canvas.translate(-pad, -pad);
            canvas.drawRenderNode(row.glow);
            canvas.drawRenderNode(row.lit);
        }
        canvas.restore();
    }

    private void drawWords(Canvas canvas, Layout layout, TextPaint lit, double p, double[] wordStart, double[] wordEnd,
                           int[] wordFrom, int[] wordTo, double vocalEnd, float v) {
        final int n = wordStart.length;
        int solidFrom = -1;  // contiguous finished range [solidFrom, solidTo) so an active ramp is never overwritten
        int solidTo = -1;
        for (int w = 0; w < n; w++) {
            final double t = wordStart[w];
            if (p < t) {
                break;
            }
            final double next = w + 1 < n ? wordStart[w + 1] : vocalEnd;
            double window = wordEnd[w] - t;
            if (next - t > 1e-6) {
                window = Math.min(window > 0 ? window : next - t, next - t);
            }
            window = Math.max(0.12, Math.min(0.6, window));
            final int a = wordFrom[w];
            final int b = wordTo[w];
            if (p >= t + window) {
                if (solidFrom < 0) {
                    solidFrom = w == 0 ? 0 : a;
                    solidTo = b;
                } else {
                    solidTo = Math.max(solidTo, b);
                }
                continue;
            }
            // the word being lit: flush completed range before it, then draw its ramp
            if (solidFrom >= 0 && solidTo > solidFrom) {
                drawSolid(canvas, layout, lit, solidFrom, solidTo, v);
                solidFrom = -1;
                solidTo = -1;
            }
            drawRamp(canvas, layout, lit, a, b, t, window, p, v);
        }
        if (solidFrom >= 0 && solidTo > solidFrom) {
            drawSolid(canvas, layout, lit, solidFrom, solidTo, v);
        }
    }

    private void drawSolid(Canvas canvas, Layout layout, TextPaint lit, int from, int to, float v) {
        if (to <= from) {
            return;
        }
        lit.setShader(null);
        lit.setColor(withAlpha(color, v));
        final int first = layout.getLineForOffset(from);
        final int last = layout.getLineForOffset(Math.max(from, to - 1));
        for (int line = first; line <= last; line++) {
            final int a = Math.max(from, layout.getLineStart(line));
            final int b = Math.min(to, layout.getLineEnd(line));
            if (b <= a) {
                continue;
            }
            final float x0 = layout.getPrimaryHorizontal(a);
            final float x1 = b >= layout.getLineEnd(line)
                    ? (layout.getParagraphDirection(line) == Layout.DIR_RIGHT_TO_LEFT
                            ? layout.getLineLeft(line) : layout.getLineRight(line))
                    : layout.getPrimaryHorizontal(b);
            canvas.save();
            clipLine(canvas, layout, line, Math.min(x0, x1), Math.max(x0, x1));
            layout.draw(canvas);
            canvas.restore();
        }
    }

    /** A lit part of one line of the layout. Where it reaches the line's own edge it reaches past it by the glow, so
     *  the glow is not cut into a box; inside the line (the sweep's front, a wrapped line's neighbour) it is exact. */
    private void clipLine(Canvas canvas, Layout layout, int line, float left, float right) {
        final float pad = clipPad;
        final float top = line == 0 ? layout.getLineTop(line) - pad : layout.getLineTop(line);
        final float bottom = line == layout.getLineCount() - 1 ? layout.getLineBottom(line) + pad : layout.getLineBottom(line);
        final float l = left <= layout.getLineLeft(line) + 0.5f ? left - pad : left;
        final float r = right >= layout.getLineRight(line) - 0.5f ? right + pad : right;
        canvas.clipRect(l, top, r, bottom);
    }

    private void drawRamp(Canvas canvas, Layout layout, TextPaint lit, int a, int b, double t, double window, double p, float v) {
        final int n = Math.max(1, b - a);
        final int curve = (int) s(P_CURVE);
        final boolean letters = on(P_CHAR_RAMP) && n > 1;
        if (!letters) {
            final double u = (p - t) / Math.max(1e-3, window);
            final float wordAlpha = v * shape((float) u, curve);
            if (wordAlpha > 0.003f) {
                drawSolid(canvas, layout, lit, a, b, wordAlpha);
            }
            return;
        }
        final double d = window * clamp(s(P_CHAR_RAMP_PCT), 5, 100) / 100.0;
        final double step = (window - d) / (n - 1);
        final int first = layout.getLineForOffset(a);
        final int last = layout.getLineForOffset(Math.max(a, b - 1));
        for (int line = first; line <= last; line++) {
            final int lineStart = Math.max(a, layout.getLineStart(line));
            final int lineEnd = Math.min(b, layout.getLineEnd(line));
            if (lineEnd <= lineStart) {
                continue;
            }
            final float x0 = layout.getPrimaryHorizontal(lineStart);
            final float x1 = lineEnd >= layout.getLineEnd(line)
                    ? (layout.getParagraphDirection(line) == Layout.DIR_RIGHT_TO_LEFT
                            ? layout.getLineLeft(line) : layout.getLineRight(line))
                    : layout.getPrimaryHorizontal(lineEnd);
            final float left = Math.min(x0, x1);
            final float right = Math.max(x0, x1);
            final int count = Math.max(1, lineEnd - lineStart);
            final int[] colors = new int[count + 1];
            final float[] stops = new float[count + 1];
            final boolean rtl = layout.getParagraphDirection(line) == Layout.DIR_RIGHT_TO_LEFT;
            for (int k = 0; k <= count; k++) {
                final int ch = Math.min(lineStart + k, lineEnd);
                final int index = Math.min(ch - a, n - 1);
                final double u = (p - (t + step * index)) / Math.max(1e-3, d);
                colors[k] = withAlpha(color, v * shape((float) u, curve));
                final float x = layout.getPrimaryHorizontal(ch);
                stops[k] = right > left ? clamp((x - left) / (right - left), 0, 1) : 0;
                if (rtl) {
                    stops[k] = 1f - stops[k];
                }
            }
            for (int k = 1; k < stops.length; k++) {
                if (stops[k] < stops[k - 1]) {
                    stops[k] = stops[k - 1];
                }
            }
            lit.setShader(new LinearGradient(rtl ? right : left, 0, rtl ? left : right, 0, colors, stops, Shader.TileMode.CLAMP));
            canvas.save();
            clipLine(canvas, layout, line, left, right);
            layout.draw(canvas);
            canvas.restore();
            lit.setShader(null);
        }
    }

    // OnlySweep: the line lights up from one edge, following its words when it has them
    private void drawSweep(Canvas canvas, Row row, Layout layout, TextPaint lit, double p) {
        final double base = Math.max(0.1, Math.min(8.0, row.end - row.start));
        final double reveal = Math.max(0.06, base * (1 - s(P_SWEEP_EARLY) / 100.0));
        float[][] points = null;
        if (on(P_WORD_FADE) && row.wordStart != null) {
            if (!row.sweepPtsReady || Math.abs(row.sweepPtsReveal - reveal) > 1e-6) {
                row.sweepPts = sweepPoints(row.text, row.start, row.wordStart, row.wordEnd, row.wordFrom, row.wordTo, reveal);
                row.sweepPtsReveal = reveal;
                row.sweepPtsReady = true;
            }
            points = row.sweepPts;
        }
        drawSweepLayout(canvas, layout, lit, p, row.start, base, reveal, row.text, points, row.v);
    }

    private void drawSweepBacking(Canvas canvas, Row row, Layout layout, TextPaint lit, double p, float alpha) {
        final double base = Math.max(0.1, Math.min(8.0, row.end - row.start));
        final double reveal = Math.max(0.06, base * (1 - s(P_SWEEP_EARLY) / 100.0));
        float[][] points = null;
        if (on(P_WORD_FADE) && row.bgStart != null) {
            if (!row.bgSweepPtsReady || Math.abs(row.bgSweepPtsReveal - reveal) > 1e-6) {
                row.bgSweepPts = sweepPoints(row.backing, row.start, row.bgStart, row.bgEnd, row.bgFrom, row.bgTo, reveal);
                row.bgSweepPtsReveal = reveal;
                row.bgSweepPtsReady = true;
            }
            points = row.bgSweepPts;
        }
        drawSweepLayout(canvas, layout, lit, p, row.start, base, reveal, row.backing, points, alpha);
    }

    private void drawSweepLayout(Canvas canvas, Layout layout, TextPaint lit, double p,
                                 double rowStart, double base, double reveal, String text,
                                 float[][] points, float alpha) {
        if (text == null || text.isEmpty()) {
            return;
        }
        final double dimDelay = base * s(P_SWEEP_OUT) / 100.0;
        final double dimDuration = Math.max(0.06, base * (1 - s(P_SWEEP_OUT) / 100.0));
        final double elapsed = p - rowStart;
        final float rt = (float) (elapsed / reveal);
        float revealFrac;
        float dimFrac = 0f;
        if (points != null) {
            revealFrac = evalPoints(points, rt);
            if (on(P_SWEEP_REVERSE)) {
                final double total = Math.max(reveal, dimDelay + dimDuration);
                dimFrac = elapsed > dimDelay ? evalPoints(points, (float) ((elapsed - dimDelay) / Math.max(1e-3, total - dimDelay))) : 0f;
            } else {
                dimFrac = elapsed > dimDelay ? Math.min(sweepCurveIn(clamp((float) ((elapsed - dimDelay) / dimDuration), 0, 1)), revealFrac) : 0f;
            }
        } else {
            revealFrac = sweepCurveOut(clamp(rt, 0, 1));
            dimFrac = elapsed > dimDelay ? Math.min(sweepCurveIn(clamp((float) ((elapsed - dimDelay) / dimDuration), 0, 1)), revealFrac) : 0f;
        }
        if (s(P_BRIGHTNESS) == 1 && s(P_SWEEP_OUT) >= 95) {
            dimFrac = 0f;
        }
        dimFrac = Math.min(dimFrac, revealFrac);
        final int length = Math.max(1, text.length());
        final float soft = on(P_SWEEP_SOFT) ? s(P_SWEEP_SOFT_DP) * density : 0f;
        lit.setColor(withAlpha(color, alpha));
        for (int line = 0; line < layout.getLineCount(); line++) {
            final int a = layout.getLineStart(line);
            final int b = layout.getLineEnd(line);
            final float fa = a / (float) length;
            final float fb = b / (float) length;
            final float sr = clamp((revealFrac - fa) / Math.max(1e-4f, fb - fa), 0, 1);
            final float sd = clamp((dimFrac - fa) / Math.max(1e-4f, fb - fa), 0, 1);
            if (sr <= sd) {
                continue;
            }
            final float left = layout.getLineLeft(line);
            final float right = layout.getLineRight(line);
            final float span = right - left;
            final boolean rtl = layout.getParagraphDirection(line) == Layout.DIR_RIGHT_TO_LEFT;
            final float w = soft > 0.5f ? Math.min(soft, span * 0.5f) : 0f;
            // Soft only where the light moves: the front while it crosses the line, the back while the line dims.
            // The line's start is lit at full colour from the first moment, and a finished line ends at full colour:
            // each soft edge narrows to nothing as it reaches the line's end (before, both ends stayed faded).
            final float u = span * sr;
            final float d0 = span * sd;
            final float lead = sr > 0f && sr < 1f ? w * Math.min(1f, (span - u) / Math.max(1e-3f, w * 0.5f)) : 0f;
            final float trail = sd > 0f ? w * Math.min(1f, d0 / Math.max(1e-3f, w * 0.5f)) : 0f;
            final float from = Math.max(0f, d0 - trail * 0.5f);      // where the light starts, from the line's start
            final float to = Math.min(span, u + lead * 0.5f);        // where it ends
            final float clipLeft = rtl ? right - to : left + from;
            final float clipRight = rtl ? right - from : left + to;
            if ((lead > 0.5f || trail > 0.5f) && to - from > 1e-3f) {
                final int c = withAlpha(color, alpha);
                final int clear = c & 0x00FFFFFF;
                final float length2 = to - from;
                // stops along the light, start to end: clear, full, full, clear; a sharp side keeps its colour
                final float fullFrom = clamp((d0 + trail * 0.5f - from) / length2, 0f, 1f);
                final float fullTo = Math.max(fullFrom, clamp((u - lead * 0.5f - from) / length2, 0f, 1f));
                final int startColor = trail > 0.5f ? clear : c;
                final int endColor = lead > 0.5f ? clear : c;
                final float x0 = rtl ? right - from : left + from;
                final float x1 = rtl ? right - to : left + to;
                sweepGradColors[0] = startColor;
                sweepGradColors[1] = c;
                sweepGradColors[2] = c;
                sweepGradColors[3] = endColor;
                sweepGradStops[0] = 0f;
                sweepGradStops[1] = fullFrom;
                sweepGradStops[2] = fullTo;
                sweepGradStops[3] = 1f;
                lit.setShader(new LinearGradient(x0, 0, x1, 0, sweepGradColors, sweepGradStops, Shader.TileMode.CLAMP));
            } else {
                lit.setShader(null);
            }
            canvas.save();
            clipLine(canvas, layout, line, clipLeft, clipRight);
            layout.draw(canvas);
            canvas.restore();
        }
        lit.setShader(null);
    }

    private float sweepCurveOut(float t) {
        switch ((int) s(P_SWEEP_CURVE)) {
            case 1: return 1 - (1 - t) * (1 - t);
            case 2: return 1 - (1 - t) * (1 - t) * (1 - t);
            case 3: return 1 - (float) Math.pow(1 - t, 4);
            case 4: return (float) ((1 - Math.pow(2, -10 * t)) / (1 - Math.pow(2, -10)));
            case 5: return (float) Math.sin(t * Math.PI / 2);
            case 6: return t;
            default: return (float) Math.sqrt(Math.max(0, 1 - (t - 1) * (t - 1)));
        }
    }

    private float sweepCurveIn(float t) {
        switch ((int) s(P_SWEEP_CURVE)) {
            case 1: return t * t;
            case 2: return t * t * t;
            case 3: return (float) Math.pow(t, 4);
            case 4: return (float) ((Math.pow(2, 10 * (t - 1)) - Math.pow(2, -10)) / (1 - Math.pow(2, -10)));
            case 5: return 1 - (float) Math.cos(t * Math.PI / 2);
            case 6: return t;
            default: return 1 - (float) Math.sqrt(Math.max(0, 1 - t * t));
        }
    }

    private static float smoother(float t) {
        t = clamp(t, 0, 1);
        return t * t * t * (t * (6 * t - 15) + 10);
    }

    /** OnlySweep's word map: (u in the reveal, fraction of the text, a pause follows) points, or null when the words
     *  do not fit the line's reveal window well enough to steer it. */
    private float[][] sweepPoints(String text, double t0, double[] wordStart, double[] wordEnd,
                                  int[] wordFrom, int[] wordTo, double reveal) {
        final int n = wordStart.length;
        final int length = Math.max(1, text.length());
        int inWindow = 0;
        for (int w = 0; w < n; w++) {
            final double us = (wordStart[w] - t0) / reveal;
            if (us >= -0.05 && us <= 1.05) {
                inWindow++;
            }
        }
        if (inWindow < Math.max(1, (n + 1) / 2)) {
            return null;
        }
        final double firstRaw = (wordStart[0] - t0) / reveal;
        final double lastRaw = (wordEnd[n - 1] - t0) / reveal;
        if (firstRaw > 0.85 || lastRaw - firstRaw <= 1e-6) {
            return null;
        }
        final double anchor = Math.max(0, firstRaw);
        final double scale = Math.min(1.0, (1.0 - anchor) / (lastRaw - firstRaw));
        final ArrayList<float[]> points = new ArrayList<>();
        points.add(new float[]{0, 0, 0});
        for (int w = 0; w < n; w++) {
            final double end = wordEnd[w] > wordStart[w] ? wordEnd[w] : wordStart[w] + 0.35;
            final boolean last = w == n - 1;
            final double nextT = last ? Double.MAX_VALUE : wordStart[w + 1];
            final boolean pause = last || nextT - end > 0.35;
            final float us = (float) clamp((float) (anchor + ((wordStart[w] - t0) / reveal - firstRaw) * scale), 0, 1);
            final float ue = (float) clamp((float) (anchor + ((end - t0) / reveal - firstRaw) * scale), 0, 1);
            points.add(new float[]{us, wordFrom[w] / (float) length, pause ? 1 : 0});
            if (!last && nextT - end > 0 && nextT - end <= 0.35) {
                continue;  // the next syllable follows at once: no stop at this one's end
            }
            points.add(new float[]{ue, last ? 1f : wordTo[w] / (float) length, 0});
            if (!last && nextT - end > 0.35) {
                final float nextUs = (float) clamp((float) (anchor + ((nextT - t0) / reveal - firstRaw) * scale), 0, 1);
                final float jumpUs = Math.max(ue, nextUs - 1e-4f);
                points.add(new float[]{jumpUs, wordTo[w] / (float) length, 0});
            }
        }
        points.add(new float[]{1, 1, 0});
        float u = 0;
        float f = 0;
        for (float[] point : points) {
            point[0] = Math.max(point[0], u);
            point[1] = Math.max(point[1], f);
            u = point[0];
            f = point[1];
        }
        return points.size() > 2 ? points.toArray(new float[0][]) : null;
    }

    private float evalPoints(float[][] points, float rt) {
        rt = clamp(rt, 0, 1);
        for (int i = 1; i < points.length; i++) {
            final float[] a = points[i - 1];
            final float[] b = points[i];
            if (rt <= b[0] || i == points.length - 1) {
                float t = b[0] > a[0] ? clamp((rt - a[0]) / (b[0] - a[0]), 0, 1) : 1f;
                final int mode = (int) s(P_SWEEP_WORD_CURVE);
                final boolean pause = a[2] != 0 || i == points.length - 1;
                if (mode == 0) {
                    t = pause ? (float) (t + 0.75 / Math.PI * Math.sin(Math.PI * t))
                            : (float) (t + 0.75 / (2 * Math.PI) * Math.sin(2 * Math.PI * t));
                } else if (mode == 2) {
                    t = smoother(t);
                } else if (mode == 3) {
                    t = (float) (t + 0.75 / Math.PI * Math.sin(Math.PI * t));
                } else if (mode == 4) {
                    t = sweepCurveOut(t);
                }
                return a[1] + (b[1] - a[1]) * clamp(t, 0, 1);
            }
        }
        return 1f;
    }

    // -- touch (LFy Gestures): the finger scrolls; a tap on a line seeks there, a double tap pauses; a swipe changes the
    // song; holding the current line and dragging steps through the lines

    private static final long TAP_MAX_MS = 300;
    private static final long DOUBLE_MS = 340;
    private static final float TAP_MOVE_DP = 20;
    private static final float TAP_LEEWAY_DP = 48;
    private static final float SWIPE_DP = 80;
    private static final long SWIPE_MAX_MS = 600;
    private static final double RESTART_SEC = 3.0;
    private static final float SCRUB_DEAD_DP = 12;
    private static final float SCRUB_MAX_LPS = 28;
    private static final long SCRUB_TICK_MS = 50;

    private long downAt;
    private boolean horizontal;
    private long lastTapAt;
    private float lastTapY;
    private float pendingTapY;
    private int holdGeneration;
    private boolean scrubbing;
    private boolean pausedByScrub;
    private int[] timed;
    private int notch;
    private float scrubPos;
    private float scrubStartY;
    private float scrubY;
    private long scrubTickAt;
    private final android.graphics.RectF pill = new android.graphics.RectF();
    private final Paint pillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private final Runnable singleTap = () -> {
        if (!on(P_DOUBLE_SEEK)) {
            final int i = rowAt(pendingTapY, on(P_WIDE_TAP));
            if (i >= 0) {
                seekRow(i);
            }
        }
    };

    private final Runnable scrubTick = new Runnable() {
        @Override
        public void run() {
            if (!scrubbing || timed == null || timed.length == 0 || rows.isEmpty()) {
                return;
            }
            final long now = SystemClock.elapsedRealtime();
            final float dt = Math.min(0.2f, (now - scrubTickAt) / 1000f);
            scrubTickAt = now;
            scrubPos = clamp(scrubPos + scrubRate() * dt, 0, timed.length - 1);
            final int before = notch;
            while (scrubPos >= notch + 1) {
                notch++;
            }
            while (scrubPos <= notch - 1) {
                notch--;
            }
            if (notch != before && notch >= 0 && notch < timed.length && timed[notch] >= 0 && timed[notch] < rows.size()) {
                seekRow(timed[notch]);
                if (on(P_HAPTIC)) {
                    performHapticFeedback(android.view.HapticFeedbackConstants.CLOCK_TICK);
                }
            }
            postDelayed(this, SCRUB_TICK_MS);
        }
    };

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (rows.isEmpty()) {
            return false;
        }
        if (past) {
            final int action = event.getActionMasked();
            if (action == MotionEvent.ACTION_DOWN) {
                fingerDown = true;
                browsed = true;
                stopLeaving(true);  // held: the leaving lines come back
            } else if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
                fingerDown = false;
            }
        }
        if (tracker == null) {
            tracker = VelocityTracker.obtain();
        }
        tracker.addMovement(event);
        final float y = event.getY() - getPaddingTop();
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_DOWN: {
                downX = event.getX();
                downY = lastY = y;
                downAt = SystemClock.elapsedRealtime();
                dragging = false;
                horizontal = false;
                if (!flinger.isFinished()) {
                    flinger.forceFinished(true);
                    dragging = true;
                }
                final int generation = ++holdGeneration;
                if (synced && on(P_SCRUB) && !dragging) {
                    final int i = rowAt(y, false);
                    if (i >= 0 && current(i)) {
                        postDelayed(() -> {
                            if (generation == holdGeneration && !dragging && !horizontal) {
                                enterScrub(lastY);
                            }
                        }, (long) clamp(s(P_SCRUB_HOLD_MS), 200, 1000));
                    }
                }
                return true;
            }
            case MotionEvent.ACTION_MOVE: {
                if (scrubbing) {
                    scrubY = y;
                    if (!pausedByScrub && Math.abs(scrubY - scrubStartY) > SCRUB_DEAD_DP * touch) {
                        final MediaController controller = MediaController.getInstance();
                        if (message != null && !controller.isMessagePaused()) {
                            controller.pauseMessage(message);
                            pausedByScrub = true;
                        }
                    }
                    return true;
                }
                final float dx = event.getX() - downX;
                final float dyTotal = y - downY;
                final float dy = y - lastY;
                lastY = y;
                if (!dragging && !horizontal && Math.hypot(dx, dyTotal) > slop) {
                    holdGeneration++;
                    if (on(P_SWIPE) && Math.abs(dx) > Math.abs(dyTotal) * 1.5f) {
                        horizontal = true;
                        final android.view.ViewParent parent = getParent();
                        if (parent != null) {
                            parent.requestDisallowInterceptTouchEvent(true);
                        }
                        return true;
                    }
                    if (dyTotal > 0 && scrollPx <= 0.5f) {
                        return false;  // pulling down at the top: the sheet closes
                    }
                    dragging = true;
                    final android.view.ViewParent parent = getParent();
                    if (parent != null) {
                        parent.requestDisallowInterceptTouchEvent(true);
                    }
                }
                if (dragging) {
                    scrollPx = Math.max(-area() * 0.3f, scrollPx - dy);
                    userUntil = SystemClock.elapsedRealtime() + userScrollMs();
                    glideAt = -1;
                    invalidate();
                }
                return true;
            }
            case MotionEvent.ACTION_UP: {
                holdGeneration++;
                final long held = SystemClock.elapsedRealtime() - downAt;
                final float dx = event.getX() - downX;
                final float dy = y - downY;
                if (scrubbing) {
                    exitScrub();
                } else if (horizontal) {
                    if (held <= SWIPE_MAX_MS && Math.abs(dx) >= Math.min(SWIPE_DP * touch, getWidth() * 0.35f) && Math.abs(dx) > Math.abs(dy) * 1.5f) {
                        swipe(dx < 0);
                    }
                } else if (dragging) {
                    tracker.computeCurrentVelocity(1000);
                    flinger.fling(0, Math.round(scrollPx), 0, -Math.round(tracker.getYVelocity()), 0, 0, 0, Integer.MAX_VALUE);
                    userUntil = SystemClock.elapsedRealtime() + userScrollMs();
                    invalidate();
                } else if (held <= TAP_MAX_MS && Math.hypot(dx, dy) <= TAP_MOVE_DP * touch) {
                    if (!creditTap(event.getX(), y)) {
                        tap(y);
                    }
                }
                dragging = false;
                horizontal = false;
                tracker.recycle();
                tracker = null;
                return true;
            }
            case MotionEvent.ACTION_CANCEL:
                holdGeneration++;
                if (scrubbing) {
                    exitScrub();
                }
                dragging = false;
                horizontal = false;
                if (tracker != null) {
                    tracker.recycle();
                    tracker = null;
                }
                return true;
            default:
                return true;
        }
    }

    private void tap(float y) {
        final long now = SystemClock.elapsedRealtime();
        removeCallbacks(singleTap);
        if (now - lastTapAt <= DOUBLE_MS && Math.abs(y - lastTapY) <= TAP_LEEWAY_DP * density) {
            lastTapAt = 0;
            doubleTap(y);
            return;
        }
        lastTapAt = now;
        lastTapY = y;
        pendingTapY = y;
        postDelayed(singleTap, DOUBLE_MS);  // a second tap may still make it a double tap
    }

    private void doubleTap(float y) {
        final int i = rowAt(y, on(P_WIDE_TAP));
        if (i < 0 || on(P_TAP_PAUSE) && current(i)) {
            togglePlay();
            return;
        }
        if (rows.get(i).past) {
            return;
        }
        seekRow(i);
        final MediaController controller = MediaController.getInstance();
        if (on(P_TAP_PAUSE) && message != null && controller.isMessagePaused()) {
            controller.playMessage(message);
        }
    }

    /** The timed line under y (the view's own coordinates); with wide, the nearest one within the leeway. */
    private int rowAt(float y, boolean wide) {
        if (!synced) {
            return -1;
        }
        int best = -1;
        float bestD = Float.MAX_VALUE;
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            if (row.blank || row.divider || row.plain) {
                continue;
            }
            final float top = row.y - scrollPx;
            final float bottom = top + row.height * row.scale;
            if (y >= top && y <= bottom) {
                return i;
            }
            final float d = y < top ? top - y : y - bottom;
            if (d < bestD) {
                bestD = d;
                best = i;
            }
        }
        return wide && bestD <= TAP_LEEWAY_DP * density ? best : -1;
    }

    /** The line playing now, or one that shares its start (a duet's lines sung at once). */
    private boolean current(int i) {
        final int now = indexAt(position());
        return now >= 0 && (i == now || Math.abs(rows.get(i).start - rows.get(now).start) < 1e-6);
    }

    private void seekRow(int i) {
        if (message == null || i < 0 || i >= rows.size()) {
            return;
        }
        final double duration = message.getDuration();
        final Row row = rows.get(i);
        if (duration <= 0 || row.blank || row.divider || row.plain || row.past) {
            return;  // the last song's lines in an endless text: no way back to them (BroNik 2026-12-13)
        }
        MediaController.getInstance().seekToProgress(message, (float) Math.max(0, Math.min(1, row.start / duration)));
        // the player reports the old position for a moment after a seek: the clock holds the new one meanwhile
        final long now = SystemClock.elapsedRealtime();
        clockBase = row.start * 1000.0 + 1;
        clockAt = now;
        sampledAt = now + 260;
        userUntil = 0;
        invalidate();
    }

    private void togglePlay() {
        final MediaController controller = MediaController.getInstance();
        final MessageObject playing = controller.getPlayingMessageObject();
        if (playing == null) {
            return;
        }
        if (controller.isMessagePaused()) {
            controller.playMessage(playing);
        } else {
            controller.pauseMessage(playing);
        }
        clockBase = -1;
        invalidate();
    }

    private void swipe(boolean left) {
        final MediaController controller = MediaController.getInstance();
        if (left) {
            controller.playNextMessage();
        } else if (position() - s(P_OFFSET) <= RESTART_SEC) {
            controller.playPreviousMessage();
        } else if (message != null) {
            controller.seekToProgress(message, 0f);
            clockBase = -1;
        }
        invalidate();
    }

    private void enterScrub(float y) {
        final ArrayList<Integer> list = new ArrayList<>();
        for (int i = 0; i < rows.size(); i++) {
            final Row row = rows.get(i);
            if (!row.blank && !row.divider && !row.plain && !row.past) {
                list.add(i);
            }
        }
        if (list.size() < 2) {
            return;
        }
        timed = new int[list.size()];
        final int now = Math.max(0, indexAt(position()));
        notch = 0;
        for (int k = 0; k < timed.length; k++) {
            timed[k] = list.get(k);
            if (Math.abs(timed[k] - now) < Math.abs(timed[notch] - now)) {
                notch = k;
            }
        }
        scrubbing = true;
        pausedByScrub = false;
        blurMix = 0f;
        scrubPos = notch;
        scrubStartY = scrubY = y;
        scrubTickAt = SystemClock.elapsedRealtime();
        final android.view.ViewParent parent = getParent();
        if (parent != null) {
            parent.requestDisallowInterceptTouchEvent(true);
        }
        if (on(P_HAPTIC)) {
            performHapticFeedback(android.view.HapticFeedbackConstants.LONG_PRESS);
        }
        for (Row row : rows) {
            row.blur = -1f;
        }
        post(scrubTick);
        invalidate();
    }

    private void exitScrub() {
        scrubbing = false;
        timed = null;
        removeCallbacks(scrubTick);
        if (pausedByScrub && message != null) {
            MediaController.getInstance().playMessage(message);
        }
        pausedByScrub = false;
        for (Row row : rows) {
            row.blur = -1f;
        }
        invalidate();
    }

    /** Lines a second the scrub moves: nothing in the dead zone, then faster the farther the finger, up to 28. */
    private float scrubRate() {
        final float dy = scrubY - scrubStartY;
        final float dead = SCRUB_DEAD_DP * touch;
        if (Math.abs(dy) <= dead) {
            return 0f;
        }
        final float screen = getResources().getDisplayMetrics().heightPixels;
        final float denom = screen - dead > 0 ? screen - dead : screen;
        final float frac = Math.min(1f, (Math.abs(dy) - dead) / denom);
        return Math.signum(dy) * SCRUB_MAX_LPS * clamp(s(P_SCRUB_SPEED), 0.3f, 3f) * (float) Math.pow(frac, 1.5);
    }

    /** The scrub's mark: a rounded plate behind the line it stands on. */
    private void drawPill(Canvas canvas) {
        if (!scrubbing || timed == null || notch < 0 || notch >= timed.length) {
            return;
        }
        final int rowIndex = timed[notch];
        if (rowIndex < 0 || rowIndex >= rows.size()) {
            return;
        }
        final Row row = rows.get(rowIndex);
        if (row.layout == null) {
            return;
        }
        float left = Float.MAX_VALUE;
        float right = 0;
        for (int line = 0; line < row.layout.getLineCount(); line++) {
            left = Math.min(left, row.layout.getLineLeft(line));
            right = Math.max(right, row.layout.getLineRight(line));
        }
        final float top = row.y - scrollPx;
        final float pivot = row.x + row.pivot;
        final float hPad = clamp(s(P_PILL_PAD_DP), 4f, 28f) * density;
        final float vPad = hPad * (2f / 3f);
        final float radPct = clamp(s(P_PILL_RADIUS_PCT), 0f, 100f) / 100f;
        final float l = pivot + (row.x + left - pivot) * row.scaleX - hPad;
        final float r = pivot + (row.x + right - pivot) * row.scaleX + hPad;
        final float b = top + row.layout.getHeight() * row.scale + vPad;
        pill.set(Math.max(0, l), Math.max(0, top - vPad), Math.min(getWidth(), r), b);
        final float radius = Math.min(pill.height() / 2f, (row.layout.getLineBottom(0) * row.scale + 2f * vPad) / 2f) * radPct;
        final float fillAlpha = clamp(s(P_PILL_ALPHA), 0, 1);
        if (fillAlpha > 0f && !on(P_PILL_OUTLINE)) {
            pillPaint.setStyle(Paint.Style.FILL);
            pillPaint.setColor(withAlpha(color, fillAlpha));
            canvas.drawRoundRect(pill, radius, radius, pillPaint);
        }
        if (on(P_PILL_OUTLINE)) {
            pillPaint.setStyle(Paint.Style.STROKE);
            pillPaint.setStrokeWidth(2 * density);
            pillPaint.setColor(withAlpha(color, 1f));
            canvas.drawRoundRect(pill, radius, radius, pillPaint);
        }
    }

    // -- helpers

    private static float clamp(float value, float low, float high) {
        return value < low ? low : Math.min(value, high);
    }

    private static int withAlpha(int color, float alpha) {
        final int a = Math.round(((color >>> 24) & 0xFF) * clamp(alpha, 0, 1));
        return (a << 24) | (color & 0x00FFFFFF);
    }
}
