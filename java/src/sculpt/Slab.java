// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.graphics.Outline;
import android.graphics.Paint;
import android.view.View;
import android.view.ViewGroup;
import android.view.ViewOutlineProvider;
import android.widget.FrameLayout;

/**
 * The card's side (P-197, BroNik: as thick as a bank card, its edge seen as it leans): a view behind the card, turned
 * with it, that draws the wall round the card's outline as a mesh, from the face to the back. Each point of the wall has
 * the color of the card beside it, lit by the direction that part of the wall looks in. A stack of shapes one behind
 * another cost 10 ms a frame and looked like a stack. The shadow is a flat view's, under both.
 */
public final class Slab extends View {
    /** A bank card (ISO/IEC 7810 ID-1) is 0.76 mm thick for 53.98 mm of width: the depth, in card widths. */
    static final float THICK = 0.76f / 53.98f;
    /** A little thicker than true for the eye (BroNik: 2.1 was too much). */
    static final float DEPTH_SCALE = 1.4f;
    /** Points round each corner and along each side between two corners. */
    private static final int CORNER = 9, SIDE = 5, POINTS = 4 * (CORNER + SIDE);
    /** Rings of the mesh: under the face's edge, the worn edge's end, the wall's start there, the back, a soft px. */
    private static final int RINGS = 5;
    /** Where each ring is in the depth, and how bright: two flat tones with a short step (a long ramp looked
     * rounded, none at all was a staircase). */
    private static final float[] DEPTH = {0f, 0.1f, 0.3f, 1f, 1f}, BRIGHT = {1.3f, 1.3f, 0.75f, 0.75f, 0.75f};
    private static final float AMBIENT = 0.48f, DIFFUSE = 0.8f;

    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final float radius;
    private final float[] px = new float[POINTS], py = new float[POINTS], nx = new float[POINTS], ny = new float[POINTS];
    private final int[] base = new int[POINTS];
    private final float[] spots = new float[POINTS * RINGS * 2];
    private final int[] colors = new int[POINTS * RINGS];
    private final short[] triangles = new short[POINTS * (RINGS - 1) * 6];
    private Bitmap skin, madeSkin;  // the card's colors, small
    private int madeW, madeH;
    private View shadow;

    Slab(Context context, float radius) {
        super(context);
        this.radius = radius;
        paint.setColor(0xffffffff);
        int at = 0;
        for (int ring = 0; ring < RINGS - 1; ring++) {
            for (int i = 0; i < POINTS; i++) {
                int a = ring * POINTS + i, b = ring * POINTS + (i + 1) % POINTS;
                triangles[at++] = (short) a;
                triangles[at++] = (short) b;
                triangles[at++] = (short) (a + POINTS);
                triangles[at++] = (short) b;
                triangles[at++] = (short) (b + POINTS);
                triangles[at++] = (short) (a + POINTS);
            }
        }
    }

