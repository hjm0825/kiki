"""Configure the isolated T100 profile used by the native TAD coordinator."""

import argparse
import json
import math
from pathlib import Path
import shutil
import sqlite3
from xml.etree import ElementTree as ET

import yaml

from release_store import registered
from module_registry import scheme_list, set_ego_scheme
from coordinator_commands import TRAFFIC_COMMAND_TIMEOUT_MS


def add_t100(catalog, spec):
    document = ET.parse(catalog)
    cars = document.find("Catalog[@name='CarCatalog']")
    existing = cars.find("Vehicle[@name='T100']")
    if existing is not None:
        cars.remove(existing)
    vehicle = ET.SubElement(cars, 'Vehicle', name='T100', vehicleCategory='car')
    dims, envelope = spec['dimensions'], spec['envelope_m']
    box = ET.SubElement(vehicle, 'BoundingBox')
    ET.SubElement(box, 'Center', x=str((envelope['front'] - envelope['rear']) / 2),
                  y=str((envelope['left'] - envelope['right']) / 2), z=str(dims['height_m'] / 2))
    ET.SubElement(box, 'Dimensions', **{key: str(dims[key + '_m']) for key in ('width','length','height')})
    limits = spec['kinematics']
    ET.SubElement(vehicle, 'Performance', maxSpeed=str(limits['maximum_speed_mps']),
                  maxAcceleration=str(limits['drive_acceleration_mps2']), maxDeceleration=str(limits['brake_deceleration_mps2']))
    axles = ET.SubElement(vehicle, 'Axles')
    for side in ('front', 'rear'):
        wheel = spec['wheel_centres'][side + '_left']
        ET.SubElement(axles, side.title() + 'Axle', trackWidth=str(spec['track_m'][side]),
                      positionX=str(dims['wheelbase_m'] if side == 'front' else 0),
                      maxSteering=str(math.radians(spec['equivalent_front_steer_limit_deg']) if side == 'front' else 0),
                      positionZ=str(wheel['z_up_m']), wheelDiameter=str(2 * wheel['radius_m']))
    props = ET.SubElement(vehicle, 'Properties')
    for key, value in [('controller','P1_Planning + C1_Control'), ('SensorGroup','1'), ('model3d','t100/t100.fbx'), ('Alias','T100'), ('interfaceCategory','ego')]:
        ET.SubElement(props, 'Property', name=key, value=value)
    ET.SubElement(vehicle, 'ReferencePoint', origin='RearAxle_SnappedToGround')
    document.write(catalog, encoding='utf-8', xml_declaration=True)


