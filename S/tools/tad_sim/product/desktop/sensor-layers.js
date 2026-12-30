'use strict'

// Only the private product renderer calls this. The native world canvas has its own inputs.
window.t100ProductSensor=(()=>{
  const ok=s=>s==='ok'||s==='empty'
  const issue={missing:'本拍缺少原件',invalid:'原件校验不符',expired:'已过期',interrupted:'断流',
    pending:'等待交付',unsupported:'解码器未接入'}
  const point=p=>Array.isArray(p)&&p.length===3&&p.every(Number.isFinite)
  const same=(a,b)=>a&&b&&Object.keys(a).length===Object.keys(b).length&&
    Object.keys(a).every(k=>a[k]===b[k])
  const names=mini=>({objects:mini.objects,sGrid:'S 传感栅格原件',cloud:'S 点云原件',
    prediction:'P2 实收静态预测',grid:mini.grid,sparse:mini.sparse,gp:mini.gp,lp:mini.lp,path:mini.path})

  function current(packet,record,proof){
    const f=packet.frame,p=f?.p2,t=packet.sample_ms,meta=record?.snapshot?.p2_product
    return !!(p&&proof&&meta&&Number.isSafeInteger(t)&&t>=0&&t===f.sim_ms&&t===proof.sample_ms&&
      packet.status==='ok'&&!Object.keys(packet.gaps||{}).length&&
      proof.run_id===record.run_id&&proof.run_id===p.context?.task&&
      same(proof.context,p.context)&&proof.context.ego===meta.ego&&
      proof.case_id===p.case_id&&p.case_id===meta.case_id)
  }
  function validSensor(raw,f,t){
    if(raw?.source!=='S.adapter.observation.Sensor'||raw.frame!=='rear_axle'||raw.sample_ms!==t||
       !Number.isSafeInteger(raw.expires_ms)||raw.expires_ms<=t||
       !['x','y','yaw'].every(k=>Number.isFinite(raw.pose?.[k])&&raw.pose[k]===f[k])||
       !Array.isArray(raw.cloud)||!raw.cloud.every(point)||!!raw.cloud.length!==(raw.state==='ok'))return false
    const g=raw.grid
    if(!g||!Number.isSafeInteger(g.width)||!Number.isSafeInteger(g.height)||g.width<=0||g.height<=0||
       g.width*g.height>1048576||!Number.isFinite(g.resolution)||g.resolution<=0||
       !point(g.origin)||g.origin[2]!==0||!Array.isArray(g.spans))return false
    let end=0,occupied=0,unknown=0
    for(const r of g.spans){
      if(!Array.isArray(r)||r.length!==3||!r.every(Number.isSafeInteger)||r[0]<end||r[0]>=r[1]||
         r[1]>g.width*g.height||![100,-1].includes(r[2]))return false
      if(r[2]===100)occupied+=r[1]-r[0]
      else unknown+=r[1]-r[0]
      end=r[1]
    }
    return occupied===g.occupied&&unknown===g.unknown
  }
  function validPrediction(row,p,t){
    const tracks=p.input?.scene?.static_centres?.tracks,objects=p.input?.observations?.objects
    return row.frame==='map'&&row.sample_ms===t&&row.expires_ms===t+100&&row.ld===(t>0)&&
      ['PointStamped','DetectedObjectArray'].includes(row.transport)&&
      Array.isArray(tracks)&&Array.isArray(objects)&&Array.isArray(row.centres)&&
      row.centres.length===tracks.length&&row.centres.length===objects.length&&
      !!row.centres.length===(row.state==='ok')&&row.centres.every((c,i)=>{
        const path=tracks[i]?.points
        return c&&point(c.xyz)&&c.id===tracks[i]?.id&&c.id===objects[i]?.id&&
          c.count===101&&c.through_ms===t+10000&&Array.isArray(path)&&path.length===c.count&&
          path.every((v,j)=>Array.isArray(v)&&v.length===4&&v[0]===t+j*100&&c.xyz.every((n,k)=>n===v[k+1]))
      })
  }
  function attach(packet,base,record,pane){
    const proof=packet.layers?.perception,t=packet.sample_ms,f=packet.frame
    const bound=current(packet,record,proof)
    const state=proof?(bound?proof.state:'invalid'):'missing'
    const valid=bound&&state==='ok'
    const raw=proof?.sensor,forecast=proof?.prediction
    let sensor=valid?raw?.state:state,prediction=valid?forecast?.state:state
    const data={...base,grid:null,sparse:null,sGrid:null,cloud:null,prediction:null}
    if(proof&&(!valid||!ok(proof.objects)||base.state!=='ok'||base.sample!==t)){
      delete data.objects
      data.state=valid?proof.objects:state
    }
    if(ok(sensor)){
      if(validSensor(raw,f,t))Object.assign(data,{sGrid:raw.grid,cloud:raw.cloud,pose:raw.pose})
      else sensor='invalid'
    }
    if(ok(prediction)){
      if(data.objects&&validPrediction(forecast,f.p2,t))data.prediction=forecast.centres
      else prediction='invalid'
    }
    const status={sGrid:sensor,cloud:sensor,prediction,grid:'unproven',sparse:'unsupported'}
    const details={
      grid:'P2 整图接收未核实 · 请另看 S 原件',
      sparse:'不支持 · P2 未输出内部障碍物地图',
      sGrid:data.sGrid?'S 采样 '+t+' ms · '+raw.grid.width+' × '+raw.grid.height+' · '+
        raw.grid.resolution+' m/格 · 橙色占用，斜纹未知，深色空闲':'S 传感栅格',
      cloud:data.cloud?'S 采样 '+t+' ms · '+data.cloud.length+' 点 · 后轴坐标 · P2 接收未核实':'S 点云',
      prediction:data.prediction?(forecast.ld?'LD 已核对':'初始握手 · 尚无 LD 回执')+' · '+
        forecast.transport+' · '+t+' ms · '+data.prediction.length+' 项'+
        (data.prediction.length?' · 每项 101 点重合，粉圈标示静态中心':' · 空观测'):'P2 预测'
    }
    for(const [k,s] of Object.entries(status)){
      pane.available(k,ok(s),k==='sGrid'||k==='prediction')
      if(k!=='grid'&&k!=='sparse'&&!ok(s))details[k]+=' · '+(issue[s]||issue.invalid)
    }
    const event=valid?(proof.loss?'漏检':proof.recovery?'恢复':''):''
    const summary=[]
    if(event)summary.push(event)
    const layers=[pane.on('sGrid')?'栅格':'',pane.on('cloud')?'点云':''].filter(Boolean)
    if(layers.length)summary.push('S 原件 '+layers.join(' / '))
    if(pane.on('prediction'))summary.push('P2 静态预测 '+data.prediction.length+' 项')
    if(proof&&!ok(sensor))summary.push('S 栅格及点云 '+(issue[sensor]||issue.invalid))
    if(proof&&!ok(prediction)&&prediction!==sensor)summary.push('P2 预测 '+(issue[prediction]||issue.invalid))
    Object.assign(pane.canvas.dataset,{sensor:sensor||'invalid',prediction:prediction||'invalid',event,
      originals:String(data.cloud?.length??-1),centres:String(data.prediction?.length??-1),
      sensorMs:String(bound?t:-1),sensorRun:bound?proof.run_id:'',sourceSha:data.sGrid?raw.raw_sha256:'',
      drawnCentres:'0'})
    data.perception={details,summary}
    return data
  }

  // S grid and cloud are drawn under at(ctx,pose). These centres are already in map metres.
  function draw(ctx,pane,data,scale){
    if(!pane.on('prediction')||!data.prediction?.length)return
    ctx.save()
    for(const {xyz:[x,y]} of data.prediction){
      ctx.beginPath();ctx.arc(x,y,5/scale,0,2*Math.PI)
      ctx.lineWidth=3.8/scale;ctx.strokeStyle='#201529';ctx.stroke()
      ctx.lineWidth=1.8/scale;ctx.strokeStyle='#ff7bc4';ctx.stroke()
      ctx.beginPath();ctx.arc(x,y,2/scale,0,2*Math.PI);ctx.fillStyle='#ff7bc4';ctx.fill()
    }
    ctx.restore()
    pane.canvas.dataset.drawnCentres=String(data.prediction.length)
  }
  return Object.freeze({names,attach,draw})
})()
