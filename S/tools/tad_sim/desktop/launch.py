#!/usr/bin/env python3
"""Open the pinned, official TAD Sim desktop with the project's navigation panel."""
import argparse
import json
import os
import shutil
import sqlite3
from xml.etree import ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit


HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def overlay(source, target, overrides):
    """Link unmodified distribution resources and copy only customized entry points."""
    target.mkdir(parents=True, exist_ok=True)
    for item in source.iterdir():
        dest = target / item.name
        if item.name in overrides:
            action = overrides[item.name]
            if isinstance(action, dict):
                # An older overlay linked this complete vendor directory.
                if dest.is_symlink():
                    if dest.resolve() != item.resolve():
                        raise RuntimeError(f'桌面覆盖目录指向未知位置：{dest}')
                    dest.unlink()
                overlay(item, dest, action)
            elif action is not None:
                content = action(item.read_text())
                temporary = dest.with_suffix(dest.suffix + '.pending')
                temporary.write_text(content)
                temporary.replace(dest)
        elif not dest.exists():
            if item.name == 'tadsim':
                # /proc/self/exe determines the packaged Electron resource path.
                shutil.copy2(item, dest)
            else:
                dest.symlink_to(item, target_is_directory=item.is_dir())


def relocate_scene_paths(userdata):
    """The native index stores absolute file paths, including user saves."""
    database = userdata / 'sys/scenario/simu_scene.sqlite'
    if not database.is_file():
        return
    with sqlite3.connect(database) as db:
        for scene_id, old in db.execute('SELECT id, path FROM scenes').fetchall():
            source = Path(old)
            for owner in ('data', 'sys'):
                suffix = ('userdata', owner, 'scenario', 'scene')
                matches = [i for i in range(len(source.parts))
                           if source.parts[i:i + len(suffix)] == suffix]
                if not matches:
                    continue
                new = userdata.joinpath(*source.parts[matches[-1] + 1:])
                if new == source:
                    break
                if not new.is_file():
                    raise ValueError(f'场景 {scene_id} 迁移后缺少文件 {new}')
                db.execute('UPDATE scenes SET path=? WHERE id=? AND path=?',
                           (str(new), scene_id, old))
                break


def install_ego_catalog(userdata, profile):
    source = profile / 'data/scenario/Catalogs/Vehicles/default.xosc'
    if not source.is_file():
        return
    vehicle = ET.parse(source).find(".//Vehicle[@name='T100']")
    if vehicle is None:
        return
    visual = ROOT / 'vehicle/models/t100.fbx'
    if not visual.is_file():
        raise ValueError(f'缺少 T100 实车显示模型：{visual}')
    for owner in ('data', 'sys'):
        target = userdata / owner / 'scenario/Catalogs/Vehicles/default.xosc'
        if not target.is_file():
            continue
        model_dir = target.parents[2] / 'models/t100'
        model_dir.mkdir(parents=True, exist_ok=True)
        for asset in (visual, visual.with_name('thumbnail_t100.png')):
            dest = model_dir / asset.name
            if not dest.is_file() or dest.read_bytes() != asset.read_bytes():
                shutil.copyfile(asset, dest)
        tree = ET.parse(target)
        catalog = tree.find("Catalog[@name='CarCatalog']")
        if catalog is None:
            continue
        target_vehicle = catalog.find("Vehicle[@name='T100']")
        added = target_vehicle is None
        if target_vehicle is None:
            catalog.append(vehicle)
            target_vehicle = vehicle
        props = target_vehicle.find('Properties')
        model = props.find("Property[@name='model3d']")
        if model is not None and model.get('value') == 't100/t100.fbx' and not added:
            continue
        if model is None:
            model = ET.SubElement(props, 'Property', name='model3d')
        model.set('value', 't100/t100.fbx')
        temporary = target.with_suffix('.tmp')
        tree.write(temporary, encoding='utf-8', xml_declaration=True)
        temporary.replace(target)