def configure(root, app, profile, *, internal_pair=None):
    """Use the installed registry except for an explicitly isolated, fresh MVP profile."""
    if internal_pair is not None and (profile.exists() or profile.parent == root/'runs/tad-sim'):
        raise ValueError('内部候选必须使用新的独立调度目录')
    service = app / 'service'
    sysdir, data = profile / 'sys', profile / 'data'
    for directory in (sysdir, data, profile / 'log', sysdir / 'scenario/scene',
                      data / 'scenario/scene', data / 'scenario/hadmap'):
        directory.mkdir(parents=True, exist_ok=True)
    template = (service / 'local_service.config.in').read_text()
    for name, value in [('InstallDirectory', service), ('ModuleLogDirectory', profile / 'log'),
                        ('appDataPath', data / 'service_data')]:
        template = template.replace('@{' + name + '}', str(value))
    config = json.loads(template)
    launcher = root/'tools/tad_sim/run_module.sh'
    if internal_pair is None:
        entries = registered(profile.parent/'modules')
    else:
        entries, launcher = internal_pair
        if len(entries)!=2 or not launcher.is_file():
            raise ValueError('内部组合或接入入口缺失')
    traffic = next(c for c in config['configs'] if c['name'] == 'Traffic')
    traffic.update(execPeriod=50, responseTime=50, initArgs={'random_seed': '55'},
                   cmdTimeout=TRAFFIC_COMMAND_TIMEOUT_MS)
    config['configs'] = [traffic]
    weather = next((c for c in config.get('defaultLaunch', []) if c['name']=='Enviroment'), None)
    if weather:
        weather.update(execPeriod=50, responseTime=50)
        config['configs'].append(weather)
    for item in entries:
        name = item['name']
        config['configs'].append(dict(name=name, execPeriod=50, responseTime=50,
            endpoint='', initArgs={}, cmdTimeout=120000, stepTimeout=60000,
            autoLaunch=True, depPaths=[], soPath='', binPath='/bin/bash',
            binArgs=[str(launcher), name],
            category=103 if name.startswith('P') else 104))
    pairs = [(v['name'],c['name']) for v in entries if v['name'].startswith('P')
             for c in entries if c['name'].startswith('C') and (c['interface'],c['protocol_sha256'])==(v['interface'],v['protocol_sha256'])]
    if not pairs:
        raise ValueError('请先导入一个规划模块和一个兼容的控制模块')
    default = ('P1_Planning','C1_Control')
    pairs.sort(key=lambda pair: (pair != default,pair))
    # Native scenes store the scheme ID. Keep existing IDs when a compatible
    # release is added, even when its name sorts before a previously imported one.
    database = data / 'service.sqlite'
    with sqlite3.connect(database) as db:
        # The native scheduler writes group assignments while the desktop polls this database.
        db.execute('PRAGMA journal_mode=WAL').fetchone()
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='module_config'").fetchone():
            # The native coordinator keeps settings in SQLite once the profile exists.
            db.execute("UPDATE module_config SET cmd_timeout=? WHERE name='Traffic' AND cmd_timeout < ?",
                       (TRAFFIC_COMMAND_TIMEOUT_MS, TRAFFIC_COMMAND_TIMEOUT_MS))
            if weather:
                db.execute('INSERT OR IGNORE INTO module_config '
                           '(name,exec_period,response_time,init_args,auto_launch,dep_paths,so_path,'
                           'bin_path,bin_args,cmd_timeout,step_timeout,category,shadow_id) '
                           "VALUES ('Enviroment',50,50,'',1,?,?,'','',?,?,1,0)",
                           ('\n'.join(weather['depPaths']), weather['soPath'],
                            weather['cmdTimeout'], weather['stepTimeout']))
        db.execute('CREATE TABLE IF NOT EXISTS multiego_scheme '
                   '(name TEXT PRIMARY KEY NOT NULL, scheme_id INTEGER, type INTEGER)')
        existing = {}
        if db.execute("SELECT 1 FROM sqlite_master WHERE name='module_scheme'").fetchone():
            existing = dict(db.execute('SELECT name, id FROM module_scheme'))
            if weather:
                db.execute("UPDATE module_scheme SET modules=? WHERE id=99999 AND name='TADSIM_GLOBAL' "
                           "AND modules='Traffic:50'", ('Traffic:50\nEnviroment:50',))
        previous = db.execute("SELECT scheme_id FROM multiego_scheme WHERE name='Ego_001'").fetchone()
        next_id = max((value for value in existing.values() if 0 < value < 99999), default=0) + 1
        schemes = []
        for v, c in pairs:
            name = v + ' + ' + c
            identifier = existing.get(name)
            if identifier is None:
                if next_id >= 99999:
                    raise ValueError('原生主车方案编号已用完')
                identifier = next_id
                next_id += 1
            schemes.append(dict(id=identifier, name=name, modules=[
                dict(name=v, priority=50), dict(name=c, priority=50)]))
        preset_names = {s['name'] for s in schemes}
        for saved in scheme_list(db) if existing else ():
            if saved['name'] in preset_names or (saved['planning'], saved['control']) not in pairs:
                continue
            schemes.append(dict(id=saved['id'], name=saved['name'], modules=[
                dict(name=saved['planning'], priority=50), dict(name=saved['control'], priority=50)]))
        active_id = previous[0] if previous and any(s['id'] == previous[0] for s in schemes) else schemes[0]['id']
        set_ego_scheme(db, active_id)
    schemes.append(dict(id=99999,name='TADSIM_GLOBAL',modules=[dict(name='Traffic',priority=50)]))
    if weather:
        schemes[-1]['modules'].append(dict(name=weather['name'],priority=50))
    config['scheme'] = dict(active=active_id,schemes=schemes)
    config.update(defaultLaunch=[], playControlRate=100, scenarioTimeLimit=0,
                  coordinationMode=1, autoReset=True)
    (sysdir / 'local_service.config').write_text(json.dumps(config, ensure_ascii=False, indent=2))
    kpi = service / 'default_grading_kpi.json'
    if kpi.is_file():
        shutil.copyfile(kpi, sysdir / kpi.name)
    for source in (service / 'Catalogs', app / 'scenario/sensors'):
        if source.is_dir():
            for base in (sysdir, data):
                target = base / 'scenario' / source.name
                if not target.exists():
                    shutil.copytree(source, target)
    spec = yaml.safe_load((root / 'vehicle/t100.yaml').read_text())
    for base in (sysdir, data):
        catalog = base / 'scenario/Catalogs/Vehicles/default.xosc'
        add_t100(catalog, spec)
        if internal_pair is not None:
            doc = ET.parse(catalog)
            prop = doc.find(".//Vehicle[@name='T100']/Properties/Property[@name='controller']")
            prop.set('value', schemes[0]['name'])
            doc.write(catalog, encoding='utf-8', xml_declaration=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('app', type=Path)
    parser.add_argument('profile', type=Path)
    args = parser.parse_args()
    configure(Path(__file__).resolve().parents[2], args.app.resolve(), args.profile.resolve())
