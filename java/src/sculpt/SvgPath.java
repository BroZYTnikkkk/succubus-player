// Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).
package sculpt;

import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.drawable.ShapeDrawable;
import android.graphics.drawable.shapes.PathShape;

/**
 * SVG path data (M L H V C S Q T A Z, absolute and relative) turned into an android.graphics.Path: the Succubus
 * design's own icons (sculpt/icon_paths.py) are kept as such strings. A framework Path, so Python can hold it.
 * Read once per icon, never per frame. Bad data ends the path where it went wrong.
 */
public final class SvgPath {
    private final String data;
    private int at;

    private SvgPath(String data) {
        this.data = data;
    }

    public static Path parse(String data) {
        Path path = new Path();
        try {
            new SvgPath(data).read(path);
        } catch (RuntimeException ignored) {
            // what was read stands
        }
        return path;
    }

    /** The icon's drawable: a stroked path of the 24 x 24 grid, size px wide. One call instead of Python's ten. */
    public static ShapeDrawable icon(Path path, float width, int size, boolean filled) {
        ShapeDrawable shape = new ShapeDrawable(new PathShape(path, 24f, 24f));
        Paint paint = shape.getPaint();
        paint.setAntiAlias(true);
        paint.setStyle(filled ? Paint.Style.FILL_AND_STROKE : Paint.Style.STROKE);
        paint.setStrokeWidth(width);
        paint.setStrokeCap(Paint.Cap.ROUND);
        paint.setStrokeJoin(Paint.Join.ROUND);
        paint.setColor(0xFF000000);
        shape.setIntrinsicWidth(size);
        shape.setIntrinsicHeight(size);
        return shape;
    }

    private void read(Path path) {
        float x = 0f, y = 0f, startX = 0f, startY = 0f;
        float controlX = 0f, controlY = 0f;  // the last curve's second control point, for S and T
        char last = ' ';
        char command = ' ';
        while (true) {
            skip();
            if (at >= data.length()) {
                return;
            }
            char c = data.charAt(at);
            if (Character.isLetter(c)) {
                command = c;
                at++;
            } else if (command == ' ' || command == 'Z' || command == 'z') {
                return;  // numbers with no command, or after a close: not a path we can read
            } else if (command == 'M') {
                command = 'L';  // more pairs after a move are lines
            } else if (command == 'm') {
                command = 'l';
            }
            boolean relative = Character.isLowerCase(command);
            float ox = relative ? x : 0f;
            float oy = relative ? y : 0f;
            switch (Character.toUpperCase(command)) {
                case 'M':
                    x = ox + number();
                    y = oy + number();
                    path.moveTo(x, y);
                    startX = x;
                    startY = y;
                    break;
                case 'L':
                    x = ox + number();
                    y = oy + number();
                    path.lineTo(x, y);
                    break;
                case 'H':
                    x = ox + number();
                    path.lineTo(x, y);
                    break;
                case 'V':
                    y = oy + number();
                    path.lineTo(x, y);
                    break;
                case 'C': {
                    float x1 = ox + number(), y1 = oy + number();
                    float x2 = ox + number(), y2 = oy + number();
                    x = ox + number();
                    y = oy + number();
                    path.cubicTo(x1, y1, x2, y2, x, y);
                    controlX = x2;
                    controlY = y2;
                    break;
                }
                case 'S': {
                    boolean follows = "CcSs".indexOf(last) >= 0;
                    float x1 = follows ? 2 * x - controlX : x;
                    float y1 = follows ? 2 * y - controlY : y;
                    float x2 = ox + number(), y2 = oy + number();
                    x = ox + number();
                    y = oy + number();
                    path.cubicTo(x1, y1, x2, y2, x, y);
                    controlX = x2;
                    controlY = y2;
                    break;
                }
                case 'Q': {
                    float x1 = ox + number(), y1 = oy + number();
                    x = ox + number();
                    y = oy + number();
                    path.quadTo(x1, y1, x, y);
                    controlX = x1;
                    controlY = y1;
                    break;
                }
                case 'T': {
                    boolean follows = "QqTt".indexOf(last) >= 0;
                    float x1 = follows ? 2 * x - controlX : x;
                    float y1 = follows ? 2 * y - controlY : y;
                    x = ox + number();
                    y = oy + number();
                    path.quadTo(x1, y1, x, y);
                    controlX = x1;
                    controlY = y1;
                    break;
                }
                case 'A': {
                    float rx = number(), ry = number(), turn = number();
                    boolean large = flag(), sweep = flag();
                    float tx = ox + number(), ty = oy + number();
                    arc(path, x, y, rx, ry, turn, large, sweep, tx, ty);
                    x = tx;
                    y = ty;
                    break;
                }
                case 'Z':
                    path.close();
                    x = startX;
                    y = startY;
                    break;
                default:
                    return;
            }
            last = command;
        }
    }

