// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RuntimeShader;
import android.graphics.Shader;
import android.os.Build;
import android.util.Log;
import android.view.View;

/**
 * The metal card's light (P-197), physically based, in AGSL (Android 13+), two full-card passes.
 * UNDER takes the flat metal's place under the words: the card's own colors as an anodized brushed sheet, lit by a key
 * and a fill light fixed in the room and a soft studio round it (anisotropic GGX, Smith visibility, Schlick Fresnel,
 * a thin clear coat). OVER lies on the cover and the words: only what the relief does to them (a white glint, a dark
 * shade, the walls fixed to the card) and a quarter of the highlight, so the ink and the picture catch the light too.
 * The card's real turn moves the lights each frame; the finger only lifts them a little. Shaders are kept as Object
 * so the class loads on older phones (as Backdrop does); any error is logged once and the old drawing takes over.
 */
public final class CardLight {
    // the room, fixed: key light upper left in front of the card, fill lower right; x and z in card widths, y in
    // card heights, from the card's middle, z toward the eye
    static final float KEY_X = -0.2f, KEY_Y = -0.6f, KEY_Z = 1.1f;
    static final float FILL_X = 0.7f, FILL_Y = 0.8f, FILL_Z = 1.4f;
    /** Toward the light in the card's plane, for the walls of the letters and of the cove: fixed, so they never swap. */
    static final float WALL_X = -0.29f, WALL_Y = -0.957f;

    static boolean broken;
    public static String why = "";

    // the parts both passes share: the relief map, the lights, the cove under the cover
    private static final String COMMON = ""
            + "uniform shader heightMap;\n"   // r: the words blurred, g: the words sharp, b: their size (g * size / 64 dp)
            + "uniform float2 uSize;\n"
            + "uniform float3 uKey;\n"        // the key light, card space px from the middle, z toward the eye
            + "uniform float3 uEye;\n"        // toward the eye, card space
            + "uniform float uPower;\n"
            + "uniform float uDp;\n"
            + "uniform float4 uCover;\n"
            + "uniform float uCoverOn;\n"
            + "const float PI = 3.14159265;\n"
            + "float boxDistance(float2 p) {\n"
            + "  float r = 8.0 * uDp;\n"
            + "  float2 mid = (uCover.xy + uCover.zw) * 0.5;\n"
            + "  float2 q = abs(p - mid) - ((uCover.zw - uCover.xy) * 0.5 - r);\n"
            + "  return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - r;\n"
            + "}\n"
            // the cove: inward direction, the wall's slope (a quarter round, steep at the rim, flat 11 dp in), distance
            + "float4 cove(float2 p) {\n"
            + "  if (uCoverOn < 0.5) { return float4(0.0, 0.0, 0.0, 10000.0); }\n"
            + "  float d = boxDistance(p);\n"
            + "  float gx = boxDistance(p + float2(1.0, 0.0)) - boxDistance(p - float2(1.0, 0.0));\n"
            + "  float gy = boxDistance(p + float2(0.0, 1.0)) - boxDistance(p - float2(0.0, 1.0));\n"
            + "  float2 inward = -normalize(float2(gx, gy) + float2(0.00001, 0.0));\n"
            + "  float c = cos(clamp(-d / (11.0 * uDp), 0.0, 1.0) * PI * 0.5);\n"
            + "  return float4(inward, d < 0.0 ? c * c : 0.0, d);\n"
            + "}\n"
            // the words: their walls' slope (1 at the steepest), ink coverage, size / 64 dp
            + "float4 words(float2 p) {\n"
            + "  float4 c = float4(heightMap.eval(p));\n"
            + "  float l = float(heightMap.eval(p - float2(1.0, 0.0)).r);\n"
            + "  float r = float(heightMap.eval(p + float2(1.0, 0.0)).r);\n"
            + "  float u = float(heightMap.eval(p - float2(0.0, 1.0)).r);\n"
            + "  float d = float(heightMap.eval(p + float2(0.0, 1.0)).r);\n"
            + "  float big = c.g > 0.004 ? c.b / c.g : 0.0;\n"
            + "  float blur = clamp(big * 64.0 * uDp * 0.045, 0.5 * uDp, 1.4 * uDp);\n"
            + "  float scale = 1.443 * blur + 1.25;\n"   // a blurred edge's steepest slope is 0.4 / sigma
            + "  return float4(float2(r - l, d - u) * 0.5 * scale, c.g, big);\n"
            + "}\n"
            // anisotropic GGX (t: along the streaks) with the height-correlated Smith visibility and Schlick Fresnel
            + "float3 aniso(float3 n, float3 t, float3 b, float3 v, float3 l, float3 f0, float at, float ab) {\n"
            + "  float nl = dot(n, l);\n"
            + "  if (nl <= 0.0) { return float3(0.0); }\n"
            + "  float nv = max(dot(n, v), 0.001);\n"
            + "  float3 h = normalize(l + v);\n"
            + "  float a2 = at * ab;\n"
            + "  float3 dd = float3(ab * dot(t, h), at * dot(b, h), a2 * dot(n, h));\n"
            + "  float w2 = a2 / dot(dd, dd);\n"
            + "  float spread = a2 * w2 * w2 / PI;\n"
            + "  float lv = nl * length(float3(at * dot(t, v), ab * dot(b, v), nv));\n"
            + "  float ll = nv * length(float3(at * dot(t, l), ab * dot(b, l), nl));\n"
            + "  float vis = 0.5 / (lv + ll);\n"
            + "  float3 fresnel = f0 + (1.0 - f0) * pow(1.0 - clamp(dot(v, h), 0.0, 1.0), 5.0);\n"
            + "  return spread * vis * fresnel * nl;\n"
            + "}\n";

