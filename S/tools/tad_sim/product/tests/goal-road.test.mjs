import {readFileSync} from 'node:fs'
import vm from 'node:vm'
import {test} from 'node:test'
import assert from 'node:assert/strict'
const box={window:{}}
vm.runInNewContext(readFileSync(new URL('../desktop/goal-road.js',import.meta.url),'utf8'),box)
const {geometry,hit,select}=box.window.t100GoalRoad
const road={origin:[140,330,0],limit:[220,330,0],left:4.5,right:1.5,lane_half_width:1.5,
  footprint:{front:1.768,rear:.82,left:.719,right:.709},
  obstacles:[{id:1,corners:[[179,329],[181,329],[181,331],[179,331]]}]}

test('click uses this lane and millimetre precision on either side of the road',()=>{
  for(const spec of [road,{...road,origin:[140,333,0],limit:[220,333,0],left:1.5,right:4.5}]){
    const g=geometry(spec)
    for(const x of [145,157.123,218]){
      const target=hit(spec,g.X(x),g.Y(g.y0+.4))
      assert.deepEqual({...target.point},{x,y:g.y0,yaw:0})
    }
    assert.ok(hit(spec,g.X(170),g.Y(g.y0+1.501)).error)
    assert.ok(hit(spec,g.X(138),g.baseline).error)
  }
})
test('off-road, occupied or ambiguous endpoints never become targets',()=>{
  for(const x of [NaN,Infinity,140,139,177.5,179.8,181.8,220.01,199.0002]){
    assert.ok(select(road,x,330).error)
  }
  assert.ok(select(road,170,332).error)
  assert.equal(select(road,177,330).point.x,177)
  assert.equal(select(road,182,330).point.x,182)
})
test('rotated obstacle checks use both separating axes',()=>{
  const tilted={...road,obstacles:[{corners:[[180,328],[182,330],[180,332],[178,330]]}]}
  assert.ok(select(tilted,176.5,330).error)
  assert.equal(select(tilted,176,330).point.x,176)
})