    private void skip() {
        while (at < data.length()) {
            char c = data.charAt(at);
            if (c != ' ' && c != ',' && c != '\n' && c != '\t' && c != '\r') {
                return;
            }
            at++;
        }
    }

    private float number() {
        skip();
        int start = at;
        if (at < data.length() && (data.charAt(at) == '-' || data.charAt(at) == '+')) {
            at++;
        }
        boolean dot = false;
        while (at < data.length()) {
            char c = data.charAt(at);
            if (c >= '0' && c <= '9') {
                at++;
            } else if (c == '.' && !dot) {
                dot = true;
                at++;
            } else if ((c == 'e' || c == 'E') && at + 1 < data.length()) {
                at++;
                if (data.charAt(at) == '-' || data.charAt(at) == '+') {
                    at++;
                }
            } else {
                break;
            }
        }
        if (at == start) {
            throw new IllegalArgumentException("a number at " + at);
        }
        return Float.parseFloat(data.substring(start, at));
    }

    /** An arc's flag: one digit, written with or without a separator after it. */
    private boolean flag() {
        skip();
        char c = data.charAt(at++);
        if (c != '0' && c != '1') {
            throw new IllegalArgumentException("a flag at " + at);
        }
        return c == '1';
    }

    /** An elliptical arc (SVG's endpoint form) as cubic curves, a quarter turn at most each. */
    private static void arc(Path path, float x0, float y0, float rx, float ry, float turnDegrees, boolean large,
                            boolean sweep, float x1, float y1) {
        if (x0 == x1 && y0 == y1) {
            return;
        }
        rx = Math.abs(rx);
        ry = Math.abs(ry);
        if (rx == 0f || ry == 0f) {
            path.lineTo(x1, y1);
            return;
        }
        double phi = Math.toRadians(turnDegrees);
        double cos = Math.cos(phi), sin = Math.sin(phi);
        double dx = (x0 - x1) / 2.0, dy = (y0 - y1) / 2.0;
        double px = cos * dx + sin * dy;
        double py = -sin * dx + cos * dy;
        double scale = (px * px) / (rx * rx) + (py * py) / (ry * ry);
        double rxd = rx, ryd = ry;
        if (scale > 1) {
            rxd *= Math.sqrt(scale);
            ryd *= Math.sqrt(scale);
        }
        double num = rxd * rxd * ryd * ryd - rxd * rxd * py * py - ryd * ryd * px * px;
        double den = rxd * rxd * py * py + ryd * ryd * px * px;
        double root = den == 0 ? 0 : Math.sqrt(Math.max(0, num / den));
        if (large == sweep) {
            root = -root;
        }
        double cxp = root * rxd * py / ryd;
        double cyp = -root * ryd * px / rxd;
        double cx = cos * cxp - sin * cyp + (x0 + x1) / 2.0;
        double cy = sin * cxp + cos * cyp + (y0 + y1) / 2.0;
        double start = Math.atan2((py - cyp) / ryd, (px - cxp) / rxd);
        double end = Math.atan2((-py - cyp) / ryd, (-px - cxp) / rxd);
        double sweepAngle = end - start;
        if (sweep && sweepAngle < 0) {
            sweepAngle += 2 * Math.PI;
        } else if (!sweep && sweepAngle > 0) {
            sweepAngle -= 2 * Math.PI;
        }
        int parts = (int) Math.ceil(Math.abs(sweepAngle) / (Math.PI / 2) - 1e-6);
        parts = Math.max(1, parts);
        double step = sweepAngle / parts;
        double k = 4.0 / 3.0 * Math.tan(step / 4);
        double angle = start;
        for (int i = 0; i < parts; i++) {
            double a1 = angle, a2 = angle + step;
            double c1 = Math.cos(a1), s1 = Math.sin(a1), c2 = Math.cos(a2), s2 = Math.sin(a2);
            double e1x = c1 - k * s1, e1y = s1 + k * c1;
            double e2x = c2 + k * s2, e2y = s2 - k * c2;
            path.cubicTo(
                    (float) (cx + rxd * cos * e1x - ryd * sin * e1y), (float) (cy + rxd * sin * e1x + ryd * cos * e1y),
                    (float) (cx + rxd * cos * e2x - ryd * sin * e2y), (float) (cy + rxd * sin * e2x + ryd * cos * e2y),
                    (float) (cx + rxd * cos * c2 - ryd * sin * s2), (float) (cy + rxd * sin * c2 + ryd * cos * s2));
            angle = a2;
        }
    }
}
