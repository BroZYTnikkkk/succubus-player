// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.animation.Animator;
import android.animation.AnimatorListenerAdapter;
import android.animation.ArgbEvaluator;
import android.animation.ValueAnimator;
import android.content.Context;
import android.content.SharedPreferences;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Insets;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.PorterDuff;
import android.graphics.RadialGradient;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.Handler;
import android.os.Message;
import android.os.PowerManager;
import android.os.SystemClock;
import android.text.TextPaint;
import android.text.TextUtils;
import android.util.DisplayMetrics;
import android.util.Log;
import android.view.Gravity;
import android.view.HapticFeedbackConstants;
import android.view.KeyEvent;
import android.view.MotionEvent;
import android.view.VelocityTracker;
import android.view.View;
import android.view.ViewConfiguration;
import android.view.WindowInsets;
import android.view.WindowManager;
import android.view.WindowMetrics;
import android.view.animation.DecelerateInterpolator;
import android.view.animation.PathInterpolator;
import android.widget.FrameLayout;

import org.telegram.messenger.ImageReceiver;
import org.telegram.messenger.MediaController;
import org.telegram.messenger.MessageObject;
import org.telegram.ui.Components.BackupImageView;

import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;

/**
 * The popup player: a small card over every app (a TYPE_APPLICATION_OVERLAY window). At rest a strip with the cover and
 * previous / pause / next over a hairline; touched, it is in focus: it grows to its whole size and the hairline turns
 * into a seek bar with the times. A touch outside or a few seconds alone take the focus away.
 *
 * What it holds depends on its size, in focus and at rest alike (stand): the buttons alone, then the song's name, a row
 * of more buttons, the lyrics or the queue (PopupPane) or a large cover. Each view is a set of places (the indexes HIGH ..
 * BAR_S, in dp); the card is drawn between the places at rest and in focus, so every view grows and changes smoothly.
 *
 * Dragged, it rests where it is let go, sticking to the screen's edges and its middle only when near them; pulled by a
 * corner, it changes its size (at rest the height it has at rest), and near the size it had before the pull it sticks
 * to it. Let go over the cross at the bottom of the screen, it closes. The cover opens the menu with every button
 * (PopupMenu), the way back to the player among them; a tap on an empty place takes the focus or gives it away, a
 * button leaves it as it is.
 *
 * Static-only API: Python never holds an object of this DEX. It makes the cover's view (Telegram's BackupImageView),
 * sends the settings, states and words (option, say) and answers the events; the rest is read from MediaController here.
 */
public final class Popup extends FrameLayout {
    private static final String TAG = "SculptPlayer";
    private static final String PREFS = "succubus_popup";

    // events to Python: Message.what, with arg1
    static final int OPEN = 1;
    static final int ENDED = 2;
    static final int WANT_LYRICS = 3;
    static final int WANT_QUEUE = 4;
    static final int JUMP = 5;
    static final int FAVORITE = 6;
    static final int SHUFFLE = 7;
    static final int REPEAT = 8;
    static final int SLEEP = 9;  // minutes, 0 off, -1 until the song ends
    static final int SPEED = 10;  // percent
    static final int SETTINGS = 11;
    static final int STATES = 12;  // in focus: are the buttons' states still true?
    static final int ORDER = 13;  // the small buttons were moved: order() has their new places

    private static final float HEIGHT = 48f;  // dp at rest, at the size it is born with; twice as much in focus
    private static final float MARGIN = 8f;  // dp from the screen's edges
    private static final float RADIUS = 16f;
    private static final float MIN_WIDE = 136f;  // dp
    private static final float MIN_TALL = 72f;  // dp, in focus
    private static final float READ = 56f;  // dp the lyrics or the queue need under the seek bar
    private static final float WORDS_TALL = 166f;  // dp the card grows to when there is no room for them
    private static final float QUEUE_TALL = 250f;
    private static final float MIN_LOW = 44f;  // dp, at rest
    private static final float EDGE_OUT = 12f;  // dp around the card in focus where a corner is caught
    private static final float CORNER = 26f;  // dp from a corner along both its edges that still are the corner
    private static final float EXTRAS = 36f;  // dp the row of the small buttons takes
    private static final float PAD = 9f;  // dp from the edge to anything but the cover
    private static final float NAMES = 28f;  // dp the two lines of the name take
    private static final float PLAY = 36f;  // dp the play button is wide at scale 1
    private static final float TILE = 70f;  // dp: lower than that there is no room for the name
    private static final float MAGNET = 14f;  // dp around the size before the pull where the edge sticks to it
    private static final float SIDE_MAGNET = 76f;  // dp from the screen's left or right edge
    private static final float END_MAGNET = 44f;  // from its top or bottom
    private static final float MIDDLE_MAGNET = 18f;  // the middle of the screen
    private static final float SPOT_MAGNET = 56f;  // the middle of an edge it stands at
    private static final float LIGHT_MAGNET = 18f;  // from an edge, when it is to lie where it flew (P-258)
    private static final float FLY = 0.25f;  // s of its speed a thrown card flies on, slowing down
    private static final float PEEK = 30f;  // dp of a card pushed behind the screen's edge that are left to see (P-259)
    private static final float PAST = 0.3f;  // of its width behind the edge: let go there, it hides
    private static final long GONE_MS = 3000;  // no song for this long: the popup closes
    private static final long HOLD_MS = 380;

    private static final int NONE = 0;
    private static final int PRESS = 1;
    private static final int DRAG = 2;
    private static final int SEEK = 3;
    private static final int EDGE = 4;  // on a corner, not moved yet
    private static final int RESIZE = 5;
    private static final int SCROLL = 6;  // the lyrics or the queue under the finger
    private static final int HELD = 7;  // the menu has opened, the finger is still down
    private static final int SWIPE = 9;  // the title goes sideways with the finger: another song
    private static final int LYRICS = 10;  // LyricFy's lines have the touch
    private static final int CARRY = 8;  // a small button under the finger, on its way to another place

    // parts of the card: 0 previous, 1 pause, 2 next
    private static final int OUTSIDE = -2;  // on the rim around the card
    private static final int COVER_PART = 3;
    private static final int PANE_PART = 4;
    private static final int DOOR_PART = 5;
    private static final int EXTRA_PART = 10;  // and on: the small buttons

    // a view: where everything is, in dp
    private static final int HIGH = 0;
    private static final int COVER_X = 1;  // the left
    private static final int COVER_Y = 2;  // the middle
    private static final int COVER_S = 3;
    private static final int BUTTON_X = 4;  // the middle button
    private static final int BUTTON_Y = 5;
    private static final int BUTTON_STEP = 6;
    private static final int BUTTON_S = 7;  // the scale
    private static final int TITLE_X = 8;
    private static final int TITLE_Y = 9;
    private static final int TITLE_W = 10;
    private static final int TITLE_S = 11;
    private static final int TITLE_A = 12;
    private static final int TITLE_C = 13;  // 0 from the left, 1 centered
    private static final int EXTRA_X = 14;  // the first one
    private static final int EXTRA_Y = 15;
    private static final int EXTRA_STEP = 16;
    private static final int EXTRA_A = 17;
    private static final int PANE_T = 18;
    private static final int PANE_H = 19;
    private static final int PANE_A = 20;
    // at rest the seek bar stands on the bottom edge itself, across the whole card, whatever its look (BroNik 2026-12-18)
    private static final float REST_LINE = 6f;  // dp a seek bar with a look adds there under the buttons
    private static final float REST_UP = 1.25f;  // its middle over the edge
    private static final float SEEK_PART = 27f;  // dp, times BAR_S: the seek bar's part of the card in focus
    private static final float SEEK_UP = 13f;  // its middle over that part's end
    private static final float REST_SCALE = 0.85f;  // of its size in focus
    private static final long REST_FRAME_MS = 33;
    private static final int BAR_Y = 21;
    private static final int BAR_ENDS = 22;
    private static final int BAR_S = 23;
    private static final int SKIP_A = 24;  // the previous and the next button
    private static final int DOOR_X = 25;  // the way into the player: a button at the top right
    private static final int DOOR_Y = 26;
    private static final int DOOR_A = 27;
    private static final int SPOTS = 28;
    private static final float DOOR = 27f;  // dp it takes off a row

    private static final HashMap<String, Integer> OPTIONS = new HashMap<>();
    private static final HashMap<String, String> WORDS = new HashMap<>();
    private static Popup active;

    private final WindowManager windows;
    private final WindowManager.LayoutParams params;
    private final SharedPreferences prefs;
    private final PowerManager power;
    private final BackupImageView cover;
    private final Handler.Callback events;
    private final float dp;
    private final int slop;

    private final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint picture = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
    private final Paint edge = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint light = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint pulled = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint glow = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint text = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Paint stroke = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final TextPaint name = new TextPaint(Paint.ANTI_ALIAS_FLAG);
    private final RectF box = new RectF();
    private final Path clip = new Path();
    private final Matrix matrix = new Matrix();
    private final Rect exclude = new Rect();
    private final Drawable previous = Glyph.create(Glyph.PREVIOUS, 22f);
    private final Drawable play = Glyph.create(Glyph.PLAY, 26f);
    private final Drawable pause = Glyph.create(Glyph.PAUSE, 26f);
    private final Drawable next = Glyph.create(Glyph.NEXT, 22f);
    private final HashMap<Integer, Drawable> icons = new HashMap<>();
    private final SeekLine.Line line;
    final PopupPane.Words words;
    private final FrameLayout lyricHost;  // a class of the system's: Python cannot hold one of this DEX
    private boolean lyricLive;
    private Method lyricFit;  // lyricfy.Pane.fit, from the module's own DEX
    private View lyricFitOf;
    final PopupPane.Queue queue;

    private static final int PLAIN_BACK = 0xFF1C1B1F;  // the card of a song without a cover
    private static final int PLAIN_ACCENT = 0xFFFFFFFF;
    private int back = PLAIN_BACK;
    private int accent = PLAIN_ACCENT;
    private float oldWide;  // dp: the width the spots in `old` stand for
    private static int lastBack;  // the colors of the card before this one: it opens in them
    private static int lastAccent;
    private int colorsOf;  // identity of the cover's bitmap the colors were read from
    private ValueAnimator recolor;
    private Bitmap behind;  // the cover made into a background, null for the plain color
    private BitmapShader behindShader;
    private int behindWanted;  // the last one asked for: a slower thread's older one is dropped

    private float focus;  // 0 at rest .. 1 in focus
    private boolean focused;
    private ValueAnimator focusing;
    private ValueAnimator moving;
    private ValueAnimator growing;
    private ValueAnimator birth;  // on its way out of the mini player
    private int unborn;  // frames to draw before it starts
    private float sideways = 1f;  // where it rests, as parts of the free room
    private float down = 0.2f;  // under Telegram's own strip with the song

    // the card on the screen; the window is larger than it in focus (a rim to catch the edges by) and as large as the
    // screen while it is resized: the card is drawn by the view then, no window has to keep up with the finger
    private final Rect area = new Rect();  // where the card may be
    private int screenWide;
    private int screenTall;
    private float cardX;
    private float cardY;  // its top at rest; a card too tall to grow down from there grows up (topAt)
    private float offX;  // under the finger and on the way to its place: how far from there
    private float offY;
    private float wide;
    private float tall;  // in focus
    private float low;  // dp at rest, 0 until it is resized there: it follows the size in focus then
    private float head;  // dp the cover, the name and the main buttons take over the lyrics, in focus and at rest
    private float tallWas;
    private float lowWas;
    private boolean resting;  // resized at rest
    private long menuGone;
    private boolean stage;
    private boolean listening;
    private boolean opened;  // the window has the focused size

    private final float[] rests = new float[SPOTS];  // the places the size asks for
    private final float[] fulls = new float[SPOTS];
    private final float[] shownRest = new float[SPOTS];  // and on the way from another view to them
    private final float[] shownFull = new float[SPOTS];
    private final float[] oldRest = new float[SPOTS];
    private final float[] oldFull = new float[SPOTS];
    private final float[] at = new float[SPOTS];  // what is drawn now
    private int view = -1;
    private int restView = -1;
    private final ArrayList<String> extra = new ArrayList<>();  // the small buttons on the card now
    final ArrayList<String> row = new ArrayList<>();  // and all that belong there
    final ArrayList<String> grid = new ArrayList<>();  // the menu's own
    private final PopupCarry.Slide slide = new PopupCarry.Slide();
    private PopupCarry carry;
    private long carriedAt;
    private boolean paneFits;
    private float morph;
    private ValueAnimator morphing;
    private int pane = 1;  // 0 none, 1 lyrics, 2 queue
    private int home = 1;  // what stands there when the queue is closed: the lyrics, unless they were put away
    private float tallBefore;  // dp it had before the lyrics made it grow, 0 when they did not
    private float queueBefore;  // and before the queue did
    private int tucked;  // the edge it hides behind: -1 the left, 1 the right, 0 it is all there
    private boolean wasTucked;  // the finger pulls it out from there
    private float fingerX;  // px of the screen, where the drag has come to
    private int pastEdge;  // the edge it would hide behind if it were let go now
    private Handle handle;  // what is left to see of it with "tuck" 1
    private boolean caught;  // the finger stopped it in flight

    // a song without a text: the card gives the lyrics' room back until a song has one (P-185)
    private boolean noWords;
    private boolean away;  // it is without that room now
    private float keptTall;  // dp, the size with the lyrics meanwhile
    private float keptLow;
    private boolean folding;  // on the way, with the lyrics' layout held
    private boolean foldMore;
    private boolean foldOpen;
    private float foldHead;
    private float foldStrip;
    private float foldSeen;
    private float spanTop;  // the window has room for both ends of that way
    private float spanHigh;
    private ValueAnimator fold;

    private int pullX;  // the corner that is pulled: -1 left, 1 right, 0 none
    private int pullY;
    private float startWide;
    private float startTall;
    private boolean heldWide;  // stuck to the size it had before the pull
    private boolean heldTall;
    private float lagWide;  // what is left of the jump out of the magnet or into it
    private float lagTall;
    private float lag;
    private float aimWide;
    private float aimTall;
    private ValueAnimator catching;

    private int gesture = NONE;
    private int part = -1;
    private float downX;
    private float downY;
    private float lastY;
    private float startX;
    private float startY;
    private VelocityTracker velocity;
    private Cross cross;
    private boolean overCross;
    PopupMenu menu;

    private float progress;
    private float seekTo;
    private double length;
    private boolean paused;
    private boolean music = true;
    private long songGone;
    private long songId;
    private long clockMs;
    private long clockAt;
    private float clockSpeed = 1f;
    private boolean queueAsked;
    private boolean closed;
    private String shownTimes = "";
    private String left = "0:00";
    private String right = "0:00";

    private float playing;  // 0 paused .. 1 playing, eased: the play button's shape follows it
    private float angle;
    private PopupViz viz;  // made when the setting is first on

    private float slideX;  // px, how far the title is from its place
    private ValueAnimator sliding;
    private String slideFrom;  // the title that has gone: the next one comes in when the words change
    private long slideTill;
    private long lastFrame;

    private final Runnable restFrame = this::frameAtRest;
    private final Runnable rest = new Runnable() {
        @Override
        public void run() {
            setFocus(false);
        }
    };

    private final Runnable hold = new Runnable() {
        @Override
        public void run() {
            if (gesture == PRESS && part >= EXTRA_PART && part - EXTRA_PART < extra.size() && !closed) {
                String key = extra.get(part - EXTRA_PART);
                if (menu == null || menu.page() != PopupMenu.MAIN) {
                    openMenu(PopupMenu.MAIN);
                }
                gesture = startCarry(key, downX, downY) ? CARRY : HELD;
            }
        }
    };

    private final Runnable tick = new Runnable() {
        @Override
        public void run() {
            if (closed) {
                return;
            }
            long wait = 500;
            try {
                if (power != null && !power.isInteractive()) {
                    wait = 2000;
                    if (listening) {
                        listen(false);  // nothing is drawn on a dark screen; the next frame asks for it again
                    }
                } else {
                    wait = focused ? 200 : 500;
                    wait = Math.min(wait, read());
                }
            } catch (Throwable e) {
                Log.w(TAG, "popup: " + e, e);
            }
            if (!closed) {
                removeCallbacks(this);
                postDelayed(this, wait);
            }
        }
    };