def extend_main(source):
    # Tencent's Electron main process owns the scene/map server. The project
    # launcher already owns the coordinator, so keep exactly one of each.
    patches = [
        ('d(t,[`--root=${u}`,`--logdir=${f.debugLog}`],{env:e})', 'void 0'),
        ('const r=o(e,t,n);r.on("exit"', 'const r=o(e,t,n);'
         'require("./t100-scene-ready.cjs").track(r,f.debugLogScenarioService);r.on("exit"'),
    ]
    wait_start = 'N(),await function(){let e=null,t=null,n=!1,r=!1,i=0;'
    wait_end = '}())}catch(e){console.log("start service failed: ",e)}u.show(),u.loadURL(r)'
    if source.count(wait_start) != 1 or source.count(wait_end) != 1:
        raise RuntimeError('无法识别 TAD Sim 1.0.0 场景服务就绪检查')
    start = source.index(wait_start)
    end = source.index(wait_end, start) + len(wait_end)
    patches.append((source[start:end],
        'u.show(),await N(),await require("./t100-scene-ready.cjs").wait(I,$))}'
        'catch(error){console.error("start service failed:",error);'
        'if(error.sceneExitCode!==101){const electron=require("electron");'
        'electron.dialog.showErrorBox("TAD SIM",String(error.message||error));'
        'electron.app.quit()}return}u.show(),u.loadURL(r)'))
    for old, new in patches:
        if source.count(old) != 1:
            raise RuntimeError('无法识别 TAD Sim 1.0.0 场景服务启动入口')
        source = source.replace(old, new)
    return source


def geometry_patches():
    # The v1.0.0 scene service writes boundingBoxCenter into dimensions.
    # Keep the native save/split-file workflow and validate its output before announcing success.
    return [
        ('const Ue=ze,qe=SimuSceneParser.saveSceneURL,',
         'const sizeTicket=ae.infos.type==="sim"?await window.t100BeforeSave(V,z):null,'
         'Ue=ze,qe=SimuSceneParser.saveSceneURL,'),
        ('return ae.infos.sceneId=Pt.sceneid,Pt;',
         'return sizeTicket&&await window.t100AfterSave(Pt.id??Pt.sceneid,sizeTicket),'
         'ae.infos.sceneId=Pt.id??Pt.sceneid,Pt;'),
        ('V("updateState",{trafficAI:oe}),!0}async function unloadScenario',
         'V("updateState",{trafficAI:oe}),await window.t100InspectGeometry(ae),!0}async function unloadScenario'),
    ]


