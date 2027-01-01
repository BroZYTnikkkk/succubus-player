// LyricFy for Succubus Player. Isolated touch, fling, tap-seek, swipe, scrub, and credit-link handler.
package lyricfy;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.SystemClock;
import android.view.HapticFeedbackConstants;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.ViewConfiguration;
import android.view.ViewParent;
import android.widget.OverScroller;

import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;

import java.util.ArrayList;

/**
 * Isolated gesture handler for Pane:
 * - Vertical drag & OverScroller fling with free-scroll auto-return timer (P_FREE_SCROLL_SEC)
 * - Single-tap seek / double-tap pause or seek / wide tap (48 dp)
 * - Horizontal track swipe (P_SWIPE)
 * - Hold-and-drag line scrubber with rounded pill indicator
 * - Clickable credit links (URLSpan) and endless past/browsed/busy semantics
 * - Strict PIT-15 (VelocityTracker recycle) and PIT-16 (getParent() != null guard) compliance
 */
final class LyricsTouch {

    interface Host {
        void requestRedraw();
        void onSeekRow(int rowIndex);
        void onTogglePlay();
        void onSwipeTrack(boolean next);
        void onStopLeaving();
        double currentPosition();
        MessageObject currentMessage();
        int getViewWidth();
        float getAreaHeight();
        int getTopPadding();
        float getDensity();
        float getTouchDensity();
        void postDelayedTask(Runnable task, long delayMs);
        void removeTask(Runnable task);
        void triggerHaptic(int feedbackConstant);
        ViewParent getHostParent();
        android.content.Context getHostContext();
    }

    private static final long TAP_MAX_MS = 300L;
    private static final long DOUBLE_MS = 340L;
    private static final float TAP_MOVE_DP = 20f;
    private static final float TAP_LEEWAY_DP = 48f;
    private static final float SWIPE_DP = 80f;
    private static final float EDGE_SWIPE_DP = 28f;
    private static final float MIN_PILL_DP = 24f;
    private static final long SWIPE_MAX_MS = 600L;
    private static final float SCRUB_DEAD_DP = 12f;
    private static final float SCRUB_MAX_LPS = 28f;
    private static final long SCRUB_TICK_MS = 50L;

    private final Host host;
    private final LyricsModel model;
    private final LyricsLayout layout;
    private final LyricsRenderer renderer;
    private final OverScroller flinger;
    private final int touchSlop;

    private VelocityTracker tracker;
    private float downX;
    private float downY;
    private float lastY;
    private long downAt;

    boolean dragging;
    boolean horizontal;
    boolean edgeSwipe;
    boolean past;
    boolean fingerDown;
    boolean browsed;
    long userUntil;
    private int pressedRowIdx = -1;

    private long lastTapAt;
    private float lastTapY;
    private float pendingTapY;
    private int holdGeneration;

    // Hold-and-drag scrub state
    boolean scrubbing;
    private boolean pausedByScrub;
    private int[] timedIndices;
    private int notch;
    private float scrubPos;
    private float scrubStartY;
    private float scrubY;
    private long scrubTickAt;