    // -- called from Python, on the UI thread

    /** Puts the popup on the screen. cover: a BackupImageView. False when the window was not let in. */
    public static boolean show(Context context, View cover, Handler.Callback events) {
        hide();
        try {
            Popup popup = new Popup(context, (BackupImageView) cover, events);
            popup.windows.addView(popup, popup.params);
            active = popup;
            popup.enter();
            return true;
        } catch (Throwable e) {
            Log.w(TAG, "popup: not shown: " + e, e);
            return false;
        }
    }

    /** Takes the popup away at once, without calling ended. */
    public static void hide() {
        Popup popup = active;
        if (popup != null) {
            popup.closed = true;
            popup.animate().cancel();
            popup.detach();
        }
    }

    /** A setting, a button's state ("on_shuffle") or its icon ("icon_shuffle"); refresh() shows them. */
    public static void option(String key, int value) {
        OPTIONS.put(key, value);
    }

    /** A word the card shows: the song's title, the menu's labels. */
    public static void say(String key, String words) {
        WORDS.put(key, words);
    }

    /** New states or words: drawn again. */
    public static void refresh() {
        if (active != null) {
            active.invalidate();
            if (active.menu != null) {
                active.menu.invalidate();
            }
        }
    }

    /** The song has no cover: neither the colors nor the background of the last one's stay (P-251). */
    public static void noCover() {
        Popup popup = active;
        if (popup != null && !popup.closed) {
            popup.colorsOf = 0;
            popup.behindWanted++;  // a background still being made is the last song's
            popup.behind = null;
            popup.behindShader = null;
            popup.line.freeCover = null;
            popup.tint(PLAIN_BACK, PLAIN_ACCENT);
            popup.invalidate();
        }
    }

    /** New settings: laid out again. */
    public static void restyle() {
        Popup popup = active;
        if (popup != null && !popup.closed) {
            popup.colorsOf = 0;
            popup.readOrder();
            popup.fitCover();
            if (!popup.stage) {
                popup.placeWindow();
            }
        }
    }

    /** The answer to WANT_LYRICS; lyrics null: there are none. mark starts the lines of a text without timings. */
    public static void lyrics(Object lyrics, String mark) {
        if (active != null) {
            active.words.take(lyrics, mark);
            active.soon();
        }
    }

    /** LyricFy's answer, in place of what is shown: LRC, with the words' times where it has them. */
    public static void marked(String lrc) {
        if (active != null) {
            active.words.marked(lrc);
            active.soon();
        }
    }

    /** Where LyricFy's own lines go (lyricfy.Pane, its "lyrics_small"): the same as in the player, at the card's size. */
    public static FrameLayout lyricHost() {
        return active == null || active.closed ? null : active.lyricHost;
    }

    /** LyricFy's lines stand in lyricHost: the card draws none itself until the next song. */
    public static void live(boolean on) {
        if (active != null) {
            active.lyricLive = on;
            active.placeLyrics();
            active.soon();
        }
    }

    /** The answer to WANT_QUEUE: the list MediaController plays from; backwards: it goes towards index 0. */
    public static void queue(List<?> songs, boolean backwards) {
        if (active != null) {
            active.queue.take(songs, backwards);
            active.soon();
        }
    }

    /** The small buttons' places: the card's, "|", the menu's. */
    public static String order() {
        Popup popup = active;
        return popup == null ? "" : TextUtils.join(",", popup.row) + "|" + TextUtils.join(",", popup.grid);
    }

    /** For checks on the phone: the card's place and size in dp, its view and what the pane shows. */
    public static String state() {
        Popup p = active;
        return p == null ? "none" : String.format(java.util.Locale.US,
                "x=%.0f y=%.0f w=%.0f h=%.0f focus=%.2f view=%d pane=%d fits=%b rest=%d/%.0f extras=%d area=%s dp=%.2f",
                p.left() / p.dp, p.top() / p.dp, p.wide / p.dp, p.tall / p.dp, p.focus, p.view, p.pane, p.paneFits,
                p.restView, p.rests[HIGH],
                p.extra.size(), p.area.toShortString(), p.dp);
    }

    static int opt(String key, int born) {
        Integer value = OPTIONS.get(key);
        return value == null ? born : value;
    }

    static String word(String key) {
        String value = WORDS.get(key);
        return value == null ? "" : value;
    }

    static int white(float alpha) {
        return 0xFFFFFF | Math.round(255 * Math.max(0f, Math.min(1f, alpha))) << 24;
    }

    void send(int what, int one, int two) {
        try {
            Message message = Message.obtain();
            message.what = what;
            message.arg1 = one;
            message.arg2 = two;
            events.handleMessage(message);
        } catch (Throwable e) {
            Log.w(TAG, "popup event " + what + ": " + e, e);
        }
    }

    private final Runnable ended = new Runnable() {
        @Override
        public void run() {
            send(ENDED, 0, 0);
        }
    };

    private final Runnable open = new Runnable() {
        @Override
        public void run() {
            send(OPEN, 0, 0);
        }
    };

