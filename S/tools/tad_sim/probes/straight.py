"""Q18 直道探测，限定为一条两车道直路，不作为通用地图导入器。"""
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time
from urllib.parse import urlencode
from urllib.request import urlopen
from xml.etree import ElementTree as ET

from city_map import CityMap, NORMAL_EDGE
from native_scene import native_pose

ROAD = 'probe_100m.xodr'


def fixture(out):
    nodes = [dict(type='Feature', properties=dict(id=key, name=key, yaw=0.0),
                  geometry=dict(type='Point', coordinates=[x, 0.0])) for key, x in [('in', 0.), ('out', 100.)]]
    edge = dict(type='Feature', properties=dict(NORMAL_EDGE, id='straight', name='straight',
                startid='in', endid='out', leftlanenum=1, lanewidth=3., roadwidth=6., obstype=1),
                geometry=dict(type='LineString', coordinates=[n['geometry']['coordinates'] for n in nodes]))
    source = out / 'map.json'
    source.write_text(json.dumps(dict(type='FeatureCollection', features=nodes + [edge])))
    (out / 'rules.json').write_text(json.dumps(dict(edge='straight', borrow_left=True)))
    return source


def convert(source, path):
    feature = json.loads(source.read_text())['features'][-1]
    prop = feature['properties']
    length = math.dist(*feature['geometry']['coordinates'])
    width, speed = prop['lanewidth'], prop['maxspeed']
    left = (prop['leftlanenum'] + .5) * width
    xml = ET.fromstring(f"""<OpenDRIVE>
    <header revMajor="1" revMinor="4" name="straight" version="1.00" date="" north="5" south="0" east="{length}" west="0">
      <geoReference>+proj=tmerc +lat_0=31 +lon_0=121 +k=1 +x_0=0 +y_0=0 +datum=WGS84 +units=m +no_defs</geoReference>
    </header>
    <road name="straight" id="1" junction="-1" length="{length}">
      <link/><planView><geometry s="0" x="0" y="{left}" hdg="0" length="{length}"><line/></geometry></planView>
      <elevationProfile><elevation s="0" a="0" b="0" c="0" d="0"/></elevationProfile>
      <lateralProfile/><lanes><laneSection s="0">
        <center><lane id="0" type="none" level="false"><link/>
        <roadMark sOffset="0" type="solid" weight="standard" color="white" width="0.15" laneChange="none"/></lane></center>
        <right/>
      </laneSection></lanes>
    </road></OpenDRIVE>""")
    for num, line in [('-1', 'broken'), ('-2', 'solid')]:
        lane = ET.SubElement(xml.find('.//right'), 'lane', id=num, type='driving', level='false')
        ET.SubElement(lane, 'link')
        ET.SubElement(lane, 'width', sOffset='0', a=str(width), b='0', c='0', d='0')
        ET.SubElement(lane, 'roadMark', sOffset='0', type=line, weight='standard', color='white',
                      width='0.15', laneChange='both' if line == 'broken' else 'none')
        ET.SubElement(lane, 'material', sOffset='0', surface='asphalt', friction='0.8', roughness='0')
        ET.SubElement(lane, 'speed', sOffset='0', max=str(speed), unit='m/s')
    ET.ElementTree(xml).write(path, encoding='utf-8', xml_declaration=True)


def install(control):
    data = control.state / 'desktop/userdata/data/scenario'
    source = fixture(control.root.parent)
    path = data / 'hadmap' / ROAD
    convert(source, path)
    # 仅在试验实例将城区转换器应用到最小直道，测量往返丢失的信息。
    control.city = city = CityMap.open(path, control.state / 'maps')
    scene_copy(control, city, ROAD)
    return source, path


