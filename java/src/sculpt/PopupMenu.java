// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.text.TextPaint;
import android.text.TextUtils;
import android.util.Log;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.WindowManager;
import android.view.animation.DecelerateInterpolator;

import java.util.ArrayList;

/**
 * The popup player's menu: a small window beside the card with the buttons that are not on it, opened by a tap on
 * the cover. The sleep timer and the speed have pages of their own in it. A button that only switches something leaves the
 * menu open; a touch outside closes it. A held button comes off and goes to another place, here or on the card.
 */
final class PopupMenu extends View {
    static final int MAIN = 0;
    static final int SLEEP = 1;
    static final int SPEED = 2;

    private static final float CELL_WIDE = 62f;  // dp
    private static final float CELL_TALL = 54f;
    private static final float LOW_TALL = 38f;  // a page of words alone
    private static final float PAD = 6f;
    private static final float GAP = 8f;  // from the card
    private static final float HINT = 20f;
    private static final long HOLD_MS = 320;
    private static final int[] MINUTES = {15, 30, 45, 60, 90};
    private static final int[] SPEEDS = {50, 75, 100, 125, 150, 175, 200};

    private static final class Cell {
        String key;
        String label;
        boolean icon;
        boolean on;
        int event;
        int value;
    }

    private final Popup host;
    private final WindowManager windows;
    private final WindowManager.LayoutParams params;
    private final float dp;
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint edge = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint text = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private final ArrayList<Cell> cells = new ArrayList<>();
    private int page;
    private int pressed = -1;
    private int columns = 4;
    private int rows = 1;
    private boolean hinted;
    private boolean carrying;
    private float downX;
    private float downY;
    private final PopupCarry.Slide slide = new PopupCarry.Slide();
    private final Runnable hold = new Runnable() {
        @Override
        public void run() {
            if (!closed && page == MAIN && pressed >= 0 && pressed < cells.size()
                    && host.startCarry(cells.get(pressed).key, downX, downY)) {
                pressed = -1;
                carrying = true;
                invalidate();
            }
        }
    };
    private boolean closed;

    /** Opens it beside the card; null when the window was not let in. */
    static PopupMenu open(Popup host, WindowManager windows, int page) {
        PopupMenu menu = new PopupMenu(host, windows, page);
        try {
            windows.addView(menu, menu.params);
            menu.setAlpha(0f);
            menu.setScaleX(0.9f);
            menu.setScaleY(0.9f);
            menu.animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(140)
                    .setInterpolator(new DecelerateInterpolator(1.8f)).start();
            return menu;
        } catch (Throwable e) {
            Log.w("SculptPlayer", "popup menu: " + e, e);
            return null;
        }
    }

