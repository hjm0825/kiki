"""Patch only the private P2 renderer. Each insertion fails closed on upstream drift."""


def integrate(source, replace, helper):
    source = replace(source, "const controls=menu(header,'mini',mini)",
                     "const controls=menu(header,'mini',p2?window.t100ProductSensor.names(mini):mini)")
    source = replace(source, "return {on:k=>controls[k][0].checked,",
                     """return {available:(k,valid,initial)=>{
      const check=controls[k][0]
      check.disabled=!valid
      check.checked=valid&&(prefs[group][k]??initial)
    },on:k=>controls[k][0].checked,""")
    source = replace(source, "const stale=d.expired,s=d.sparse,invalid=",
                     """if(host.dataset.p2)d=window.t100ProductSensor.attach(p,d,latest.record,pane)
    const stale=d.expired,s=d.sparse,invalid=""")
    source = replace(source, "for(const [k,label] of Object.entries(mini)){",
                     """const labels=d.perception?window.t100ProductSensor.names(mini):mini
    for(const [k,label] of Object.entries(labels)){
      if(d.perception?.details[k]){
        pane.note(k,d.perception.details[k])
        continue
      }""")
    source = replace(source, "const sensor=f?.p2?(d.objects?'感知输入 '",
                     "const sensor=f?.p2?(d.objects?'P2 感知输入 '")
    source = replace(source, "info.textContent=[sensor,on('sparse')",
                     "info.textContent=[sensor,...(d.perception?.summary||[]),on('sparse')")
    source = replace(source, "if(on('grid')&&d.grid){",
                     """if(d.sGrid&&on('sGrid')){
      ctx.save();at(ctx,d.pose);raster(ctx,d.sGrid,false,scale);ctx.restore()
    }
    if(on('grid')&&d.grid){""")
    source = replace(source, "if(on('prediction'))line(ctx,o.prediction,",
                     "if(!f.p2&&on('prediction'))line(ctx,o.prediction,")
    source = replace(source, "tracks(ctx,pane,scale,d.gp?.points,ok?f.trajectory:null,p.actual_path)",
                     """tracks(ctx,pane,scale,d.gp?.points,ok?f.trajectory:null,p.actual_path)
    if(d.perception)window.t100ProductSensor.draw(ctx,pane,d,scale)""")
    return helper+'\n;\n'+source