    private static final String UNDER = COMMON
            + "uniform shader baseMap;\n"     // the card's plain background
            + "uniform shader sheetMap;\n"    // the brushed streaks: white light ones, black dark ones
            + "uniform float3 uFill;\n"
            + "uniform float3 uRoom0;\n"      // card space to the room: the rows
            + "uniform float3 uRoom1;\n"
            + "uniform float3 uRoom2;\n"
            + "uniform float uPale;\n"       // 1: light words on the card
            + "float streak(float2 p) {\n"
            + "  float4 s = float4(sheetMap.eval(p));\n"
            + "  return 2.0 * s.r - s.a;\n"
            + "}\n"
            // the studio: a broad softbox above and behind the eye, a dark horizon, a faint floor
            + "float studio(float3 r) {\n"
            + "  float up = -r.y;\n"
            + "  float box = smoothstep(0.55, 0.92, dot(r, float3(-0.25, -0.6, 0.76)));\n"
            + "  float ground = 0.12 * (1.0 - smoothstep(-0.7, -0.1, up));\n"
            + "  return 0.3 + 0.5 * smoothstep(0.0, 0.8, up) + ground + 0.9 * box;\n"
            + "}\n"
            + "half4 main(float2 p) {\n"
            + "  float3 c = float3(baseMap.eval(p).rgb);\n"
            + "  float3 base = c * c;\n"
            + "  base = mix(base, float3(dot(base, float3(0.2126, 0.7152, 0.0722))), 0.1);\n"  // anodized: a touch greyed
            // a light card leaves room above it for the highlight: at full brightness it washed out to white
            + "  base *= mix(1.0, 0.64, smoothstep(0.35, 0.85, dot(base, float3(0.2126, 0.7152, 0.0722))));\n"
            // under light words a middle-toned card shines less: they were lost in the band of light
            + "  float calm = 1.0 - 0.6 * uPale * smoothstep(0.06, 0.25, dot(base, float3(0.2126, 0.7152, 0.0722)));\n"
            + "  base *= 1.0 - 0.45 * (1.0 - calm);\n"
            + "  float line = streak(p);\n"
            + "  base *= 1.0 + 1.9 * line;\n"
            + "  float tiltY = (streak(p + float2(0.0, 1.0)) - streak(p - float2(0.0, 1.0))) * 1.1;\n"
            // no relief here: it would lie under the ink and the cover, which hide it, and cost half of the pass
            + "  float3 n = normalize(float3(0.0, tiltY, 1.0));\n"
            + "  float3 t = normalize(float3(1.0, 0.0, 0.0) - n * n.x);\n"
            + "  float3 b = cross(n, t);\n"
            + "  float3 pos = float3(p - uSize * 0.5, 0.0);\n"
            // the eye is near: across the card it looks at the room from different sides, so the light lies in a place
            + "  float3 v = normalize(uEye * uSize.x * 2.4 - pos);\n"
            + "  float3 f0 = mix(float3(0.04), base, 0.85);\n"
            // the highlight is the sheet's own color, a little brighter: a pale one greyed the dark cards (BroNik)
            + "  float3 shine = f0 * 1.25 + 0.025;\n"
            + "  float3 col = (1.35 + 6.0 * line) * calm * uPower * aniso(n, t, b, v, normalize(uKey - pos), shine, 0.165, 0.6);\n"
            + "  col += 0.18 * aniso(n, t, b, v, normalize(uFill - pos), shine, 0.22, 0.55);\n"
            + "  col += 0.2 * uPower * aniso(n, t, b, v, normalize(uKey - pos), float3(0.04), 0.25, 0.25);\n"
            + "  float nv = max(dot(n, v), 0.001);\n"
            + "  float3 fv = f0 + (1.0 - f0) * pow(1.0 - nv, 5.0);\n"
            + "  float3 r = reflect(-v, n);\n"
            + "  float3 room = float3(dot(uRoom0, r), dot(uRoom1, r), dot(uRoom2, r));\n"
            // ambient: at rest exactly the plain background's brightness (F0 ~ 0.85 base, plus 0.15 base)
            + "  float env = mix(1.0, studio(room) / studio(float3(0.0, 0.0, 1.0)), 0.6);\n"
            // the sheet rolls away darker at both sides of the band of light, as brushed metal does (BroNik: more light)
            + "  float off = dot(t, normalize(normalize(uKey - pos) + v)) / 0.17;\n"
            + "  env *= 0.66 + 0.5 * exp(-off * off);\n"
            + "  col += fv * env + 0.15 * base * (0.8 + 0.2 * env);\n"
            // a soft shoulder over the middle tones, as film: the highlight keeps the card's color, never flat white
            + "  float top = max(max(col.r, col.g), max(col.b, 0.0001));\n"
            + "  float bent = top > 0.45 ? 1.0 - 0.55 * exp((0.45 - top) / 0.55) : top;\n"
            + "  col = mix(col * bent / top, float3(bent), 0.35 * smoothstep(0.6, 1.0, bent));\n"
            + "  float grain = fract(sin(dot(p, float2(12.9898, 78.233))) * 43758.5453) - 0.5;\n"  // against banding
            + "  return half4(sqrt(max(col, float3(0.0))) + grain / 255.0, 1.0);\n"
            + "}\n";