    /**
     * Puts a slab behind the card: the card leaves its parent, a frame takes its place (same index, same params) with
     * the shadow, the slab and then the card in it. Null when the card has no parent to take it from.
     */
    static Slab under(View card, final float radius) {
        if (!(card.getParent() instanceof ViewGroup)) {
            return null;
        }
        ViewGroup parent = (ViewGroup) card.getParent();
        int index = parent.indexOfChild(card);
        ViewGroup.LayoutParams params = card.getLayoutParams();
        parent.removeViewAt(index);
        FrameLayout frame = new FrameLayout(card.getContext());
        frame.setClipChildren(false);  // the side and the turned corners reach past the box
        frame.setClipToPadding(false);
        Slab slab = new Slab(card.getContext(), radius);
        // the shadow lies flat: the system threw the leaning card's one far down and cut it on a straight line
        slab.shadow = new Flat(card.getContext());
        slab.shadow.setOutlineProvider(new ViewOutlineProvider() {
            @Override
            public void getOutline(View view, Outline outline) {
                outline.setRoundRect(0, 0, view.getWidth(), view.getHeight(), radius);
                outline.setAlpha(0.99f);  // under an opaque one the shadow has a hole, seen past the leaning card
            }
        });
        slab.shadow.setElevation(card.getElevation());
        // MATCH both ways: FrameLayout measures them again, exact, once the card's height is known (see Flat)
        frame.addView(slab.shadow, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));
        frame.addView(slab, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.MATCH_PARENT));
        frame.addView(card, new FrameLayout.LayoutParams(ViewGroup.LayoutParams.MATCH_PARENT,
                ViewGroup.LayoutParams.WRAP_CONTENT));
        if (params != null) {
            parent.addView(frame, index, params);
        } else {
            parent.addView(frame, index);
        }
        slab.setElevation(card.getElevation());  // the same height: drawn in their order
        slab.follow(card);
        return slab;
    }

    /**
     * Never makes the frame grow: only an exact size is taken. FrameLayout's first pass gives a MATCH child the
     * parent's AT_MOST or UNSPECIFIED height (0 here); with two MATCH children it measures both again, exactly.
     */
    private static int exact(int spec) {
        return MeasureSpec.getMode(spec) == MeasureSpec.EXACTLY ? MeasureSpec.getSize(spec) : 0;
    }

    @Override
    protected void onMeasure(int widthSpec, int heightSpec) {
        setMeasuredDimension(exact(widthSpec), exact(heightSpec));
    }

    /** The view that casts the shadow. */
    private static final class Flat extends View {
        Flat(Context context) {
            super(context);
        }

        @Override
        protected void onMeasure(int widthSpec, int heightSpec) {
            setMeasuredDimension(exact(widthSpec), exact(heightSpec));
        }
    }

    /** The side's colors: the card's background, small. */
    void setSkin(Bitmap picture) {
        skin = picture;
        invalidate();
    }

    /** Turned, scaled and placed as the card is, this frame. */
    void follow(View card) {
        setPivotX(card.getPivotX());
        setPivotY(card.getPivotY());
        setRotation(card.getRotation());
        setRotationX(card.getRotationX());
        setRotationY(card.getRotationY());
        setScaleX(card.getScaleX());
        setScaleY(card.getScaleY());
        setTranslationX(card.getTranslationX());
        setTranslationY(card.getTranslationY());
        setCameraDistance(card.getCameraDistance());
        setAlpha(card.getAlpha());
        if (shadow != null) {
            shadow.setRotation(card.getRotation());
            shadow.setScaleX(card.getScaleX());
            shadow.setScaleY(card.getScaleY());
            shadow.setAlpha(card.getAlpha());
        }
        invalidate();  // the side's parallax depends on the turn
    }

    /** The outline, clockwise from the top left corner: its points, where each looks, the card's color there. */
    private void make(int w, int h) {
        if (w == madeW && h == madeH && skin == madeSkin) {
            return;
        }
        madeW = w;
        madeH = h;
        madeSkin = skin;
        int at = 0;
        for (int corner = 0; corner < 4; corner++) {
            float cx = corner == 1 || corner == 2 ? w - radius : radius;
            float cy = corner >= 2 ? h - radius : radius;
            for (int i = 0; i < CORNER; i++) {
                double angle = Math.PI * (1 + 0.5 * corner + 0.5 * i / (CORNER - 1));
                nx[at] = (float) Math.cos(angle);
                ny[at] = (float) Math.sin(angle);
                px[at] = cx + nx[at] * radius;
                py[at] = cy + ny[at] * radius;
                at++;
            }
            int from = at - 1;
            float length = (corner % 2 == 0 ? w : h) - 2 * radius;
            for (int i = 1; i <= SIDE; i++) {  // on to the next corner
                float step = length * i / (SIDE + 1);
                nx[at] = nx[from];
                ny[at] = ny[from];
                px[at] = px[from] - ny[from] * step;
                py[at] = py[from] + nx[from] * step;
                at++;
            }
        }
        for (int i = 0; i < POINTS; i++) {
            base[i] = skin.getPixel(Math.max(0, Math.min(skin.getWidth() - 1, (int) (px[i] / w * skin.getWidth()))),
                    Math.max(0, Math.min(skin.getHeight() - 1, (int) (py[i] / h * skin.getHeight()))));
        }
    }

    private static int lit(int color, float k) {
        // past full brightness toward white a little: a worn metal edge
        float over = Math.max(0f, k - 1f) * 70f;
        int r = (int) Math.min(255, ((color >> 16) & 255) * Math.min(1f, k) + over);
        int g = (int) Math.min(255, ((color >> 8) & 255) * Math.min(1f, k) + over);
        int b = (int) Math.min(255, (color & 255) * Math.min(1f, k) + over);
        return r << 16 | g << 8 | b;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        int w = getWidth(), h = getHeight();
        float rx = getRotationX(), ry = getRotationY();
        if (w <= 0 || h <= 0 || skin == null || (Math.abs(rx) < 0.05f && Math.abs(ry) < 0.05f)
                || android.os.Build.VERSION.SDK_INT < 29) {  // flat: no side is seen; before 29 no meshes on the GPU
            return;
        }
        make(w, h);
        float depth = w * THICK * DEPTH_SCALE;
        // rotationY > 0 sends the right edge away: depth z maps (z = 0 face) to x' = x cos b - z sin b, so in this
        // (already turned) plane a point z behind is at dx = -z tan b; rotationX > 0 (top away): dy = +z tan a.
        double a = Math.toRadians(rx), b = Math.toRadians(ry);
        float dx = (float) -Math.tan(b) * depth, dy = (float) Math.tan(a) * depth;
        // the room's key light as the card sees it (CardLight's, for the middle of the card)
        float lx = CardLight.KEY_X, ly = CardLight.KEY_Y * h / w, lz = CardLight.KEY_Z;
        float length = (float) Math.sqrt(lx * lx + ly * ly + lz * lz);
        float sa = (float) Math.sin(a), ca = (float) Math.cos(a), sb = (float) Math.sin(b), cb = (float) Math.cos(b);
        float toX = (cb * lx + sa * sb * ly - ca * sb * lz) / length, toY = (ca * ly + sa * lz) / length;
        for (int i = 0; i < POINTS; i++) {
            float light = AMBIENT + DIFFUSE * Math.max(0f, nx[i] * toX + ny[i] * toY);
            for (int ring = 0; ring < RINGS; ring++) {
                int at = ring * POINTS + i;
                float out = ring == 0 ? -3f : ring == RINGS - 1 ? 0f : -1f;  // the face's own edge is 1 px in
                spots[at * 2] = px[i] + dx * DEPTH[ring] + nx[i] * out;
                spots[at * 2 + 1] = py[i] + dy * DEPTH[ring] + ny[i] * out;
                colors[at] = (ring == RINGS - 1 ? 0 : 0xff000000) | lit(base[i], light * BRIGHT[ring]);
            }
        }
        canvas.drawVertices(Canvas.VertexMode.TRIANGLES, spots.length, spots, 0, null, 0, colors, 0, triangles, 0,
                triangles.length, paint);
    }
}
