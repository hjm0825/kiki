import fs from 'node:fs'
import vm from 'node:vm'
import assert from 'node:assert/strict'
import {createHash} from 'node:crypto'
import path from 'node:path'

const assets='S/vendor/tadsim-1.0.0/opt/tadsim/resources/app/build/electron/assets'
const [editor,...other]=fs.readdirSync(assets).filter(f=>/^index-.*\.js$/.test(f))
assert(editor&&!other.length)
const source=fs.readFileSync(path.join(assets,editor),'utf8')
const part=source.slice(source.indexOf('const REVISION="122",'),source.indexOf('function MeshMatcapMaterial('))
assert(part.startsWith('const REVISION="122",')&&part.includes('class BoxBufferGeometry extends BufferGeometry'))
const ctx=vm.createContext({console,window:{}})
function run(code) {
  return vm.runInContext(code,ctx,{timeout:5000,displayErrors:false})
}

assert.equal(createHash('sha256').update(part).digest('hex'),'63e5086522dad6d0e5c58325887e8661f8a44d095addd077a1cb9273aa2361c3')
run(part)
const desktop='S/tools/tad_sim/desktop'
const previous='S/runs/s-replay-ub8uava8/'+desktop
const read=(folder,file)=>fs.readFileSync(path.join(folder,file),'utf8')
const packs=JSON.parse(fs.readFileSync(0,'utf8'))
const branch=read(desktop,'verify.mjs')
const measure=run('('+branch.slice(branch.indexOf('function measureWalls('),branch.indexOf('async function geometry('))+')')
function bind(folder){
  const text=read(folder,'launch.py')
  const factories=[...text.matchAll(/'(createRecorded(?:Wall|Box):[^'\n]+,)'/g)].map(m=>m[1])
  assert.equal(factories.length,folder===desktop?2:1)
  run('window.t100Native={'+factories.join('')+'}')
  const impl=read(folder,'native-replay.js')
  assert.equal(impl.split('return {mount,prepare,paint,clear:wipe,visibility}').length,2)
  return run(impl.replace('return {mount,prepare,paint,clear:wipe,visibility}',
                          'return {wallMesh,dimensionBox,clearBoxes}'))
}
function scene() {
  const node=run('new Object3D()')
  const ct={lonlat2xyz:(lon,lat)=>[6378137*lon*Math.PI/180,6378137*Math.log(Math.tan(Math.PI/4+lat*Math.PI/360)),0]}
  const playerScene={hadmap:{ct},scene:node}
  return {player:{wrapper:{playerScene}},scene:playerScene,items:node.children}
}
function boxes(ops){
  const {player,items}=scene()
  ops.dimensionBox(player,{id:7,lon:0,lat:0,length:2,width:3,height:4,yaw_enu:.1},new Set())
  const box=items[0]
  assert.equal(box.geometry.type,'BoxGeometry')
  assert.deepEqual([...box.scale.toArray()],[2,3,4])
  assert.equal(box.position.z,2)
  ops.clearBoxes(player)
  assert.equal(items.length,0)
}
const old=bind(previous)
boxes(old)
assert.throws(()=>old.wallMesh(scene().player,packs['1066'][0],new Set()),/g.getAttribute is not a function/)
console.log('已重现 1066 的 v1 旧方盒接口错误')
const api=bind(desktop)
boxes(api)
for(const [slot,objects] of Object.entries(packs)){
  const {player,scene:world,items}=scene()
  for(const o of objects)api.wallMesh(player,o,new Set())
  const verified=measure(world,objects)
  assert.equal(verified.length,objects.length)
  for(const o of objects)api.wallMesh(player,o,new Set())
  assert.equal(items.length,objects.length)
  const obj=objects[0],m=items[0],g=m.geometry,points=g.getAttribute('position')
  assert.throws(()=>api.wallMesh(player,{...obj,height:obj.height+1},new Set()),/发生变化/)
  assert.throws(()=>api.wallMesh(player,{...obj,wall_faces:obj.wall_faces.slice(1)},new Set()),/几何缺失/)
  assert.throws(()=>api.wallMesh(player,{...obj,analytic_wall:{kind:'unknown'}},new Set()),/几何缺失/)
  assert.throws(()=>api.wallMesh(scene().player,{...obj,lon:NaN},new Set()),/几何缺失/)
  assert.throws(()=>measure(world,objects.slice(1)),/数量/)
  assert.throws(()=>measure(world,objects.map(o=>({...o,id:obj.id}))),/编号/)
  m.visible=false; assert.throws(()=>measure(world,objects),/面数/);m.visible=true
  const x=points.getX(0)
  points.setX(0,x+.05);assert.throws(()=>measure(world,objects),/顶点/)
  points.setX(0,NaN);assert.throws(()=>measure(world,objects),/顶点/)
  points.setX(0,x)
  assert.deepEqual(measure(world,objects),verified)
  console.log(slot,verified.length,'面墙',verified.reduce((a,x)=>a+x.vertices,0),'个顶点，最大偏差米',Math.max(...verified.map(x=>x.error_m)))
  api.clearBoxes(player);assert.equal(items.length,0)
}