    private PopupMenu(Popup host, WindowManager windows, int page) {
        super(host.getContext());
        this.host = host;
        this.windows = windows;
        dp = getResources().getDisplayMetrics().density;
        edge.setStyle(Paint.Style.STROKE);
        edge.setStrokeWidth(Math.max(1f, dp));
        edge.setColor(0x24FFFFFF);
        text.setTextAlign(Paint.Align.CENTER);
        params = new WindowManager.LayoutParams(1, 1, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.LEFT;
        params.setTitle("Succubus popup menu");
        Popup.wholeScreen(params);
        Popup.standStill(params);
        turn(page);
    }

    private void turn(int page) {
        this.page = page;
        fillCells();
        int count = cells.size();
        columns = page != MAIN ? 4 : count <= 4 ? Math.max(3, count) : count <= 6 || count == 9 ? 3 : 4;
        rows = Math.max(1, (count + columns - 1) / columns);
        hinted = page == MAIN && !host.knowsCarry();
        place();
    }

    int page() {
        return page;
    }

    /** The buttons' order has changed. While one is carried the menu only grows: its places must not run away. */
    void reorder() {
        if (page != MAIN || closed) {
            return;
        }
        if (host.carried() == null) {
            turn(MAIN);
            return;
        }
        fillCells();
        int needed = (cells.size() + columns - 1) / columns;
        if (needed > rows) {
            rows = needed;
            place();
        }
        invalidate();
    }

    boolean over(float rawX, float rawY) {
        float rim = 10f * dp;
        return rawX > params.x - rim && rawX < params.x + params.width + rim && rawY > params.y - rim
                && rawY < params.y + params.height + rim;
    }

    /** The place in the order for a button let go here. */
    int placeAt(float rawX, float rawY) {
        float pad = PAD * dp;
        float wide = (params.width - 2f * pad) / columns;
        int column = (int) Popup.between((rawX - params.x - pad) / wide, 0, columns - 1);
        int row = (int) Popup.between((rawY - params.y - pad) / cellTall(), 0, rows - 1);
        return row * columns + column;
    }

    private void fillCells() {
        cells.clear();
        if (page == MAIN) {
            for (String key : host.menuKeys()) {
                Cell cell = add(key, Popup.word("m_" + key), 0, 0);
                cell.icon = true;
                cell.on = host.isOn(key);
            }
            return;
        }
        add("back", Popup.word("m_back"), 0, 0);
        if (page == SLEEP) {
            add("", Popup.word("m_off"), Popup.SLEEP, 0);
            for (int minutes : MINUTES) {
                add("", minutes + " " + Popup.word("m_min"), Popup.SLEEP, minutes);
            }
            add("", Popup.word("m_song_end"), Popup.SLEEP, -1);
        } else {
            for (int speed : SPEEDS) {
                String value = speed % 100 == 0 ? "" + speed / 100 : speed % 10 == 0
                        ? speed / 100 + "." + speed / 10 % 10 : "" + speed / 100f;
                add("", value + "x", Popup.SPEED, speed).on = speed == Popup.opt("speed", 100);
            }
        }
    }

    private Cell add(String key, String label, int event, int value) {
        Cell cell = new Cell();
        cell.key = key;
        cell.label = label;
        cell.event = event;
        cell.value = value;
        cells.add(cell);
        return cell;
    }

    private float cellTall() {
        return (page == MAIN ? CELL_TALL : LOW_TALL) * dp;
    }

    private void place() {
        Rect area = host.area();
        RectF card = host.card();
        params.width = Math.min(area.width(), Math.round((CELL_WIDE * columns + 2f * PAD) * dp));
        params.height = Math.round(rows * cellTall() + (2f * PAD + (hinted ? HINT : 0f)) * dp);
        params.x = Math.round(Popup.between(card.centerX() - params.width / 2f, area.left, area.right - params.width));
        boolean over = card.centerY() > area.centerY();
        float y = over ? card.top - GAP * dp - params.height : card.bottom + GAP * dp;
        params.y = Math.round(Popup.between(y, area.top, area.bottom - params.height));
        setPivotX(card.centerX() - params.x);
        setPivotY(over ? params.height : 0f);
        if (isAttachedToWindow()) {
            windows.updateViewLayout(this, params);
        }
        invalidate();
    }

    void close() {
        if (closed) {
            return;
        }
        closed = true;
        removeCallbacks(hold);
        if (carrying) {
            carrying = false;
            host.endCarry(false);
        }
        host.menuClosed();
        animate().alpha(0f).setDuration(110).withEndAction(new Runnable() {
            @Override
            public void run() {
                try {
                    windows.removeViewImmediate(PopupMenu.this);
                } catch (Throwable e) {
                    Log.w("SculptPlayer", "popup menu: " + e);
                }
            }
        }).start();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        fillCells();  // the states may have changed since
        float half = edge.getStrokeWidth() / 2f;
        float round = 18f * dp;
        box.set(half, half, getWidth() - half, getHeight() - half);
        fill.setColor(Popup.mix(host.back(), 0xFF000000, 0.15f));
        canvas.drawRoundRect(box, round, round, fill);
        host.rim(canvas, getWidth(), getHeight(), round);
        canvas.drawRoundRect(box, round, round, edge);
        float pad = PAD * dp;
        float wide = (getWidth() - 2f * pad) / columns;
        float tall = cellTall();
        String carried = host.carried();
        boolean glides = page == MAIN && host.carriedLately();
        slide.begin();
        for (int i = 0; i < cells.size(); i++) {
            Cell cell = cells.get(i);
            float left = pad + i % columns * wide;
            float top = pad + i / columns * tall;
            if (page == MAIN) {
                float[] place = slide.to(cell.key, left, top, glides, dp / 2f);
                left = place[0];
                top = place[1];
                if (cell.key.equals(carried)) {  // its place; the button itself is under the finger
                    host.plate(canvas, left + 4f * dp, top + 4f * dp, left + wide - 4f * dp, top + tall - 4f * dp,
                            12f * dp, 0.6f);
                    continue;
                }
            }
            float x = left + wide / 2f;
            if (i == pressed || cell.on) {
                host.plate(canvas, left + 2f * dp, top + 2f * dp, left + wide - 2f * dp, top + tall - 2f * dp,
                        12f * dp, i == pressed ? 1.6f : 0.9f);
            }
            int color = cell.on ? host.lit(1f) : Popup.white(0.92f);
            float base = top + tall - 11f * dp;
            if (cell.icon) {
                host.icon(canvas, cell.key, x, top + 20f * dp, 22f * dp, color);
                text.setTextSize(9.5f * dp);
            } else {
                text.setTextSize(12.5f * dp);
                base = top + tall / 2f - (text.ascent() + text.descent()) / 2f;
            }
            text.setColor(color);
            CharSequence label = cell.label;
            while (text.measureText(label, 0, label.length()) > wide - 5f * dp && text.getTextSize() > 8f * dp) {
                text.setTextSize(text.getTextSize() - 0.5f * dp);  // a longer word of another language
            }
            label = TextUtils.ellipsize(label, text, wide - 5f * dp, TextUtils.TruncateAt.END);
            canvas.drawText(label, 0, label.length(), x, base, text);
        }
        if (hinted) {
            text.setTextSize(9.5f * dp);
            text.setColor(Popup.white(0.5f));
            CharSequence hint = TextUtils.ellipsize(Popup.word("m_hint"), text, getWidth() - 2f * pad,
                    TextUtils.TruncateAt.END);
            canvas.drawText(hint, 0, hint.length(), getWidth() / 2f, getHeight() - pad - 5f * dp, text);
        }
        if (slide.moving()) {
            postInvalidateOnAnimation();
        }
    }

    private int cellAt(float x, float y) {
        float pad = PAD * dp;
        int column = (int) Math.floor((x - pad) / ((getWidth() - 2f * pad) / columns));
        int row = (int) Math.floor((y - pad) / cellTall());
        int index = row * columns + column;
        return column < 0 || column >= columns || row < 0 || index >= cells.size() ? -1 : index;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (closed) {
            return false;
        }
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_OUTSIDE:
                if (!host.onExtras(event.getRawX(), event.getRawY())) {
                    close();
                }
                return true;
            case MotionEvent.ACTION_DOWN:
                pressed = cellAt(event.getX(), event.getY());
                downX = event.getRawX();
                downY = event.getRawY();
                if (pressed >= 0 && page == MAIN) {
                    postDelayed(hold, HOLD_MS);
                }
                invalidate();
                return true;
            case MotionEvent.ACTION_MOVE:
                if (carrying) {
                    host.moveCarry(event.getRawX(), event.getRawY());
                } else if (pressed != -1 && cellAt(event.getX(), event.getY()) != pressed) {
                    pressed = -1;
                    removeCallbacks(hold);
                    invalidate();
                }
                return true;
            case MotionEvent.ACTION_UP:
                removeCallbacks(hold);
                if (carrying) {
                    carrying = false;
                    host.endCarry(true);
                    return true;
                }
                int chosen = pressed;
                pressed = -1;
                invalidate();
                if (chosen >= 0 && chosen < cells.size()) {
                    choose(cells.get(chosen));
                }
                return true;
            case MotionEvent.ACTION_CANCEL:
                removeCallbacks(hold);
                if (carrying) {
                    carrying = false;
                    host.endCarry(false);
                }
                pressed = -1;
                invalidate();
                return true;
            default:
                return true;
        }
    }

    private void choose(Cell cell) {
        if (cell.event != 0) {
            host.send(cell.event, cell.value, 0);
            close();
            return;
        }
        switch (cell.key) {
            case "back":
                turn(MAIN);
                break;
            case "sleep":
                turn(SLEEP);
                break;
            case "speed":
                turn(SPEED);
                break;
            case "fav":
            case "shuffle":
            case "repeat":
            case "back10":
            case "next10":
                host.act(cell.key);
                break;
            default:
                close();
                host.act(cell.key);
                break;
        }
    }
}