def workspace_patches():
    """Bind project sessions to the pinned native Vue components without driving WorldSim."""
    state = 'window.t100Native.desktop'
    home = ('createVNode(pe,{class:"player-editor-content"}),'
            'e.isPlaying?(openBlock(),createBlock(_e,{key:1})):createCommentVNode("",!0),'
            'e.isPlaying?(openBlock(),createBlock(xe,{key:2})):createCommentVNode("",!0)]),'
            'e.isPlaying?(openBlock(),createBlock(Ce,{key:0})):createCommentVNode("",!0),e.isModifying?')
    return [
        # The route helper uses a shared yellow line material. Measurement and HD map
        # markings have separate materials. Keep the point geometry available to picking.
        ('EditorCurve.PathMat=new LineBasicMaterial({color:16776960,',
         'EditorCurve.PathMat=new LineBasicMaterial({visible:false,color:16776960,'),
        ('addToScene(V){V.add(this.sprite),V.add(this.box)}',
         'addToScene(V){if(!/-(SE|R)-Start$/.test(this.text)){V.add(this.sprite);V.add(this.box)}}'),
        (home, home.replace('e.isPlaying?', f'(e.isPlaying||{state}.nav||{state}.history)?')
                   .replace('e.isModifying?', f'(e.isModifying&&!{state}.nav&&!{state}.history)?')),
        ('buttonObject(){const{playingStatus:e}=this;',
         'playingMode(){const d='+state+';return d.nav||d.history?"single":this.$store.state.scenario.playingMode},'
         'timestamp(){const d='+state+';return d.nav||d.history?d.time:this.$store.state.scenario.timestamp},'
         'buttonObject(){const d='+state+';if(d.nav||d.history){const run=d.nav?d.phase==="running":d.playing;'
         'return {play:{vif:!run,enabled:d.history||d.phase==="paused"},pause:{vif:run},step:{enabled:false},'
         'stop:{enabled:d.phase!=="stopping"}}}if(d.deferredWorld!=null&&d.deferredWorld===this.currentScenario?.id)'
         'return {play:{vif:true,enabled:true},pause:{vif:false},step:{enabled:false},stop:{enabled:false}};'
         'const{playingStatus:e}=this;'),
        # Opening the library must not schedule the highlighted WorldSim before the
        # user chooses a project recording. Clicking a native playlist row still runs resetScenario.
        ('try{await player.scenario.updateHadmapInfo(),await z("resetScenario",e.currentScenario),',
         'try{await player.scenario.updateHadmapInfo(),window.t100Native.desktop.deferredWorld=e.currentScenario.id,'
         'V("updateState",{playingStatus:"uninitialized"}),'),
        ('async function resetScenario({dispatch:e,commit:V,state:z},re){',
         'async function resetScenario({dispatch:e,commit:V,state:z},re){window.t100Native.desktop.deferredWorld=null;'),
        ('await z("module-set/activeModuleSet",ue,{root:!0})}function play(e)',
         'await z("module-set/activeModuleSet",ue,{root:!0});return oe.some(ego=>ego.name==="T100")}function play(e)'),
        (',await ae("switchScenarioModuleSet",oe),ae("pb-config/resetChosenPbConfigList",void 0,{root:!0}),'
         'electron$e.modules.setup(ie,async(ue,le)=>{',
         ';const projectEgo=await ae("switchScenarioModuleSet",oe);'
         'ae("pb-config/resetChosenPbConfigList",void 0,{root:!0});'
         'await window.t100World.setup(V,projectEgo,electron$e.modules.setup.bind(electron$e.modules),'
         'async(ue,le)=>{'),
        ('de===13?await showSuccessMessage(_e):await showErrorMessage(_e))})}function unSetup(){'
         'electron$e.modules.unSetup(async(e,V)=>{',
         'de===13?await showSuccessMessage(_e):await showErrorMessage(_e))}).catch(async err=>{'
         'window.t100Native.desktop.autoplay=null;re("updateState",{playingStatus:"uninitialized",loading:false});'
         'await showErrorMessage(String(err))})}function unSetup(){const released=window.t100World.current();'
         'electron$e.modules.unSetup(async(e,V)=>{if(e.retCode===1||e.retCode===2)await window.t100World.release(released);'),
        ('async function afterPlayFinished(e,V){const{state:z,rootState:re,',
         'async function afterPlayFinished(e,V){const wasWorld=await window.t100World.release(window.t100World.current());'
         'const{state:z,rootState:re,'),
        ('xe&&await ie("setup",he)}}}async function setup(e,V)',
         'if(xe&&wasWorld&&he)window.t100Native.desktop.deferredWorld=he.id;'
         'else if(xe)await ie("setup",he)}}}async function setup(e,V)'),
        ('z.shouldPlayAfterSetup&&play(e),ae("log2world/getLog2WorldConfig"',
         '(z.shouldPlayAfterSetup||window.t100Native.desktop.autoplay===oe)&&'
         '(window.t100Native.desktop.autoplay=null,play(e)),ae("log2world/getLog2WorldConfig"'),
        ('messageBoxSuccess(i18n$1.t("tips.scenarioSavedSuccess")),!0}catch(he)',
         'window.t100Native.desktop.nav||messageBoxSuccess(i18n$1.t("tips.scenarioSavedSuccess")),!0}catch(he)'),
        ('modulesFocus(){return this.modulesActive.filter(',
         'modulesFocus(){if('+state+'.nav)return '+state+'.modules;return this.modulesActive.filter('),
        ('currentMessage(){return this.logMessage&&this.currentLogFileName?',
         'currentMessage(){if('+state+'.nav){const m='+state+'.modules.find(m=>m.name===this.currentName);'
         'return Array.isArray(m?.log)?m.log.join(String.fromCharCode(10)):m?.log}return this.logMessage&&this.currentLogFileName?'),
        ('ae.displayValue?(openBlock(),createBlock(oe,{key:0,data:ae.displayValue,deep:2,',
         f'({state}.nav||ae.displayValue)?(openBlock(),createBlock(oe,{{key:0,data:{state}.nav?'
         f'{state}.messages:ae.displayValue,deep:2,'),
        ('list(){if(Object.keys(this.moduleStatus).length<1)return[];',
         'list(){if('+state+'.nav)return '+state+'.modules.map(m=>({name:m.name,groupName:m.group,'
         'initiated:m.initialized,connected:m.connected,timeCost:m.step_ms??"—",fps:m.fps??"—"}));'
         'if(Object.keys(this.moduleStatus).length<1)return[];'),
        ('disabled:e.status!=="playing",onClick:V[4]||(V[4]=Pt=>e.toggleChartsVisible("moduleChartVisible"))',
         'id:"t100-module-chart-toggle",disabled:e.status!=="playing"&&!'+state+'.nav,onClick:V[4]||(V[4]=Pt=>e.toggleChartsVisible("moduleChartVisible"))'),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', required=True, type=Path)
    parser.add_argument('--api', default='http://127.0.0.1:8786')
    parser.add_argument('--debug-port', type=int)
    args = parser.parse_args()
    base = urlsplit(args.api)
    if base.scheme != 'http' or base.hostname != '127.0.0.1' or base.path not in ('', '/'):
        raise SystemExit('T100 API 必须使用本机回环地址')
    distribution = ROOT / 'vendor/tadsim-1.0.0/opt/tadsim'
    app = distribution / 'resources/app'
    if json.loads((app / 'package.json').read_text())['version'] != '1.0.0':
        raise SystemExit('需要 TAD Sim 单机版 1.0.0')
    state = args.profile.resolve().parent
    target = state / 'desktop/application'
    userdata = state / 'desktop/userdata'
    relocate_scene_paths(userdata)
    install_ego_catalog(userdata, args.profile)

    def extend_index(source):
        if source.count('</body>') != 1:
            raise RuntimeError('无法识别 TAD Sim 编辑器入口')
        return source.replace('</body>', '<link rel="stylesheet" href="./t100-native-shell.css">'
                              '<script src="./t100-native-replay.js"></script>'
                              '<script src="./t100-layers.js"></script>'
                              '<script src="./t100-decision.js"></script>'
                              '<script src="./t100-analysis.js"></script>'
                              '<script src="./t100-comparison.js"></script>'
                              '<script src="./t100-intervention.js"></script>'
                              '<script src="./t100-workspace.js"></script>'
                              '<script src="./t100-modules.js"></script>'
                              '<script src="./t100-map-editor.js"></script>'
                              '<script src="./t100-zones.js"></script>'
                              '<script src="./t100-elements.js"></script>'
                              '<script src="./t100-events.js"></script>'
                              '<script src="./t100-batches.js"></script>'
                              '<script src="./t100-p2.js"></script>'
                              '<script src="./t100-entry.js"></script></body>')

    def extend_editor(source):
        system_scene = userdata / 'sys/scenario/scene'
        presets = [str(system_scene / file.name) for file in (app / 'scenario/scene').iterdir()
                   if file.suffix in ('.sim', '.xosc') and (not (system_scene / file.name).exists()
                   or file.read_bytes() == (system_scene / file.name).read_bytes())]
        # In this desktop the native service returns preset="" for all rows.
        # Hide only unchanged copies of the supplied Tencent demonstrations.
        scene_filter = ('e("updateState",{scenarioList:V.filter(item=>!'+json.dumps(presets)+
                        '.includes(item.path)).map(item=>Object.assign(item,{preset:"0"}))})')
        patches = [
            ('this.getModuleSetList(),this.selectPlanner(0),this.setParamsWidth',
             'this.getModuleSetList(),this.selectPlanner(Math.max(0,this.plannerList.findIndex('
             'p=>p.variable==="T100"))),this.setParamsWidth'),
            ('simViz=new SimViz,conversion=','simViz=(()=>{const viz=new SimViz;'
             'window.t100Native={editor:viz.scenario,player:viz.player,createPlayer:()=>new SimPlayer,'
             'desktop:reactive({nav:false,history:false,phase:"idle",time:0,playing:false,modules:[],messages:[],deferredWorld:null,autoplay:null}),'
             'chooseModuleFolder:async()=>{const r=await dialog$8.showOpenDialog({title:"选择模块包所在文件夹",'
             'properties:["openDirectory"]});return r.filePaths?.[0]||""},'
             'goalMarker:()=>new Mesh(new SphereGeometry(.65,16,12),new MeshBasicMaterial({color:0x19c4ea,depthTest:false})),'
             'createScene:wrapper=>new PlayerScene({wrapper}),'
             'createRecordedBox:(l,w,h)=>new Mesh(new BoxGeometry(l,w,h),new MeshLambertMaterial({color:0x8f9eae})),'
             # The v1 BoxGeometry wrapper converts buffers into legacy faces.
             # Only analytic replay walls replace the position attribute.
             'createRecordedWall:()=>new Mesh(new BoxBufferGeometry(1,1,1),new MeshLambertMaterial({color:0x8f9eae})),'
             'unSetup:cb=>electron$e.modules.unSetup(cb)};return viz})(),conversion='),
            (r'function validateScenarioName(e){return/^[a-z0-9][\w+\-.()]*$/i.test(e)}',
             r'function validateScenarioName(e){return/^[a-z0-9\p{Script=Han}][\w+\-.()\p{Script=Han}]*$/iu.test(e)}'),
            ('场景名称前缀只能包含字母、数字、加号、减号、下划线、点号和括号，且首字符必须是字母、数字',
             '场景名可使用汉字、字母、数字、加减号、下划线、点号及括号，以汉字、字母或数字开头'),
            ('The scenario name can only contain letters, numbers, +, -, _, . and (), and the first character must be letters or numbers',
             'Use Chinese characters, letters, numbers, +, -, _, . and (). Start with a Chinese character, letter or number.'),
            ('e("updateState",{scenarioList:V})', scene_filter),
            ('const ie=await renameScenario(ae);ie.code===0?',
             'const ie=await window.t100RenameScene(ae);ie.code===0?'),
            # checkRoutes indexes only the first N results (one per route).
            # The official code also submits 577 empty traffic-light route
            # ends as geographic positions, making the SDK scan off-map.
            ('const oe=re.map(({startLon:le,startLat:de})=>({startLon:le,startLat:de})).concat('
             're.map(({endLon:le,endLat:de})=>({startLon:le,startLat:de}))).concat('
             're.reduce((le,de)=>{const{endPosArr:he}=de;return le.push(...he.map('
             '({lon:pe,lat:_e})=>({startLon:pe,startLat:_e}))),le},[])),ue=await this.simuScene.hadmap',
             'const oe=re.map(({startLon:le,startLat:de})=>({startLon:le,startLat:de})),'
             'ue=await this.simuScene.hadmap'),
            ('createBaseVNode("span",_hoisted_1$2e,toDisplayString$1(ae.sceneName+ae.nameExt),1)',
             'createVNode(ue,{class:"scenario-name",modelValue:ae.sceneName,'
             '"onUpdate:modelValue":name=>ae.sceneName=name,'
             'disabled:!e.scenarioList.some(item=>item.id===e.presentScenario.id),'
             'onChange:ie.onSceneNameChange},{append:()=>[ae.nameExt]})'),
            ('case"controller":return"车辆控制器"', 'case"controller":return"算法配置"'),
            ('createTextVNode("控制器")])],2)]),createVNode($e,',
             'createTextVNode("算法配置")])],2)]),createVNode($e,'),
            ('createVNode(le,{class:"param-cell",label:"控制器"}',
             'e.currentPlanner.variable==="T100"?createBaseVNode("div",{id:"t100-ego-config"}):'
             'createVNode(le,{class:"param-cell",label:"控制器"}'),
            ('createVNode(pe,{label:"控制器",prop:"catalogParams[0].properties.controller"}',
             'de.modelValue.variable==="T100"?createCommentVNode("",!0):'
             'createVNode(pe,{label:"控制器",prop:"catalogParams[0].properties.controller"}'),
            ('createBaseVNode("div",_hoisted_33,[createVNode(Ue,{onClick:ie.reset}',
             'createBaseVNode("div",_hoisted_33,[createVNode(Ue,{onClick:()=>'
             'document.getElementById("t100-ego-config")?window.t100Modules.restore():ie.reset()}'),
            ('createVNode(Ue,{onClick:ie.saveP}', 'createVNode(Ue,{onClick:()=>'
             'document.getElementById("t100-ego-config")?window.t100Modules.save():ie.saveP()}'),
            ('{sim:{planner:{egolist:oe}}}=ie,ue=oe.map(le=>{const de=re.find(he=>he.variable===le.name);',
             '{sim:{planner:{egolist:oe}}}=ie;if(oe.some(item=>item.name==="T100"))return true;'
             'const ue=oe.map(le=>{const de=re.find(he=>he.variable===le.name);'),
            ('open:"打开",recent:"打开最近"', 'open:"打开场景",recent:"打开最近"'),
            ('open:"Open",recent:', 'open:"Open scenario",recent:'),
        ]
        patches.extend(geometry_patches())
        patches.extend(workspace_patches())
        for old, new in patches:
            if old.startswith('open:"Open"') and old not in source:
                continue
            if source.count(old) != 1:
                raise RuntimeError(f'无法识别 TAD Sim 1.0.0 的场景库入口：{old}')
            source = source.replace(old, new)
        return source

    editor_js, = (app / 'build/electron/assets').glob('index-*.js')
    overlay(distribution, target, {'resources': {'app': {'build': {'electron': {
        'main.js': extend_main, 'index.html': extend_index,
        'assets': {editor_js.name: extend_editor},
    }}}}})
    renderer = target / 'resources/app/build/electron'
    shutil.copyfile(HERE / 'scene-ready.cjs', renderer / 't100-scene-ready.cjs')
    for legacy in ('t100-panel.html','t100-panel.js','t100-panel.css'):
        (renderer / legacy).unlink(missing_ok=True)
    shutil.copyfile(HERE / 'native-replay.js', renderer / 't100-native-replay.js')
    shutil.copyfile(HERE / 'native-shell.css', renderer / 't100-native-shell.css')
    for name in ('layers', 'decision', 'analysis', 'comparison', 'intervention', 'workspace', 'modules', 'map-editor', 'zones', 'elements', 'events', 'batches', 'p2', 'entry'):
        (renderer / f't100-{name}.js').write_text((HERE / f'{name}.js').read_text().replace(
            "'@@API@@'", json.dumps(args.api.rstrip('/'))))
    os.environ['NO_PROXY'] = 'localhost,127.0.0.1,::1'
    # Official desktop initialization upgrades its own templates. Keep it
    # separate from the coordinator's immutable T100 setup and runtime DB.
    argv = [str(target / 'tadsim'), '--user-data-dir=' + str(state / 'desktop/userdata')]
    if args.debug_port:
        argv.extend(['--remote-debugging-address=127.0.0.1',
                     '--remote-debugging-port=' + str(args.debug_port)])
    os.execv(argv[0], argv)


if __name__ == '__main__':
    main()