    private static final String OVER = COMMON
            + "uniform shader baseMap;\n"
            + "uniform float2 uToLight;\n"
            + "uniform float uWall;\n"
            + "uniform float uPale;\n"
            // printed ink / enamel on metal (P-197-ink): tuned in sRGB, isotropic, fixed to the card
            + "const float INK_SHEET = 0.075;\n"        // sheet color pickup through the ink film
            + "const float INK_PIGMENT = 0.095;\n"      // warm off-white pigment body on light ink
            + "const float INK_DARK_PIGMENT = 0.045;\n" // warm matte body on dark ink
            + "const float3 INK_WARM = float3(0.86, 0.82, 0.75);\n"       // warm titanium white pigment
            + "const float3 INK_WARM_DARK = float3(0.24, 0.22, 0.20);\n"  // warm matte charcoal pigment
            + "const float INK_BASE_SHADE = 0.045;\n"   // matte ink stays below emissive #fff even in the light
            + "const float INK_FALLOFF = 0.075;\n"      // extra dimming out of the band of light
            + "const float INK_BAND_WIDTH = 0.28;\n"    // broad room-light falloff across the ink
            + "const float INK_CLOUD_DP = 9.0;\n"      // large soft cloudy spots, dp
            + "const float INK_MOTTLE_DP = 2.6;\n"      // finer cloudy variation, dp
            + "const float INK_CLOUD_BLEED = 0.14;\n"  // cloudy thickness variation (sheet show-through)
            + "const float INK_DARK_BLEED = 2.4;\n"     // dark ink shows its texture by the sheet only: that much more
            + "const float INK_CLOUD_SHADE = 0.24;\n"  // cloudy pigment density variation
            + "const float INK_GRAIN_DP = 0.65;\n"      // matte micro-grain cell size, dp
            + "const float INK_GRAIN = 0.095;\n"        // matte micro-grain amplitude
            + "const float INK_EDGE = 0.07;\n"         // slight wear/thinning toward a stroke's edge
            + "const float INK_TEX_SMALL_DP = 10.0;\n"  // least texture at this text size, dp
            + "const float INK_TEX_BIG_DP = 44.0;\n"    // full texture amplitude from this size up, dp
            + "float inkHash(float2 cell) {\n"
            + "  float3 p3 = fract(float3(cell.xyx) * 0.1031);\n"
            + "  p3 += dot(p3, p3.yzx + 33.33);\n"
            + "  return fract((p3.x + p3.y) * p3.z);\n"
            + "}\n"
            + "float inkNoise(float2 q) {\n"
            + "  float2 i = floor(q);\n"
            + "  float2 f = fract(q);\n"
            + "  float2 u = f * f * (3.0 - 2.0 * f);\n"
            + "  return mix(mix(inkHash(i), inkHash(i + float2(1.0, 0.0)), u.x),\n"
            + "             mix(inkHash(i + float2(0.0, 1.0)), inkHash(i + float2(1.0, 1.0)), u.x), u.y);\n"
            + "}\n"
            + "half4 main(float2 p) {\n"
            + "  float4 w = words(p);\n"
            // the same for dark and light ink: a glint on the wall toward the light, a shade on the one away
            + "  float ink = w.z * (0.55 + 0.45 * min(1.0, w.w * 64.0 / 30.0)) * uWall;\n"
            + "  float q = dot(w.xy, uToLight);\n"
            + "  float glint = 0.22 * smoothstep(0.0, 1.0, q) * ink;\n"
            + "  float shade = 0.55 * smoothstep(0.0, 1.0, -q) * ink;\n"
            // the cove: a shade on every side, deeper on the sides toward the light, a short glint on the far ones
            + "  float4 k = cove(p);\n"
            + "  float face = dot(k.xy, uToLight);\n"
            + "  shade += (0.1 + 0.49 * smoothstep(-0.35, 1.0, -face)) * k.z * uWall;\n"
            + "  float c = cos(clamp(-k.w / (6.0 * uDp), 0.0, 1.0) * PI * 0.5);\n"
            + "  glint += 0.14 * smoothstep(0.0, 1.0, face) * (k.w < 0.0 ? c * c : 0.0) * uWall;\n"
            + "  shade += 0.22 * (1.0 - smoothstep(0.0, uDp, abs(k.w))) * uCoverOn;\n"  // the mouth: a fine dark cut
            // the bottom lip of the recess faces the light: a fine bright line outside, on the far sides only (all round,
            // it read as a raised frame)
            + "  glint += 0.2 * smoothstep(0.2, 1.0, face) * (1.0 - smoothstep(0.3 * uDp, uDp, abs(k.w - 0.6 * uDp))) * uCoverOn;\n"
            // a quarter of the highlight on the ink and the picture (no streaks there)
            + "  float inside = max(w.z, uCoverOn * (1.0 - smoothstep(-1.0, 1.0, k.w)));\n"
            + "  float3 bc = float3(baseMap.eval(p).rgb);\n"
            + "  float3 f0 = mix(float3(0.04), bc * bc, 0.85);\n"
            + "  float3 pos = float3(p - uSize * 0.5, 0.0);\n"
            + "  float3 spec = uPower * aniso(float3(0.0, 0.0, 1.0), float3(1.0, 0.0, 0.0), float3(0.0, 1.0, 0.0), uEye,\n"
            + "      normalize(uKey - pos), f0, 0.22, 0.55);\n"
            + "  glint += 0.25 * 0.6 * sqrt(dot(spec, float3(0.2126, 0.7152, 0.0722))) * inside;\n"
            // the ink is printed on the metal (P-197-ink): warm matte pigment, sheet color pickup, isotropic cloudy
            // density + micro-grain + edge wear (stronger on big digits, crisp on small text), broad room-light falloff
            + "  float inkMix = 0.0;\n"
            + "  float3 inkTint = float3(0.0);\n"
            + "  if (w.z > 0.004) {\n"
            + "    float2 dpPos = p / max(uDp, 0.5);\n"
            + "    float2 rotDp = float2(0.8 * dpPos.x - 0.6 * dpPos.y, 0.6 * dpPos.x + 0.8 * dpPos.y);\n"
            + "    float cloud = (inkNoise(dpPos / INK_CLOUD_DP) * 0.65\n"
            + "        + inkNoise(rotDp / INK_MOTTLE_DP + float2(17.3, 29.7)) * 0.35) - 0.5;\n"
            + "    float grain = inkHash(floor(dpPos / INK_GRAIN_DP)) - 0.5;\n"
            + "    float size = smoothstep(INK_TEX_SMALL_DP, INK_TEX_BIG_DP, w.w * 64.0);\n"
            + "    float texScale = mix(0.4, 1.0, size);\n"   // a little of the texture on the small words too
            + "    float tone = mix(0.6, 1.0, size);\n"       // which lose less to the sheet and the dark: to be read
            + "    float edge = smoothstep(0.15, 0.85, length(w.xy));\n"
            + "    float bleed = clamp(INK_SHEET * tone\n"
            + "        + ((-cloud * INK_CLOUD_BLEED + grain * INK_GRAIN * 0.6) * mix(INK_DARK_BLEED, 1.0, uPale) + edge * INK_EDGE) * texScale, 0.0, 0.30) * w.z;\n"
            + "    float pigAmt = mix(INK_DARK_PIGMENT, INK_PIGMENT, uPale) * w.z;\n"
            + "    float3 pigCol = mix(INK_WARM_DARK, INK_WARM, uPale);\n"
            + "    inkMix = bleed + pigAmt;\n"
            + "    inkTint = bc * bleed + pigCol * pigAmt;\n"
            + "    float3 v = normalize(uEye * uSize.x * 2.4 - pos);\n"
            + "    float off = normalize(normalize(uKey - pos) + v).x / INK_BAND_WIDTH;\n"
            + "    float band = exp(-off * off);\n"
            + "    float inkShade = max(0.0, INK_BASE_SHADE + INK_FALLOFF * tone * (1.0 - band)\n"
            + "        + (-cloud * INK_CLOUD_SHADE + grain * INK_GRAIN) * texScale);\n"
            + "    shade += inkShade * w.z;\n"
            + "  }\n"
            // the cover is a lacquered print: a window's wide faint reflection runs across the picture with any lean
            // (the metal's own highlight mostly passes by it); turned from the light it dims
            + "  float on = uCoverOn * (1.0 - smoothstep(-1.0, 1.0, k.w));\n"
            + "  float2 side = max(uCover.zw - uCover.xy, float2(1.0));\n"
            + "  float2 slant = float2(0.88, 0.47);\n"
            + "  float at = dot((p - (uCover.xy + uCover.zw) * 0.5) / side, slant) + 0.3 - 2.6 * dot(uEye.xy, slant);\n"
            + "  float wide = at / 0.4;\n"
            + "  glint += 0.12 * exp(-wide * wide) * on;\n"
            + "  shade += 0.6 * clamp(dot(uEye.xy, uToLight), 0.0, 0.28) * on;\n"
            + "  glint = clamp(glint, 0.0, 1.0);\n"
            + "  shade = clamp(shade, 0.0, 0.85);\n"
            + "  float dim = (1.0 - shade) * (1.0 - glint);\n"
            + "  return half4(half3(inkTint * dim + glint), 1.0 - (1.0 - inkMix) * dim);\n"
            + "}\n";

