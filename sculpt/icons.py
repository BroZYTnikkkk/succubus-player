# Succubus Player for exteraGram. Copyright 2026 BroNik (@BroZYTnikkkk).

"""Icons the client does not have, drawn from paths once (never per frame). A name here is used like a drawable's
name in the icon lists (common.PANEL_TABS): where it is not known, the next name in the list is taken."""

from java import jclass, jint

from .common import _dp


def _house():
    """Home: an outlined house with a round-topped door (BroNik 2026-12-08), in a 24 dp box like the client's."""
    Path = jclass("android.graphics.Path")
    path = Path()
    path.moveTo(4.5, 10.2)
    path.lineTo(12.0, 4.0)
    path.lineTo(19.5, 10.2)
    path.lineTo(19.5, 18.5)
    path.quadTo(19.5, 20.0, 18.0, 20.0)
    path.lineTo(6.0, 20.0)
    path.quadTo(4.5, 20.0, 4.5, 18.5)
    path.close()
    path.moveTo(9.75, 20.0)
    path.lineTo(9.75, 15.25)
    path.arcTo(jclass("android.graphics.RectF")(9.75, 13.0, 14.25, 17.5), 180.0, 180.0, False)
    path.lineTo(14.25, 20.0)
    return path


PATHS = {"sculpt_house": (_house, 1.9)}  # name -> (path in a 24 x 24 box, stroke width in that box)


def drawn(name):
    """A new drawable for one of PATHS, None for any other name."""
    entry = PATHS.get(name)
    if entry is None:
        return None
    make, width = entry
    shape = jclass("android.graphics.drawable.ShapeDrawable")(jclass("android.graphics.drawable.shapes.PathShape")(make(), 24.0, 24.0))
    Paint = jclass("android.graphics.Paint")
    paint = shape.getPaint()
    paint.setAntiAlias(True)
    paint.setStyle(Paint.Style.STROKE)
    paint.setStrokeWidth(width)
    paint.setStrokeCap(Paint.Cap.ROUND)
    paint.setStrokeJoin(Paint.Join.ROUND)
    paint.setColor(jint(-16777216))
    shape.setIntrinsicWidth(_dp(24))
    shape.setIntrinsicHeight(_dp(24))
    return shape
