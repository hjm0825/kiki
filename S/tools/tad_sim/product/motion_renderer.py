"""Narrow hooks into the temporary product analysis script, never the installed S renderer."""


def integrate(source, replace, helper):
    source = replace(source, "target:['目标速度','m/s','S 轨迹投影复算']",
                     "target:['目标速度','m/s','C1 控制目标']")
    source = replace(source, "lateral:['横偏','m','轨迹投影复算']",
                     "lateral:['横偏','m','C1 报告']")
    source = replace(source, "'实速 − 目标复算'", "'实速 − C1 控制目标复算'")
    source = replace(source, "throttle:['油门','比例','应用指令'],brake:['制动','比例','应用指令']",
                     """throttle:['油门','比例','S 实际施加'],brake:['制动','比例','S 实际施加'],
    applied_age:['施加来源时差','ms','施加拍减来源拍复算']""")
    source = replace(source, "const row=el(order,'div',fields[k][0])",
                     "const row=el(order,'div',fields[k][0]);row.dataset.metric=k")
    source = replace(source, "const canvas=el(panel,'canvas'),hint=el(panel,'output'),marks=el(panel,'div')",
                     """const motion=window.t100ProductMotion
    const canvas=el(panel,'canvas'),hint=el(panel,'output'),marks=el(panel,'div')
    const describe=motion.mount(panel,el,button,seek,sec)
    function windowInfo(data){
      describe(data,step,lanes.map((name,i)=>enabled[i].checked?name:null),solo?[solo]:chosen,fields,now,canvas)
    }""")
    source = replace(source, "灰色断点表示未记录或无有效样本。", "灰线标记缺测，事件轨空白表示无事件记录。")
    source = replace(source, "rows=page.rows;step=page.step",
                     "rows=motion.checked(page,id,start,finish,step)")
    source = replace(source, "button(marks,sec(m.at_ms??row.t)",
                     "const event=button(marks,sec(m.at_ms??row.t)")
    source = replace(source, """''),()=>seek(row.t))""",
                     """''),()=>seek(row.t))
          event.disabled=!motion.present(row)
          event.dataset.eventMs=String(row.t)
          event.dataset.eventId=String(m.event_id??'')
          if(event.disabled)event.title='该帧不可用，保留事件原始时刻'""")
    source = replace(source, "hint.textContent=[sec(row.t),...Object.values(row.gaps),",
                     """hint.dataset.ms=String(row.t)
      hint.textContent=[sec(row.t),motion.hint(row,sec),...Object.values(row.gaps),""")
    source = replace(source, "canvas.height=0;hint.textContent='';selected(null);return",
                     "canvas.height=0;hint.textContent='';delete hint.dataset.ms;selected(null);windowInfo([]);return")
    source = replace(source, "selected(rows[pos])",
                     "selected(rows[pos]);windowInfo(rows)")
    source = replace(source, "else hint.textContent='查看时刻在当前时间窗外'",
                     "else{delete hint.dataset.ms;hint.textContent='查看时刻在当前时间窗外'}")
    source = replace(source, "          last=state",
                     """          if(!motion.present(r)||i!==0&&state==null){
            c.fillStyle='#95a3b2'
            c.fillRect(xAt(j),y+7,Math.max(1,xAt(j+1)-xAt(j)),1)
          }
          last=state""")
    source = replace(source, "          c.stroke()\n        })",
                     """          c.stroke()
          motion.strip(c,rows,xAt,k,y+h-2-i)
        })""")
    source = replace(source, "i===0?'无事件记录':'缺测'",
                     "!window.t100ProductMotion.present(row)?'缺帧':i===0?'无事件记录':'缺测'")
    source = replace(source, "if(model.tick(source)&&source<=row.t&&source%step===0){",
                     """if(motion.present(row)&&model.tick(source)&&source<=row.t&&source%step===0){
          if(motion.laneTarget(rows,source,step)===false){
            el(lane,'small',sec(source)+' · 来源帧缺失')
            return
          }""")
    source = replace(source, "const b=button(lane,sec(source),()=>seek(source))",
                     """const b=button(lane,sec(source),()=>motion.followLane(rows,id,source,step,
            at=>get('/api/v2/runs/'+id+'?analysis=1&start='+at+'&end='+at),
            ()=>b.isConnected&&!panel.hidden&&now===row.t,seek,
            text=>{message.textContent=text}))""")
    source = replace(source, "if(Math.abs(delta)<4)seek(rows[index(e)].t)",
                     """if(Math.abs(delta)<4){
        const target=rows[index(e)]
        if(motion.present(target))seek(target.t)
        else message.textContent='该时刻无可用录制帧，无法定位'
      }""")
    return helper+'\n;\n'+source