    private Object under, over;  // RuntimeShader
    private BitmapShader baseMap, sheetMap, heightMap;
    private final Paint paint = new Paint();
    private float w, h, density, power, wall, coverOn;
    boolean pale;  // the card's words are light
    private final float[] key = new float[3], fill = new float[3], eye = new float[3], room = new float[9];
    private final float[] cover = new float[4];

    static boolean usable() {
        return Build.VERSION.SDK_INT >= 33 && !broken;
    }

    /** Logged once; from then on the card keeps the old drawing. */
    static void fail(Throwable t) {
        if (!broken) {
            broken = true;
            why = "card light: " + t;
            Log.w("sculpt", why);
        }
    }

    /** The card's maps, made once per size: plain background (any size), brushed sheet (tiled), relief. */
    void maps(Bitmap base, Bitmap sheet, Bitmap relief, int width, int height) {
        baseMap = map(base, width, height, Shader.TileMode.CLAMP);
        sheetMap = map(sheet, width, height, Shader.TileMode.REPEAT);
        heightMap = map(relief, width, height, Shader.TileMode.CLAMP);
    }

    private static BitmapShader map(Bitmap bitmap, int width, int height, Shader.TileMode mode) {
        BitmapShader shader = new BitmapShader(bitmap, mode, mode);
        shader.setFilterMode(BitmapShader.FILTER_MODE_LINEAR);
        Matrix m = new Matrix();
        m.setScale(width / (float) bitmap.getWidth(), height / (float) bitmap.getHeight());
        shader.setLocalMatrix(m);
        return shader;
    }

