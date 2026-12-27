from adapter.scene_events import inside
from probes.formal_polygon_check import probe,rectangle


def test_closed_edges_not_half_open():
    area = rectangle(180.,210.)
    samples = [(x,370.,area) for x in (179.95,180.,180.05,209.95,210.,210.05)]
    native,files = probe(samples)
    assert 'geo_lib/src/geo_ulti.cpp' in files
    assert native==[False,True,True,True,True,False]
    assert [inside((x,y),ring[:-1]) for x,y,ring in samples]==[False,True,True,True,False,False]
