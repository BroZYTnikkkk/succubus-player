// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.ValueAnimator;
import android.graphics.RenderEffect;
import android.graphics.Shader;
import android.os.Build;
import android.text.TextUtils;
import android.util.Log;
import android.view.Choreographer;
import android.view.View;
import android.view.ViewGroup;
import android.widget.TextView;

import java.lang.ref.WeakReference;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Arrays;

/**
 * Gentle song-change transition for the big player's words (title, artist, album, quality pill, header subtitle).
 *
 * Old words fade out and blur slightly while slipping a few dp in the direction of the switch; new words emerge
 * from the opposite side in a staggered wave. Runs purely on Choreographer here (no Python per frame), starts two
 * frames after bindMessage so the 100-150 ms song-change stall finishes first, and caps each frame's time step so
 * heavy frames never cause a jump.
 */
public final class Words {
    // flags for addText / pill
    public static final int FLAG_NO_SHIFT = 1;
    public static final int FLAG_REQUEST_LAYOUT = 2;  // the view's width follows its words (resize)
    public static final int FLAG_HIDE_IF_EMPTY = 4;  // no words: invisible (not GONE, that lays the player out)

    // how a view resized in place keeps its place (anchor)
    public static final int ANCHOR_START = 0, ANCHOR_CENTER = 1, ANCHOR_END = 2;

    // DESIGN: timing and curve tuning (BroNik / Claude can adjust on the phone)
    private static final float ITEM_MS = 260f;        // total duration of one line's transition
    private static final float OUT_END = 0.50f;       // switcher: outgoing finishes at 50% of ITEM_MS
    private static final float IN_START = 0.28f;      // switcher: incoming starts at 28% (soft overlap)
    private static final float SINGLE_MID = 0.42f;    // single TextView: text swaps while invisible at 42%
    private static final int WARMUP_FRAMES = 2;       // wait 2 frames after bindMessage before ticking
    private static final float MAX_STEP_MS = 24f;     // cap dt per frame so a stall never teleports

    private static final float LEAVE_MS = 140f;       // swipe: the old words go while the covers still fly
    private static final float LEAVE_HOLD_MS = 900f;  // swipe: no other song came by then, the words return
    private static final float RETURN_MS = 150f;

    private static Leaver leaving;
    private static final ArrayList<View> gone = new ArrayList<>(4); // left with the swipe, for the wave being made
    private static Runner wave;
    private static Runner solo;
    private static Runner pending;

    private static WeakReference<View> anchored = new WeakReference<>(null);
    private static int anchorMode, anchorMax;
    private static float anchorAt;

    private Words() {
    }

    /** Where the quality pill stands, as the player's layout pass put it: its start, middle or end at x, its width
     *  up to maxWidth. Its new words then resize it in place (resize). */
    public static void anchor(View view, int mode, float x, int maxWidth) {
        anchored = new WeakReference<>(view);
        anchorMode = mode;
        anchorAt = x;
        anchorMax = maxWidth;
    }

    /** Before a change of a title or author switcher's TextView (new words, GONE to VISIBLE): the player and the
     *  switcher are marked as asked for a layout already, so the TextView's request stops at the switcher instead of
     *  laying out the whole player (Python's layout, 15+ ms in a song change). Returns the switcher to give to
     *  release, or null when a layout is on its way anyway. The switcher's size and place do not depend on its words. */
    static View hold(View inner) {
        Object parent = inner == null ? null : inner.getParent();
        if (!(parent instanceof ViewGroup) || !(((View) parent).getParent() instanceof View)) {
            return null;
        }
        View switcher = (View) parent;
        View layout = (View) switcher.getParent();
        if (!layout.isLaidOut() || layout.isLayoutRequested() || layout.isInLayout() || !switcher.isLaidOut()
                || switcher.isLayoutRequested() || switcher.getWidth() <= 0 || switcher.getHeight() <= 0) {
            return null;
        }
        layout.forceLayout();
        switcher.forceLayout();
        return switcher;
    }