    /**
     * This frame's room as the card sees it. R = Rx * Ry * Rz takes card space to the room (x right, y down, z toward
     * the eye): rotationY > 0 sends the right edge away, rotationX > 0 the top edge; the lights are R^T * room.
     */
    void frame(View card, int width, int height, float strength, Rect box, boolean boxOn) {
        w = width;
        h = height;
        density = card.getResources().getDisplayMetrics().density;
        double a = Math.toRadians(card.getRotationX()), b = Math.toRadians(card.getRotationY());
        double c = Math.toRadians(card.getRotation());
        float ca = (float) Math.cos(a), sa = (float) Math.sin(a), cb = (float) Math.cos(b), sb = (float) Math.sin(b);
        float cc = (float) Math.cos(c), sc = (float) Math.sin(c);
        float[] r = room;  // row major
        r[0] = cb * cc;
        r[1] = -cb * sc;
        r[2] = sb;
        r[3] = ca * sc + sa * sb * cc;
        r[4] = ca * cc - sa * sb * sc;
        r[5] = -sa * cb;
        r[6] = sa * sc - ca * sb * cc;
        r[7] = sa * cc + ca * sb * sc;
        r[8] = ca * cb;
        toCard(key, KEY_X * w, KEY_Y * h, KEY_Z * w);
        toCard(fill, FILL_X * w, FILL_Y * h, FILL_Z * w);
        toCard(eye, 0, 0, 1);
        // the walls: only brighter or weaker as the light leans along their fixed direction, by at most a quarter
        float length = (float) Math.sqrt(key[0] * key[0] + key[1] * key[1] + key[2] * key[2]);
        float along = (key[0] * WALL_X + key[1] * WALL_Y) / Math.max(1f, length);
        float restLength = (float) Math.sqrt(KEY_X * w * KEY_X * w + KEY_Y * h * KEY_Y * h + KEY_Z * w * KEY_Z * w);
        float rest = (KEY_X * w * WALL_X + KEY_Y * h * WALL_Y) / Math.max(1f, restLength);
        wall = Math.max(0.75f, Math.min(1.25f, 1f + 1.2f * (along - rest)));
        power = 1f + 0.1f * strength;
        coverOn = boxOn ? 1f : 0f;
        cover[0] = box.left;
        cover[1] = box.top;
        cover[2] = box.right;
        cover[3] = box.bottom;
    }

