"""Geometry and control gates for the TAD vehicle adapter."""
from __future__ import annotations
from dataclasses import dataclass
import math
from typing import Iterable, Optional, Sequence


@dataclass(frozen=True)
class Pose2D:
    x: float
    y: float
    yaw: float


@dataclass(frozen=True)
class GridSpec:
    resolution: float = 0.05
    width: int = 600
    height: int = 400
    origin_x: float = -5.0
    origin_y: float = -10.0

    def validate(self) -> None:
        if not math.isfinite(self.resolution) or self.resolution <= 0.0:
            raise ValueError("grid resolution must be positive and finite")
        if self.width <= 0 or self.height <= 0:
            raise ValueError("grid dimensions must be positive")
        if self.height % 2:
            raise ValueError("grid height must be even for centred local y")
        expected_y = -0.5 * self.height * self.resolution
        if not math.isclose(self.origin_y, expected_y, abs_tol=1e-9):
            raise ValueError("grid origin_y must centre the local y axis")


@dataclass(frozen=True)
class ControlRequest:
    scene_epoch: int
    task_id: str
    sequence: int
    stamp_seconds: float
    throttle: float
    brake: float
    steer: float


@dataclass(frozen=True)
class GatedControl:
    throttle: float
    brake: float
    steer: float
    accepted: bool
    reason: str
    source_sequence: int = 0


def map_to_base(point: tuple[float, float], base_pose: Pose2D) -> tuple[float, float]:
    dx = point[0] - base_pose.x
    dy = point[1] - base_pose.y
    cosine = math.cos(base_pose.yaw)
    sine = math.sin(base_pose.yaw)
    return cosine * dx + sine * dy, -sine * dx + cosine * dy


def oriented_box_corners(
    center_x: float,
    center_y: float,
    yaw: float,
    extent_x: float,
    extent_y: float,
) -> list[tuple[float, float]]:
    """Return four map-frame corners for a planar oriented box."""
    values = (center_x, center_y, yaw, extent_x, extent_y)
    if not all(math.isfinite(value) for value in values):
        raise ValueError("oriented box values must be finite")
    if extent_x <= 0.0 or extent_y <= 0.0:
        raise ValueError("oriented box extents must be positive")
    cosine = math.cos(yaw)
    sine = math.sin(yaw)
    return [
        (
            center_x + cosine * local_x - sine * local_y,
            center_y + sine * local_x + cosine * local_y,
        )
        for local_x, local_y in (
            (-extent_x, -extent_y),
            (extent_x, -extent_y),
            (extent_x, extent_y),
            (-extent_x, extent_y),
        )
    ]


def convex_polygons_overlap(
    first: Sequence[tuple[float, float]],
    second: Sequence[tuple[float, float]],
    clearance: float = 0.0,
) -> bool:
    """Return whether two convex polygons overlap or violate ``clearance``.

    The separating-axis test treats touching as overlap. A positive clearance
    also rejects polygons whose projected gap is smaller than that margin.
    """
    if len(first) < 3 or len(second) < 3:
        raise ValueError("convex polygons require at least three points")
    if clearance < 0.0:
        raise ValueError("clearance must be non-negative")

    for polygon in (first, second):
        for index, start in enumerate(polygon):
            end = polygon[(index + 1) % len(polygon)]
            edge_x = end[0] - start[0]
            edge_y = end[1] - start[1]
            axis_x, axis_y = -edge_y, edge_x
            norm = math.hypot(axis_x, axis_y)
            if norm <= 1e-12:
                continue
            axis_x /= norm
            axis_y /= norm
            first_projection = [x * axis_x + y * axis_y for x, y in first]
            second_projection = [x * axis_x + y * axis_y for x, y in second]
            if (
                max(first_projection) + clearance < min(second_projection)
                or max(second_projection) + clearance < min(first_projection)
            ):
                return False
    return True


def _point_in_polygon(point: tuple[float, float], polygon: Sequence[tuple[float, float]]) -> bool:
    inside = False
    x_value, y_value = point
    previous = polygon[-1]
    for current in polygon:
        if (current[1] > y_value) != (previous[1] > y_value):
            crossing_x = (
                (previous[0] - current[0])
                * (y_value - current[1])
                / (previous[1] - current[1])
                + current[0]
            )
            if x_value <= crossing_x:
                inside = not inside
        previous = current
    return inside