    /** After hold's change: the switcher alone is measured and laid out again, its TextViews too (new words need
     *  their width even where the TextView did not ask), and the player's mark is taken back (a layout() of the same
     *  bounds with no measure clears it without laying anything out). */
    static void release(View switcher) {
        if (switcher == null) {
            return;
        }
        View layout = (View) switcher.getParent();
        try {
            if (switcher instanceof ViewGroup) {
                ViewGroup group = (ViewGroup) switcher;
                for (int i = 0; i < group.getChildCount(); i++) {
                    group.getChildAt(i).forceLayout();
                }
            }
            switcher.measure(View.MeasureSpec.makeMeasureSpec(switcher.getWidth(), View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(switcher.getHeight(), View.MeasureSpec.EXACTLY));
            switcher.layout(switcher.getLeft(), switcher.getTop(), switcher.getRight(), switcher.getBottom());
        } finally {
            if (layout != null) {
                layout.layout(layout.getLeft(), layout.getTop(), layout.getRight(), layout.getBottom());
            }
        }
    }

    /** New words in a view whose box does not follow them (the player gives it one) or that is gone: that view alone
     *  is laid out again. TextView asks for a layout of the whole player even when it is not shown at all. */
    public static void setText(TextView view, String text) {
        Object above = view.getParent();
        View parent = above instanceof ViewGroup ? (View) above : null;
        if (parent == null || !parent.isLaidOut() || parent.isLayoutRequested() || parent.isInLayout()
                || view.isLayoutRequested() && view.getVisibility() != View.GONE) {
            view.setText(text);
            return;
        }
        parent.forceLayout();  // a request stops at a parent that has asked already
        try {
            view.setText(text);
            if (view.isLayoutRequested() && view.getVisibility() != View.GONE) {
                view.measure(View.MeasureSpec.makeMeasureSpec(view.getWidth(), View.MeasureSpec.EXACTLY),
                        View.MeasureSpec.makeMeasureSpec(view.getHeight(), View.MeasureSpec.EXACTLY));
                view.layout(view.getLeft(), view.getTop(), view.getRight(), view.getBottom());
            }
        } finally {
            parent.layout(parent.getLeft(), parent.getTop(), parent.getRight(), parent.getBottom());
        }
    }

    /** New words in a view whose width follows them: the anchored pill is measured and placed again on its own.
     *  A requestLayout would lay out the whole player, its Python part (10+ ms) right in the song change. */
    public static void resize(View view) {
        if (view == null) {
            return;
        }
        int height = view.getHeight();
        if (view != anchored.get() || view.getParent() == null || !view.isLaidOut() || height <= 0
                || view.isInLayout()) {
            view.requestLayout();
            return;
        }
        view.forceLayout();  // the same measure specs: without it the old width comes back from the cache
        view.measure(View.MeasureSpec.makeMeasureSpec(anchorMax, View.MeasureSpec.AT_MOST),
                View.MeasureSpec.makeMeasureSpec(height, View.MeasureSpec.EXACTLY));
        int width = view.getMeasuredWidth();
        int left = anchorMode == ANCHOR_START ? (int) anchorAt
                : anchorMode == ANCHOR_END ? (int) anchorAt - width : (int) (anchorAt - width / 2f);
        view.layout(left, view.getTop(), left + width, view.getTop() + height);
    }

    /** Immediately finishes all running animations and leaves every view in its clean final state. */
    public static void finish() {
        gone.clear();
        if (leaving != null) {
            for (int i = 0; i < leaving.views.size(); i++) {
                gone.add(leaving.views.get(i));
            }
            leaving.snap();
            leaving = null;
        }
        if (pending != null) {
            pending.snap();
            pending = null;
        }
        if (wave != null) {
            wave.snap();
            wave = null;
        }
        if (solo != null) {
            solo.snap();
            solo = null;
        }
    }

    /** Finishes all animations and drops every retained view reference (called on sheet close / unload). */
    public static void release() {
        finish();
        gone.clear();
    }

    /**
     * A swipe of the cover: the view's words leave at once, with the covers, and stay away until the song changes;
     * the wave of that change (begin ... go) then only brings the new ones in.
     */
    public static void leave(View view, int direction, float shiftPx, float blurPx, int delayMs) {
        if (view == null) {
            return;
        }
        if (leaving == null) {
            leaving = new Leaver(direction * shiftPx, Build.VERSION.SDK_INT >= 31 ? blurPx : 0f);
            Choreographer.getInstance().postFrameCallback(leaving);
        }
        leaving.views.add(view);
        leaving.delays.add((float) delayMs);
        leaving.alphas.add(view.getAlpha());
    }

    private static final class Leaver implements Choreographer.FrameCallback {
        final ArrayList<View> views = new ArrayList<>(4);
        final ArrayList<Float> delays = new ArrayList<>(4);
        final ArrayList<Float> alphas = new ArrayList<>(4);
        final float shift;
        final float blur;
        long since;
        int[] steps;

        Leaver(float shift, float blur) {
            this.shift = shift;
            this.blur = blur;
        }

        @Override
        public void doFrame(long now) {
            if (leaving != this) {
                return;
            }
            if (since == 0L) {
                since = now;
                steps = new int[views.size()];
            }
            final float ms = (now - since) / 1_000_000f;
            if (ms >= LEAVE_HOLD_MS + RETURN_MS) {
                snap();
                leaving = null;
                return;
            }
            for (int i = 0; i < views.size(); i++) {
                final View view = views.get(i);
                if (ms >= LEAVE_HOLD_MS) {
                    view.setTranslationX(0f);
                    steps[i] = applyBlur(view, 0f, steps[i]);
                    alpha(i, (ms - LEAVE_HOLD_MS) / RETURN_MS);
                    continue;
                }
                final float u = Math.max(0f, Math.min(1f, (ms - delays.get(i)) / LEAVE_MS));
                alpha(i, 1f - smoothstep(u));
                view.setTranslationX(-shift * u * u);
                // in steps of 2 px, and none once out of sight: the covers fly in these very frames
                steps[i] = applyBlur(view, u < 1f ? Math.round(blur * u / 2f) * 2f : 0f, steps[i]);
            }
            Choreographer.getInstance().postFrameCallback(this);
        }

        private void alpha(int i, float a) {
            if (Build.VERSION.SDK_INT >= 29) {
                views.get(i).setTransitionAlpha(a);
            } else {
                views.get(i).setAlpha(alphas.get(i) * a);
            }
        }

        void snap() {
            Choreographer.getInstance().removeFrameCallback(this);
            for (int i = 0; i < views.size(); i++) {
                alpha(i, 1f);
                views.get(i).setTranslationX(0f);
                clearBlur(views.get(i));
            }
        }
    }

    /** Finishes any previous wave and begins collecting items for a new song-change wave. */
    public static void begin(int direction, float shiftPx, float blurPx) {
        if (pending != null) {
            pending.snap();
            pending = null;
        }
        if (wave != null) {
            wave.snap();
            wave = null;
        }
        boolean anim = ValueAnimator.areAnimatorsEnabled();
        float blur = (anim && blurPx > 0f && Build.VERSION.SDK_INT >= 31) ? blurPx : 0f;
        pending = new Runner(direction, anim ? shiftPx : 0f, blur, anim, false);
    }

    /** Adds a ClippingTextViewSwitcher pair (inView = getTextView() with new text, outView = getNextTextView()). */
    public static void addSwitcher(View inView, View outView, String oldText, int delayMs) {
        if (pending == null || !(inView instanceof TextView) || !(outView instanceof TextView)) {
            return;
        }
        String oldStr = oldText != null && !gone.contains(inView) ? oldText : "";
        CharSequence cur = ((TextView) inView).getText();
        String newStr = cur != null ? cur.toString() : "";
        if (TextUtils.equals(oldStr, newStr)) {
            return;
        }
        Item item = new Item((TextView) inView, (TextView) outView, oldStr, newStr, Math.max(0, delayMs), 0);
        pending.items.add(item);
    }

    /** Adds a single TextView (album, quality pill, header subtitle) to the pending wave. */
    public static void addText(View view, String oldText, String newText, int delayMs, int flags) {
        if (pending == null || !(view instanceof TextView)) {
            return;
        }
        String oldStr = oldText != null && !gone.contains(view) ? oldText : "";
        String newStr = newText != null ? newText : "";
        if (TextUtils.equals(oldStr, newStr)) {
            if (newStr.isEmpty()) { // its words left with the swipe, and there are no others
                ((TextView) view).setText("");
                if ((flags & FLAG_HIDE_IF_EMPTY) != 0) {
                    view.setVisibility(View.INVISIBLE);
                }
            }
            return;
        }
        Item item = new Item((TextView) view, null, oldStr, newStr, Math.max(0, delayMs), flags);
        pending.items.add(item);
    }

    /** Applies frame-0 state synchronously (no flicker) and starts the Choreographer loop for the pending wave. */
    public static void go() {
        Runner r = pending;
        pending = null;
        gone.clear();
        if (r == null || r.items.isEmpty()) {
            return;
        }
        if (!r.animated) {
            r.snap();
            return;
        }
        wave = r;
        r.start();
    }

    /**
     * Standalone gentle transition for a single TextView that updates asynchronously after bindMessage
     * (e.g. quality pill after file probe, or late album tags). Does not disturb an active main wave.
     */
    public static void pill(View view, String oldText, String newText, int direction,
                            float shiftPx, float blurPx, int flags) {
        if (!(view instanceof TextView)) {
            return;
        }
        String oldStr = oldText != null ? oldText : "";
        String newStr = newText != null ? newText : "";
        if ((wave != null && wave.retarget(view, newStr)) || (solo != null && solo.retarget(view, newStr))) {
            return; // the old words are still on their way out: these come in after them
        }
        if (oldStr.equals(newStr)) {
            return; // there already, or coming in
        }
        if (solo != null) {
            solo.snap();
            solo = null;
        }
        if (wave != null) {
            wave.detach(view);
        }
        if (!oldStr.isEmpty() || !newStr.isEmpty()) {
            view.setVisibility(View.VISIBLE); // after the snaps above, which hide a view left without words
        }
        boolean anim = ValueAnimator.areAnimatorsEnabled();
        float blur = (anim && blurPx > 0f && Build.VERSION.SDK_INT >= 31) ? blurPx : 0f;
        Runner r = new Runner(direction, anim ? shiftPx : 0f, blur, anim, true);
        r.items.add(new Item((TextView) view, null, oldStr, newStr, 0, flags));
        if (!anim) {
            r.snap();
            return;
        }
        solo = r;
        r.start();
    }

    private static final class Item {
        final TextView inView;
        final TextView outView; // non-null for ClippingTextViewSwitcher
        final String oldText;
        String newText;
        final float delayMs;
        final int flags;
        final float baseAlpha;  // used on API < 29 where setTransitionAlpha is unavailable
        boolean swapped;
        int inBlurStep = -1;
        int outBlurStep = -1;

        Item(TextView inView, TextView outView, String oldText, String newText, int delayMs, int flags) {
            this.inView = inView;
            this.outView = outView;
            this.oldText = oldText;
            this.newText = newText;
            this.delayMs = delayMs;
            this.flags = flags;
            this.baseAlpha = inView.getAlpha();
        }

        boolean isSwitcher() {
            return outView != null;
        }

        boolean noShift() {
            return (flags & FLAG_NO_SHIFT) != 0;
        }

        /** The single view's words: with a width of its own the pill is laid out by resize, right after. */
        void say(String text) {
            if (requestLayoutOnSwap()) {
                inView.setText(text);
            } else {
                Words.setText(inView, text);
            }
        }

        boolean requestLayoutOnSwap() {
            return (flags & FLAG_REQUEST_LAYOUT) != 0;
        }

        boolean hideIfEmpty() {
            return (flags & FLAG_HIDE_IF_EMPTY) != 0;
        }
    }

    private static final class Runner implements Choreographer.FrameCallback {
        final int direction;
        final float shiftPx;
        final float blurPx;
        final boolean animated;
        final boolean isSolo;
        final ArrayList<Item> items = new ArrayList<>(5);

        float totalMs;
        float elapsedMs;
        int warmup = WARMUP_FRAMES;
        long lastFrameNanos;
        boolean running;
        boolean finished;

        Runner(int direction, float shiftPx, float blurPx, boolean animated, boolean isSolo) {
            this.direction = direction;
            this.shiftPx = shiftPx;
            this.blurPx = blurPx;
            this.animated = animated;
            this.isSolo = isSolo;
        }

        void start() {
            float maxEnd = 0f;
            for (int i = 0; i < items.size(); i++) {
                Item it = items.get(i);
                prepareInitial(it);
                float end = it.delayMs + ITEM_MS;
                if (end > maxEnd) {
                    maxEnd = end;
                }
            }
            totalMs = maxEnd;
            running = true;
            Choreographer.getInstance().postFrameCallback(this);
        }

        private void prepareInitial(Item it) {
            float shift = it.noShift() ? 0f : direction * shiftPx;
            if (it.isSwitcher()) {
                // inView already holds newText from bindMessage; outView holds oldText during fade-out
                showWhole(it.outView);
                if (!it.oldText.isEmpty()) {
                    View held = hold(it.outView);
                    try {
                        it.outView.setText(it.oldText);
                        it.outView.setVisibility(View.VISIBLE);
                    } finally {
                        release(held);
                    }
                    it.outView.setAlpha(1f);
                    it.outView.setTranslationX(0f);
                    clearBlur(it.outView);
                    it.outBlurStep = 0;
                } else {
                    it.outView.setVisibility(View.INVISIBLE);
                }
                it.inView.setAlpha(0f);
                it.inView.setTranslationX(shift);
                clearBlur(it.inView);
                it.inBlurStep = 0;
            } else {
                if (it.oldText.isEmpty()) {
                    // appearing from nothing: set new text once now, animate in only
                    it.swapped = true;
                    if (!TextUtils.equals(it.inView.getText(), it.newText)) {
                        it.say(it.newText);
                    }
                    if (it.requestLayoutOnSwap()) {
                        resize(it.inView);
                    }
                    setSingleAlpha(it, 0f);
                    it.inView.setTranslationX(shift);
                } else {
                    // keep oldText visible during the out phase; swap at midpoint while alpha == 0
                    if (!TextUtils.equals(it.inView.getText(), it.oldText)) {
                        it.say(it.oldText);
                    }
                    setSingleAlpha(it, 1f);
                    it.inView.setTranslationX(0f);
                }
                clearBlur(it.inView);
                it.inBlurStep = 0;
            }
        }

        @Override
        public void doFrame(long frameTimeNanos) {
            if (!running || finished) {
                return;
            }
            if (warmup > 0) {
                warmup--;
                lastFrameNanos = frameTimeNanos;
                Choreographer.getInstance().postFrameCallback(this);
                return;
            }
            if (lastFrameNanos > 0L) {
                float dt = (frameTimeNanos - lastFrameNanos) / 1_000_000f;
                if (dt > 0f) {
                    elapsedMs += Math.min(dt, MAX_STEP_MS);
                }
            }
            lastFrameNanos = frameTimeNanos;

            if (elapsedMs >= totalMs) {
                snap();
                clearSlot();
                return;
            }

            for (int i = 0; i < items.size(); i++) {
                stepItem(items.get(i));
            }
            Choreographer.getInstance().postFrameCallback(this);
        }

        private void stepItem(Item it) {
            float local = elapsedMs - it.delayMs;
            if (local <= 0f) {
                return;
            }
            float p = Math.min(1f, local / ITEM_MS);
            float shift = it.noShift() ? 0f : direction * shiftPx;

            if (it.isSwitcher()) {
                // outgoing old text
                if (!it.oldText.isEmpty()) {
                    if (p < OUT_END) {
                        float u = p / OUT_END;
                        float fade = 1f - smoothstep(u);
                        float slide = u * u;
                        it.outView.setAlpha(fade);
                        it.outView.setTranslationX(-shift * slide);
                        it.outBlurStep = applyBlur(it.outView, blurPx * u, it.outBlurStep);
                    } else if (it.outView.getVisibility() == View.VISIBLE) {
                        it.outView.setAlpha(0f);
                        it.outView.setTranslationX(0f);
                        it.outBlurStep = applyBlur(it.outView, 0f, it.outBlurStep);
                        it.outView.setVisibility(View.INVISIBLE); // not GONE: that lays the sheet out mid-move
                    }
                }
                // incoming new text
                if (!it.newText.isEmpty()) {
                    float start = it.oldText.isEmpty() ? 0f : IN_START;
                    if (p > start) {
                        float v = Math.min(1f, (p - start) / (1f - start));
                        float eased = decelCubic(v);
                        it.inView.setAlpha(eased);
                        it.inView.setTranslationX(shift * (1f - eased));
                        it.inBlurStep = applyBlur(it.inView, blurPx * (1f - eased), it.inBlurStep);
                    }
                }
            } else {
                if (it.oldText.isEmpty()) {
                    // fade/slide in only
                    float eased = decelCubic(p);
                    setSingleAlpha(it, eased);
                    it.inView.setTranslationX(shift * (1f - eased));
                    it.inBlurStep = applyBlur(it.inView, blurPx * (1f - eased), it.inBlurStep);
                } else if (it.newText.isEmpty()) {
                    // fade/slide out only, then clear text
                    float u = Math.min(1f, p / OUT_END);
                    if (u < 1f) {
                        setSingleAlpha(it, 1f - smoothstep(u));
                        it.inView.setTranslationX(-shift * u * u);
                        it.inBlurStep = applyBlur(it.inView, blurPx * u, it.inBlurStep);
                    } else if (!it.swapped) {
                        it.swapped = true;
                        it.say("");
                        if (it.hideIfEmpty()) {
                            it.inView.setVisibility(View.INVISIBLE);
                        }
                        if (it.requestLayoutOnSwap()) {
                            resize(it.inView);
                        }
                        setSingleAlpha(it, 1f);
                        it.inView.setTranslationX(0f);
                        it.inBlurStep = applyBlur(it.inView, 0f, it.inBlurStep);
                    }
                } else {
                    // single TextView: out (0..SINGLE_MID), swap at alpha 0, in (SINGLE_MID..1)
                    if (p < SINGLE_MID) {
                        float u = p / SINGLE_MID;
                        setSingleAlpha(it, 1f - smoothstep(u));
                        it.inView.setTranslationX(-shift * u * u);
                        it.inBlurStep = applyBlur(it.inView, blurPx * u, it.inBlurStep);
                    } else {
                        if (!it.swapped) {
                            it.swapped = true;
                            it.say(it.newText);
                            if (it.requestLayoutOnSwap()) {
                                resize(it.inView);
                            }
                        }
                        float v = Math.min(1f, (p - SINGLE_MID) / (1f - SINGLE_MID));
                        float eased = decelCubic(v);
                        setSingleAlpha(it, eased);
                        it.inView.setTranslationX(shift * (1f - eased));
                        it.inBlurStep = applyBlur(it.inView, blurPx * (1f - eased), it.inBlurStep);
                    }
                }
            }
        }

        /** Other words for a view whose old ones are not gone yet (the pill's file was read meanwhile). */
        boolean retarget(View view, String text) {
            for (int i = 0; i < items.size(); i++) {
                Item it = items.get(i);
                if (it.inView == view && !it.isSwitcher() && !it.swapped) {
                    it.newText = text;
                    return true;
                }
            }
            return false;
        }

        void detach(View view) {
            for (int i = items.size() - 1; i >= 0; i--) {
                Item it = items.get(i);
                if (it.inView == view || it.outView == view) {
                    snapItem(it);
                    items.remove(i);
                }
            }
        }

        void snap() {
            if (finished) {
                return;
            }
            finished = true;
            if (running) {
                running = false;
                Choreographer.getInstance().removeFrameCallback(this);
            }
            for (int i = 0; i < items.size(); i++) {
                snapItem(items.get(i));
            }
        }

        private void snapItem(Item it) {
            if (it.isSwitcher()) {
                it.inView.setAlpha(1f);
                it.inView.setTranslationX(0f);
                clearBlur(it.inView);
                it.outView.setAlpha(0f);
                it.outView.setTranslationX(0f);
                clearBlur(it.outView);
                it.outView.setVisibility(View.INVISIBLE);
            } else {
                if (!it.swapped) {
                    it.swapped = true;
                    if (!TextUtils.equals(it.inView.getText(), it.newText)) {
                        it.say(it.newText);
                    }
                    if (it.newText.isEmpty() && it.hideIfEmpty()) {
                        it.inView.setVisibility(View.INVISIBLE);
                    }
                    if (it.requestLayoutOnSwap()) {
                        resize(it.inView);
                    }
                }
                setSingleAlpha(it, 1f);
                it.inView.setTranslationX(0f);
                clearBlur(it.inView);
            }
        }

        private void clearSlot() {
            if (isSolo) {
                if (solo == this) {
                    solo = null;
                }
            } else {
                if (wave == this) {
                    wave = null;
                }
            }
        }
    }

    /**
     * ClippingTextViewSwitcher cuts three quarters off its inactive view (clipProgress) and draws the words' common
     * beginning apart while the active one is see-through (stableOffest): both are for its own animation, off here.
     */
    private static void showWhole(View inner) {
        final Object switcher = inner.getParent();
        for (Class<?> c = switcher == null ? null : switcher.getClass(); c != null; c = c.getSuperclass()) {
            try {
                final Field clip = c.getDeclaredField("clipProgress");
                clip.setAccessible(true);
                Arrays.fill((float[]) clip.get(switcher), 0f);
                final Field stable = c.getDeclaredField("stableOffest");
                stable.setAccessible(true);
                stable.setInt(switcher, -1);
                return;
            } catch (NoSuchFieldException e) {
                // declared in a parent class
            } catch (Exception e) {
                Log.w("SculptPlayer", "words: " + e);
                return;
            }
        }
        Log.w("SculptPlayer", "words: the switcher has no clipProgress");
    }

    private static float smoothstep(float t) {
        return t * t * (3f - 2f * t);
    }

    private static float decelCubic(float t) {
        float inv = 1f - t;
        return 1f - inv * inv * inv;
    }

    private static void setSingleAlpha(Item it, float a) {
        if (Build.VERSION.SDK_INT >= 29) {
            it.inView.setTransitionAlpha(a);
        } else {
            it.inView.setAlpha(it.baseAlpha * a);
        }
    }

    private static int applyBlur(View view, float radius, int lastStep) {
        if (Build.VERSION.SDK_INT < 31) {
            return 0;
        }
        // quantize in 0.5 px steps (same as Slide.java) to avoid rebuilding identical RenderEffects
        int step = radius > 0.6f ? Math.round(radius * 2f) : 0;
        if (step != lastStep) {
            view.setRenderEffect(step > 0
                    ? RenderEffect.createBlurEffect(step / 2f, step / 2f, Shader.TileMode.DECAL) : null);
        }
        return step;
    }

    private static void clearBlur(View view) {
        if (Build.VERSION.SDK_INT >= 31) {
            view.setRenderEffect(null);
        }
    }
}