    private void toCard(float[] out, float x, float y, float z) {
        float[] r = room;
        out[0] = r[0] * x + r[3] * y + r[6] * z;
        out[1] = r[1] * x + r[4] * y + r[7] * z;
        out[2] = r[2] * x + r[5] * y + r[8] * z;
    }

    private void common(RuntimeShader shader) {
        shader.setInputShader("heightMap", heightMap);
        shader.setFloatUniform("uSize", w, h);
        shader.setFloatUniform("uKey", key[0], key[1], key[2]);
        shader.setFloatUniform("uEye", eye[0], eye[1], eye[2]);
        shader.setFloatUniform("uPower", power);
        shader.setFloatUniform("uDp", density);
        shader.setFloatUniform("uCover", cover[0], cover[1], cover[2], cover[3]);
        shader.setFloatUniform("uCoverOn", coverOn);
    }

    /**
     * One pass as a picture, for the card to share: a software canvas cannot run these shaders, so the pass is drawn
     * by the GPU into a buffer of its own and read back. Throws when that fails.
     */
    @android.annotation.TargetApi(33)
    Bitmap picture(boolean below, java.util.List<Rect> words) {
        int width = (int) w, height = (int) h;
        android.media.ImageReader reader = android.media.ImageReader.newInstance(width, height,
                android.graphics.PixelFormat.RGBA_8888, 1, android.hardware.HardwareBuffer.USAGE_GPU_SAMPLED_IMAGE
                        | android.hardware.HardwareBuffer.USAGE_GPU_COLOR_OUTPUT);
        android.graphics.HardwareRenderer renderer = new android.graphics.HardwareRenderer();
        try {
            android.graphics.RenderNode node = new android.graphics.RenderNode("card light");
            node.setPosition(0, 0, width, height);
            Canvas canvas = node.beginRecording(width, height);
            if (below) {
                drawUnder(canvas);
            } else {
                drawOver(canvas, words);
            }
            node.endRecording();
            renderer.setSurface(reader.getSurface());
            renderer.setOpaque(false);
            renderer.setContentRoot(node);
            renderer.createRenderRequest().setWaitForPresent(true).syncAndDraw();
            try (android.media.Image image = reader.acquireNextImage();
                 android.hardware.HardwareBuffer buffer = image.getHardwareBuffer()) {
                return Bitmap.wrapHardwareBuffer(buffer, android.graphics.ColorSpace.get(
                        android.graphics.ColorSpace.Named.SRGB)).copy(Bitmap.Config.ARGB_8888, false);
            }
        } finally {
            renderer.destroy();
            reader.close();
        }
    }