    private Popup(Context context, BackupImageView cover, Handler.Callback events) {
        super(context);
        this.cover = cover;
        this.events = events;
        dp = getResources().getDisplayMetrics().density;
        slop = ViewConfiguration.get(context).getScaledTouchSlop();
        windows = (WindowManager) context.getSystemService(Context.WINDOW_SERVICE);
        power = (PowerManager) context.getSystemService(Context.POWER_SERVICE);
        prefs = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
        sideways = prefs.getFloat("x", sideways);
        down = prefs.getFloat("y", down);
        home = prefs.getInt("words", 1);
        pane = home;
        tallBefore = prefs.getFloat("before", 0f);
        readOrder();
        setWillNotDraw(false);
        line = new SeekLine.Line(this);
        line.free = true;
        words = new PopupPane.Words(this, dp);
        queue = new PopupPane.Queue(this, dp);
        edge.setStyle(Paint.Style.STROKE);
        edge.setStrokeWidth(Math.max(1f, dp));
        edge.setColor(0x24FFFFFF);
        pulled.setStyle(Paint.Style.STROKE);
        pulled.setStrokeWidth(2f * dp);
        stroke.setStyle(Paint.Style.STROKE);
        stroke.setStrokeCap(Paint.Cap.ROUND);
        text.setFontFeatureSettings("tnum");
        text.setTextAlign(Paint.Align.CENTER);

        lyricHost = new FrameLayout(context);
        lyricHost.setVisibility(INVISIBLE);
        addView(lyricHost, new LayoutParams(1, 1));
        addView(cover, new LayoutParams(1, 1));
        cover.setPivotX(0f);
        cover.setPivotY(0f);

        params = new WindowManager.LayoutParams(1, 1, WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_WATCH_OUTSIDE_TOUCH
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        params.gravity = Gravity.TOP | Gravity.LEFT;
        params.setTitle("Succubus popup");
        if (lastBack != 0) {
            back = lastBack;
            accent = lastAccent;
        }
        wholeScreen(params);
        standStill(params);
        toRest();
        fitCover();
    }

    // -- the window

    private int px(float value) {
        return Math.round(value * dp);
    }

    /** The window's place is counted from the screen's corner, the bars included: it may go lower than other windows. */
    static void wholeScreen(WindowManager.LayoutParams params) {
        if (Build.VERSION.SDK_INT >= 30) {
            params.flags |= WindowManager.LayoutParams.FLAG_LAYOUT_IN_SCREEN
                    | WindowManager.LayoutParams.FLAG_LAYOUT_NO_LIMITS;
            params.setFitInsetsTypes(0);
            params.layoutInDisplayCutoutMode = WindowManager.LayoutParams.LAYOUT_IN_DISPLAY_CUTOUT_MODE_ALWAYS;
        }
    }

    /**
     * Where the card may be: under the status bar and the camera, beside the three buttons of the navigation, but over
     * the gesture line at the bottom, which lets touches through.
     */
    private void readArea() {
        if (Build.VERSION.SDK_INT >= 30) {
            WindowMetrics metrics = windows.getMaximumWindowMetrics();
            WindowInsets all = metrics.getWindowInsets();
            Insets bars = Insets.max(all.getInsetsIgnoringVisibility(WindowInsets.Type.statusBars()
                    | WindowInsets.Type.displayCutout()), all.getInsets(WindowInsets.Type.tappableElement()));
            screenWide = metrics.getBounds().width();
            screenTall = metrics.getBounds().height();
            area.set(bars.left, bars.top, screenWide - bars.right, screenTall - bars.bottom);
        } else {
            DisplayMetrics metrics = getResources().getDisplayMetrics();
            screenWide = metrics.widthPixels;
            screenTall = metrics.heightPixels;
            area.set(0, 0, screenWide, screenTall);
        }
        int margin = px(MARGIN);
        area.inset(margin, margin);
    }

    /** Its kept size and place; a third of the screen's shorter side wide until it is resized. */
    private void toRest() {
        readArea();
        float width = prefs.getFloat("wide", 0f) * dp;
        float height = prefs.getFloat("tall", 0f) * dp;
        wide = between(width > 0f ? width : Math.min(screenWide, screenTall) / 3f, MIN_WIDE * dp, area.width());
        tall = between(height > 0f ? height : 2f * HEIGHT * dp, MIN_TALL * dp, area.height());
        if (!prefs.contains("words")) {  // the lyrics are there from the first time
            if (tall < WORDS_TALL * dp) {
                tallBefore = tall / dp;
                tall = Math.min(WORDS_TALL * dp, area.height());
            }
            prefs.edit().putInt("words", 1).putFloat("tall", tall / dp).putFloat("before", tallBefore).apply();
        }
        low = prefs.getFloat("low", 0f);
        offX = 0f;
        offY = 0f;
        tucked = 0;
        dropHandle();
        if (away) {
            away = false;
            pane = home;
            fitWords(300);
        }
        place();
        cardX = area.left + sideways * sideRoom();
        cardY = area.top + down * downRoom();
        placeWindow();
    }

    static float between(float value, float low, float high) {
        return Math.max(low, Math.min(high, value));
    }

    private float sideRoom() {
        return Math.max(1f, area.width() - wide);
    }

    /** How far down it may rest. In focus it may not fit there: it grows up then. */
    private float downRoom() {
        return Math.max(1f, area.height() - rests[HIGH] * dp);
    }

    /** The top of a card this tall. */
    private float topAt(float height) {
        // in the middle of the screen's side it grows both ways from there
        float y = down == 0.5f ? cardY + (rests[HIGH] * dp - height) / 2f : cardY;
        return Math.max(area.top, Math.min(y, area.bottom - height));
    }

    private float top() {
        return topAt(at[HIGH] * dp) + offY;
    }

    private float left() {
        return cardX + offX;
    }

    private float cardHeight() {
        return at[HIGH] * dp;
    }

    /** Where it is, or will be once it has grown into focus. */
    RectF card() {
        float height = focused ? tall : cardHeight();
        float top = topAt(height) + offY;
        return new RectF(left(), top, left() + wide, top + height);
    }

    Rect area() {
        return area;
    }

    /** The window around the card, as large as the moment needs. */
    private void placeWindow() {
        place();
        if (stage) {
            params.x = 0;
            params.y = 0;
            params.width = screenWide;
            params.height = screenTall;
        } else {
            float rim = opened ? EDGE_OUT * dp : 0f;
            float height = opened ? tall : rests[HIGH] * dp;
            float top = topAt(height) + offY;
            if (spanHigh > 0f) {
                top = spanTop;
                height = spanHigh;
            }
            params.x = Math.round(left() - rim);
            params.y = Math.round(top - rim);
            params.width = Math.round(left() + wide + rim) - params.x;
            params.height = Math.round(top + height + rim) - params.y;
        }
        update();
        placeCover();
        invalidate();
    }

    /** The picture is laid out at its largest size and only scaled down from it. */
    private void fitCover() {
        place();
        int size = Math.round(Math.max(shownFull[COVER_S], shownRest[COVER_S]) * dp);
        size = Math.max(size, Math.round(Math.max(fulls[COVER_S], rests[COVER_S]) * dp));
        LayoutParams place = (LayoutParams) cover.getLayoutParams();
        if (place.width != size) {
            place.width = size;
            place.height = size;
            cover.setLayoutParams(place);
        }
        cover.setRoundRadius(Math.round(size * between(opt("cover_round", 25), 0, 50) / 100f));
        placeCover();
    }

    /**
     * The system slides a window to its new place on its own. Here the window moves only to keep the card where it
     * is (the rim, the resizing), so the slide would throw the card aside for a moment.
     */
    static void standStill(WindowManager.LayoutParams params) {
        try {
            if (Build.VERSION.SDK_INT >= 34) {
                WindowManager.LayoutParams.class.getMethod("setCanPlayMoveAnimation", boolean.class).invoke(params, false);
            } else {
                java.lang.reflect.Field flags = WindowManager.LayoutParams.class.getField("privateFlags");
                flags.setInt(params, flags.getInt(params) | 0x40);  // PRIVATE_FLAG_NO_MOVE_ANIMATION
            }
        } catch (Throwable e) {
            Log.w(TAG, "popup: the window will slide: " + e);
        }
    }

    private void update() {
        if (!closed && isAttachedToWindow()) {
            windows.updateViewLayout(this, params);
            if (Build.VERSION.SDK_INT >= 29) {
                // it stands at the screen's edge: without this a pull on that edge is the system's "back"
                setSystemGestureExclusionRects(stage ? Collections.<Rect>emptyList() : mine());
            }
        }
    }

    /** Where a pull is the card's own. The system gives an edge of the screen 200 dp in all: a taller card has only its
     *  corners and its seek bar there. */
    private List<Rect> mine() {
        int width = params.width;
        int height = params.height;
        if (tucked != 0 && height > 196f * dp) {
            exclude.set(0, height / 2 - px(98f), width, height / 2 + px(98f));
            return Collections.singletonList(exclude);
        }
        if (height <= 196f * dp) {
            exclude.set(0, 0, width, height);
            return Collections.singletonList(exclude);
        }
        int in = px((opened ? EDGE_OUT : 0f) + CORNER + 4f);
        ArrayList<Rect> all = new ArrayList<>();
        all.add(new Rect(0, 0, width, in));
        all.add(new Rect(0, height - in, width, height));
        if (opened) {
            int line = px(EDGE_OUT + fulls[BAR_Y]);
            all.add(new Rect(0, line - px(20f), width, line + px(20f)));
        }
        return all;
    }

    private void enter() {
        if (opt("from_w", 0) > 0) {
            post(tick);
            born();
            return;
        }
        setAlpha(0f);
        setScaleX(0.85f);
        setScaleY(0.85f);
        animate().alpha(1f).scaleX(1f).scaleY(1f).setDuration(220)
                .setInterpolator(new DecelerateInterpolator(1.8f)).start();
        // it comes in focus, what it can do is seen at once; the window is already laid out by then
        post(new Runnable() {
            @Override
            public void run() {
                setFocus(true);
            }
        });
        post(tick);
    }

    /**
     * It comes out of the mini player (BroNik 2026-12-18): the card begins as large as that one and where it stands
     * ("from_...", px of the screen), and shrinks on its way to its own place; near the end it takes the focus.
     */
    private void born() {
        final float fromX = opt("from_x", 0);
        final float fromY = opt("from_y", 0);
        final float fromWide = opt("from_w", 0);
        final float fromTall = opt("from_h", 0) / dp;
        option("from_w", 0);
        final float toWide = wide;
        final float toLow = low;
        final float toTall = rests[HIGH];
        final float toX = cardX;
        final float toY = topAt(toTall * dp);
        stage = true;
        birth = ValueAnimator.ofFloat(1f, 0f);
        birth.setDuration(380);
        birth.setInterpolator(new PathInterpolator(0.3f, 0f, 0.1f, 1f));
        java.util.function.BiConsumer<Float, Boolean> at = (t, over) -> {
            wide = over ? toWide : toWide + (fromWide - toWide) * t;
            low = over ? toLow : toTall + (fromTall - toTall) * t;
            place();
            // up to the rest's size only: the focus, once it comes, grows from the place itself
            offX = over ? 0f : toX + (fromX - toX) * t - cardX;
            offY = over ? 0f : (toY + (fromY - toY) * t - toY);
            if (!focused && t < 0.12f) {
                setFocus(true);
            }
            if (over) {
                birth = null;
                stage = false;
                fitCover();
                placeWindow();
            } else {
                placeCover();
                invalidate();
            }
        };
        birth.addUpdateListener(a -> at.accept((Float) a.getAnimatedValue(), a.getAnimatedFraction() >= 1f));
        at.accept(1f, false);
        fitCover();
        unborn = 3;  // the first frames are long ones, the way would be over before they are seen
    }

    private void leave(Runnable after) {
        if (closed) {
            return;
        }
        closed = true;
        animate().alpha(0f).scaleX(0.7f).scaleY(0.7f).setDuration(150).withEndAction(new Runnable() {
            @Override
            public void run() {
                detach();
            }
        }).start();
        if (after != null) {
            after.run();
        }
    }

    private void detach() {
        if (active == this) {
            active = null;
        }
        removeCallbacks(tick);
        removeCallbacks(rest);
        removeCallbacks(hold);
        removeCallbacks(restFrame);
        removeCallbacks(slideIn);
        for (ValueAnimator animator : new ValueAnimator[]{recolor, focusing, moving, catching, growing, morphing,
                sliding, birth}) {
            if (animator != null) {
                animator.cancel();
            }
        }
        if (fold != null) {
            fold.cancel();
        }
        removeCallbacks(fitting);
        dropHandle();
        listen(false);
        endCarry(false);
        if (SystemClock.uptimeMillis() - Frame.shownAt > 500) {
            SeekLine.Line.pulseShown = false;  // not an open player's
        }
        dropCross();
        if (menu != null) {
            menu.close();
        }
        try {
            if (getParent() != null) {
                windows.removeViewImmediate(this);
            }
        } catch (Throwable e) {
            Log.w(TAG, "popup: not removed: " + e);
        }
    }

    @Override
    protected void onConfigurationChanged(Configuration config) {
        super.onConfigurationChanged(config);
        if (birth != null) {
            birth.end();
        }
        for (ValueAnimator animator : new ValueAnimator[]{moving, catching, growing}) {
            if (animator != null) {
                animator.cancel();
            }
        }
        if (fold != null) {
            fold.end();
        }
        lagWide = 0f;
        lagTall = 0f;
        stage = false;
        gesture = NONE;
        dropCross();
        endCarry(false);
        if (menu != null) {
            menu.close();
        }
        post(new Runnable() {
            @Override
            public void run() {
                if (!closed) {
                    toRest();
                    fitCover();
                }
            }
        });
    }

    // -- the views by size

    /** Works out where everything is now: the view for the size, on the way from the one before it, at this focus. */
    private void place() {
        float w = wide / dp;
        float h = tall / dp;
        int was = view;
        int wasRest = restView;
        boolean hadPane = paneFits;
        int hadExtras = fulls[EXTRA_A] > 0f ? extra.size() : 0;
        pickExtras(w);
        int now = layFull(fulls, w, h);
        restView = layRest(rests, fulls, w, h);
        view = now;
        if (was != -1 && (was != now || wasRest != restView || hadPane != paneFits || hadExtras != (fulls[EXTRA_A] > 0f ? extra.size() : 0))) {
            System.arraycopy(shownFull, 0, oldFull, 0, SPOTS);
            System.arraycopy(shownRest, 0, oldRest, 0, SPOTS);
            oldWide = w;
            startMorph();
        }
        // the card may change its width on the way to the new view: the buttons stay by its right edge
        oldFull[BUTTON_X] += w - oldWide;
        oldRest[BUTTON_X] += w - oldWide;
        oldWide = w;
        for (int i = 0; i < SPOTS; i++) {
            shownFull[i] = fulls[i] + (oldFull[i] - fulls[i]) * morph;
            shownRest[i] = rests[i] + (oldRest[i] - rests[i]) * morph;
        }
        shownFull[HIGH] = fulls[HIGH];
        shownRest[HIGH] = rests[HIGH];
        for (int i = 0; i < SPOTS; i++) {
            at[i] = shownRest[i] + (shownFull[i] - shownRest[i]) * focus;
        }
        at[BUTTON_X] = Math.min(at[BUTTON_X], w - at[BUTTON_STEP] * at[SKIP_A] - PLAY * at[BUTTON_S] * 0.45f);
    }

    private void startMorph() {
        if (morphing != null) {
            morphing.cancel();
        }
        if (!isAttachedToWindow()) {
            morph = 0f;
            return;
        }
        morph = 1f;
        morphing = ValueAnimator.ofFloat(1f, 0f);
        morphing.setDuration(200);
        morphing.setInterpolator(new DecelerateInterpolator(1.6f));
        morphing.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                morph = (Float) animator.getAnimatedValue();
                placeCover();
                invalidate();
            }
        });
        morphing.start();
    }

    /** The small buttons of the card that fit its width; the one that opens the menu is never left out. */
    private void pickExtras(float w) {
        int room = Math.max(1, (int) ((w - 12f) / 31f));
        extra.clear();
        for (int i = 0; i < row.size() && extra.size() < room; i++) {
            extra.add(row.get(i));
        }
        if (row.contains("menu") && !extra.contains("menu")) {
            extra.set(extra.size() - 1, "menu");
        }
    }

    /** The small buttons in a line from here, this wide. */
    private void spread(float[] o, float from, float room, float most) {
        int count = Math.max(1, extra.size());
        o[EXTRA_STEP] = Math.min(room / count, most);
        o[EXTRA_X] = from + room / 2f - o[EXTRA_STEP] * (count - 1) / 2f;
    }

    /**
     * The cover, the name, the main buttons and (more) the small ones under them in the card's upper `foot` dp. The same
     * for both states, so what has room in both does not change its size on the way. The views: 0 the buttons alone,
     * 1 the name with the buttons under it beside the cover, 2 a large cover over them, 3 wide: one row, 4 wide: a large
     * cover with the rest beside it, 5 the cover with the name, the buttons under both.
     */
    private int stand(float[] o, float w, float foot, boolean more, boolean bare, boolean door) {
        int found = stand(o, w, foot, more);
        boolean beside = found == 0 || bare && found == 1;  // a place of its own at the end of the row
        if (door && beside) {
            found = stand(o, w - DOOR, foot, more);
            spread(o, 6f, w - 12f, 44f);
        }
        int made = dress(o, beside && door ? w - DOOR : w, foot, bare, found);
        o[DOOR_A] = door ? 1f : 0f;
        o[DOOR_X] = w - 17f;
        o[DOOR_Y] = 17f;
        if (!door) {
            return made;
        }
        if (beside) {
            o[DOOR_Y] = foot - (more ? EXTRAS : 0f) < 84f ? o[BUTTON_Y] : 17f;
        } else if (found == 3) {
            o[DOOR_Y] = o[BUTTON_Y];
            if (!bare) {
                o[BUTTON_STEP] = 37f;
                o[BUTTON_X] = w - DOOR - 8f - 55f;
                o[TITLE_W] = o[BUTTON_X] - 55f - 4f - o[TITLE_X];
            } else {
                o[BUTTON_X] -= DOOR;
                o[TITLE_W] -= DOOR;
            }
        } else if (found != 2) {  // beside the name; over a large cover it stands on the cover itself
            o[TITLE_W] -= DOOR - PAD;
            o[DOOR_Y] = Math.max(17f, Math.min(o[TITLE_Y], 24f));
        }
        return made;
    }

    /** bare: the play button alone, without the previous and the next one. */
    private int dress(float[] o, float w, float foot, boolean bare, int found) {
        o[SKIP_A] = bare ? 0f : 1f;
        if (!bare) {
            return found;
        }
        float half = PLAY * o[BUTTON_S] / 2f;
        if (found == 0 || found == 1 || found == 3) {
            // the play button alone at the right, the name between it and the cover
            float s = found == 1 ? between(Math.min(foot / 62f, w / 170f), 0.8f, 1.15f) : o[BUTTON_S];
            float middle = found == 1 ? o[COVER_Y] : o[BUTTON_Y];
            half = PLAY * s / 2f;
            o[BUTTON_S] = s;
            o[BUTTON_STEP] = PLAY * s * 1.05f;
            o[BUTTON_X] = w - Math.max(6f, Math.min(PAD, middle - half)) - half;
            o[BUTTON_Y] = middle;
            o[TITLE_W] = o[BUTTON_X] - half - 6f - o[TITLE_X];
            float lacks = Math.min(60f - o[TITLE_W], o[COVER_S] - 44f);
            if (lacks > 0f) {  // a name cut after three letters is worse than a smaller cover
                o[COVER_S] -= lacks;
                o[TITLE_X] -= lacks;
                o[TITLE_W] += lacks;
            }
            o[TITLE_Y] = middle;
            o[TITLE_A] = o[TITLE_W] > 30f && foot >= 36f ? 1f : 0f;
            o[TITLE_S] = found == 0 ? between(foot / 44f, 0.85f, 1f) : 1f;
        }
        return found + 10;
    }

    private int stand(float[] o, float w, float foot, boolean more) {
        float free = foot - (more ? EXTRAS : 0f);
        float middle = free / 2f;
        o[EXTRA_A] = more ? 1f : 0f;
        o[EXTRA_Y] = foot - 17f;
        spread(o, 6f, w - 12f, 44f);
        o[TITLE_A] = 1f;
        o[TITLE_C] = 0f;
        o[TITLE_S] = 1f;
        o[BUTTON_S] = 1f;
        if (w >= 280f && (free < 180f || foot < w * 0.65f)) {
            if (foot >= 110f) {
                float size = Math.min(foot - 14f, w * 0.4f);
                float from = 8f + size + 10f;
                float room = w - from - PAD;
                float names = NAMES * 1.1f;
                float small = more ? 26f : 0f;
                float s = between((foot - 2f * PAD - names - small - (more ? 14f : 8f)) / PLAY, 0.7f, 1.15f);
                float rows = names + PLAY * s + small;
                float gap = between((foot - 2f * PAD - rows) / (more ? 2f : 1f), 4f, 14f);
                float first = (foot - rows - gap * (more ? 2f : 1f)) / 2f + 1f;
                o[COVER_X] = 8f;
                o[COVER_S] = size;
                o[COVER_Y] = 1f + foot / 2f;
                o[TITLE_X] = from;
                o[TITLE_W] = room;
                o[TITLE_S] = 1.1f;
                o[TITLE_Y] = first + names / 2f;
                o[BUTTON_X] = from + room / 2f;
                o[BUTTON_Y] = first + names + gap + PLAY * s / 2f;
                o[BUTTON_STEP] = Math.min(room / 3f, 56f);
                o[BUTTON_S] = s;
                spread(o, from, room, 38f);
                o[EXTRA_Y] = more ? first + rows + 2f * gap - small / 2f : foot - 17f;
                return 4;
            }
            float size = between(free - 12f, 30f, 60f);
            o[COVER_X] = 8f;
            o[COVER_S] = size;
            o[COVER_Y] = middle + 1f;
            o[BUTTON_STEP] = 42f;
            o[BUTTON_X] = w - 8f - 63f;
            o[BUTTON_Y] = middle + 1f;
            o[TITLE_X] = 8f + size + 9f;
            o[TITLE_W] = o[BUTTON_X] - 63f - 4f - o[TITLE_X];
            o[TITLE_Y] = middle + 1f;
            return 3;
        }
        if (free < TILE) {
            float s = between(Math.min(free / 48f, w / 136f), 0.7f, 1.35f);
            o[COVER_X] = 6f * s;
            o[COVER_S] = 36f * s;
            o[COVER_Y] = middle;
            buttonsBeside(o, w, s, 64f * s);
            o[BUTTON_Y] = middle;
            o[TITLE_X] = o[COVER_X] + o[COVER_S] + 8f;
            o[TITLE_W] = w - o[TITLE_X] - 8f;
            o[TITLE_Y] = Math.max(8f, middle - 16f);
            o[TITLE_A] = 0f;
            return 0;
        }
        float s = between(w / 175f, 0.85f, 1.25f);
        if (free >= 180f) {
            float button = Math.min(s, 1.15f);
            float bottom = free - PAD - PLAY * button;  // where the buttons begin
            float size = Math.min(w - 20f, bottom - 8f - NAMES - 8f - 10f);
            float spare = Math.max(0f, bottom - 8f - NAMES - 8f - 10f - size);
            o[COVER_S] = size;
            o[COVER_X] = (w - size) / 2f;
            o[COVER_Y] = 10f + spare * 0.3f + size / 2f;
            o[TITLE_X] = PAD;
            o[TITLE_W] = w - 2f * PAD;
            o[TITLE_C] = 1f;
            o[TITLE_Y] = 10f + spare * 0.65f + size + 8f + NAMES / 2f;
            o[BUTTON_S] = button;
            o[BUTTON_X] = w / 2f;
            o[BUTTON_STEP] = Math.min((w - 2f * PAD) / 3f, 56f * s);
            o[BUTTON_Y] = bottom + PLAY * button / 2f;
            return 2;
        }
        if (free >= Math.max(124f, w * 0.42f + 62f)) {
            float button = Math.min(s, 1.15f);
            float size = Math.min(free - 8f - 10f - PLAY * button - PAD, w * 0.42f);
            o[COVER_X] = 8f;
            o[COVER_S] = size;
            o[COVER_Y] = 8f + size / 2f;
            o[TITLE_X] = 8f + size + 9f;
            o[TITLE_W] = w - o[TITLE_X] - PAD;
            o[TITLE_Y] = o[COVER_Y];
            o[BUTTON_S] = button;
            o[BUTTON_X] = w / 2f;
            o[BUTTON_STEP] = Math.min((w - 2f * PAD) / 3f, 56f * s);
            o[BUTTON_Y] = (8f + size + free) / 2f;
            return 5;
        }
        float size = Math.min(free - 13f, w * 0.35f);
        float left = 7.5f + size + PAD;
        float room = w - left - PAD;
        float step = Math.min(room / 3f, 50f);
        float button = between(Math.min(step / PLAY, (free - 2f * PAD - NAMES - 3f) / PLAY), 0.6f, 1.1f);
        float gap = between(free - 2f * PAD - NAMES - PLAY * button, 3f, 10f);
        float first = (free - NAMES - gap - PLAY * button) / 2f + 1f;
        o[COVER_X] = 7.5f;
        o[COVER_S] = size;
        o[COVER_Y] = middle + 1f;
        o[TITLE_X] = left;
        o[TITLE_W] = room;
        o[TITLE_Y] = first + NAMES / 2f;
        o[BUTTON_STEP] = step;
        o[BUTTON_S] = button;
        o[BUTTON_X] = left + room / 2f;
        o[BUTTON_Y] = first + NAMES + gap + PLAY * button / 2f;
        return 1;
    }

    /**
     * The card in focus. The lyrics or the queue stand under the seek bar and take all the height the rest leaves
     * (paneFits); the small buttons stand wherever there is room.
     */
    private int layFull(float[] o, float w, float h) {
        boolean any = !extra.isEmpty() || carry != null;  // a button on its way needs a place to go to
        boolean broad = w >= 280f;
        boolean more = false;
        float b = between(w / 156f, 0.85f, 1.15f);  // the seek bar's part is SEEK_PART of these
        float foot = h;
        paneFits = false;
        head = broad ? 56f : between(w * 0.44f, 78f, 92f);
        if (folding) {
            more = foldMore;
            head = foldHead;
            foot = head + (more ? EXTRAS : 0f);
            paneFits = true;
        } else if (pane != 0) {
            more = any && h - head - EXTRAS - SEEK_PART * b >= READ;
            if (!more) {
                head = between(h - SEEK_PART * b - READ, broad ? 54f : TILE, head);
            }
            foot = head + (more ? EXTRAS : 0f);
            paneFits = h - foot - SEEK_PART * b >= READ - 2f;
        }
        if (!paneFits) {
            b = between(Math.min(h / 96f, w / 156f), 0.85f, 1.4f);
            foot = h - SEEK_PART * b;
            more = any && foot - EXTRAS >= (broad ? 50f : TILE);
        }
        float body = foot + SEEK_PART * b;
        // in focus the skips go only where the name has to share a narrow card with them
        int found = stand(o, w, foot, more, opt("skips", 0) == 2 && w < 200f && foot - (more ? EXTRAS : 0f) < 124f, true);
        o[HIGH] = h;
        o[BAR_S] = b;
        o[BAR_Y] = body - SEEK_UP * b;
        o[BAR_ENDS] = 36f * b;
        o[PANE_T] = body + 1f;
        o[PANE_A] = folding ? foldSeen : paneFits ? 1f : 0f;
        o[PANE_H] = paneFits ? Math.max(0f, h - 8f - o[PANE_T]) : 0f;
        return found;
    }

    /** The three buttons at the right of the cover, together in the middle of what it leaves. */
    private static void buttonsBeside(float[] o, float w, float s, float most) {
        float room = w - o[COVER_X] - o[COVER_S] - 6f;
        float step = Math.min(room / 3f, most);
        o[BUTTON_STEP] = step;
        o[BUTTON_S] = s;
        o[BUTTON_X] = o[COVER_X] + o[COVER_S] + 2f + room / 2f;
    }

    /** The card at rest: the height it was given there, or half of its own, with the lyrics or the queue in sight. */
    private int layRest(float[] o, float[] full, float w, float h) {
        boolean open = paneFits && opt("rest_pane", 1) != 0;
        float high = low > 0f ? between(low, MIN_LOW, h)
                : open ? Math.min(h, Math.max(h / 2f, head + 62f)) : between(h / 2f, MIN_LOW - 8f, 86f);
        open = folding ? foldOpen : open && high >= 98f;
        boolean line = opt("rest_seek", -1) >= 0;  // a seek bar at rest takes more room than the hairline at the edge
        if (line && !open && low <= 0f) {
            high = Math.min(h, high + REST_LINE);
        }
        float strip = open ? folding ? foldStrip : between(high - 54f, 46f, head) : line ? high - 2f - REST_LINE : high - 2f;
        // at rest the way into the player is there only when it takes nothing from the name and the buttons
        boolean door = strip >= 62f && w >= (strip >= 180f ? 150f : 190f) || w >= 330f;
        int found = stand(o, w, strip, false, opt("skips", 0) != 0, door);
        o[HIGH] = high;
        o[EXTRA_X] = full[EXTRA_X];
        o[EXTRA_STEP] = full[EXTRA_STEP];
        o[EXTRA_Y] = high - 8f;
        o[PANE_T] = open ? strip + 5f : Math.min(full[PANE_T], high);
        o[PANE_A] = open ? folding ? foldSeen : 1f : 0f;
        o[PANE_H] = open ? Math.max(0f, high - strip - (line ? 14f : 10f)) : 0f;
        o[BAR_S] = full[BAR_S];
        o[BAR_Y] = high - REST_UP;
        o[BAR_ENDS] = 0f;
        return found;
    }

    // -- the lyrics and the queue

    /** The lyrics (1) there or away, or the queue (2) in their place; the card grows for what finds no room, and back. */
    void togglePane(int kind) {
        if (fold != null) {
            fold.end();
        }
        float seen = tall;
        boolean without = away;
        if (away) {  // from here on as if the lyrics stood there, and it is that size
            away = false;
            pane = home;
            tall = keptTall * dp;
            low = keptLow;
        }
        place();
        boolean there = pane == kind && paneFits;
        float back = 0f;
        if (pane == 2 && (there || kind == 1) && queueBefore > 0f) {
            back = queueBefore;
            queueBefore = 0f;
        }
        if (kind == 1) {
            home = there ? 0 : 1;
        }
        pane = there || kind == 1 ? home : kind;
        if (pane == 0 && tallBefore > 0f) {
            back = tallBefore;
            tallBefore = 0f;
        }
        float high = tall;
        tall = back > 0f ? back * dp : tall;
        place();
        float born = (pane == 2 ? QUEUE_TALL : WORDS_TALL) * dp;
        float to = pane != 0 && (!paneFits || pane == 2) ? Math.max(tall, born) : tall;
        if (to > tall) {
            if (pane == 2) {
                queueBefore = tall / dp;
            } else {
                tallBefore = tall / dp;
            }
        }
        tall = without ? seen : high;
        place();
        prefs.edit().putInt("words", home).putFloat("before", tallBefore).apply();
        fitWords(kind == 2 ? 400 : 1500);  // the song may have no text: asked for, it says so first
        if (to != tall) {
            grow(to);
        } else if (!stage) {
            placeWindow();
        }
        fitCover();
        soon();
    }

    boolean paneShown(int kind) {
        return pane == kind && paneFits || kind == 1 && away;
    }

    // -- a song without a text (P-185)

    /** The playing song has a text (or not): known only once the search for it is over, until then the card stays. */
    public static void wordless(boolean gone) {
        if (active != null) {
            active.noWords = gone;
            active.fitWords(0);
        }
    }

    private final Runnable fitting = new Runnable() {
        @Override
        public void run() {
            fitWords();
        }
    };

    private void fitWords(long later) {
        removeCallbacks(fitting);
        postDelayed(fitting, later);
    }

    /** The lyrics' room is given back while the song has none, and taken again, at the size the listener gave it. */
    private void fitWords() {
        if (closed || (noWords ? away || pane != 1 : !away)) {
            return;
        }
        if (gesture != NONE || stage || birth != null && birth.isRunning() || fold != null && fold.isRunning()
                || moving != null && moving.isRunning() || focusing != null && focusing.isRunning()) {
            fitWords(300);
            return;
        }
        place();
        if (noWords && !paneFits) {
            return;  // it has no room for them anyway
        }
        final boolean goes = noWords;
        final float fromTall = tall / dp;
        final float fromLow = rests[HIGH];
        final float fromY = cardY;
        final float toTall;
        final float endLow;
        float w = wide / dp;
        float[] full = new float[SPOTS];
        float[] rest = new float[SPOTS];
        if (goes) {
            foldMore = fulls[EXTRA_A] > 0f;
            foldHead = head;
            foldOpen = rests[PANE_A] > 0f;
            foldStrip = rests[PANE_T] - 5f;
            keptTall = fromTall;
            keptLow = low;
            toTall = Math.max(MIN_TALL, Math.min(fromTall, tallBefore > 0f ? tallBefore : fulls[PANE_T] - 1f));
            endLow = low <= 0f ? 0f : foldOpen ? Math.min(low, foldStrip + 2f) : Math.min(low, toTall);
            pane = 0;
        } else {
            toTall = Math.max(fromTall, keptTall);
            endLow = keptLow;
            pane = 1;
        }
        float nowLow = low;
        low = endLow;
        layFull(full, w, toTall);
        layRest(rest, full, w, toTall);
        if (!goes) {
            if (!paneFits) {  // resized meanwhile: no room for them
                away = false;
                tall = toTall * dp;
                fold = null;
                placeWindow();
                fitCover();
                keepSize();
                return;
            }
            foldMore = full[EXTRA_A] > 0f;
            foldHead = head;
            foldOpen = rest[PANE_A] > 0f;
            foldStrip = rest[PANE_T] - 5f;
        }
        final float toLow = rest[HIGH];
        final float toY = area.top + down * Math.max(1f, area.height() - toLow * dp);
        low = nowLow;
        pane = 1;
        away = goes;
        folding = true;
        // the window takes both ends of the way in at once: at rest it must not cover the rest of the screen
        float one = opened ? fromTall : fromLow;
        float two = opened ? toTall : toLow;
        float a = topOf(fromY, fromLow * dp, one * dp);
        float b = topOf(toY, toLow * dp, two * dp);
        spanTop = Math.min(a, b);
        spanHigh = Math.max(a + one * dp, b + two * dp) - spanTop;
        fold = ValueAnimator.ofFloat(0f, 1f);
        fold.setDuration(380);
        fold.setInterpolator(new DecelerateInterpolator(1.8f));
        fold.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                float t = (Float) animator.getAnimatedValue();
                // the lines grow small in a low pane: they are gone before it is, and come once it is nearly whole
                foldSeen = goes ? Math.max(0f, 1f - 3f * t) : Math.max(0f, (t - 0.6f) / 0.4f);
                tall = (fromTall + (toTall - fromTall) * t) * dp;
                low = fromLow + (toLow - fromLow) * t;
                cardY = fromY + (toY - fromY) * t;
                placeCover();
                invalidate();
            }
        });
        fold.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animator) {
                fold = null;
                folding = false;
                spanHigh = 0f;
                if (closed) {
                    return;
                }
                pane = goes ? 0 : 1;
                tall = toTall * dp;
                low = endLow;
                place();
                cardY = area.top + down * downRoom();
                placeWindow();
                fitCover();
                keepSize();
                soon();
                if (noWords != away) {
                    fitWords(100);  // the next song came meanwhile
                }
            }
        });
        placeWindow();
        fold.start();
    }

    /** topAt for another place and height at rest. */
    private float topOf(float y, float restHigh, float height) {
        if (down == 0.5f) {
            y += (restHigh - height) / 2f;
        }
        return Math.max(area.top, Math.min(y, area.bottom - height));
    }

    private void grow(float target) {
        if (growing != null) {
            growing.cancel();
        }
        final float from = tall;
        final float to = between(target, MIN_TALL * dp, area.height());
        stage = true;
        placeWindow();
        growing = ValueAnimator.ofFloat(0f, 1f);
        growing.setDuration(260);
        growing.setInterpolator(new DecelerateInterpolator(1.8f));
        growing.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                tall = from + (to - from) * (Float) animator.getAnimatedValue();
                placeCover();
                invalidate();
            }
        });
        growing.addListener(new AnimatorListenerAdapter() {
            @Override
            public void onAnimationEnd(Animator animator) {
                if (closed) {
                    return;
                }
                tall = to;
                stage = false;
                keepSize();
                placeWindow();
                fitCover();
            }
        });
        growing.start();
    }

    /** The queue's height is not kept: the card comes back without it. */
    private void keepSize() {
        prefs.edit().putFloat("wide", wide / dp)
                .putFloat("tall", away ? keptTall : queueBefore > 0f ? queueBefore : tall / dp)
                .putFloat("before", tallBefore).putFloat("low", away ? keptLow : low).apply();
    }

    /** What the pane shows is asked for once, when the pane is there. */
    private void feed() {
        if ((pane == 1 && paneFits || away) && words.wants()) {  // away: this song may have them
            words.looking();
            send(WANT_LYRICS, 0, 0);
        } else if (pane == 2 && paneFits && !queueAsked) {
            queueAsked = true;
            send(WANT_QUEUE, 0, 0);
        }
    }

    private void soon() {
        removeCallbacks(tick);
        post(tick);
        invalidate();
    }

    MessageObject song() {
        return MediaController.getInstance().getPlayingMessageObject();
    }

    /** Where the song is now: between two looks at it the clock goes on by itself. */
    long songMs() {
        long now = SystemClock.uptimeMillis();
        return paused ? clockMs : clockMs + (long) ((now - clockAt) * (double) clockSpeed);
    }

    private void setClock(long ms, boolean stands, boolean leap) {
        long went = songMs();
        // the player tells its place in steps: a small difference is taken in slowly, the words do not jerk
        boolean near = !leap && !stands && !paused && Math.abs(ms - went) < 260;
        clockMs = near ? went + (ms - went) / 8 : ms;
        clockAt = SystemClock.uptimeMillis();
        clockSpeed = Math.max(0.1f, MediaController.getInstance().getPlaybackSpeed(true));
    }

    /** At rest, over other apps, the words are lit in fewer steps. */
    void again() {
        if (focused) {
            postInvalidateOnAnimation();
        } else {
            restFrame();
        }
    }

    /** The card and LyricFy's lines in it in one frame: by timers of their own the screen was drawn twice as often. */
    private void frameAtRest() {
        invalidate();
        View lines = lyricLive ? lyricHost.getChildAt(0) : null;
        if (lines != null) {
            lines.invalidate();
        }
    }

    /** The next frame at rest. One timer: with postInvalidateDelayed every other redraw started one more of its own. */
    private void restFrame() {
        removeCallbacks(restFrame);
        postDelayed(restFrame, REST_FRAME_MS);
    }

    boolean stands() {
        return paused;
    }

    void seekMs(long ms) {
        MessageObject song = song();
        if (song != null && length > 0) {
            float part = between((float) (ms / 1000.0 / length), 0f, 1f);
            MediaController.getInstance().seekToProgress(song, part);
            progress = part;
            soon();
        }
    }

    // -- the song

    /** Reads what plays now; returns how soon to look again. */
    private long read() {
        MediaController controller = MediaController.getInstance();
        MessageObject song = controller.getPlayingMessageObject();
        long now = SystemClock.uptimeMillis();
        long wait = 500;
        if (song == null) {
            if (songGone == 0) {
                songGone = now;
            } else if (now - songGone > GONE_MS) {
                leave(ended);
            }
            return wait;
        }
        songGone = 0;
        boolean isMusic = song.isMusic();
        if (isMusic != music) {
            music = isMusic;  // a voice message plays meanwhile: the card waits unseen
            showAll();
        }
        if (!music) {
            return wait;
        }
        long id = song.getId() * 31L + song.getDialogId();
        boolean leap = id != songId;
        if (leap) {
            songId = id;
            words.forget();
            noWords &= away;  // of this song it is not known yet; the card as it is waits for the answer
            lyricLive = false;
            placeLyrics();
            queueAsked = false;  // the list may be another one; where it stands is found again
            invalidate();
        }
        if (lyricLive && lyricHost.getChildCount() == 0) {  // LyricFy was turned off meanwhile: the card's own lines
            lyricLive = false;
            placeLyrics();
            words.forget();
        }
        feed();
        boolean stands = controller.isMessagePaused();
        float place = gesture == SEEK ? seekTo : Math.max(0f, Math.min(1f, song.audioProgress));
        length = song.getDuration();
        setClock((long) (length * 1000.0 * place), stands, leap || gesture == SEEK);
        String from = clock(length * place);
        String to = opt("time_left", 0) != 0 ? "-" + clock(length - Math.floor(length * place)) : clock(length);
        String times = from + " / " + to;
        if (stands != paused || Math.abs(place - progress) * wide > 0.4f
                || (focus > 0f && !times.equals(shownTimes))) {
            paused = stands;
            progress = place;
            shownTimes = times;
            left = from;
            right = to;
            invalidate();
        }
        if (pane == 1 && paneFits && !lyricLive) {
            long ms = (long) (length * 1000.0 * place);
            if (words.at(ms)) {
                invalidate();
            }
            if (!stands) {  // the next line lights in its own time, not at the next look
                long left = words.next(ms);
                if (left > 0) {
                    wait = Math.max(40, (long) (left / Math.max(0.5f, controller.getPlaybackSpeed(true))));
                }
            }
        }
        readColors();
        return wait;
    }

    private static String clock(double seconds) {
        int all = (int) Math.max(0, seconds);
        String tail = (all % 60 < 10 ? ":0" : ":") + all % 60;
        int minutes = all / 60;
        if (minutes < 60) {
            return minutes + tail;
        }
        return minutes / 60 + (minutes % 60 < 10 ? ":0" : ":") + minutes % 60 + tail;
    }

    /** The card takes a dark shade of the cover's own main color, the bar a light one. */
    private void readColors() {
        ImageReceiver receiver = cover.getImageReceiver();
        Bitmap bitmap = receiver != null ? receiver.getBitmap() : null;
        if (bitmap == null || bitmap.isRecycled() || System.identityHashCode(bitmap) == colorsOf) {
            return;
        }
        colorsOf = System.identityHashCode(bitmap);
        int main = Bars.vividParts(Bars.coverPalette(bitmap))[1] | 0xFF000000;
        line.freeCover = bitmap;
        makeBehind(bitmap);
        tint(mix(main, 0xFF121214, 0.72f), mix(main, 0xFFFFFFFF, 0.45f));
    }

    private void tint(final int toBack, final int toAccent) {
        final ArgbEvaluator colors = new ArgbEvaluator();
        final int fromBack = back;
        final int fromAccent = accent;
        if (recolor != null) {
            recolor.cancel();
        }
        recolor = ValueAnimator.ofFloat(0f, 1f);
        recolor.setDuration(300);
        recolor.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                float t = (Float) animator.getAnimatedValue();
                back = lastBack = (Integer) colors.evaluate(t, fromBack, toBack);
                accent = lastAccent = (Integer) colors.evaluate(t, fromAccent, toAccent);
                invalidate();
                if (handle != null) {
                    handle.paint(mix(back, accent, 0.72f));
                }
            }
        });
        recolor.start();
    }

    /** The background from the cover ("back": 0 a plain color, 99 the cover itself, else a kind of Backdrop.make). */
    private void makeBehind(Bitmap bitmap) {
        final int wanted = ++behindWanted;
        final int kind = opt("back", 0);
        if (kind == 0) {
            behind = null;
            behindShader = null;
            return;
        }
        final float blur = opt("back_blur", 60) / 100f;
        int side = kind == 99 ? 320 : 400;
        // a copy at once: the client may drop its bitmap while the thread works
        final Bitmap small = Bitmap.createScaledBitmap(bitmap, side, side, true);
        final Bitmap own = small == bitmap ? bitmap.copy(Bitmap.Config.ARGB_8888, false) : small;
        new Thread("popup-back") {
            @Override
            public void run() {
                final Bitmap made = kind == 99 ? own : Backdrop.make(own, kind, blur, false);
                post(new Runnable() {
                    @Override
                    public void run() {
                        if (wanted == behindWanted && made != null) {
                            behind = made;
                            behindShader = new BitmapShader(made, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
                            invalidate();
                        }
                    }
                });
            }
        }.start();
    }

    /** A plain mix: ArgbEvaluator's goes through light and leaves the card too bright. */
    static int mix(int from, int to, float part) {
        int color = 0xFF;
        for (int shift = 16; shift >= 0; shift -= 8) {
            int a = from >> shift & 0xFF;
            int b = to >> shift & 0xFF;
            color = color << 8 | Math.round(a + (b - a) * part);
        }
        return color;
    }

    int back() {
        return back;
    }

    int lit(float alpha) {
        return accent & 0xFFFFFF | Math.round(255 * between(alpha, 0f, 1f)) << 24;
    }

    /** What stands on the accent color: dark on a light one. */
    private int onAccent() {
        return Color.luminance(accent) > 0.22f ? 0xFF161618 : 0xFFFFFFFF;
    }

    void plate(Canvas canvas, float left, float top, float right, float bottom, float round, float alpha) {
        box.set(left, top, right, bottom);
        fill.setColor(white(0.12f * alpha));
        canvas.drawRoundRect(box, round, round, fill);
    }

    // -- focus

    private boolean tookKeys;

    /** The card is touched: the keyboard goes. Telegram's own is asked to; another app's goes only with the focus of
     *  its window, so the card's takes that until it is left. */
    private void typing(boolean touched) {
        if (!touched ? !tookKeys : tookKeys || Keyboard.hide() || !Keyboard.shown(this)) {
            return;
        }
        tookKeys = touched;
        if (touched) {
            params.flags = params.flags & ~WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE
                    | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL;
            params.softInputMode = WindowManager.LayoutParams.SOFT_INPUT_STATE_ALWAYS_HIDDEN;
        } else {
            params.flags |= WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE;
        }
        update();
    }

    @Override
    public boolean dispatchKeyEvent(KeyEvent event) {
        if (tookKeys && event.getKeyCode() == KeyEvent.KEYCODE_BACK) {
            if (event.getAction() == KeyEvent.ACTION_UP) {
                setFocus(false);
            }
            return true;
        }
        return super.dispatchKeyEvent(event);
    }

    private void setFocus(boolean on) {
        removeCallbacks(rest);
        if (closed || !on && menu != null) {
            return;
        }
        int stays = opt("focus_ms", 4000);
        if (on && stays > 0) {
            postDelayed(rest, stays);
        }
        if (on == focused) {
            return;
        }
        focused = on;
        if (!on) {
            typing(false);
        }
        if (focusing != null) {
            focusing.cancel();
        }
        if (on) {
            opened = true;  // the window first, the card grows inside it
            if (!stage) {
                placeWindow();
            }
            send(STATES, 0, 0);
        }
        focusing = ValueAnimator.ofFloat(focus, on ? 1f : 0f);
        focusing.setDuration(on ? 240 : 200);
        focusing.setInterpolator(new DecelerateInterpolator(1.8f));
        focusing.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                focus = (Float) animator.getAnimatedValue();
                placeCover();
                invalidate();
            }
        });
        focusing.addListener(new AnimatorListenerAdapter() {
            private boolean cancelled;

            @Override
            public void onAnimationCancel(Animator animator) {
                cancelled = true;
            }

            @Override
            public void onAnimationEnd(Animator animator) {
                if (!cancelled && !focused) {
                    opened = false;  // what is under the closed part gets its touches back
                    SeekLine.Line.pulseShown = false;
                    if (!stage) {
                        placeWindow();
                    }
                }
            }
        });
        focusing.start();
        if (on) {
            soon();
        }
    }

    // -- drawing

    private void placeCover() {
        place();
        float size = at[COVER_S] * dp;
        float scale = size / Math.max(1, cover.getLayoutParams().width);
        cover.setScaleX(scale);
        cover.setScaleY(scale);
        cover.setTranslationX(left() - params.x + at[COVER_X] * dp);
        cover.setTranslationY(top() - params.y + at[COVER_Y] * dp - size / 2f);
        placeLyrics();
    }

    private boolean lyricsStand() {
        return lyricLive && pane == 1 && paneFits && at[PANE_A] > 0.02f;
    }

    /** LyricFy's lines go with the card: their width and letters stay on the way into focus, only the height grows. */
    private void placeLyrics() {
        boolean there = lyricsStand();
        if (there != (lyricHost.getVisibility() == VISIBLE)) {
            lyricHost.setVisibility(there ? VISIBLE : INVISIBLE);
        }
        if (!there) {
            return;
        }
        int width = Math.round(wide);
        int height = Math.max(1, Math.round(at[PANE_H] * dp));
        LayoutParams size = (LayoutParams) lyricHost.getLayoutParams();
        if (size.width != width || size.height != height) {
            size.width = width;
            size.height = height;
            lyricHost.setLayoutParams(size);
        }
        lyricHost.setTranslationX(Math.round(left() - params.x));
        lyricHost.setTranslationY(Math.round(top() - params.y + at[PANE_T] * dp));
        lyricHost.setAlpha(between(at[PANE_A], 0f, 1f));
        View lines = lyricHost.getChildAt(0);
        if (lines == null) {
            return;
        }
        try {
            if (lyricFitOf != lines) {
                lyricFitOf = lines;
                lyricFit = lines.getClass().getMethod("fit", float.class, boolean.class, int.class, int.class);
            }
            int rows = opt("lyric_rows", 0);
            if (lyricFit != null) {
                lyricFit.invoke(lines, rows > 0 ? fulls[PANE_H] * dp / rows : lyricSize(0), rows > 0,
                        opt("lyric_align", 0), focused ? 0 : (int) REST_FRAME_MS);
            }
        } catch (Exception e) {
            lyricFit = null;
            Log.w("SculptPlayer", "popup lyrics: " + e);
        }
    }

    /** The letters follow the size in focus and stay so at rest: nothing is laid out again on the way. */
    private float lyricSize(int rows) {
        float high = fulls[PANE_H];
        float size = rows > 0 ? high / (rows * 1.5f) : Math.min(high / 5f, (wide / dp) / 12f);
        return Math.round(between(size, rows > 0 ? 9f : 11.5f, rows > 0 ? 30f : 20f) * 2f) / 2f * dp;
    }

    @Override
    protected boolean drawChild(Canvas canvas, View child, long time) {
        if (child != lyricHost || child.getVisibility() != VISIBLE) {
            return super.drawChild(canvas, child, time);
        }
        float x = child.getTranslationX();
        float y = child.getTranslationY();
        words.at.set(x, y, x + child.getWidth(), y + child.getHeight());
        int saved = canvas.saveLayer(words.at, null);
        boolean again = super.drawChild(canvas, child, time);
        words.fade(canvas, Math.min(20f * dp, child.getHeight() / 5f), 1f, 1f);
        canvas.restoreToCount(saved);
        return again;
    }

    @Override
    protected void onDraw(Canvas canvas) {
        long now = SystemClock.uptimeMillis();
        float dt = lastFrame == 0 || now - lastFrame > 300 ? 0.016f : Math.min(0.05f, (now - lastFrame) / 1000f);
        lastFrame = now;
        if (unborn > 0) {
            unborn--;
            post(() -> {
                if (unborn > 0) {
                    placeWindow();  // the whole screen: not heard before the window was attached
                } else if (birth != null && !birth.isStarted()) {
                    birth.start();
                }
            });
        }
        float width = wide;
        float height = cardHeight();
        float round = opt("round", 0) > 0 ? opt("round", 0) * dp : RADIUS * between(tall / (96f * dp), 0.85f, 1.5f) * dp;
        float radius = Math.min(round, Math.min(width, height) / 2f);
        int whole = canvas.save();
        canvas.translate(left() - params.x, top() - params.y);
        drawBack(canvas, width, height, radius);
        rim(canvas, width, height, radius);
        clip.reset();
        box.set(0, 0, width, height);
        clip.addRoundRect(box, radius, radius, Path.Direction.CW);
        int shown = opt("vis", 0);  // 1 always, 2 in focus, 3 at rest
        boolean vis = (shown == 1 || shown == (focused ? 2 : 3)) && (focused || opt("rest_moves", 1) != 0);
        listen(!paused && (vis || focused ? vis || (opt("play_options", 0) & PlayLook.BEATS) != 0 || moves(opt("seek", 0))
                : opt("rest_moves", 1) != 0 && moves(opt("rest_seek", -1))));
        boolean again = vis && drawViz(canvas, width, height, dt);
        drawNote(canvas);
        drawTitle(canvas);
        again |= drawPane(canvas, width);
        again |= drawExtras(canvas);
        again |= drawButtons(canvas, dt);
        again |= drawLine(canvas, width, height);

        float half = edge.getStrokeWidth() / 2f;
        box.set(half, half, width - half, height - half);
        canvas.drawRoundRect(box, radius - half, radius - half, edge);
        if (gesture == RESIZE) {
            // the size it would go back to: its line is lit while the edge sticks to it
            pulled.setColor(accent);
            pulled.setAlpha(heldWide && heldTall ? 255 : 110);
            canvas.drawRoundRect(box, radius - half, radius - half, pulled);
        }
        canvas.restoreToCount(whole);
        if (again && isShown()) {
            postInvalidateOnAnimation();
        } else {
            lastFrame = 0;
        }
    }

    private void drawBack(Canvas canvas, float width, float height, float radius) {
        int solid = Math.round(255 * between(opt("back_alpha", 100), 20, 100) / 100f);
        box.set(0, 0, width, height);
        if (behindShader == null) {
            fill.setColor(back);
            fill.setAlpha(solid);
            canvas.drawRoundRect(box, radius, radius, fill);
            return;
        }
        float scale = Math.max(width / behind.getWidth(), height / behind.getHeight());
        matrix.setScale(scale, scale);
        matrix.postTranslate((width - behind.getWidth() * scale) / 2f, (height - behind.getHeight() * scale) / 2f);
        behindShader.setLocalMatrix(matrix);
        picture.setShader(behindShader);
        picture.setAlpha(solid);
        canvas.drawRoundRect(box, radius, radius, picture);
        fill.setColor(0xFF0E0E10);  // a light cover must not swallow the white buttons and words
        fill.setAlpha(Math.round(solid * between(opt("back_dim", 40), 0, 90) / 100f));
        canvas.drawRoundRect(box, radius, radius, fill);
    }

    /** The cover's place while there is no picture in it: a tile with a note. */
    private void drawNote(Canvas canvas) {
        ImageReceiver receiver = cover.getImageReceiver();
        float size = at[COVER_S] * dp;
        if (size < 4f * dp || receiver == null || receiver.getBitmap() != null) {
            return;
        }
        float left = at[COVER_X] * dp;
        float top = at[COVER_Y] * dp - size / 2f;
        plate(canvas, left, top, left + size, top + size, size * between(opt("cover_round", 25), 0, 50) / 100f, 1f);
        icon(canvas, "note", left + size / 2f, top + size / 2f, size * 0.5f, lit(0.7f));
    }

    /** Light along the edge, fading inwards: the card looks rounded there, as glass does. */
    void rim(Canvas canvas, float width, float height, float radius) {
        if (opt("rim", 1) == 0) {
            return;
        }
        int steps = 7;
        light.setStyle(Paint.Style.STROKE);
        light.setStrokeWidth(dp);
        light.setColor(mix(accent, 0xFFFFFFFF, 0.4f));
        for (int i = 0; i < steps; i++) {
            float part = 1f - i / (float) steps;
            float in = (i + 0.5f) * dp;
            light.setAlpha(Math.round(62 * part * part));
            box.set(in, in, width - in, height - in);
            float round = Math.max(0f, radius - in);
            canvas.drawRoundRect(box, round, round, light);
        }
    }

    /** The client's analyzer feeds the pulse; it runs only while the card shows them. */
    private void listen(boolean on) {
        if (on) {
            Beat.listen(true);
        } else if (listening && SystemClock.uptimeMillis() - Frame.shownAt > 500) {
            Beat.listen(false);  // an open player looks after it itself
        }
        listening = on;
    }

    private boolean drawViz(Canvas canvas, float width, float height, float dt) {
        if (viz == null) {
            viz = new PopupViz(dp);
        }
        int saved = canvas.save();
        canvas.clipPath(clip);
        boolean moving = viz.draw(canvas, width, height, lit(between(opt("vis_light", 25), 5, 100) / 100f), !paused, dt);
        canvas.restoreToCount(saved);
        if (moving && !focused && focus == 0f) {
            if (isShown()) {
                restFrame();  // half as often over other apps
            }
            return false;
        }
        return moving;
    }

    /** The way into the player, over the cover when that is under it. */
    @Override
    protected void dispatchDraw(Canvas canvas) {
        super.dispatchDraw(canvas);
        float alpha = at[DOOR_A];
        if (alpha < 0.02f) {
            return;
        }
        int saved = canvas.save();
        canvas.translate(left() - params.x + at[DOOR_X] * dp, top() - params.y + at[DOOR_Y] * dp);
        boolean touched = gesture == PRESS && part == DOOR_PART;
        float far = at[COVER_X] + at[COVER_S] - at[DOOR_X];
        boolean over = far > 0f && at[COVER_Y] - at[COVER_S] / 2f < at[DOOR_Y];
        fill.setColor(over ? 0xFF000000 : 0xFFFFFFFF);
        fill.setAlpha(Math.round(alpha * (over ? touched ? 170 : 110 : touched ? 70 : 26)));
        canvas.drawCircle(0f, 0f, 11.5f * dp, fill);
        stroke.setColor(white(0.9f * alpha));
        stroke.setStrokeWidth(1.6f * dp);
        float a = 4.4f * dp;
        float b = 1.1f * dp;
        float c = 3.3f * dp;
        for (int i = -1; i <= 1; i += 2) {  // two arrows apart: to the whole screen
            canvas.drawLine(i * b, -i * b, i * a, -i * a, stroke);
            canvas.drawLine(i * a, -i * a, i * (a - c), -i * a, stroke);
            canvas.drawLine(i * a, -i * a, i * a, -i * (a - c), stroke);
        }
        canvas.restoreToCount(saved);
    }

    private void drawTitle(Canvas canvas) {
        if (slideX == 0f) {
            titleRows(canvas, 1f);
            return;
        }
        // it goes under the edges of its own place, not over the cover
        float from = at[TITLE_X] * dp;
        float width = Math.max(1f, at[TITLE_W] * dp);
        int saved = canvas.save();
        canvas.clipRect(from, 0f, from + width, cardHeight());
        canvas.translate(slideX, 0f);
        titleRows(canvas, 1f - between(Math.abs(slideX) / width, 0f, 1f));
        canvas.restoreToCount(saved);
    }

    // -- a swipe over the title: another song (BroNik 2026-12-18)

    private boolean onTitle(float px, float py) {
        float x = px / dp - at[TITLE_X];
        return at[TITLE_A] > 0.5f && x > -6f && x < at[TITLE_W] + 6f
                && Math.abs(py / dp - at[TITLE_Y]) < 18f * at[TITLE_S] + 4f;
    }

    private void endSwipe(boolean lifted) {
        float speed = 0f;
        if (velocity != null) {
            velocity.computeCurrentVelocity(1000);
            speed = velocity.getXVelocity();
        }
        boolean on = lifted && song() != null && (Math.abs(slideX) > 44f * dp && speed * slideX >= 0f
                || Math.abs(speed) > 420f * dp && speed * slideX > 0f);
        if (!on) {
            slideTo(0f, 180, null);
            return;
        }
        boolean forth = slideX < 0f;
        performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
        slideTo((forth ? -1f : 1f) * at[TITLE_W] * dp, 110, () -> {
            slideFrom = word("title");
            slideTill = SystemClock.uptimeMillis() + 600;
            MediaController controller = MediaController.getInstance();
            MessageObject playing = controller.getPlayingMessageObject();
            try {
                if (forth) {
                    controller.playNextMessage();
                } else if (playing != null) {
                    playing.audioProgressSec = 0;  // the song before, not this one from its start
                    controller.playPreviousMessage();
                }
            } catch (Throwable e) {
                Log.w(TAG, "popup swipe: " + e, e);
            }
            slideX = -slideX;
            post(slideIn);
        });
    }

    private final Runnable slideIn = new Runnable() {
        @Override
        public void run() {
            if (word("title").equals(slideFrom) && SystemClock.uptimeMillis() < slideTill) {
                postDelayed(this, 30);
                return;
            }
            soon();
            slideTo(0f, 220, null);
        }
    };

    private void slideTo(float x, int ms, Runnable then) {
        if (sliding != null) {
            sliding.cancel();
        }
        ValueAnimator animator = ValueAnimator.ofFloat(slideX, x);
        animator.setDuration(ms);
        animator.setInterpolator(new DecelerateInterpolator());
        animator.addUpdateListener(a -> {
            slideX = (float) a.getAnimatedValue();
            invalidate();
            if (a.getAnimatedFraction() >= 1f && sliding == a) {
                sliding = null;
                if (then != null && !closed) {
                    then.run();
                }
            }
        });
        sliding = animator;
        animator.start();
    }

    private void titleRows(Canvas canvas, float seen) {
        float alpha = at[TITLE_A] * seen;
        float width = at[TITLE_W] * dp;
        if (alpha < 0.02f || width < 12f * dp) {
            return;
        }
        float s = at[TITLE_S];
        float middle = at[TITLE_Y] * dp;
        name.setFakeBoldText(true);
        name.setTextSize(13.5f * s * dp);
        row(canvas, word("title"), width, middle - 3f * s * dp, white(alpha));
        name.setFakeBoldText(false);
        name.setTextSize(11.5f * s * dp);
        row(canvas, word("artist"), width, middle + 12f * s * dp, white(0.66f * alpha));
    }

    private void row(Canvas canvas, String words, float width, float base, int color) {
        CharSequence shown = TextUtils.ellipsize(words, name, width, TextUtils.TruncateAt.END);
        name.setColor(color);
        float free = width - name.measureText(shown, 0, shown.length());
        canvas.drawText(shown, 0, shown.length(), at[TITLE_X] * dp + free / 2f * at[TITLE_C], base, name);
    }

    private boolean drawPane(Canvas canvas, float width) {
        if (at[PANE_A] < 0.02f || pane == 0 || lyricsStand()) {
            return false;
        }
        PopupPane shown = pane == 1 ? words : queue;
        float side = (pane == 1 ? 12f : 6f) * dp;
        shown.at.set(side, at[PANE_T] * dp, width - side, (at[PANE_T] + at[PANE_H]) * dp);
        words.size = lyricSize(opt("lyric_rows", 0));
        words.align = opt("lyric_align", 0);
        return shown.draw(canvas, at[PANE_A]);
    }

    private boolean drawExtras(Canvas canvas) {
        float alpha = at[EXTRA_A] * Math.max(0f, focus * 2f - 1f);
        if (alpha < 0.02f) {
            return false;
        }
        float y = at[EXTRA_Y] * dp;
        boolean glides = carriedLately();
        slide.begin();
        if (carry != null) {  // the place for the button under the finger
            plate(canvas, 6f * dp, y - 15f * dp, wide - 6f * dp, y + 15f * dp, 15f * dp, 0.5f * alpha);
        }
        for (int i = 0; i < extra.size(); i++) {
            String key = extra.get(i);
            float x = slide.to(key, (at[EXTRA_X] + at[EXTRA_STEP] * i) * dp, y, glides, dp / 2f)[0];
            boolean on = isOn(key);
            boolean touched = gesture == PRESS && part == EXTRA_PART + i;
            boolean carried = carry != null && key.equals(carry.key);
            if (on || touched || carried) {
                float half = 13.5f * dp;
                plate(canvas, x - half, y - half, x + half, y + half, half, alpha * (touched || carried ? 2f : 1.2f));
            }
            if (!carried) {
                icon(canvas, key, x, y, 19f * dp, on ? lit(alpha) : white(0.78f * alpha));
            }
        }
        return slide.moving();
    }

    boolean isOn(String key) {
        return "lyrics".equals(key) ? paneShown(1) : "queue".equals(key) ? paneShown(2) : opt("on_" + key, 0) != 0;
    }

    /** One of the client's icons, whose number Python sent ("icon_<key>"), in a color of ours. */
    void icon(Canvas canvas, String key, float x, float y, float size, int color) {
        boolean back10 = "back10".equals(key);
        if (back10 || "next10".equals(key)) {
            skip(canvas, x, y, size, color, back10);
            return;
        }
        if ("lyrics".equals(key)) {
            stroke.setColor(color);
            stroke.setStrokeWidth(size * 0.085f);
            float half = size * 0.37f;
            for (int i = 0; i < 4; i++) {
                float row = y + (i - 1.5f) * size * 0.22f;
                canvas.drawLine(x - half, row, x + half * (i == 1 ? 0.35f : i == 3 ? -0.1f : 1f), row, stroke);
            }
            return;
        }
        int id = opt("icon_" + key, 0);
        if (id == 0) {
            return;
        }
        Drawable drawable = icons.get(id);
        if (drawable == null) {
            try {
                drawable = getContext().getDrawable(id).mutate();
            } catch (Throwable e) {
                Log.w(TAG, "popup icon " + key + ": " + e);
                OPTIONS.put("icon_" + key, 0);
                return;
            }
            icons.put(id, drawable);
        }
        drawable.setColorFilter(color | 0xFF000000, PorterDuff.Mode.SRC_IN);
        drawable.setAlpha(color >>> 24);
        glyph(canvas, drawable, x, y, size);
    }

    /** Ten seconds back or on: an arrow round the number. */
    private void skip(Canvas canvas, float x, float y, float size, int color, boolean back) {
        float r = size * 0.4f;
        stroke.setColor(color);
        stroke.setStrokeWidth(size * 0.085f);
        box.set(x - r, y - r, x + r, y + r);
        canvas.drawArc(box, -90f, back ? 300f : -300f, false, stroke);
        float way = back ? 1f : -1f;
        float head = size * 0.14f;
        canvas.drawLine(x, y - r, x + way * head, y - r - head, stroke);
        canvas.drawLine(x, y - r, x + way * head, y - r + head, stroke);
        text.setColor(color);
        text.setTextSize(size * 0.4f);
        canvas.drawText("10", x, y - (text.ascent() + text.descent()) / 2f, text);
    }

    private boolean drawButtons(Canvas canvas, float dt) {
        int look = opt("play", PlayLook.BARE);
        int options = opt("play_options", 0);
        float s = at[BUTTON_S];
        float step = at[BUTTON_STEP] * dp;
        float y = at[BUTTON_Y] * dp;
        boolean again = false;
        playing += ((paused ? 0f : 1f) - playing) * Math.min(1f, dt * 12f);
        if (Math.abs((paused ? 0f : 1f) - playing) < 0.01f) {
            playing = paused ? 0f : 1f;
        } else {
            again = true;
        }
        boolean shaped = look >= PlayLook.CIRCLE && look != PlayLook.BARE;
        for (int i = 0; i < 3; i++) {
            float x = at[BUTTON_X] * dp + step * (i - 1);
            boolean touched = gesture == PRESS && part == i;
            if (i != 1 && at[SKIP_A] < 0.02f) {
                continue;
            }
            if (i == 1 && shaped) {
                boolean broad = look == PlayLook.PILL || look == PlayLook.MORPH || look == PlayLook.REMOTE;
                float side = Math.min(36f * s * dp, step * (broad ? 0.72f : 0.98f));
                boolean moves = (options & PlayLook.MOTION) != 0 && focused;
                float hit = moves && !paused && (options & PlayLook.BEATS) != 0 ? Beat.hit() : 0f;
                if (moves && !paused) {  // at rest it stands: no frames are spent over other apps
                    angle = (angle + 30f * dt) % 3600f;
                    again = true;
                }
                float k = (touched ? 0.92f : 1f) * (1f + 0.05f * hit);
                if ((options & PlayLook.GLOW) != 0) {
                    drawGlow(canvas, x, y, side * (0.95f + 0.12f * hit));
                }
                int tint = PlayLook.shape(canvas, look, x, y, side, side, k, playing, hit, dp, options, accent,
                        onAccent(), 0xFFFFFFFF, angle);
                Drawable icon = paused ? play : pause;
                icon.setColorFilter(tint, PorterDuff.Mode.SRC_IN);
                glyph(canvas, icon, x, y, side * 0.6f);
                continue;
            }
            if (touched) {
                fill.setColor(0x26FFFFFF);
                canvas.drawCircle(x, y, Math.min(step / 2f, 19f * s * dp), fill);
            }
            Drawable icon = i == 0 ? previous : i == 2 ? next : paused ? play : pause;
            icon.setColorFilter(null);
            icon.setAlpha(i == 1 ? 255 : Math.round(255 * at[SKIP_A]));
            glyph(canvas, icon, x, y, (i == 1 ? 26f : 22f) * s * dp);
        }
        return again;
    }

    private void drawGlow(Canvas canvas, float x, float y, float radius) {
        glow.setShader(new RadialGradient(x, y, radius, new int[]{lit(0.55f), lit(0.28f), lit(0f)},
                new float[]{0f, 0.55f, 1f}, Shader.TileMode.CLAMP));
        canvas.drawCircle(x, y, radius, glow);
    }

    /** The pulse, the comet, the turning cover, the bars and One UI's wave; the other looks stand still. */
    private static boolean moves(int look) {
        return look == 5 || look == 6 || look == 7 || look == 9 || look == 10;
    }

    /** The hairline along the bottom edge and the seek bar are one line: focus carries it from one to the other. */
    private boolean drawLine(Canvas canvas, float width, float height) {
        float bar = at[BAR_S];
        float ends = at[BAR_ENDS] * dp;
        float from = ends;
        float to = width - ends;
        int style = opt("seek", 0);
        int resting = opt("rest_seek", -1);  // -1 the hairline, -2 none, else a look of its own, as "seek"
        boolean same = style > 0 && resting == style;
        boolean early = !same && focus < 0.5f;  // two looks: one fades into the plain line, the other out of it
        float styled = same ? 1f : early ? resting > 0 ? 1f - focus * 2f : 0f : style > 0 ? focus * 2f - 1f : 0f;
        if (early) {
            style = Math.max(0, resting);
        }
        float small = resting >= 0 ? REST_SCALE + (1f - REST_SCALE) * focus : 1f;
        float thin = resting >= 0 ? 4f : 2.5f;
        float seen = resting == -2 ? focus : 1f;
        float thick = (thin + (4f * bar - thin) * focus) * dp;
        float y = Math.min(at[BAR_Y] * dp, height - thick / 2f);
        float head = from + (to - from) * progress;
        boolean again = false;
        if (styled < 1f) {
            float round = thick / 2f * (resting >= 0 ? 1f : focus);
            int saved = canvas.save();
            if (focus < 1f) {
                canvas.clipPath(clip);
            }
            box.set(from, y - thick / 2f, to, y + thick / 2f);
            fill.setColor(white(0.19f * (1f - styled) * seen));
            canvas.drawRoundRect(box, round, round, fill);
            box.right = head;
            fill.setColor(lit((1f - styled) * seen));
            canvas.drawRoundRect(box, round, round, fill);
            canvas.restoreToCount(saved);
            if (focus > 0f && opt("seek", 0) == 0) {
                canvas.drawCircle(head, y, (gesture == SEEK ? 8f : 5.5f) * bar * dp * focus, fill);
            }
        }
        if (styled > 0f) {
            if (style == 5) {
                SeekLine.Line.pulseShown = true;
            }
            int saved = styled < 1f ? canvas.saveLayerAlpha(0, y - 24f * dp, width, height, Math.round(255 * styled))
                    : canvas.save();
            if (focus < 1f) {
                canvas.clipPath(clip);  // on the edge the card cuts it off
            }
            line.rim = 1f - focus;
            line.freeSpeed = MediaController.getInstance().getPlaybackSpeed(true);
            canvas.translate(0f, y);
            canvas.scale(small, small);
            again = line.drawFree(canvas, style, from / small, to / small, 0f, progress, gesture == SEEK, !paused, accent,
                    white(0.2f), onAccent());
            canvas.restoreToCount(saved);
        }
        if (focus > 0f) {
            text.setColor(white(0.75f * focus));
            text.setTextSize(10.5f * bar * dp);
            float base = y - (text.ascent() + text.descent()) / 2f;
            float half = 18f * bar * dp;
            canvas.drawText(left, half, base, text);
            canvas.drawText(right, width - half, base, text);
        }
        if (again && !focused && focus == 0f) {
            // at rest only the looks that move are drawn by themselves, and half as often; the rest go with the tick
            // (on a pause the bars still grow when their song's file has been read)
            if (moves(style) && opt("rest_moves", 1) != 0 && (!paused || style == 9) && isShown()) {
                restFrame();
            }
            return false;
        }
        return again;
    }

    static void glyph(Canvas canvas, Drawable icon, float x, float y, float size) {
        int half = Math.round(size / 2f);
        int cx = Math.round(x);
        int cy = Math.round(y);
        icon.setBounds(cx - half, cy - half, cx + half, cy + half);
        icon.draw(canvas);
    }

    // -- touch

    @Override
    public boolean onInterceptTouchEvent(MotionEvent event) {
        return true;
    }

    @Override
    public boolean onTouchEvent(MotionEvent event) {
        if (closed) {
            return false;
        }
        float rawX = event.getRawX();
        float rawY = event.getRawY();
        switch (event.getActionMasked()) {
            case MotionEvent.ACTION_OUTSIDE:
                setFocus(false);
                return true;
            case MotionEvent.ACTION_DOWN:
                if (birth != null) {
                    birth.end();
                }
                if (fold != null) {
                    fold.end();
                }
                caught = moving != null && moving.isRunning();
                if (caught) {
                    moving.cancel();  // it stops under the finger, where it has flown to
                }
                typing(true);
                downX = rawX;
                downY = rawY;
                lastY = rawY;
                startX = left();
                startY = top();
                float x = event.getX() - (left() - params.x);
                float y = event.getY() - (top() - params.y);
                part = partAt(x, y);
                removeCallbacks(rest);
                velocity = VelocityTracker.obtain();
                track(event);
                if (tucked != 0) {
                    part = OUTSIDE;  // what is left of it to see is there to be pulled out by, whatever is drawn on it
                    gesture = PRESS;
                } else if (cornerAt(x, y)) {
                    gesture = EDGE;
                } else if (focus > 0.5f && y > (at[BAR_Y] - 15f * at[BAR_S]) * dp
                        && (!paneFits || y < (at[BAR_Y] + 14f * at[BAR_S]) * dp)) {
                    gesture = SEEK;
                    seek(x);
                } else if (focused && part == PANE_PART && lyricsStand()) {
                    gesture = LYRICS;
                    toLyrics(event);
                } else {
                    gesture = PRESS;
                    if (part >= EXTRA_PART) {
                        postDelayed(hold, HOLD_MS);
                    } else if (part == PANE_PART && focused) {
                        shownPane().hold();
                    }
                }
                invalidate();
                return true;
            case MotionEvent.ACTION_MOVE:
                track(event);
                if (gesture == LYRICS) {
                    toLyrics(event);
                    return true;
                }
                boolean far = Math.hypot(rawX - downX, rawY - downY) > slop;
                if (gesture == CARRY) {
                    moveCarry(rawX, rawY);
                } else if (gesture == SEEK) {
                    seek(event.getX() - (left() - params.x));
                } else if (gesture == EDGE && far) {
                    startResize();
                } else if (gesture == PRESS && far) {
                    removeCallbacks(hold);
                    if (part == PANE_PART && focused && Math.abs(rawY - downY) > Math.abs(rawX - downX)) {
                        gesture = SCROLL;
                        lastY = rawY;
                    } else if (part == -1 && opt("title_swipe", 1) != 0 && sliding == null && slideX == 0f
                            && Math.abs(rawX - downX) > 1.4f * Math.abs(rawY - downY)
                            && onTitle(downX - left(), downY - top())) {
                        gesture = SWIPE;
                        startX = rawX;
                    } else {
                        startDrag();
                    }
                }
                if (gesture == RESIZE) {
                    resize(rawX, rawY);
                } else if (gesture == DRAG) {
                    drag(rawX, rawY);
                } else if (gesture == SWIPE) {
                    slideX = rawX - startX;
                    invalidate();
                } else if (gesture == SCROLL) {
                    shownPane().drag(rawY - lastY);
                    lastY = rawY;
                    invalidate();
                }
                return true;
            case MotionEvent.ACTION_UP:
            case MotionEvent.ACTION_CANCEL:
                track(event);
                removeCallbacks(hold);
                if (gesture == LYRICS) {
                    toLyrics(event);
                    soon();
                }
                release(event.getActionMasked() == MotionEvent.ACTION_UP);
                return true;
            default:
                return true;
        }
    }

    /** The lines take the whole touch as in the player: a tap on a line, the scroll, the hold, a swipe to the next song. */
    private void toLyrics(MotionEvent event) {
        MotionEvent copy = MotionEvent.obtain(event);
        copy.offsetLocation(-lyricHost.getTranslationX(), -lyricHost.getTranslationY());
        lyricHost.dispatchTouchEvent(copy);
        copy.recycle();
    }

    private PopupPane shownPane() {
        return pane == 2 ? queue : words;
    }

    /** The finger is up; lifted is false when the system took the touch away: nothing is done then. */
    private void release(boolean lifted) {
        int was = gesture;
        gesture = NONE;
        boolean wanted = focused;
        if (was == CARRY) {
            endCarry(lifted);
        }
        if (was == PRESS && tucked != 0) {
            untuck();
        } else if ((was == PRESS || was == EDGE) && lifted) {
            wanted = press();
        } else if (was == RESIZE) {
            endResize();
        } else if (was == SWIPE) {
            endSwipe(lifted);
        } else if (was == SCROLL && velocity != null) {
            velocity.computeCurrentVelocity(1000);
            shownPane().thrown(velocity.getYVelocity());
        } else if (was == SEEK && lifted) {
            MessageObject song = song();
            if (song != null) {
                MediaController.getInstance().seekToProgress(song, seekTo);
            }
        } else if (was == DRAG) {
            if (overCross && lifted) {
                leave(ended);
            } else {
                settle(true);
                wanted = wanted && tucked == 0;
            }
        }
        if (caught && was != DRAG && was != RESIZE && tucked == 0 && !closed) {
            glide(0f, 0f, 0f);  // it was only touched on its way: on to its place
        }
        dropCross();
        if (velocity != null) {
            velocity.recycle();
            velocity = null;
        }
        if (!closed) {
            if (was != HELD && was != CARRY) {
                setFocus(wanted);
            }
            invalidate();
        }
    }

    /** The window moves under the finger: the speed is measured on the screen, not in the view. */
    private void track(MotionEvent event) {
        if (velocity == null) {
            return;
        }
        MotionEvent copy = MotionEvent.obtain(event);
        copy.setLocation(event.getRawX(), event.getRawY());
        velocity.addMovement(copy);
        copy.recycle();
    }

    private int partAt(float px, float py) {
        if (px < 0 || py < 0 || px > wide || py > cardHeight()) {
            return OUTSIDE;
        }
        float x = px / dp;
        float y = py / dp;
        if (at[DOOR_A] > 0.6f && Math.abs(x - at[DOOR_X]) < 18f && Math.abs(y - at[DOOR_Y]) < 19f) {
            return DOOR_PART;
        }
        float cover = at[COVER_S] / 2f + 2f;
        if (Math.abs(x - at[COVER_X] - at[COVER_S] / 2f) < cover && Math.abs(y - at[COVER_Y]) < cover) {
            return COVER_PART;
        }
        if (at[EXTRA_A] > 0.5f && focus > 0.7f && !extra.isEmpty() && Math.abs(y - at[EXTRA_Y]) < 15f) {
            float from = at[EXTRA_X] - at[EXTRA_STEP] / 2f;
            int index = (int) Math.floor((x - from) / at[EXTRA_STEP]);
            if (index >= 0 && index < extra.size()
                    && Math.abs(x - at[EXTRA_X] - index * at[EXTRA_STEP]) < 21f) {
                return EXTRA_PART + index;
            }
        }
        float reach = Math.max(20f, 22f * at[BUTTON_S]);
        int button = (int) between((x - at[BUTTON_X]) / at[BUTTON_STEP] + 1.5f, 0f, 2f);
        if (at[SKIP_A] < 0.5f) {
            button = 1;
        }
        // not wider than a finger: what is left of the row is an empty place, and that has a tap of its own
        if (Math.abs(y - at[BUTTON_Y]) < reach
                && Math.abs(x - at[BUTTON_X] - (button - 1) * at[BUTTON_STEP]) < reach + 1f) {
            return button;
        }
        if (at[PANE_A] > 0.5f && y > at[PANE_T] && y < at[PANE_T] + at[PANE_H]) {
            return PANE_PART;
        }
        return -1;
    }

    /** Whether the finger is on one of the card's corners; pullX and pullY say which. */
    private boolean cornerAt(float x, float y) {
        float in = Math.min(CORNER * dp, wide * 0.2f);
        float up = Math.min(CORNER * dp, cardHeight() * 0.36f);  // a low card keeps a place to be dragged by
        pullX = x < in ? -1 : x > wide - in ? 1 : 0;
        pullY = y < up ? -1 : y > cardHeight() - up ? 1 : 0;
        return pullX != 0 && pullY != 0;
    }

    /** A tap. Returns whether the card is in focus after it. */
    private boolean press() {
        MediaController controller = MediaController.getInstance();
        MessageObject song = controller.getPlayingMessageObject();
        if (part == COVER_PART) {
            setFocus(true);  // the menu stands beside the card as it will be
            act("menu");
            return true;
        }
        if (part == DOOR_PART) {
            leave(open);  // the card goes, the player comes
            return focused;
        }
        if (part == -1 || part == OUTSIDE) {
            // the same touch has just closed the menu: that is enough for it
            return SystemClock.uptimeMillis() - menuGone < 400 ? focused : !focused;
        }
        if (part == PANE_PART) {
            boolean taken = !focused || shownPane().tap(downX - left(), downY - top());
            soon();
            return taken;
        }
        if (song == null) {
            return focused;
        }
        if (part >= EXTRA_PART) {
            if (part - EXTRA_PART < extra.size()) {
                act(extra.get(part - EXTRA_PART));
            }
            return focused;
        } else if (part == 0) {
            controller.playPreviousMessage();
        } else if (part == 2) {
            controller.playNextMessage();
        } else if (controller.isMessagePaused()) {
            controller.playMessage(song);
        } else {
            controller.pauseMessage(song);
        }
        soon();
        return focused;
    }

    /** A small button, or the same one in the menu. */
    void act(String key) {
        switch (key) {
            case "lyrics":
                togglePane(1);
                break;
            case "queue":
                togglePane(2);
                break;
            case "menu":
                if (menu != null) {
                    menu.close();
                } else {
                    openMenu(PopupMenu.MAIN);
                }
                break;
            case "sleep":
                openMenu(PopupMenu.SLEEP);
                break;
            case "speed":
                openMenu(PopupMenu.SPEED);
                break;
            case "fav":
                send(FAVORITE, 0, 0);
                break;
            case "shuffle":
                send(SHUFFLE, 0, 0);
                break;
            case "repeat":
                send(REPEAT, 0, 0);
                break;
            case "settings":
                send(SETTINGS, 0, 0);
                break;
            case "open":
                leave(open);
                break;
            case "close":
                leave(ended);
                break;
            case "back10":
            case "next10":
                seekMs(Math.max(0, (long) (progress * length * 1000) + (key.equals("next10") ? 10000 : -10000)));
                break;
            default:
                break;
        }
    }

    void openMenu(int page) {
        if (menu != null) {
            menu.close();
        }
        send(STATES, 0, 0);
        removeCallbacks(rest);
        menu = PopupMenu.open(this, windows, page);
    }

    /** The menu is gone: the card's time in focus starts over. */
    void menuClosed() {
        menu = null;
        menuGone = SystemClock.uptimeMillis();
        if (focused && !closed) {
            setFocus(true);
        }
    }

    // -- the small buttons' places

    private void readOrder() {
        if (carry != null) {
            return;
        }
        row.clear();
        grid.clear();
        for (String key : word("row").split(",")) {
            if (!key.isEmpty()) {
                row.add(key);
            }
        }
        for (String key : word("grid").split(",")) {
            if (!key.isEmpty()) {
                grid.add(key);
            }
        }
    }

    /** What the menu shows: the card's buttons that are not in sight, then its own. */
    ArrayList<String> menuKeys() {
        ArrayList<String> keys = new ArrayList<>();
        for (String key : row) {
            if (!key.equals("menu") && !(fulls[EXTRA_A] > 0f && extra.contains(key))) {
                keys.add(key);
            }
        }
        keys.addAll(grid);
        return keys;
    }

    /** Whether a touch is on the card's small buttons or its cover: the menu is theirs then. */
    boolean onExtras(float rawX, float rawY) {
        int touched = partAt(rawX - left(), rawY - top());
        return touched >= EXTRA_PART || touched == COVER_PART;
    }

    boolean startCarry(String key, float rawX, float rawY) {
        if (carry != null || closed) {
            return false;
        }
        carry = PopupCarry.start(this, windows, key, rawX, rawY);
        if (carry == null) {
            return false;
        }
        performHapticFeedback(HapticFeedbackConstants.LONG_PRESS);
        prefs.edit().putBoolean("carried", true).apply();
        placeCover();
        showOrder();
        return true;
    }

    void moveCarry(float rawX, float rawY) {
        if (carry != null) {
            carry.move(rawX, rawY);
        }
    }

    void endCarry(boolean dropped) {
        PopupCarry old = carry;
        if (old == null) {
            return;
        }
        old.end(dropped);
        carry = null;
        carriedAt = SystemClock.uptimeMillis();
        WORDS.put("row", TextUtils.join(",", row));
        WORDS.put("grid", TextUtils.join(",", grid));
        if (!closed) {
            placeCover();
            showOrder();
            send(ORDER, 0, 0);
        }
    }

    String carried() {
        return carry == null ? null : carry.key;
    }

    boolean carriedLately() {
        return carry != null || SystemClock.uptimeMillis() - carriedAt < 500;
    }

    /** The menu's hint on moving the buttons is there until the first one was moved. */
    boolean knowsCarry() {
        return prefs.getBoolean("carried", false);
    }

    /** The button under the finger takes its place among the others at once; false when it is over neither window. */
    boolean carryTo(String key, float rawX, float rawY) {
        float x = (rawX - left()) / dp;
        float y = (rawY - top()) / dp;
        ArrayList<String> others;
        int index;
        boolean onCard = fulls[EXTRA_A] > 0f && x > 0f && x < wide / dp && Math.abs(y - fulls[EXTRA_Y]) < 26f;
        if (onCard) {
            others = new ArrayList<>(extra);
            index = (int) Math.floor((x - fulls[EXTRA_X]) / fulls[EXTRA_STEP] + 0.5f);
        } else if (menu != null && !key.equals("menu") && menu.page() == PopupMenu.MAIN && menu.over(rawX, rawY)) {
            others = menuKeys();
            index = menu.placeAt(rawX, rawY);
        } else {
            return false;
        }
        others.remove(key);
        index = Math.max(0, Math.min(index, others.size()));
        ArrayList<String> newRow = new ArrayList<>(row);
        ArrayList<String> newGrid = new ArrayList<>(grid);
        newRow.remove(key);
        newGrid.remove(key);
        if (index < others.size()) {
            String after = others.get(index);
            ArrayList<String> list = newRow.contains(after) ? newRow : newGrid;
            list.add(list.indexOf(after), key);
        } else if (onCard) {
            newRow.add(others.isEmpty() ? 0 : newRow.indexOf(others.get(others.size() - 1)) + 1, key);
        } else {
            newGrid.add(key);
        }
        order(newRow, newGrid);
        return true;
    }

    void order(ArrayList<String> newRow, ArrayList<String> newGrid) {
        if (newRow.equals(row) && newGrid.equals(grid)) {
            return;
        }
        row.clear();
        row.addAll(newRow);
        grid.clear();
        grid.addAll(newGrid);
        performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
        placeCover();
        showOrder();
    }

    private void showOrder() {
        invalidate();
        if (menu != null) {
            menu.reorder();
        }
    }

    private void seek(float x) {
        float from = at[BAR_ENDS] * dp;
        seekTo = between((x - from) / Math.max(1f, wide - 2f * from), 0f, 1f);
        soon();
    }

    // -- another size

    private void startResize() {
        gesture = RESIZE;
        if (growing != null) {
            growing.cancel();
        }
        if (focusing != null) {
            focusing.end();
        }
        startX = left();
        startY = top();
        startWide = wide;
        resting = !focused;
        startTall = cardHeight();
        tallWas = tall;
        lowWas = low;
        heldWide = true;
        heldTall = true;
        lagWide = 0f;
        lagTall = 0f;
        stage = true;
        placeWindow();
    }

    /**
     * The pulled corner follows the finger, the opposite one stands. Within MAGNET of the size the card had before the
     * pull it takes that size, with a tick under the finger; it goes into the magnet and out of it smoothly.
     */
    private void resize(float rawX, float rawY) {
        float width = startWide;
        float height = startTall;
        float least = (resting ? MIN_LOW : MIN_TALL) * dp;
        if (pullX != 0) {
            // at the screen's edge there is no room beyond the corner: the card grows to the other side then
            width = between(startWide + pullX * (rawX - downX), MIN_WIDE * dp, area.width());
        }
        if (pullY != 0) {
            height = between(startTall + pullY * (rawY - downY), least, area.height());
        }
        boolean holdWide = Math.abs(width - startWide) < MAGNET * dp;
        boolean holdTall = Math.abs(height - startTall) < MAGNET * dp;
        if (holdWide) {
            width = startWide;
        }
        if (holdTall) {
            height = startTall;
        }
        if (holdWide != heldWide || holdTall != heldTall) {
            if (holdWide && !heldWide || holdTall && !heldTall) {
                performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
            }
            heldWide = holdWide;
            heldTall = holdTall;
            catchUp(wide - width, cardHeight() - height);
        }
        aimWide = width;
        aimTall = height;
        applySize();
    }

    /** The size on the screen: the one aimed at and what is left of the jump to it. */
    private void applySize() {
        wide = aimWide + lagWide * lag;
        float height = aimTall + lagTall * lag;
        if (resting) {
            low = height / dp;
            tall = Math.max(tallWas, Math.min(height + 34f * dp, area.height()));  // in focus the seek bar comes to it
        } else {
            tall = height;
        }
        place();
        offX = between(pullX < 0 ? startX + startWide - wide : startX, area.left, area.right - wide) - cardX;
        offY = between(pullY < 0 ? startY + startTall - cardHeight() : startY, area.top, area.bottom - cardHeight())
                - topAt(cardHeight());
        placeCover();
        invalidate();
    }

    private void catchUp(float fromWide, float fromTall) {
        if (catching != null) {
            catching.cancel();
        }
        lagWide = fromWide;
        lagTall = fromTall;
        lag = 1f;
        catching = ValueAnimator.ofFloat(1f, 0f);
        catching.setDuration(140);
        catching.setInterpolator(new DecelerateInterpolator(1.6f));
        catching.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                lag = (Float) animator.getAnimatedValue();
                if (stage) {
                    applySize();
                }
            }
        });
        catching.start();
    }

    private void endResize() {
        if (catching != null) {
            catching.cancel();
        }
        lag = 0f;
        applySize();
        stage = false;
        if (resting && heldTall) {
            low = lowWas;
        }
        if (!heldWide || !heldTall) {
            if (away) {  // the size with the lyrics grows as much
                keptTall = Math.max(tall / dp, keptTall + (tall - tallWas) / dp);
                keptLow = keptLow > 0f && low > 0f && lowWas > 0f ? Math.max(low, keptLow + low - lowWas) : keptLow;
            }
            if (!heldTall && tall != tallWas) {
                tallBefore = 0f;
                queueBefore = 0f;
            }
            keepSize();
        }
        fitCover();
        settle(false);
        placeWindow();
    }

    private void startDrag() {
        gesture = DRAG;
        wasTucked = tucked != 0;
        tucked = 0;
        pastEdge = 0;
        raiseCross();
        invalidate();
    }

    private void drag(float rawX, float rawY) {
        int margin = px(MARGIN);
        fingerX = rawX;
        // past the sides it goes too: let go there, it hides behind the edge
        offX = between(startX + rawX - downX, area.left - margin - wide * 0.8f, area.right + margin - wide * 0.2f) - cardX;
        int past = past();
        if (past != pastEdge) {
            pastEdge = past;
            if (past != 0 && !wasTucked) {
                performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
            }
        }
        offY = between(startY + rawY - downY, area.top - margin, area.bottom + margin - cardHeight())
                - topAt(cardHeight());
        placeWindow();
        boolean over = cross != null && cross.near(rawX, rawY);
        if (over != overCross) {
            overCross = over;
            cross.hold(over);
            performHapticFeedback(HapticFeedbackConstants.KEYBOARD_TAP);
            animate().scaleX(over ? 0.8f : 1f).scaleY(over ? 0.8f : 1f).alpha(over ? 0.6f : 1f).setDuration(140).start();
        }
    }

    /** One way of a place: near an end of it or (when asked) its middle it goes right there, else it stays. */
    private static float stick(float value, float from, float room, float ends, float middle) {
        float part = value - from;
        if (part < ends) {
            return 0f;
        }
        if (part > room - ends) {
            return 1f;
        }
        if (middle > 0f && Math.abs(part - room / 2f) < middle) {
            return 0.5f;
        }
        return part / room;
    }

    /**
     * The edge a good part of the card is pushed behind: -1 the left, 1 the right, 0 none. Taken by the side that goes
     * there first, it cannot be pushed that far: the finger at the very edge says the same.
     */
    private int past() {
        float from = area.left - px(MARGIN);
        float to = area.right + px(MARGIN);
        float over = left() + wide - to;
        float under = from - left();
        return over > wide * PAST || over > 0f && fingerX > to - 14f * dp ? 1
                : under > wide * PAST || under > 0f && fingerX < from + 14f * dp ? -1 : 0;
    }

    /**
     * Let go: a thrown card flies on by its own speed, slows down and stays where it stops, on the screen. How far the
     * edges and the middles draw it is a setting (P-258): not at all, only right at an edge, or strongly, as before.
     * Pushed behind an edge by the finger itself it hides there (P-259); no throw takes it off the screen.
     */
    private void settle(boolean thrown) {
        float speedX = 0f;
        float speedY = 0f;
        if (thrown && velocity != null) {
            velocity.computeCurrentVelocity(1000);
            speedX = velocity.getXVelocity();
            speedY = velocity.getYVelocity();
        }
        if (Math.hypot(speedX, speedY) < 260f * dp) {
            speedX = 0f;  // put down, not thrown
            speedY = 0f;
        }
        animate().scaleX(1f).scaleY(1f).alpha(1f).setDuration(140).start();
        final float fromX = left();
        final float fromY = top();
        float height = cardHeight();
        int magnet = opt("magnet", 1);
        boolean strong = magnet == 2;
        int past = thrown ? past() : 0;
        if (past != 0 && speedX * past > -400f * dp
                && !(wasTucked && (startX - fromX) * past > 20f * dp)) {  // not on its way back
            down = between((fromY - area.top) / downRoom(), 0f, 1f);
            sideways = past > 0 ? 1f : 0f;
            keepPlace();
            offX = fromX - cardX;
            offY = fromY - topAt(height);
            tuck(past);
            return;
        }
        float ends = strong ? END_MAGNET * dp : magnet == 1 ? LIGHT_MAGNET * dp : 0f;
        float wasX = sideways;
        float wasY = down;
        float y = fromY + speedY * FLY;
        if (y + height > area.bottom - ends) {
            down = 1f;  // at the bottom, whatever its height is: it rests on the very bottom
        } else {
            down = stick(Math.min(y, area.top + downRoom()), area.top, downRoom(), ends, 0f);
        }
        // the middle of an edge pulls from further away than the middle of the screen (BroNik 2026-12-18); a wide
        // card has little room to move in: the ends leave some of it to the middle
        boolean end = down == 0f || down == 1f;
        float room = sideRoom();
        sideways = stick(fromX + speedX * FLY, area.left, room,
                strong ? Math.min(SIDE_MAGNET * dp, room * 0.3f) : Math.min(ends, room * 0.15f),
                strong ? Math.min((end ? SPOT_MAGNET : MIDDLE_MAGNET) * dp, room * 0.2f) : 0f);
        boolean side = sideways == 0f || sideways == 1f;
        if (strong && !end && Math.abs(y + height / 2f - area.exactCenterY()) < (side ? SPOT_MAGNET : MIDDLE_MAGNET) * dp) {
            down = 0.5f;
        }
        if (thrown && magnet != 0 && (side && Math.abs(fromX - area.left - sideways * room) > 2f * dp
                || sideways == 0.5f && wasX != 0.5f || !end && down == 0.5f && wasY != 0.5f)) {
            performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);  // the edge or its middle has taken it
        }
        keepPlace();
        offX = fromX - cardX;
        offY = fromY - topAt(height);
        glide(speedX, speedY, 0f);
    }

    private void keepPlace() {
        prefs.edit().putFloat("x", sideways).putFloat("y", down).apply();
        cardX = area.left + sideways * sideRoom();
        cardY = area.top + down * downRoom();
    }

    /** From where it is to its place (toOff: that far beside it), each way from the speed it was let go with. */
    private void glide(float speedX, float speedY, final float toOff) {
        if (moving != null) {
            moving.cancel();
        }
        final float wayX = offX - toOff;
        final float wayY = offY;
        final float msX = glideMs(-wayX, speedX);
        final float msY = glideMs(-wayY, speedY);
        final float most = Math.max(msX, msY);
        moving = ValueAnimator.ofFloat(0f, most);
        moving.setDuration((long) most);
        moving.setInterpolator(new android.view.animation.LinearInterpolator());
        moving.addUpdateListener(new ValueAnimator.AnimatorUpdateListener() {
            @Override
            public void onAnimationUpdate(ValueAnimator animator) {
                float ms = (Float) animator.getAnimatedValue();
                offX = toOff + wayX * left(ms / msX);
                offY = wayY * left(ms / msY);
                placeWindow();
            }

            private float left(float part) {
                float rest = Math.max(0f, 1f - part);
                return rest * rest * rest;
            }
        });
        moving.addListener(new AnimatorListenerAdapter() {
            private boolean cancelled;

            @Override
            public void onAnimationCancel(Animator animator) {
                cancelled = true;
            }

            @Override
            public void onAnimationEnd(Animator animator) {
                if (!cancelled && tucked != 0 && !closed && opt("tuck", 0) == 1) {
                    raiseHandle();
                }
            }
        });
        moving.start();
    }

    /** The slowing down begins at the very speed the finger left it with: three ways a time for a cubic one. */
    private static float glideMs(float way, float speed) {
        return Math.abs(speed) < 1f || way * speed <= 0f ? 260f : between(3000f * way / speed, 160f, 900f);
    }

    // -- behind the edge (P-259)

    /** It hides behind the edge: a strip of it stays in sight ("tuck" 0), or a narrow handle of its color (1). */
    private void tuck(int side) {
        tucked = side;
        performHapticFeedback(HapticFeedbackConstants.CLOCK_TICK);
        int margin = px(MARGIN);
        float seen = opt("tuck", 0) == 1 ? -8f * dp : Math.min(PEEK * dp, wide * 0.3f);  // the handle: gone with its shadow
        glide(0f, 0f, (side > 0 ? area.right + margin - seen : area.left - margin - wide + seen) - cardX);
    }

    private void untuck() {
        if (tucked == 0 || closed) {
            return;
        }
        tucked = 0;
        dropHandle();
        glide(0f, 0f, 0f);
    }

    private void raiseHandle() {
        dropHandle();
        Handle grip = new Handle(getContext(), dp, tucked, mix(back, accent, 0.72f), this::untuck);
        WindowManager.LayoutParams place = new WindowManager.LayoutParams(px(26f), px(96f),
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCH_MODAL
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        place.gravity = Gravity.TOP | Gravity.LEFT;
        place.setTitle("Succubus popup handle");
        wholeScreen(place);
        standStill(place);
        int margin = px(MARGIN);
        place.x = tucked > 0 ? area.right + margin - place.width : area.left - margin;
        place.y = Math.round(between(top() + cardHeight() / 2f - place.height / 2f, area.top, area.bottom - place.height));
        try {
            windows.addView(grip, place);
            handle = grip;
            showAll();
        } catch (Throwable e) {
            Log.w(TAG, "popup handle: " + e);
            untuck();
        }
    }

    /** Nothing at all while a voice message plays; of a card behind its handle nothing is drawn. */
    private void showAll() {
        setVisibility(!music ? GONE : handle != null ? INVISIBLE : VISIBLE);
        if (handle != null) {
            handle.setVisibility(music ? VISIBLE : GONE);
        }
    }

    private void dropHandle() {
        Handle old = handle;
        handle = null;
        if (old != null) {
            showAll();
            try {
                windows.removeViewImmediate(old);
            } catch (Throwable e) {
                Log.w(TAG, "popup handle: " + e);
            }
        }
    }

    /** The card behind the edge, as a small tongue of its color; a tap or a pull brings the card back. */
    private static final class Handle extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF box = new RectF();
        private final float dp;
        private final int side;
        private int color;
        private final Runnable out;
        private float downX;
        private boolean pulled;

        Handle(Context context, float dp, int side, int color, Runnable out) {
            super(context);
            this.dp = dp;
            this.side = side;
            this.out = out;
            paint(color);
            setTranslationX(side * 14f * dp);
            animate().translationX(0f).setDuration(180).setInterpolator(new DecelerateInterpolator(1.8f)).start();
        }

        void paint(int of) {
            color = of | 0xFF000000;
            invalidate();
        }

        @Override
        protected void onLayout(boolean changed, int l, int t, int r, int b) {
            if (Build.VERSION.SDK_INT >= 29) {
                setSystemGestureExclusionRects(Collections.singletonList(new Rect(0, 0, r - l, b - t)));
            }
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float wide = (pulled ? 14f : 11f) * dp;
            float tall = 62f * dp;
            float top = (getHeight() - tall) / 2f;
            float from = side > 0 ? getWidth() - wide : -wide;
            box.set(from, top, from + 2f * wide, top + tall);  // half of it is behind the edge: only the inner corners are round
            paint.setStyle(Paint.Style.FILL);
            paint.setColor(color);
            canvas.drawRoundRect(box, wide, wide, paint);
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(dp);
            paint.setColor(0x30FFFFFF);
            box.inset(0.5f * dp, 0.5f * dp);
            canvas.drawRoundRect(box, wide, wide, paint);
            float x = side > 0 ? getWidth() - wide * 0.45f : wide * 0.45f;
            paint.setStrokeWidth(2f * dp);
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setColor(0xB0FFFFFF);
            canvas.drawLine(x, top + tall * 0.36f, x, top + tall * 0.64f, paint);
        }

        @Override
        public boolean onTouchEvent(MotionEvent event) {
            switch (event.getActionMasked()) {
                case MotionEvent.ACTION_DOWN:
                    downX = event.getRawX();
                    pulled = true;
                    invalidate();
                    return true;
                case MotionEvent.ACTION_MOVE:
                    if (pulled && (downX - event.getRawX()) * side > 10f * dp) {
                        pulled = false;
                        post(out);  // not from inside its own touch: the window goes with it
                    }
                    return true;
                case MotionEvent.ACTION_UP:
                    if (pulled) {
                        pulled = false;
                        post(out);
                    }
                    return true;
                case MotionEvent.ACTION_CANCEL:
                    pulled = false;
                    invalidate();
                    return true;
                default:
                    return true;
            }
        }
    }

    // -- the cross at the bottom of the screen while the card is dragged

    private void raiseCross() {
        dropCross();
        Cross target = new Cross(getContext(), dp);
        WindowManager.LayoutParams place = new WindowManager.LayoutParams(px(72f), px(72f),
                WindowManager.LayoutParams.TYPE_APPLICATION_OVERLAY,
                WindowManager.LayoutParams.FLAG_NOT_FOCUSABLE | WindowManager.LayoutParams.FLAG_NOT_TOUCHABLE
                        | WindowManager.LayoutParams.FLAG_HARDWARE_ACCELERATED, PixelFormat.TRANSLUCENT);
        place.gravity = Gravity.BOTTOM | Gravity.CENTER_HORIZONTAL;
        place.y = px(28f);
        try {
            windows.addView(target, place);
            cross = target;
            target.setAlpha(0f);
            target.animate().alpha(1f).setDuration(160).start();
        } catch (Throwable e) {
            Log.w(TAG, "popup cross: " + e);
        }
    }

    private void dropCross() {
        overCross = false;
        Cross old = cross;
        cross = null;
        if (old != null) {
            try {
                windows.removeViewImmediate(old);
            } catch (Throwable e) {
                Log.w(TAG, "popup cross: " + e);
            }
        }
    }

    private static final class Cross extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final float dp;
        private final int[] at = new int[2];
        private boolean held;

        Cross(Context context, float dp) {
            super(context);
            this.dp = dp;
            paint.setStrokeCap(Paint.Cap.ROUND);
            paint.setStrokeWidth(2.4f * dp);
        }

        boolean near(float rawX, float rawY) {
            if (getWidth() == 0) {
                return false;
            }
            getLocationOnScreen(at);
            return Math.hypot(rawX - at[0] - getWidth() / 2f, rawY - at[1] - getHeight() / 2f) < 60f * dp;
        }

        void hold(boolean held) {
            this.held = held;
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            float x = getWidth() / 2f;
            float y = getHeight() / 2f;
            float arm = 7.5f * dp;
            paint.setColor(held ? 0xF0D0393B : 0xD01C1B1F);
            canvas.drawCircle(x, y, (held ? 34f : 28f) * dp, paint);
            paint.setColor(0xFFFFFFFF);
            canvas.drawLine(x - arm, y - arm, x + arm, y + arm, paint);
            canvas.drawLine(x - arm, y + arm, x + arm, y - arm, paint);
        }
    }
}