    private final RectF pillRect = new RectF();
    private final Paint pillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);

    private final Runnable singleTapTask;

    private final Runnable scrubTickTask = new Runnable() {
        @Override
        public void run() {
            if (!scrubbing || timedIndices == null || timedIndices.length == 0 || model.rows.isEmpty()) {
                return;
            }
            final long now = SystemClock.elapsedRealtime();
            final float dt = Math.min(0.2f, (now - scrubTickAt) / 1000f);
            scrubTickAt = now;
            scrubPos = LyricsConfig.clamp(scrubPos + scrubRate() * dt, 0f, timedIndices.length - 1);
            final int before = notch;
            while (scrubPos >= notch + 1) {
                notch++;
            }
            while (scrubPos <= notch - 1) {
                notch--;
            }
            if (notch != before && notch >= 0 && notch < timedIndices.length) {
                final int rowIndex = timedIndices[notch];
                if (rowIndex >= 0 && rowIndex < model.rows.size()) {
                    host.onSeekRow(rowIndex);
                    if (LyricsConfig.hapticEnabled()) {
                        host.triggerHaptic(HapticFeedbackConstants.CLOCK_TICK);
                    }
                }
            }
            host.postDelayedTask(this, SCRUB_TICK_MS);
        }
    };

    LyricsTouch(Host host, LyricsModel model, LyricsLayout layout, LyricsRenderer renderer) {
        this.host = host;
        this.model = model;
        this.layout = layout;
        this.renderer = renderer;
        this.flinger = new OverScroller(host.getHostContext());
        this.touchSlop = ViewConfiguration.get(host.getHostContext()).getScaledTouchSlop();
        this.singleTapTask = () -> {
            if (!LyricsConfig.doubleSeek()) {
                final int i = rowAt(pendingTapY, LyricsConfig.wideTap());
                if (i >= 0) {
                    this.host.onSeekRow(i);
                }
            }
        };
    }

    boolean isFingerDown() {
        return fingerDown;
    }

    boolean isDragging() {
        return dragging;
    }

    boolean isFlinging() {
        return !flinger.isFinished();
    }

    boolean isScrubbing() {
        return scrubbing;
    }

    boolean isFreeScrolling(long now) {
        return now < userUntil;
    }

    boolean isBrowsed() {
        return browsed;
    }

    boolean isBusy() {
        return fingerDown || !flinger.isFinished() || SystemClock.elapsedRealtime() < userUntil;
    }

    int getPressedRowIndex() {
        return (fingerDown && !dragging && !horizontal && !scrubbing) ? pressedRowIdx : -1;
    }

    void clearPress() {
        if (pressedRowIdx != -1) {
            pressedRowIdx = -1;
            host.requestRedraw();
        }
    }

    int getScrubRowIndex() {
        return scrubbing && timedIndices != null && notch >= 0 && notch < timedIndices.length
                ? timedIndices[notch] : -1;
    }

    boolean isScrubRow(int rowIndex) {
        return scrubbing && timedIndices != null && notch >= 0 && notch < timedIndices.length
                && timedIndices[notch] == rowIndex;
    }

    void stopFling() {
        if (!flinger.isFinished()) {
            flinger.forceFinished(true);
        }
    }

    boolean stepFling(LyricsRenderer r, float totalHeight, float areaHeight) {
        if (flinger.isFinished()) {
            return false;
        }
        if (flinger.computeScrollOffset()) {
            final float maxScroll = Math.max(0f, totalHeight - areaHeight * 0.4f);
            r.scrollPx = LyricsConfig.clamp(flinger.getCurrY(), 0f, maxScroll);
            return true;
        }
        return false;
    }

    void setPast(boolean on) {
        if (past == on) {
            return;
        }
        past = on;
        if (!on) {
            fingerDown = false;
            browsed = false;
            host.requestRedraw();
        }
    }

    void resetForNewSong() {
        detach();
        browsed = false;
        userUntil = 0L;
        lastTapAt = 0L;
    }

    String describeState(long now) {
        return "down=" + fingerDown + ",drag=" + dragging + ",fling=" + !flinger.isFinished()
                + ",scrub=" + scrubbing + ",free=" + (now < userUntil) + ",browsed=" + browsed + ",past=" + past;
    }

    void detach() {
        host.removeTask(singleTapTask);
        host.removeTask(scrubTickTask);
        holdGeneration++;
        stopFling();
        if (scrubbing) {
            scrubbing = false;
            timedIndices = null;
            final MessageObject msg = host.currentMessage();
            if (pausedByScrub && msg != null) {
                MediaController.getInstance().playMessage(msg);
            }
            pausedByScrub = false;
        }
        dragging = false;
        horizontal = false;
        edgeSwipe = false;
        fingerDown = false;
        pressedRowIdx = -1;
        recycleTracker();
    }

    private void recycleTracker() {
        if (tracker != null) {
            tracker.recycle();
            tracker = null;
        }
    }

    boolean onTouchEvent(MotionEvent event) {
        final float touch = host.getTouchDensity();
        final int action = event.getActionMasked();
        if (model.rows.isEmpty()) {
            if (!LyricsConfig.swipeEnabled()) {
                return false;
            }
            final int vw = host.getViewWidth();
            final float edgePx = EDGE_SWIPE_DP * touch;
            if (action == MotionEvent.ACTION_DOWN) {
                final float x = event.getX();
                if (vw > 0 && (x <= edgePx || x >= vw - edgePx)) {
                    downX = x;
                    downY = lastY = event.getY();
                    downAt = SystemClock.elapsedRealtime();
                    edgeSwipe = true;
                    horizontal = true;
                    disallowParentIntercept();
                    return true;
                }
                edgeSwipe = false;
                return false;
            }
            if (!edgeSwipe) {
                return false;
            }
            if (action == MotionEvent.ACTION_UP) {
                final long held = SystemClock.elapsedRealtime() - downAt;
                final float dx = event.getX() - downX;
                final float dy = event.getY() - downY;
                edgeSwipe = false;
                horizontal = false;
                if (held <= SWIPE_MAX_MS
                        && Math.abs(dx) >= Math.min(SWIPE_DP * touch, vw * 0.30f)
                        && Math.abs(dx) > Math.abs(dy)) {
                    host.onSwipeTrack(dx < 0f);
                }
                return true;
            }
            if (action == MotionEvent.ACTION_CANCEL) {
                edgeSwipe = false;
                horizontal = false;
            }
            return true;
        }
        if (action == MotionEvent.ACTION_DOWN) {
            fingerDown = true;
            if (past) {
                browsed = true;
                host.onStopLeaving();
            }
            host.requestRedraw();
        } else if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {
            fingerDown = false;
            host.requestRedraw();
        }
        if (tracker == null) {
            tracker = VelocityTracker.obtain();
        }
        tracker.addMovement(event);

        final float y = event.getY() - host.getTopPadding();

        switch (action) {
            case MotionEvent.ACTION_DOWN: {
                downX = event.getX();
                downY = lastY = y;
                downAt = SystemClock.elapsedRealtime();
                dragging = false;
                horizontal = false;
                final int vw = host.getViewWidth();
                final float edgePx = EDGE_SWIPE_DP * touch;
                edgeSwipe = LyricsConfig.swipeEnabled() && vw > 0
                        && (downX <= edgePx || downX >= vw - edgePx);
                pressedRowIdx = -1;
                if (!flinger.isFinished()) {
                    flinger.forceFinished(true);
                    dragging = true;
                }
                final int generation = ++holdGeneration;
                if (model.synced && !dragging && !edgeSwipe) {
                    final int hit = rowAt(y, false);
                    if (hit >= 0 && LyricsModel.isSeekable(model.rows.get(hit))) {
                        pressedRowIdx = hit;
                    }
                    if (LyricsConfig.scrubEnabled() && hit >= 0 && isCurrentRow(hit)) {
                        host.postDelayedTask(() -> {
                            if (generation == holdGeneration && !dragging && !horizontal) {
                                enterScrub(lastY);
                            }
                        }, LyricsConfig.scrubHoldMs());
                    }
                }
                return true;
            }
            case MotionEvent.ACTION_MOVE: {
                if (scrubbing) {
                    scrubY = y;
                    if (!pausedByScrub && Math.abs(scrubY - scrubStartY) > SCRUB_DEAD_DP * touch) {
                        final MediaController controller = MediaController.getInstance();
                        final MessageObject msg = host.currentMessage();
                        if (msg != null && !controller.isMessagePaused()) {
                            controller.pauseMessage(msg);
                            pausedByScrub = true;
                        }
                    }
                    return true;
                }
                final float dx = event.getX() - downX;
                final float dyTotal = y - downY;
                final float dy = y - lastY;
                lastY = y;

                if (!dragging && !horizontal && Math.hypot(dx, dyTotal) > touchSlop) {
                    holdGeneration++;
                    if (pressedRowIdx != -1) {
                        pressedRowIdx = -1;
                        host.requestRedraw();
                    }
                    final float horizRatio = edgeSwipe ? 1.0f : 1.5f;
                    if (LyricsConfig.swipeEnabled() && Math.abs(dx) > Math.abs(dyTotal) * horizRatio) {
                        horizontal = true;
                        disallowParentIntercept();
                        return true;
                    }
                    if (dyTotal > 0f && renderer.scrollPx <= 0.5f) {
                        fingerDown = false;
                        edgeSwipe = false;
                        pressedRowIdx = -1;
                        recycleTracker();
                        host.requestRedraw();
                        return false;  // Pull down at top lets parent sheet dismiss cleanly without sticking fingerDown
                    }
                    dragging = true;
                    disallowParentIntercept();
                }
                if (dragging) {
                    renderer.scrollPx = Math.max(-host.getAreaHeight() * 0.3f, renderer.scrollPx - dy);
                    userUntil = SystemClock.elapsedRealtime() + LyricsConfig.freeScrollMs();
                    host.requestRedraw();
                }
                return true;
            }
            case MotionEvent.ACTION_UP: {
                holdGeneration++;
                final long held = SystemClock.elapsedRealtime() - downAt;
                final float dx = event.getX() - downX;
                final float dy = y - downY;
                final boolean wasEdge = edgeSwipe;

                if (scrubbing) {
                    exitScrub();
                } else if (horizontal) {
                    final float minDist = Math.min(SWIPE_DP * touch, host.getViewWidth() * (wasEdge ? 0.30f : 0.35f));
                    final float ratio = wasEdge ? 1.0f : 1.5f;
                    if (held <= SWIPE_MAX_MS
                            && Math.abs(dx) >= minDist
                            && Math.abs(dx) > Math.abs(dy) * ratio) {
                        host.onSwipeTrack(dx < 0f);
                    }
                } else if (dragging) {
                    tracker.computeCurrentVelocity(1000);
                    final int maxScroll = Math.max(0, Math.round(layout.totalHeight - host.getAreaHeight() * 0.4f));
                    flinger.fling(0, Math.round(renderer.scrollPx), 0, -Math.round(tracker.getYVelocity()),
                            0, 0, 0, Math.max(0, maxScroll));
                    userUntil = SystemClock.elapsedRealtime() + LyricsConfig.freeScrollMs();
                    host.requestRedraw();
                } else if (held <= TAP_MAX_MS && Math.hypot(dx, dy) <= TAP_MOVE_DP * touch) {
                    if (!layout.handleCreditTap(host.getHostContext(), event.getX(), y, host.getDensity())) {
                        handleTap(y);
                    }
                }
                dragging = false;
                horizontal = false;
                edgeSwipe = false;
                pressedRowIdx = -1;
                recycleTracker();
                host.requestRedraw();
                return true;
            }
            case MotionEvent.ACTION_CANCEL:
                holdGeneration++;
                if (scrubbing) {
                    exitScrub();
                }
                dragging = false;
                horizontal = false;
                edgeSwipe = false;
                pressedRowIdx = -1;
                recycleTracker();
                host.requestRedraw();
                return true;
            default:
                return true;
        }
    }

    /** PIT-16: Always guard getParent() != null before requestDisallowInterceptTouchEvent. */
    private void disallowParentIntercept() {
        final ViewParent parent = host.getHostParent();
        if (parent != null) {
            parent.requestDisallowInterceptTouchEvent(true);
        }
    }

    private void handleTap(float y) {
        final long now = SystemClock.elapsedRealtime();
        host.removeTask(singleTapTask);
        if (now - lastTapAt <= DOUBLE_MS && Math.abs(y - lastTapY) <= TAP_LEEWAY_DP * host.getDensity()) {
            lastTapAt = 0L;
            handleDoubleTap(y);
            return;
        }
        lastTapAt = now;
        lastTapY = y;
        pendingTapY = y;
        host.postDelayedTask(singleTapTask, DOUBLE_MS);
    }

    private void handleDoubleTap(float y) {
        final int i = rowAt(y, LyricsConfig.wideTap());
        if (i < 0 || (LyricsConfig.tapPause() && isCurrentRow(i))) {
            host.onTogglePlay();
            return;
        }
        if (model.rows.get(i).past) {
            return;
        }
        host.onSeekRow(i);
        final MediaController controller = MediaController.getInstance();
        final MessageObject msg = host.currentMessage();
        if (LyricsConfig.tapPause() && msg != null && controller.isMessagePaused()) {
            controller.playMessage(msg);
        }
    }

    private int rowAt(float y, boolean wide) {
        if (!model.synced) {
            return -1;
        }
        final ArrayList<LyricsModel.Row> rows = model.rows;
        int best = -1;
        float bestDist = Float.MAX_VALUE;
        for (int i = 0; i < rows.size(); i++) {
            final LyricsModel.Row row = rows.get(i);
            if (row.blank || row.divider || row.plain) {
                continue;
            }
            if (row.collapsible && row.heightSpring.getValue() < 0.1f) {
                continue;
            }
            final float rowY = (row.springsInit && row.lastVisitedFrame == renderer.frameId)
                    ? row.y : row.laidY;
            final float screenY = rowY - renderer.scrollPx;
            final float scale = row.isBg ? (0.90f + 0.10f * row.heightSpring.getValue()) * row.scale : row.scale;
            final float pivot = row.isBg ? row.effHeight * 0.5f : row.pivotY;
            final float top = screenY + pivot - pivot * scale;
            final float bottom = screenY + pivot + (row.effHeight - pivot) * scale;
            if (y >= top && y <= bottom) {
                return i;
            }
            final float d = y < top ? top - y : y - bottom;
            if (d < bestDist) {
                bestDist = d;
                best = i;
            }
        }
        return wide && bestDist <= TAP_LEEWAY_DP * host.getDensity() ? best : -1;
    }

    private boolean isCurrentRow(int idx) {
        final int nowIdx = model.findActiveIndex(host.currentPosition());
        return nowIdx >= 0 && (idx == nowIdx
                || Math.abs(model.rows.get(idx).start - model.rows.get(nowIdx).start) < 1e-6);
    }

    private void enterScrub(float y) {
        final ArrayList<Integer> list = new ArrayList<>();
        for (int i = 0; i < model.rows.size(); i++) {
            final LyricsModel.Row r = model.rows.get(i);
            if (LyricsModel.isSeekable(r) && !r.isBg && !r.isPause) {
                list.add(i);
            }
        }
        if (list.size() < 2) {
            return;
        }
        timedIndices = new int[list.size()];
        final int cur = Math.max(0, model.findActiveIndex(host.currentPosition()));
        notch = 0;
        for (int k = 0; k < timedIndices.length; k++) {
            timedIndices[k] = list.get(k);
            if (Math.abs(timedIndices[k] - cur) < Math.abs(timedIndices[notch] - cur)) {
                notch = k;
            }
        }
        scrubbing = true;
        pressedRowIdx = -1;
        pausedByScrub = false;
        scrubPos = notch;
        scrubStartY = scrubY = y;
        scrubTickAt = SystemClock.elapsedRealtime();
        disallowParentIntercept();
        if (LyricsConfig.hapticEnabled()) {
            host.triggerHaptic(HapticFeedbackConstants.LONG_PRESS);
        }
        model.resetBlurSteps();
        host.postDelayedTask(scrubTickTask, 0L);
        host.requestRedraw();
    }

    private void exitScrub() {
        scrubbing = false;
        timedIndices = null;
        host.removeTask(scrubTickTask);
        final MessageObject msg = host.currentMessage();
        if (pausedByScrub && msg != null) {
            MediaController.getInstance().playMessage(msg);
        }
        pausedByScrub = false;
        model.resetBlurSteps();
        host.requestRedraw();
    }

    private float scrubRate() {
        final float dy = scrubY - scrubStartY;
        final float dead = SCRUB_DEAD_DP * host.getTouchDensity();
        if (Math.abs(dy) <= dead) {
            return 0f;
        }
        final float screen = host.getHostContext().getResources().getDisplayMetrics().heightPixels;
        final float denom = screen - dead > 0f ? screen - dead : screen;
        final float frac = Math.min(1f, (Math.abs(dy) - dead) / denom);
        return Math.signum(dy) * SCRUB_MAX_LPS * LyricsConfig.scrubSpeed() * (float) Math.pow(frac, 1.5);
    }

    /** Draws the rounded scrub pill behind the currently selected line during hold-scrubbing. */
    void drawPill(Canvas canvas, int color, float density) {
        if (!scrubbing || timedIndices == null || notch < 0 || notch >= timedIndices.length) {
            return;
        }
        final int rowIndex = timedIndices[notch];
        if (rowIndex < 0 || rowIndex >= model.rows.size()) {
            return;
        }
        final LyricsModel.Row row = model.rows.get(rowIndex);
        float left = Float.MAX_VALUE;
        float right = 0f;
        float contentHeight = row.mainHeight;
        float firstLineBottom = 0f;
        final LyricsModel.VisualRow[] vrows = row.visualRows != null ? row.visualRows : row.bgVisualRows;
        if (vrows != null && vrows.length > 0) {
            for (int k = 0; k < vrows.length; k++) {
                final LyricsModel.VisualRow vr = vrows[k];
                left = Math.min(left, vr.rowLeft);
                right = Math.max(right, vr.rowLeft + vr.width);
            }
            firstLineBottom = vrows[0].bottomY;
            if (contentHeight <= 0f) {
                contentHeight = vrows[vrows.length - 1].bottomY;
            }
        } else if (row.plainLayout != null) {
            for (int line = 0; line < row.plainLayout.getLineCount(); line++) {
                left = Math.min(left, row.plainLayout.getLineLeft(line));
                right = Math.max(right, row.plainLayout.getLineRight(line));
            }
            contentHeight = row.plainLayout.getHeight();
            firstLineBottom = row.plainLayout.getLineBottom(0);
        } else {
            return;
        }
        if (left >= right) {
            return;
        }
        final float rowY = (row.springsInit && row.lastVisitedFrame == renderer.frameId) ? row.y : row.laidY;
        final float top = rowY - renderer.scrollPx;
        final float pivotX = row.x + row.pivotX;
        final float pivotY = top + row.pivotY;
        final float hPad = LyricsConfig.pillPadDp() * density;
        final float vPad = hPad * (2f / 3f);
        final float radPct = LyricsConfig.pillRadiusPct();
        final float l = pivotX + (row.x + left - pivotX) * row.scale - hPad;
        final float r = pivotX + (row.x + right - pivotX) * row.scale + hPad;
        final float t = pivotY + (top - pivotY) * row.scale - vPad;
        final float b = pivotY + (top + contentHeight - pivotY) * row.scale + vPad;
        pillRect.set(Math.max(0f, l), Math.max(0f, t), Math.min(host.getViewWidth(), r), b);
        final float minSide = MIN_PILL_DP * density;
        if (pillRect.width() < minSide || pillRect.height() < minSide) {
            return;
        }
        final float radius = Math.min(pillRect.height() * 0.5f,
                (firstLineBottom * row.scale + 2f * vPad) * 0.5f) * radPct;

        final float fillAlpha = LyricsConfig.pillAlpha();
        if (fillAlpha > 0f && !LyricsConfig.pillOutline()) {
            pillPaint.setStyle(Paint.Style.FILL);
            pillPaint.setColor(LyricsRenderer.withAlpha(color, fillAlpha));
            canvas.drawRoundRect(pillRect, radius, radius, pillPaint);
        }
        if (LyricsConfig.pillOutline()) {
            pillPaint.setStyle(Paint.Style.STROKE);
            pillPaint.setStrokeWidth(2f * density);
            pillPaint.setColor(LyricsRenderer.withAlpha(color, 1f));
            canvas.drawRoundRect(pillRect, radius, radius, pillPaint);
        }
    }
}