    /** Pass A, opaque: the whole metal surface. */
    void drawUnder(Canvas canvas) {
        if (under == null) {
            under = new RuntimeShader(UNDER);
        }
        RuntimeShader shader = (RuntimeShader) under;
        common(shader);
        shader.setInputShader("baseMap", baseMap);
        shader.setInputShader("sheetMap", sheetMap);
        shader.setFloatUniform("uPale", pale ? 1f : 0f);
        shader.setFloatUniform("uFill", fill[0], fill[1], fill[2]);
        shader.setFloatUniform("uRoom0", room[0], room[1], room[2]);
        shader.setFloatUniform("uRoom1", room[3], room[4], room[5]);
        shader.setFloatUniform("uRoom2", room[6], room[7], room[8]);
        paint.setShader(shader);
        canvas.drawRect(0, 0, w, h, paint);
        paint.setShader(null);
    }

    /** Pass B, over the cover and the words (their boxes only, empty elsewhere): premultiplied glint and shade. */
    void drawOver(Canvas canvas, java.util.List<Rect> words) {
        if (over == null) {
            over = new RuntimeShader(OVER);
        }
        RuntimeShader shader = (RuntimeShader) over;
        common(shader);
        shader.setInputShader("baseMap", baseMap);
        shader.setFloatUniform("uToLight", WALL_X, WALL_Y);
        shader.setFloatUniform("uWall", wall);
        shader.setFloatUniform("uPale", pale ? 1f : 0f);
        paint.setShader(shader);
        for (int i = 0; i < words.size(); i++) {
            canvas.drawRect(words.get(i), paint);
        }
        if (coverOn > 0) {
            float edge = density + 1;  // the fine cut round it
            canvas.drawRect(cover[0] - edge, cover[1] - edge, cover[2] + edge, cover[3] + edge, paint);
        }
        paint.setShader(null);
    }
}