def scene_copy(control, city, name, goal_x=90, start_pose=(10,0,0)):
    data = control.state / 'desktop/userdata/data/scenario'
    start = native_pose(city, *start_pose)
    goal = native_pose(city, goal_x, 0, 0)
    start_text, goal_text = [f'{lon},{lat},0' for lon, lat, _ in (start, goal)]
    doc = ET.parse(data / 'scene/路口转弯.sim')
    doc.find('mapfile').text = '../hadmap/' + name
    doc.find('mapfile').attrib.update(lon='121', lat='31', alt='0', unrealLevelIndex='0')
    doc.find('info').text = '试验直道'
    doc.find('traffic').text = 'straight_traffic.xml'
    for route in doc.findall('.//route'):
        route.attrib.update(start=start_text, end=goal_text)
    for element in doc.findall('.//InputPath'):
        element.set('points', start_text + ';' + goal_text)
    for element in doc.findall('.//theta'):
        element.text = str(start[2])
    scene = data / 'scene/straight.sim'
    doc.write(scene, encoding='utf-8', xml_declaration=True)
    traffic = ET.parse(data / 'scene/路口转弯_traffic.xml')
    traffic.find('.//route').attrib.update(start=start_text, end=goal_text)
    traffic.write(scene.with_name('straight_traffic.xml'), encoding='utf-8', xml_declaration=True)
    with sqlite3.connect(control.state / 'desktop/userdata/sys/scenario/simu_scene.sqlite') as db:
        db.execute("INSERT INTO scenes VALUES(3,'试验直道',?,'sim')", (str(scene),))


def read_map(source, dest, domain):
    with dest.with_suffix('.log').open('wb') as stream:
        subprocess.run(['bash', '-ec', """
            source /opt/ros/humble/setup.bash
            prefix="$PWD/runs/tad-sim/modules/P1_Planning/install"
            COLCON_CURRENT_PREFIX="$prefix" source "$prefix/local_setup.bash"
            exec /usr/bin/python3 -B tools/tad_sim/probes/map_readback.py "$@"
        """, 'probe', str(source), str(dest)], env=dict(os.environ, ROS_DOMAIN_ID=str(domain)),
                       stdout=stream, stderr=subprocess.STDOUT, timeout=30, check=True)
    return json.loads(dest.read_text())


def hadmap(app, out, path, *, links=False, variants=None):
    # 独立的场景服务资料，避免启动服务时升级现有场景索引。
    user = out / 'view'
    sysdir = user / 'sys/scenario'
    shutil.copytree(app / 'scenario', sysdir)
    data = user / 'data/scenario'
    (data / 'hadmap').mkdir(parents=True)
    (data / 'scene').mkdir()
    shutil.copyfile(path, data / 'hadmap' / ROAD)
    other = ET.parse(path)
    for material in other.findall('.//material'):
        material.set('surface', 'concrete')
    other.write(data / 'hadmap/concrete.xodr', encoding='utf-8', xml_declaration=True)
    config = sysdir / 'hadmap_config.xml'
    doc = ET.parse(config)
    variants=variants or {}
    for name,file in variants.items():
        shutil.copyfile(file,data/'hadmap'/name)
    for name in (ROAD, 'concrete.xodr',*variants):
        ET.SubElement(doc.getroot(), 'hadmap', lon='121', lat='31', alt='0',
                      unrealLevelIndex='0', preset='0').text = name
    doc.write(config, encoding='utf-8', xml_declaration=True)
    service = app / 'service'
    result = {}
    with (out / 'hadmap.log').open('wb') as log:
        child = subprocess.Popen([service / 'txSimService', '--scenario_dir=' + str(sysdir),
                                  '--app_dir=' + str(user), '--service_dir=' + str(service / 'scenario_service')],
                                 env=dict(os.environ, LD_LIBRARY_PATH=str(service / 'simdeps')),
                                 stdout=log, stderr=subprocess.STDOUT)
        try:
            commands = [(ROAD, cmd) for cmd in ('loadhadmap', 'getallroaddata', 'getalllanedata',
                                                 'getalllaneboundarydata')]
            if links:
                commands.append((ROAD, 'getalllanelinkdata'))
            commands.extend([('concrete.xodr', 'loadhadmap'), ('concrete.xodr', 'getallroaddata')])
            for name in variants:
                commands.extend((name,cmd) for cmd in ('loadhadmap','getalllanedata',
                                'getalllaneboundarydata','getalllanelinkdata'))
            for name, cmd in commands:
                url = 'http://127.0.0.1:9000/hadmapdata?' + urlencode(dict(cmd=cmd, mapname=name, sampleDistance=1))
                for i in range(80):
                    try:
                        with urlopen(url, timeout=5) as response:
                            prefix='' if name==ROAD else 'concrete_' if name=='concrete.xodr' else name+'/'
                            result[prefix+cmd] = json.load(response)
                        break
                    except OSError:
                        if i == 79 or child.poll() is not None:
                            raise
                        time.sleep(.25)
            (out / 'hadmap.json').write_text(json.dumps(result))
        finally:
            if child.poll() is None:
                child.terminate()
                child.wait(timeout=10)
    return result


