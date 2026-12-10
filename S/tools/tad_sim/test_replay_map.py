import math
from pathlib import Path

import pytest
from pyproj import Geod, Transformer

from replay_map import CITY_NAME, RING_BUNDLE, ReplayMap, archive_map


def test_native_view_uses_true_heading_and_distinct_recorded_positions():
    projection = '+proj=utm +zone=25 +datum=WGS84 +units=m +no_defs'
    x, y = Transformer.from_crs('EPSG:4326', projection, always_xy=True).transform(-30.56, 51.17)
    # The local frame has grid-east x and begins at an arbitrary projected offset.
    view = ReplayMap(CITY_NAME, projection, (200 - x, 300 - y))
    result = view.frame(dict(frame=dict(x=200, y=300, yaw=0, trajectory=[[201, 300]],
                                       objects=[dict(id=1, x=200, y=302, yaw=1, native_type=1)]),
                             actual_path=[[199, 300], [200, 300]]))
    assert result['ego'][:2] == pytest.approx([-30.56, 51.17], abs=1e-8)
    assert abs(result['ego'][2]) > math.radians(1)
    assert result['actual_path'][-1] == pytest.approx(result['ego'][:2])
    assert result['objects'][0]['lat'] > result['ego'][1]
    assert result['objects'][0]['native_model_id'] == 1
    assert result['trajectory'][0][0] > result['ego'][0]
    missing = view.frame(dict(frame=None, actual_path=[]))
    assert missing['ego'] is None and missing['objects'] == [] and missing['trajectory'] == []


def test_archive_road_5_matches_native_road_with_west_south_offset():
    view, _ = archive_map(Path(__file__).resolve().parents[2], RING_BUNDLE)
    # Native hadmapdata/getallroaddata, t100_ring.xodr, road 5. The desktop
    # registers its tangent-frame origin at the following eight-decimal coordinates.
    native_origin = (-0.00019763, -0.00009044)
    azimuth, _, distance = Geod(ellps='WGS84').inv(*native_origin, *view.wgs84(-11.75, 10.25))
    east = distance * math.sin(math.radians(azimuth))
    north = distance * math.cos(math.radians(azimuth))
    assert (east, north) == pytest.approx((-11.99992903, 10.0003375), abs=.002)
