"""Pure spatial-geometry helpers for placement bounds/overlap checks.

No DB/ORM/Pydantic dependency — floats and shape strings in, bool out.
"""


def fits_within_bounds(
    x: float,
    y: float,
    width: float,
    height: float,
    container_width: float,
    container_height: float,
) -> bool:
    """Whether bounding box [x, x+width] x [y, y+height] sits entirely inside
    [0, container_width] x [0, container_height]. Inclusive of the edges.

    Shape-agnostic: circles use the same bounding-box check as rectangles,
    since x/y/width/height already represent a circle's bounding square.
    """
    return x >= 0 and y >= 0 and x + width <= container_width and y + height <= container_height


def _rect_rect_overlap(
    x1: float, y1: float, w1: float, h1: float,
    x2: float, y2: float, w2: float, h2: float,
) -> bool:
    return x1 < x2 + w2 and x1 + w1 > x2 and y1 < y2 + h2 and y1 + h1 > y2


def _circle_circle_overlap(
    x1: float, y1: float, w1: float, h1: float,
    x2: float, y2: float, w2: float, h2: float,
) -> bool:
    cx1, cy1 = x1 + w1 / 2.0, y1 + h1 / 2.0
    cx2, cy2 = x2 + w2 / 2.0, y2 + h2 / 2.0
    # Width/height of a circle's bounding box aren't DB-constrained to be equal,
    # so derive the radius as the average of the two rather than assuming a square.
    r1 = (w1 + h1) / 4.0
    r2 = (w2 + h2) / 4.0
    dx, dy = cx1 - cx2, cy1 - cy2
    return dx * dx + dy * dy < (r1 + r2) ** 2


def _rect_circle_overlap(
    rx: float, ry: float, rw: float, rh: float,
    cx: float, cy: float, cw: float, ch: float,
) -> bool:
    circle_cx, circle_cy = cx + cw / 2.0, cy + ch / 2.0
    radius = (cw + ch) / 4.0
    closest_x = max(rx, min(circle_cx, rx + rw))
    closest_y = max(ry, min(circle_cy, ry + rh))
    dx, dy = closest_x - circle_cx, closest_y - circle_cy
    return dx * dx + dy * dy < radius * radius


def shapes_overlap(
    x1: float, y1: float, w1: float, h1: float, shape1: str,
    x2: float, y2: float, w2: float, h2: float, shape2: str,
) -> bool:
    """Whether two placement bounding shapes genuinely overlap (strict —
    touching/tangent edges do not count)."""
    if shape1 == "rectangle" and shape2 == "rectangle":
        return _rect_rect_overlap(x1, y1, w1, h1, x2, y2, w2, h2)
    if shape1 == "circle" and shape2 == "circle":
        return _circle_circle_overlap(x1, y1, w1, h1, x2, y2, w2, h2)
    if shape1 == "rectangle" and shape2 == "circle":
        return _rect_circle_overlap(x1, y1, w1, h1, x2, y2, w2, h2)
    return _rect_circle_overlap(x2, y2, w2, h2, x1, y1, w1, h1)