def top_view(native, out):
    """根据编辑器服务返回的实点生成等比例俯视试样。"""
    lines = sorted(native['getalllaneboundarydata']['array'], key=lambda b: b['id'])
    lanes = sorted(native['getalllanedata']['array'], key=lambda e: e['id'])
    if len(lines) != 3 or len(lanes) != 2 or not all(
            abs(p['y'] - y) < .002 for obj, y in zip(lines + lanes, (4.5, 1.5, -1.5, 0., 3.))
            for p in obj['array']):
        raise ValueError('直道路界或中心线与源图不符')

    def points(coords):
        return ' '.join(f"{p['x']:.4f},{p['y']:.4f}" for p in coords)

    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1080 170" width="1080" height="170">',
           '<rect width="1080" height="170" fill="#eaf1ef"/>',
           '<g font-family="sans-serif" fill="#213036" font-size="15">',
           '<text x="40" y="27">原生地图服务采样 · 俯视试样</text>',
           '<text x="1040" y="27" text-anchor="end">100 m × 6 m</text>',
           '<text x="140" y="145" text-anchor="middle">起点 10 m</text>',
           '<text x="940" y="145" text-anchor="middle">终点 90 m</text></g>',
           '<g transform="translate(40 100) scale(10 -10)">']
    extent = lines[0]['array'] + lines[-1]['array'][::-1]
    svg.append(f'<polygon points="{points(extent)}" fill="#414f59"/>')
    for line in lines:
        dash = 'stroke-dasharray="3 3"' if line['mark'] == 2 else ''
        svg.append(f'<polyline points="{points(line["array"])}" fill="none" stroke="#fff" stroke-width=".15" {dash}/>')
    for x, color in ((10, '#38d8ae'), (90, '#ffb15a')):
        svg.append(f'<circle cx="{x}" cy="0" r=".56" fill="{color}" stroke="white" stroke-width=".16"/>')
    svg.append('</g></svg>')
    (out / 'straight.svg').write_text('\n'.join(svg) + '\n')
    return dict(boundary_y=[b['array'][0]['y'] for b in lines],
                center_y=[e['array'][0]['y'] for e in lanes],
                lane_speed_field=[e['sl'] for e in lanes],
                marks=[b['mark'] for b in lines],
                material={key: native[prefix + 'getallroaddata']['array'][0]['mat']
                          for key, prefix in [('asphalt', ''), ('concrete', 'concrete_')]})


def probe(control, app):
    out = control.root.parent
    source, path = install(control)
    result = {'direct': read_map(source, out / 'direct.json', 31),
              'roundtrip': read_map(control.city.bundle.effective_path, out / 'roundtrip.json', 32)}
    token = control.prepare({'scene_id': 3, 'record': True})['token']
    job = control.sessions[token]
    # Control 的旧界面名称为常量，避免试验录制误标为城区。
    request = Path(job.path).with_suffix('.t100.json')
    job.manifest['snapshot']['map_name'] = '试验直道'
    request.write_text(json.dumps(job.manifest, ensure_ascii=False))
    control.start(dict(token=token))
    deadline = time.monotonic() + 70
    while not job.completed.wait(.1):
        sample = (control.latest(job).get('packet') or {}).get('sample_ms', -1)
        if sample >= 5000 or time.monotonic() >= deadline:
            control.stop(dict(token=token))
            break
    sdk_file = control.runs / token / 'sdk-execution.json'
    if job.error or not sdk_file.exists():
        raise RuntimeError(job.error or 'SDK 未写入重置证据')
    sdk = json.loads(sdk_file.read_bytes())
    result.update(run_id=token, steps=sdk['steps'], start=sdk['start'], goal=sdk['goal'],
                  task_ms=sdk['task_start_ms'], native_map=Path(sdk['native_reset']['map_file']).name)
    (out / 'straight.json').write_text(json.dumps(result, ensure_ascii=False))
    native = hadmap(app, out, path)
    result['view'] = top_view(native, out)
    if (not sdk['steps'] or sdk['task_start_ms'] is None or
            any(math.dist(sdk[k][:2], (x, 0)) > .03 for k, x in [('start', 10), ('goal', 90)]) or
            not native['loadhadmap'] or not native['concrete_loadhadmap']):
        raise RuntimeError('SDK 或原生地图回读不完整')
    return result
