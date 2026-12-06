// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.content.Context;
import java.util.HashMap;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.Switch;

/**
 * exteraGram's own switch (Material 3 when the app draws its switches so) in the player's colors. The switch reads
 * its colors from a Theme.ResourcesProvider only; this one answers the given keys with the given colors and leaves
 * the rest to the app's theme. Built here because Python cannot implement the provider: it has default methods.
 */
public final class Md3 {
    private Md3() {
    }

    private static final class Palette implements Theme.ResourcesProvider {
        private final HashMap<Integer, Integer> colors = new HashMap<>();

        @Override
        public int getColor(int key) {
            final Integer color = colors.get(key);
            return color != null ? color : Theme.getColor(key);
        }
    }

    /** keys[i] (Theme.key_*) is drawn in colors[i]. */
    public static Switch toggle(Context context, int[] keys, int[] colors) {
        final Palette palette = new Palette();
        for (int i = 0; i < Math.min(keys.length, colors.length); i++) {
            palette.colors.put(keys[i], colors[i]);
        }
        return new Switch(context, palette);
    }
}
