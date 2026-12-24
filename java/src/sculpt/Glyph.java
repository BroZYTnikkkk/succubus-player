// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.res.Resources;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.CornerPathEffect;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.widget.ImageView;

/**
 * The plugin's own transport icons, the same in every client (exteraGram and AyuGram name and draw theirs
 * differently, and some have none for previous / next): soft-cornered play, pause, previous and next on a 24-unit
 * grid, and "full screen" (four corners). Drawn white; an ImageView's color filter tints them.
 */
public final class Glyph extends Drawable {
    public static final int PLAY = 0;
    public static final int PAUSE = 1;
    public static final int PREVIOUS = 2;
    public static final int NEXT = 3;
    public static final int EXPAND = 4;  // four corners pointing out: full screen
    public static final int FORWARD = 5;  // two triangles pointing on, no bar (Apple Music's skips)
    public static final int REWIND = 6;
    public static final int POPUP = 7;  // a frame with a small card in its corner: the player over other apps

    private final int kind;
    private final int size;
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path path = new Path();
    private final RectF bar = new RectF();
    private final RectF bar2 = new RectF();
    private float corner;

    private Glyph(int kind, float sizeDp, float density) {
        this.kind = kind;
        this.size = Math.round(sizeDp * density);
        paint.setColor(0xffffffff);
        paint.setStyle(Paint.Style.FILL_AND_STROKE);
        paint.setStrokeJoin(Paint.Join.ROUND);
    }

    /** What an icon really paints (alpha over 60) in its intrinsic box: its width and height in px, zeros for nothing. */
    public static int[] drawnBox(Drawable icon, int width, int height) {
        Drawable.ConstantState state = icon.getConstantState();
        Drawable copy = state != null ? state.newDrawable().mutate() : icon;
        Bitmap bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        copy.setBounds(0, 0, width, height);
        copy.draw(new Canvas(bitmap));
        int[] pixels = new int[width * height];
        bitmap.getPixels(pixels, 0, width, 0, 0, width, height);
        bitmap.recycle();
        int left = width;
        int right = -1;
        int top = height;
        int bottom = -1;
        for (int y = 0; y < height; y++) {
            for (int x = 0; x < width; x++) {
                if (pixels[y * width + x] >>> 24 > 60) {
                    left = Math.min(left, x);
                    right = Math.max(right, x);
                    top = Math.min(top, y);
                    bottom = y;
                }
            }
        }
        return right < 0 ? new int[]{0, 0} : new int[]{right - left + 1, bottom - top + 1};
    }

    /** kind: PLAY, PAUSE, PREVIOUS, NEXT or EXPAND; sizeDp: the drawable's side. */
    public static Drawable create(int kind, float sizeDp) {
        return new Glyph(kind, sizeDp, Resources.getSystem().getDisplayMetrics().density);
    }

    /**
     * Puts the icon into view. Python cannot take objects of this DEX's classes (Chaquopy refuses to wrap them), so
     * the drawable never leaves Java.
     */
    public static void apply(ImageView view, int kind, float sizeDp) {
        Drawable current = view.getDrawable();
        if (current instanceof Glyph && ((Glyph) current).kind == kind) {
            return;
        }
        view.setImageDrawable(create(kind, sizeDp));
    }

