// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Path;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;

/** A picture cut to the Material 3 Expressive cookie, for the mixes' and playlists' covers of that design. */
public final class Shaped {
    private static final class Cut extends FrameLayout {
        private final Path path = new Path();

        Cut(Context context) {
            super(context);
        }

        @Override
        protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
            // the cookie's lobes reach past its radius: a little smaller, so they stay inside the square
            M3eShapes.buildCookie12(path, width / 2f, height / 2f, width * 0.46f, height * 0.46f, 1f, 0f);
        }

        @Override
        protected void dispatchDraw(Canvas canvas) {
            int saved = canvas.save();
            canvas.clipPath(path);
            super.dispatchDraw(canvas);
            canvas.restoreToCount(saved);
        }
    }

    private Shaped() {
    }

    /** Puts the picture into the holder, cut to the shape; the holder's own parent gives it its size. */
    public static void cookie(ViewGroup holder, View picture) {
        Cut cut = new Cut(holder.getContext());
        cut.addView(picture, new FrameLayout.LayoutParams(-1, -1));
        holder.addView(cut, new FrameLayout.LayoutParams(-1, -1));
    }
}
