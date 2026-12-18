// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.util.Log;
import android.view.Gravity;
import android.view.View;
import android.view.WindowManager;

import java.util.ArrayList;
import java.util.HashMap;

/**
 * A small button of the popup player under the finger, on its way to another place: in the card's row or in the menu.
 * The finger stays with the window it went down on; this one only draws the button above both.
 */
final class PopupCarry extends View {
    private final Popup host;
    private final WindowManager windows;
    private final float dp;
    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final int[] corner = new int[2];
    private final ArrayList<String> row;  // the order before, for a button dropped nowhere
    private final ArrayList<String> grid;
    final String key;
    private float x;
    private float y;

    static PopupCarry start(Popup host, WindowManager windows, String key, float x, float y) {
        PopupCarry carry = new PopupCarry(host, windows, key);
        carry.x = x;
        carry.y = y;
        WindowManager.LayoutParams place = new WindowManager.LayoutParams(WindowManager.LayoutParams.MATCH_PARENT,
                WindowManager.LayoutParams.MATCH_PARENT, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        place.gravity = Gravity.TOP | Gravity.LEFT;
        place.setTitle("Succubus popup button");
        Popup.wholeScreen(place);
        try {
            windows.addView(carry, place);
            return carry;
        } catch (Throwable e) {
            Log.w("SculptPlayer", "popup button: " + e, e);
            return null;
        }
    }

    private PopupCarry(Popup host, WindowManager windows, String key) {
        super(host.getContext());
        this.host = host;
        this.windows = windows;
        this.key = key;
        dp = getResources().getDisplayMetrics().density;
        row = new ArrayList<>(host.row);
        grid = new ArrayList<>(host.grid);
    }

    void move(float x, float y) {
        this.x = x;
        this.y = y;
        if (!host.carryTo(key, x, y)) {
            host.order(row, grid);
        }
        invalidate();
    }

    void end(boolean dropped) {
        if (!dropped) {
            host.order(row, grid);
        }
        try {
            windows.removeViewImmediate(this);
        } catch (Throwable e) {
            Log.w("SculptPlayer", "popup button: " + e);
        }
    }

    @Override
    protected void onDraw(Canvas canvas) {
        getLocationOnScreen(corner);
        float cx = x - corner[0];
        float cy = y - corner[1] - 12f * dp;  // a little above the finger
        fill.setColor(Popup.mix(host.back(), 0xFFFFFFFF, 0.16f));
        canvas.drawCircle(cx, cy, 21f * dp, fill);
        host.icon(canvas, key, cx, cy, 25f * dp, host.isOn(key) ? host.lit(1f) : 0xFFFFFFFF);
    }

    /** Where each button of a window is drawn: on its way to its place while the order changes, else right there. */
    static final class Slide {
        private final HashMap<String, float[]> places = new HashMap<>();
        private boolean moving;

        void begin() {
            moving = false;
        }

        float[] to(String key, float x, float y, boolean glides, float near) {
            float[] place = places.get(key);
            if (place == null) {
                places.put(key, place = new float[]{x, y});
            }
            place[0] += (x - place[0]) * 0.28f;
            place[1] += (y - place[1]) * 0.28f;
            if (glides && Math.abs(x - place[0]) + Math.abs(y - place[1]) > near) {
                moving = true;
            } else {
                place[0] = x;
                place[1] = y;
            }
            return place;
        }

        /** By the last drawing: somebody has not arrived yet. */
        boolean moving() {
            return moving;
        }
    }
}
