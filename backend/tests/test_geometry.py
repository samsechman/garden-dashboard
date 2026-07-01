"""
Pure unit tests for app.geometry — no DB/fixtures needed.

Covers:
- Rectangle-rectangle overlap (including touching edges, containment, identical)
- Circle-circle overlap (including exact tangency)
- Rectangle-circle overlap (including argument-order dispatch)
- shapes_overlap dispatch routing
- fits_within_bounds (inclusive edges, negative coords, overflow)
"""
from app.geometry import (
    _circle_circle_overlap,
    _rect_circle_overlap,
    _rect_rect_overlap,
    fits_within_bounds,
    shapes_overlap,
)


# ── Rectangle-rectangle ──────────────────────────────────────────────────────

class TestRectRectOverlap:
    def test_clearly_overlapping(self):
        assert _rect_rect_overlap(0, 0, 10, 10, 5, 5, 10, 10) is True

    def test_clearly_separated(self):
        assert _rect_rect_overlap(0, 0, 10, 10, 100, 100, 10, 10) is False

    def test_exactly_touching_edges_not_overlap(self):
        assert _rect_rect_overlap(0, 0, 10, 10, 10, 0, 10, 10) is False

    def test_one_fully_inside_other(self):
        assert _rect_rect_overlap(0, 0, 20, 20, 5, 5, 5, 5) is True

    def test_identical_rectangles(self):
        assert _rect_rect_overlap(0, 0, 10, 10, 0, 0, 10, 10) is True


# ── Circle-circle ─────────────────────────────────────────────────────────────

class TestCircleCircleOverlap:
    def test_overlapping(self):
        # centers at (5,5) r=5 and (8,5) r=5 -> distance 3 < 10
        assert _circle_circle_overlap(0, 0, 10, 10, 3, 0, 10, 10) is True

    def test_far_apart(self):
        assert _circle_circle_overlap(0, 0, 10, 10, 1000, 1000, 10, 10) is False

    def test_exactly_tangent_not_overlap(self):
        # circle1: center (5,5) r=5; circle2: center (15,5) r=5 -> distance 10 == r1+r2
        assert _circle_circle_overlap(0, 0, 10, 10, 10, 0, 10, 10) is False


# ── Rectangle-circle ──────────────────────────────────────────────────────────

class TestRectCircleOverlap:
    def test_circle_center_inside_rectangle(self):
        # rect [0,10]x[0,10]; circle center (5,5) r=2
        assert _rect_circle_overlap(0, 0, 10, 10, 3, 3, 4, 4) is True

    def test_circle_far_from_rectangle(self):
        assert _rect_circle_overlap(0, 0, 10, 10, 1000, 1000, 4, 4) is False

    def test_circle_intersecting_rectangle_edge(self):
        # rect [0,10]x[0,10]; circle center (12,5) r=3 -> closest point (10,5), dist 2 < 3
        assert _rect_circle_overlap(0, 0, 10, 10, 9, 2, 6, 6) is True

    def test_circle_near_corner_but_not_touching(self):
        # rect [0,10]x[0,10]; circle center (13,13) r=1 -> closest point (10,10), dist sqrt(18)=4.24 > 1
        assert _rect_circle_overlap(0, 0, 10, 10, 12, 12, 2, 2) is False


# ── shapes_overlap dispatch ───────────────────────────────────────────────────

class TestShapesOverlapDispatch:
    def test_rectangle_rectangle_routes_correctly(self):
        assert shapes_overlap(0, 0, 10, 10, "rectangle", 5, 5, 10, 10, "rectangle") is True
        assert shapes_overlap(0, 0, 10, 10, "rectangle", 100, 100, 10, 10, "rectangle") is False

    def test_circle_circle_routes_correctly(self):
        assert shapes_overlap(0, 0, 10, 10, "circle", 3, 0, 10, 10, "circle") is True
        assert shapes_overlap(0, 0, 10, 10, "circle", 1000, 1000, 10, 10, "circle") is False

    def test_rectangle_circle_both_argument_orders_agree(self):
        # rect [0,10]x[0,10]; circle center (12,5) r=3 -> overlap
        result_rect_first = shapes_overlap(0, 0, 10, 10, "rectangle", 9, 2, 6, 6, "circle")
        result_circle_first = shapes_overlap(9, 2, 6, 6, "circle", 0, 0, 10, 10, "rectangle")
        assert result_rect_first is True
        assert result_circle_first is True
        assert result_rect_first == result_circle_first

    def test_rectangle_circle_no_overlap_both_orders_agree(self):
        result_rect_first = shapes_overlap(0, 0, 10, 10, "rectangle", 1000, 1000, 6, 6, "circle")
        result_circle_first = shapes_overlap(1000, 1000, 6, 6, "circle", 0, 0, 10, 10, "rectangle")
        assert result_rect_first is False
        assert result_circle_first is False
        assert result_rect_first == result_circle_first


# ── fits_within_bounds ────────────────────────────────────────────────────────

class TestFitsWithinBounds:
    def test_fully_inside(self):
        assert fits_within_bounds(5, 5, 10, 10, 100, 100) is True

    def test_overflowing_right_edge(self):
        assert fits_within_bounds(95, 0, 10, 10, 100, 100) is False

    def test_overflowing_bottom_edge(self):
        assert fits_within_bounds(0, 95, 10, 10, 100, 100) is False

    def test_exactly_flush_with_edge_is_inclusive(self):
        assert fits_within_bounds(0, 0, 100, 100, 100, 100) is True

    def test_negative_x_is_false(self):
        assert fits_within_bounds(-1, 0, 10, 10, 100, 100) is False

    def test_negative_y_is_false(self):
        assert fits_within_bounds(0, -1, 10, 10, 100, 100) is False
