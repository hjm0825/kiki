import gzip
import json
from xml.etree import ElementTree as ET

import pytest
import yaml

from adapter.adapter_core import Pose2D
from first_trace import T100
from formal_bend import arcs
from formal_bend_export import check,model,segment
from formal_scene import _source
from probes.formal_bend_export_check import sample
from site_map import files


@pytest.fixture(scope='module')
def rows():
    return json.loads(gzip.decompress(_source().read_bytes()))['conditions']


@pytest.mark.parametrize('turns',[[-90],[90],[90,-90],[-90,90]])
def test_export_and_join(rows,turns):
    row = next(r for r in rows if r['params'].get('turns_deg')==turns and
               r['params'].get('radius_m')==4 and r['params'].get('width_m')==1.6)
    poses = []
    parts = 2
    data = check(row,parts,poses)
    assert data['roads']==parts*len(turns)
    assert data['curve_m']<.00002<data['chord_in_m']
    path = arcs(row,Pose2D(150.,150.,0.))
    measured = sample(path,poses,yaml.safe_load(T100.read_bytes())['envelope_m'],parts)
    assert measured['intruding'] and (measured['overlaps']>0)==(len(turns)==2)


def test_xml_tangent_and_length(rows):
    row = next(r for r in rows if r['clause']=='Q21.7')
    path = arcs(row,Pose2D(150.,150.,0.))
    source = model(path,2)
    road = ET.fromstring(files(source)[1]['roads.xodr']).find("road[@name='arc_0']")
    ref = source.references['arc_0']
    road.set('length','9')
    with pytest.raises(ValueError,match='弦长'):
        segment(path[0],ref,road,0,2)
    road.find('planView/geometry').set('hdg','0.1')
    with pytest.raises(ValueError,match='切向'):
        segment(path[0],ref,road,0,2)
