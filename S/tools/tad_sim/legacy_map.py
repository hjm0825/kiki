"""Read the geometry of archived ring runs."""
import math


def _sample_bezier(control_points, resolution: float = 0.05):
    """Sample the map's MultiPoint Bezier representation like route_map_server."""
    degree = len(control_points) - 1
    sampled = [control_points[0]]
    previous = sampled[0]
    for step in range(1001):
        t = step / 1000.0
        x = 0.0
        y = 0.0
        for index, control in enumerate(control_points):
            factor = (
                math.comb(degree, index)
                * ((1.0 - t) ** (degree - index))
                * (t ** index)
            )
            x += control[0] * factor
            y += control[1] * factor
        current = (x, y)
        if math.hypot(current[0] - previous[0], current[1] - previous[1]) >= resolution:
            sampled.append(current)
            previous = current
    if math.hypot(
        control_points[-1][0] - sampled[-1][0],
        control_points[-1][1] - sampled[-1][1],
    ) > 1e-9:
        sampled.append(control_points[-1])
    return sampled