def _orientation(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _segments_intersect(a, b, c, d) -> bool:
    first = _orientation(a, b, c)
    second = _orientation(a, b, d)
    third = _orientation(c, d, a)
    fourth = _orientation(c, d, b)
    return first * second <= 0.0 and third * fourth <= 0.0


def _point_segment_distance(point, start, end) -> float:
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    squared_length = dx * dx + dy * dy
    if squared_length <= 1e-24:
        return math.hypot(point[0] - start[0], point[1] - start[1])
    projection = (
        (point[0] - start[0]) * dx + (point[1] - start[1]) * dy
    ) / squared_length
    projection = max(0.0, min(1.0, projection))
    nearest_x = start[0] + projection * dx
    nearest_y = start[1] + projection * dy
    return math.hypot(point[0] - nearest_x, point[1] - nearest_y)


def convex_polygons_distance(
    first: Sequence[tuple[float, float]],
    second: Sequence[tuple[float, float]],
) -> float:
    """Return the minimum Euclidean boundary distance of two convex polygons."""
    if len(first) < 3 or len(second) < 3:
        raise ValueError("convex polygons require at least three points")
    if convex_polygons_overlap(first, second):
        return 0.0
    first_edges = list(zip(first, first[1:] + first[:1]))
    second_edges = list(zip(second, second[1:] + second[:1]))
    distances = []
    for point in first:
        distances.extend(
            _point_segment_distance(point, start, end)
            for start, end in second_edges
        )
    for point in second:
        distances.extend(
            _point_segment_distance(point, start, end)
            for start, end in first_edges
        )
    return min(distances)


def _polygon_intersects_cell(
    polygon: Sequence[tuple[float, float]],
    minimum_x: float,
    minimum_y: float,
    maximum_x: float,
    maximum_y: float,
) -> bool:
    cell = [
        (minimum_x, minimum_y),
        (maximum_x, minimum_y),
        (maximum_x, maximum_y),
        (minimum_x, maximum_y),
    ]
    if any(
        minimum_x <= x_value <= maximum_x
        and minimum_y <= y_value <= maximum_y
        for x_value, y_value in polygon
    ):
        return True
    if any(_point_in_polygon(corner, polygon) for corner in cell):
        return True
    polygon_edges = list(zip(polygon, polygon[1:] + polygon[:1]))
    cell_edges = list(zip(cell, cell[1:] + cell[:1]))
    return any(
        _segments_intersect(*polygon_edge, *cell_edge)
        for polygon_edge in polygon_edges
        for cell_edge in cell_edges
    )


def rasterize_polygons(
    polygons: Iterable[Sequence[tuple[float, float]]],
    spec: GridSpec,
) -> list[int]:
    """Rasterize base-frame polygons, including thin cell-edge crossings."""
    spec.validate()
    data = [0] * (spec.width * spec.height)
    for polygon in polygons:
        polygon = list(polygon)
        if len(polygon) < 3:
            continue
        x_values = [point[0] for point in polygon]
        y_values = [point[1] for point in polygon]
        first_column = max(
            0, math.floor((min(x_values) - spec.origin_x) / spec.resolution)
        )
        last_column = min(
            spec.width - 1,
            math.floor((max(x_values) - spec.origin_x) / spec.resolution),
        )
        first_row = max(
            0, math.floor((min(y_values) - spec.origin_y) / spec.resolution)
        )
        last_row = min(
            spec.height - 1,
            math.floor((max(y_values) - spec.origin_y) / spec.resolution),
        )
        if first_column > last_column or first_row > last_row:
            continue
        # CARLA actor footprints are convex. Intersect the whole horizontal cell
        # band with their edges once; all columns between the extrema are occupied.
        turns = [_orientation(polygon[i-2], polygon[i-1], polygon[i]) for i in range(len(polygon))]
        convex = (min(turns) > 0 or max(turns) < 0) and len(polygon) <= 4
        edges = list(zip(polygon, polygon[1:] + polygon[:1]))
        for row in range(first_row, last_row + 1):
            minimum_y = spec.origin_y + row * spec.resolution
            if convex:
                maximum_y = minimum_y + spec.resolution
                xs = [x for x, y in polygon if minimum_y <= y <= maximum_y]
                for (ax, ay), (bx, by) in edges:
                    if ay == by:
                        continue
                    for y in (minimum_y, maximum_y):
                        if min(ay, by) <= y <= max(ay, by):
                            xs.append(ax + (y - ay) * (bx - ax) / (by - ay))
                if xs:
                    left = max(first_column, math.ceil((min(xs) - spec.origin_x) / spec.resolution) - 1)
                    right = min(last_column, math.floor((max(xs) - spec.origin_x) / spec.resolution))
                    if left <= right:
                        start = row * spec.width + left
                        data[start:start + right - left + 1] = [100] * (right - left + 1)
                continue
            for column in range(first_column, last_column + 1):
                minimum_x = spec.origin_x + column * spec.resolution
                if _polygon_intersects_cell(
                    polygon,
                    minimum_x,
                    minimum_y,
                    minimum_x + spec.resolution,
                    minimum_y + spec.resolution,
                ):
                    data[row * spec.width + column] = 100
    return data


def sample_polygon_perimeter(
    polygon: Sequence[tuple[float, float]], spacing: float
) -> list[tuple[float, float]]:
    if not math.isfinite(spacing) or spacing <= 0.0:
        raise ValueError("point spacing must be positive and finite")
    points: list[tuple[float, float]] = []
    polygon = list(polygon)
    for start, end in zip(polygon, polygon[1:] + polygon[:1]):
        length = math.dist(start, end)
        count = max(1, math.ceil(length / spacing))
        for index in range(count):
            ratio = index / count
            points.append((
                start[0] + ratio * (end[0] - start[0]),
                start[1] + ratio * (end[1] - start[1]),
            ))
    return points


class ControlGate:
    """Validate command identity, ordering, timestamps, and actuator values."""

    def __init__(self, timeout_seconds: float = 0.5) -> None:
        if timeout_seconds <= 0.0:
            raise ValueError("control timeout must be positive")
        self.timeout_seconds = timeout_seconds
        self._latest: Optional[ControlRequest] = None
        self._received_monotonic: Optional[float] = None
        self._last_sequence: Optional[int] = None
        self._rejection = "no_command"

    def reset(self) -> None:
        self._latest = None
        self._received_monotonic = None
        self._last_sequence = None
        self._rejection = "no_command"

    def receive(
        self,
        command: ControlRequest,
        *,
        scene_epoch: int,
        task_id: str,
        now_sim: float,
        now_monotonic: float,
    ) -> bool:
        values = (command.stamp_seconds, command.throttle, command.brake, command.steer)
        if not all(math.isfinite(value) for value in values):
            self._rejection = "non_finite"
            return False
        if command.scene_epoch != scene_epoch or command.task_id != task_id:
            self._rejection = "context_mismatch"
            return False
        if self._last_sequence is not None and command.sequence <= self._last_sequence:
            self._rejection = "sequence_not_increasing"
            return False
        if command.stamp_seconds > now_sim + 1e-6:
            self._rejection = "future_stamp"
            return False
        if now_sim - command.stamp_seconds > self.timeout_seconds:
            self._rejection = "stale_on_arrival"
            return False
        if not (
            0.0 <= command.throttle <= 1.0
            and 0.0 <= command.brake <= 1.0
            and -1.0 <= command.steer <= 1.0
        ):
            self._rejection = "range_error"
            return False
        self._latest = command
        self._received_monotonic = now_monotonic
        self._last_sequence = command.sequence
        self._rejection = ""
        return True

    def output(
        self,
        *,
        scene_epoch: int,
        task_id: str,
        now_sim: float,
        now_monotonic: float,
        control_allowed: bool,
        faulted: bool = False,
    ) -> GatedControl:
        if faulted:
            return self._brake("fault")
        if not control_allowed:
            return self._brake("control_not_allowed")
        if self._latest is None or self._received_monotonic is None:
            return self._brake(self._rejection)
        command = self._latest
        if command.scene_epoch != scene_epoch or command.task_id != task_id:
            return self._brake("context_changed")
        if (
            now_sim - command.stamp_seconds > self.timeout_seconds
            or now_monotonic - self._received_monotonic > self.timeout_seconds
        ):
            return self._brake("timeout")
        throttle = command.throttle
        brake = command.brake
        if brake > 0.0:
            throttle = 0.0
        return GatedControl(
            throttle, brake, command.steer, True, "accepted", command.sequence
        )

    @staticmethod
    def _brake(reason: str) -> GatedControl:
        return GatedControl(0.0, 1.0, 0.0, False, reason)