    @Override
    protected void onBoundsChange(Rect bounds) {
        float s = Math.min(bounds.width(), bounds.height()) / 24f;
        float x = bounds.left + (bounds.width() - 24f * s) / 2f;
        float y = bounds.top + (bounds.height() - 24f * s) / 2f;
        corner = 1.6f * s;
        paint.setStrokeWidth(1.2f * s);
        paint.setPathEffect(new CornerPathEffect(corner));
        path.reset();
        switch (kind) {
            case PLAY:
                triangle(x, y, s, 7.5f, 4.5f, 20f, 12f, 7.5f, 19.5f);
                break;
            case PAUSE:
                bar.set(x + 6f * s, y + 4.5f * s, x + 10.2f * s, y + 19.5f * s);
                bar2.set(x + 13.8f * s, y + 4.5f * s, x + 18f * s, y + 19.5f * s);
                break;
            case PREVIOUS:
                triangle(x, y, s, 18.5f, 5.5f, 18.5f, 18.5f, 8f, 12f);
                bar.set(x + 5f * s, y + 5.5f * s, x + 7.6f * s, y + 18.5f * s);
                break;
            case EXPAND:
                paint.setStrokeWidth(2f * s);
                paint.setStrokeCap(Paint.Cap.ROUND);
                paint.setPathEffect(null);
                corner(x, y, s, 4.5f, 9.5f, 4.5f, 4.5f, 9.5f, 4.5f);
                corner(x, y, s, 14.5f, 4.5f, 19.5f, 4.5f, 19.5f, 9.5f);
                corner(x, y, s, 19.5f, 14.5f, 19.5f, 19.5f, 14.5f, 19.5f);
                corner(x, y, s, 9.5f, 19.5f, 4.5f, 19.5f, 4.5f, 14.5f);
                break;
            case POPUP:
                paint.setStrokeWidth(2f * s);
                paint.setStrokeCap(Paint.Cap.ROUND);
                paint.setPathEffect(new CornerPathEffect(3f * s));
                // the frame stays open where the card stands
                path.moveTo(x + 8.5f * s, y + 18.5f * s);
                path.lineTo(x + 3.5f * s, y + 18.5f * s);
                path.lineTo(x + 3.5f * s, y + 5f * s);
                path.lineTo(x + 20.5f * s, y + 5f * s);
                path.lineTo(x + 20.5f * s, y + 9.5f * s);
                bar.set(x + 11.5f * s, y + 12.5f * s, x + 21.5f * s, y + 19.5f * s);
                break;
            case FORWARD:
                triangle(x, y, s, 2.5f, 6f, 12f, 12f, 2.5f, 18f);
                triangle(x, y, s, 12f, 6f, 21.5f, 12f, 12f, 18f);
                break;
            case REWIND:
                triangle(x, y, s, 21.5f, 6f, 12f, 12f, 21.5f, 18f);
                triangle(x, y, s, 12f, 6f, 2.5f, 12f, 12f, 18f);
                break;
            default:
                triangle(x, y, s, 5.5f, 5.5f, 16f, 12f, 5.5f, 18.5f);
                bar.set(x + 16.4f * s, y + 5.5f * s, x + 19f * s, y + 18.5f * s);
                break;
        }
    }

    private void corner(float x, float y, float s, float x1, float y1, float x2, float y2, float x3, float y3) {
        path.moveTo(x + x1 * s, y + y1 * s);
        path.lineTo(x + x2 * s, y + y2 * s);
        path.lineTo(x + x3 * s, y + y3 * s);
    }

    private void triangle(float x, float y, float s, float x1, float y1, float x2, float y2, float x3, float y3) {
        path.moveTo(x + x1 * s, y + y1 * s);
        path.lineTo(x + x2 * s, y + y2 * s);
        path.lineTo(x + x3 * s, y + y3 * s);
        path.close();
    }

    @Override
    public void draw(Canvas canvas) {
        if (kind == EXPAND || kind == POPUP) {
            Paint.Style style = paint.getStyle();
            paint.setStyle(Paint.Style.STROKE);
            canvas.drawPath(path, paint);
            if (kind == POPUP) {
                paint.setStyle(Paint.Style.FILL);
                canvas.drawRoundRect(bar, corner, corner, paint);
            }
            paint.setStyle(style);
            return;
        }
        if (!path.isEmpty()) {
            canvas.drawPath(path, paint);
        }
        if (kind != PLAY && kind != FORWARD && kind != REWIND) {
            Paint.Style style = paint.getStyle();
            paint.setStyle(Paint.Style.FILL);
            canvas.drawRoundRect(bar, corner, corner, paint);
            if (kind == PAUSE) {
                canvas.drawRoundRect(bar2, corner, corner, paint);
            }
            paint.setStyle(style);
        }
    }

    @Override
    public void setAlpha(int alpha) {
        paint.setAlpha(alpha);
        invalidateSelf();
    }

    @Override
    public void setColorFilter(ColorFilter filter) {
        paint.setColorFilter(filter);
        invalidateSelf();
    }

    @Override
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }

    @Override
    public int getIntrinsicWidth() {
        return size;
    }

    @Override
    public int getIntrinsicHeight() {
        return size;
    }
}
