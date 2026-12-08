import fs from 'node:fs/promises';
import path from 'node:path';
import {pathToFileURL} from 'node:url';
import {Presentation,PresentationFile} from '@oai/artifact-tool';

const ROOT='/home/leador/hjm_ws/决策规划知识库';
const WORK=ROOT+'/汇报材料/outputs/年终总结-01a1d2bc';
const BUILD=WORK+'/support/deck';
const SKILL='/home/leador/.codex/plugins/cache/openai-primary-runtime/presentations/26.1112.11217/skills/presentations';
const PY='/home/leador/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/bin/python3';
process.env.RUNTIME_NODE_MODULES='/home/leador/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules';
const FONT='Noto Sans CJK SC';
const C={green:'#10B981',dark:'#1F2937',gray:'#4B5563',light:'#ECFDF5',line:'#D9E3DF',orange:'#F15A17',amber:'#A66A13',white:'#FFFFFF'};
const p=Presentation.create({slideSize:{width:1280,height:720}});
const evidence=JSON.parse(await fs.readFile(WORK+'/support/confirmed-evidence-20261113.json','utf8'));
let serial=0;
function text(s,str,x,y,w,h,size=26,color=C.dark,bold=false){
 const a=s.shapes.add({geometry:'textbox',name:'text-'+(++serial),position:{left:x,top:y,width:w,height:h},fill:'none',line:{fill:'none',width:0}});
 a.text=str;a.text.style={typeface:FONT,fontSize:size,bold,color,verticalAlignment:'top',alignment:'left',wrap:'square'};a.text.insets=0;return a;
}
function rect(s,x,y,w,h,fill=C.light){return s.shapes.add({geometry:'rect',position:{left:x,top:y,width:w,height:h},fill,line:{fill:'none',width:0}});}
function rule(s,y,x=70,w=1140){rect(s,x,y,w,1,C.line);}
function arrow(s,x,y,w=48,color=C.green){s.shapes.add({geometry:'rightArrow',position:{left:x,top:y,width:w,height:20},fill:color,line:{fill:'none',width:0}});}
async function img(s,file,x,y,w,h,fit='contain'){
 const b=await fs.readFile(file);s.images.add({blob:b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength),contentType:/jpe?g$/i.test(file)?'image/jpeg':'image/png',alt:path.basename(file),fit,position:{left:x,top:y,width:w,height:h}});
}
async function page(title,notes,foot=''){
 const s=p.slides.add();s.background.fill=C.white;
 text(s,title,70,55,1070,64,42,C.dark,true);
 await img(s,BUILD+'/template-image2.png',1165,38,55,63);
 rule(s,133);
 text(s,String(p.slides.items.length).padStart(2,'0'),1166,670,50,25,16,C.gray);
 s.speakerNotes.text=notes+(foot?'\n统计依据：'+foot:'');return s;
}
function metric(s,n,label,x,y,w=250){text(s,n,x,y,w,84,64,C.green,true);text(s,label,x,y+89,w,60,23,C.gray);}
function step(s,n,title,body,x,y,w=260){text(s,n,x,y,65,54,36,C.green,true);text(s,title,x,y+65,w,42,28,C.dark,true);text(s,body,x,y+119,w,150,23,C.gray);}
function flow(s,labels,x,y,w=1140){const gap=52,bw=(w-gap*(labels.length-1))/labels.length;labels.forEach((a,i)=>{rect(s,x+i*(bw+gap),y,bw,90);text(s,a,x+18+i*(bw+gap),y+20,bw-36,65,25,C.dark,true);if(i<labels.length-1)arrow(s,x+bw+10+i*(bw+gap),y+34,32);});}
const source=(v)=>ROOT+'/'+v;

const DATA=ROOT+'/汇报材料/2026年终总结需求与证据';
const stats=JSON.parse(await fs.readFile(DATA+'/已确认图表数据.json','utf8'));
const sim=JSON.parse(await fs.readFile(DATA+'/simulation-value-evidence-v3.json','utf8'));
function bar(s,cats,vals,x,y,w,h,max=6,size=21){return s.charts.add('bar',{position:{left:x,top:y,width:w,height:h},categories:cats,series:[{name:'分析与处理记录',values:vals,fill:C.green}],hasLegend:false,barOptions:{direction:'bar',gapWidth:70},dataLabels:{showValue:true,position:'outEnd',textStyle:{typeface:FONT,fontSize:size}},xAxis:{min:0,max,textStyle:{typeface:FONT,fontSize:17}},yAxis:{min:0,max,majorUnit:max<=6?1:undefined,textStyle:{typeface:FONT,fontSize:size}},chartFill:C.white});}
function tab(s,values,x,y,w,h,widths,size=22){const t=s.tables.add({rows:values.length,columns:widths.length,left:x,top:y,width:w,height:h,columnWidths:widths,values});t.borders.assign({style:'solid',fill:C.white,width:0});for(let r=0;r<values.length;r++){t.rows[r].height=h/values.length;for(let c=0;c<widths.length;c++){const z=t.getCell(r,c);z.fill=C.white;z.text.style={typeface:FONT,fontSize:size,bold:r===0,color:r===0?C.green:C.dark,verticalAlignment:'middle'};z.text.insets={left:5,right:10,top:5,bottom:5};}}return t;}
function down(s,x,y,h=30){s.shapes.add({geometry:'downArrow',position:{left:x,top:y,width:22,height:h},fill:C.green,line:{fill:'none',width:0}});}
function node(s,title,body,x,y,w=330,h=100){rect(s,x,y,w,h);text(s,title,x+18,y+12,w-36,38,27,C.dark,true);text(s,body,x+18,y+55,w-36,h-55,22,C.gray);}
{
 const s=p.slides.add();s.background.fill=C.white;
 await img(s,BUILD+'/template-image1.png',628.333,0,651.667,720);
 await img(s,BUILD+'/template-image2.png',48,46,64,73);
 text(s,'2026',76,214,530,82,64,C.orange,true);
 text(s,'决策规划\n个人工作总结',76,305,540,158,52,C.dark,true);
 text(s,'胡津鸣',80,520,400,46,28,C.gray);
 text(s,'项目交付与产品改进',80,572,500,42,26,C.gray);
 s.speakerNotes.text='个人年度工作总结。所有材料按用户指定纳入2026年范围。参考年中PPT仅用于版式与品牌素材，其原有成果、数字与计划均未作为本报告事实依据。用户身份：hujinming。';
}
{
 const s=await page('年度贡献概览','来源：用户确认23个项目，独立承担基于EGO的无人机局部规划开发与部署，独立搭建AI协作仿真平台，叉车现场应用为协鑫和龙口。效率提升按60/43.4-1换算，历史典型下限60秒为参照。场景准备8人时与10分钟为用户经验估计，首次开发和预设制作另计。43.4秒为10次成功样本的平均规划加取货用时。3项全局规划功能来自11月月度计划。专利仅为叉车申报材料，不表示授权。');
 const items=[
 ['66 条','问题分析与处理','47条项目关联记录\n19条内部研发测试记录'],
 ['1 项','无人机探索与巡检','独立承担开发与部署\n完成4类任务实飞验证'],
 ['1 套','独立搭建仿真平台','ROS + CARLA + RViz\n场景重复准备约减少97.9%'],
 ['+38.2%','叉车取货节拍效率','历史60s参照，优化后43.4s\n协鑫、龙口现场应用'],
 ['3 项','全局规划功能升级','回环、转向约束、双向作业\n2.0增加中文故障诊断'],
 ['14 组','实车场景库建设','3类窄通道测试工况\n另形成1项叉车专利申报材料']
 ];
 items.forEach((v,i)=>{const x=75+(i%3)*390,y=i<3?170:416;text(s,v[0],x,y,350,72,52,C.green,true);text(s,v[1],x,y+83,355,44,28,C.dark,true);text(s,v[2],x,y+139,355,77,23,C.gray);});
 rule(s,399);
}
{
 const s=await page('问题分析与处理贡献','来源：已确认图表数据.json及云效两库本人评论。66条为实质工作项记录，47条项目关联与19条内部测试；按本人贡献最高层级归一分类，12+14+40=66。Q13认可用分析处理量。69条本人评论工作项中排除3条纯沟通/空信息。');
 metric(s,'66','条实质分析与处理记录',75,173,490);
 text(s,'47',75,366,210,85,60,C.green,true);text(s,'项目关联记录',75,459,260,40,25);
 text(s,'19',365,366,210,85,60,C.green,true);text(s,'内部研发测试记录',365,459,280,40,25);
 text(s,'个人贡献类型',715,180,450,45,30,C.dark,true);
 bar(s,stats.role_distribution.map(x=>x.name),stats.role_distribution.map(x=>x.records),660,258,550,280,46,23);
 rule(s,564);text(s,'记录依据',75,598,180,40,25,C.green,true);text(s,'机器人项目问题库、机器人售后问题库中的本人评论',275,598,920,50,25);
}
{
 const s=await page('各项目问题分析与处理数量','来源：已确认图表数据.json，47条项目关联记录，27个归一标签。条数按工作项去重，不代表全部现场问题或已解决总量。别名按用户确认合并。另有用户确认参与、未在本次云效实质样本对应的成都双流、比亚迪、广丰、国家电网、海神。');
 const chunks=[stats.projects.slice(0,14),stats.projects.slice(14)];
 for(let i=0;i<2;i++){const a=[...chunks[i]].reverse();bar(s,a.map(x=>x.name.replace('（河北赛美）','')),a.map(x=>x.records),65+i*585,163,555,435,6,20);}
 rule(s,615);text(s,'其他已确认支持项目',75,639,270,36,22,C.green,true);text(s,'成都双流、比亚迪、广丰、国家电网、海神',365,639,820,36,22);
}
{
 const s=await page('重复问题集中在哪些环节','来源：已确认图表数据.json。66条每条指定一个主要类别，合计66；图为问题类别分布，不是已确认根因或解决率。前三类38/66=57.6%。');
 const a=[...stats.problem_categories].reverse();bar(s,a.map(x=>x.category==='信息不足'?'其他待归类':x.category),a.map(x=>x.record_count),65,171,765,456,19,23);
 text(s,'57.6%',900,199,300,84,58,C.green,true);text(s,'记录集中在前三类',900,295,300,80,27,C.dark,true);
 text(s,'路径生成\n路网配置与接入\n感知定位输入',900,407,310,170,25,C.gray);
}
{
 const s=await page('共性缺陷与产品改进方向','来源：common-issue-synthesis.json，7个可重叠共性主题。后列为后续方向。SEMW-2896异常输入保护，SEMW-3515合法性修复，SEMW-3641速度索引分析，SEMW-1795/1836时间与显示修复，JLQN-799字段链路分析，SEMW-3722叉取碰撞统一自测，SEMW-2731心跳适配。');
 const rows=[['路网配置与接入','孤点、方向与近邻匹配规则','地图预检、起点诊断、地图回归'],['路径功能边界','短段、角度与跨模块规则不一致','统一合法性检查与重规划条件'],['速度与停车体验','输出索引、限速覆盖、底盘响应','连续性指标与车型参数校验'],['感知定位输入','障碍闪烁、时间与坐标不一致','输入质量检测、异常自动取证'],['任务与模块接口','取消、替换、到点及属性丢失','任务ID贯通、停止原因可见'],['叉取作业协同','姿态调整与安全检测相互影响','统一安全边界、分段统计节拍'],['版本部署与诊断','错包、未就绪、信息不透明','版本自检、就绪状态与界面诊断']];
 tab(s,[['共性问题','重复出现的原因','后续产品改进'],...rows],70,163,1140,462,[245,435,460]);
}

{
 const s=await page('全局规划功能优化','来源：'+source('11月月度计划.md')+'，列明双流/知匠8字回环、双流转向能力约束、胜宏单路网兼容前进后退已接入2.0。个人贡献按用户确认：基于现有模块开展需求分析、功能优化、故障码设计实现及验证。图为功能关系示意，不是现场路径截图。','三项功能在月度记录中标注“2.0已接入”；现场版本验收另行跟踪。');
 const list=[['01','回环路径规划','成都双流、知匠','支持8字回环任务的路径组织'],['02','车辆转向能力约束','成都双流','规划路径考虑车辆转向能力'],['03','前进／后退兼容','惠州胜宏','同一路网支持不同作业方向']];
 list.forEach((r,i)=>{const y=190+i*143;text(s,r[0],75,y,100,70,48,C.green,true);text(s,r[1],185,y+3,350,48,32,C.dark,true);text(s,r[2],185,y+59,350,38,23,C.gray);arrow(s,560,y+36,55);text(s,r[3],666,y+25,520,85,29,C.dark);if(i<2)rule(s,y+117);});
}
{
 const s=await page('2.0故障诊断：让异常原因直接可见','来源：全局路径规划故障码设计与上报方案.md、fault-ui-value-v3.json与用户最新Q12。51个具体原因，8类，另有兜底码。2.0已有中文故障界面，尚未现场项目使用。示意为信息流程，不是界面截图。点击信封看中文原因，处理指引与恢复入口为下一步。');
 text(s,'过去：依赖研发逐层查日志',75,174,550,46,29,C.gray,true);
 text(s,'现在：2.0可查看中文故障原因',675,174,540,46,29,C.green,true);
 flow(s,['规划异常','保留首因与证据','中文原因展示'],75,260);
 metric(s,'51','个具体故障原因',75,420,310);metric(s,'8','类诊断覆盖',440,420,260);
 text(s,'界面可解释的典型原因',800,420,400,42,27,C.dark,true);
 text(s,'起点距可用路网过远\n起点没有可通行出边\n路径搜索节点下标越界',800,479,405,132,24,C.gray);
 text(s,'下一步：现场部署，跟踪诊断耗时与研发介入次数',75,628,1120,42,25,C.green,true);
}

{
 const s=await page('叉车取货提效与现场应用','来源：用户提供的叉车三段式规划样机测试报告及最新项目更正，现场应用为协鑫和龙口。效率提升=60/43.4-1=38.2%，为作业节拍换算，非小时吞吐量实测。总用时为规划与取货合计，成功样本10次均值43.4秒，无起始旋转4次均值27.5秒。原流程典型耗时60至120秒，本页取典型下限60秒作历史参照。耗时缩短分别为(60-43.4)/60=27.7%、(60-27.5)/60=54.2%，属于历史区间参照而非同工况配对试验。现场图片来自汇报材料/IMG_2762.JPG，视频抽帧来自汇报材料/年度贡献概览.mp4的0秒和133.14秒。视频用于展示作业过程，测试统计来自报告。个人贡献：在同事框架下完成后续优化方案设计、开发、接口适配、调参、仿真及现场调试。');
 text(s,'现场应用：协鑫、龙口',75,154,660,40,26,C.green,true);
 await img(s,BUILD+'/fork-start.jpg',75,205,350,197);
 await img(s,source('汇报材料/IMG_2762.JPG'),465,205,350,197);
 await img(s,BUILD+'/fork-loaded.jpg',855,205,350,197);
 text(s,'姿态调整与接入',75,413,350,35,22,C.dark,true);
 text(s,'现场空间与偏差记录',465,413,350,35,22,C.dark,true);
 text(s,'叉取后带货退出',855,413,350,35,22,C.dark,true);
 text(s,'取货耗时与历史参照（秒）',75,465,540,34,24,C.dark,true);
 s.charts.add('bar',{position:{left:68,top:508,width:525,height:145},categories:['原流程典型下限','优化后均值','无起始旋转'],series:[{name:'规划与取货总用时',values:[60,43.4,27.5],fill:C.green}],hasLegend:false,barOptions:{direction:'bar',gapWidth:65},dataLabels:{showValue:true,position:'outEnd',textStyle:{typeface:FONT,fontSize:20}},xAxis:{min:0,max:75,textStyle:{typeface:FONT,fontSize:17}},yAxis:{textStyle:{typeface:FONT,fontSize:20}},chartFill:C.white});
 text(s,'+38.2%',660,464,260,73,51,C.green,true);
 text(s,'取货节拍效率提升',660,541,260,35,24,C.dark,true);
 text(s,'60s参照，10次成功样本',660,584,270,56,20,C.gray);
 text(s,'27.7%',965,464,260,73,51,C.green,true);
 text(s,'平均耗时缩短',965,541,250,35,22,C.dark,true);
 text(s,'60s参照降至43.4s',965,584,250,56,20,C.gray);
}
{
 const s=await page('无人机启发式探索与巡检','来源：uav-value-evidence-v3.json，用户Q20–23及最新Q6确认。个人负责基于EGO局部规划开发、接口适配、部署与实飞；目标点人工指定。终点反复短距离加减速已实飞复测解决，依据用户明确确认。2模式3服务5状态来自无人机规划接口.md。');
 await img(s,source('汇报材料/无人机视频素材/key_074s.jpg'),75,174,430,425);
 text(s,'独立完成局部规划模块交付',555,176,640,44,31,C.green,true);
 const rows=[['接口接入','外部地图、定位与控制链路适配'],['任务执行','2种模式、3个任务服务、5类状态'],['实飞优化','终点反复加减速问题已复测解决']];
 rows.forEach((r,i)=>{const y=255+i*100;text(s,r[0],555,y,150,42,27,C.dark,true);text(s,r[1],715,y,480,80,25,C.gray);});
 rule(s,573,555,640);text(s,'4类厂房实飞任务',555,595,640,40,27,C.green,true);text(s,'定点巡航、引导建图、绕障、狭窄区域通行',555,642,650,34,23);
}
{
 const s=await page('无人机建图与窄通道仿真演示','来源：汇报材料/无人机视频素材/normal_video.mp4前10秒，同步裁取点云视图及3D仿真视图，去除桌面，未改变播放速度。此页为仿真演示，实飞依据上一页。H.264视频。');
 text(s,'点云地图与规划轨迹',75,155,700,38,25,C.green,true);text(s,'窄通道飞行画面',811,155,400,38,25,C.green,true);
 await img(s,source('汇报材料/无人机视频素材/已整理/无人机_建图与窄通道_纯画面封面.png'),75,204,1134,437);
 text(s,'仿真演示，点击画面播放',75,654,900,32,20,C.gray);
}

{
 const s=await page('实车场景库建设：直线窄通道','来源：牵引车窄通道可通行能力测试报告.docx与simulation-value-evidence-v3.json。全部14工况分两页展示；3类通道、7种布置组合，14张图。实车测试1m/s，RCS2.0.0.6，人员胡津鸣、邱子威。');
 text(s,'3类通道 / 7种布置组合 / 14组实测工况',75,155,1130,45,29,C.green,true);
 for(let i=0;i<6;i++){const a=sim.real_test_images[i],x=75+(i%3)*390,y=221+Math.floor(i/3)*211;await img(s,a.path,x,y,350,169);text(s,`${a.road_line_position}  ${a.width_m.toFixed(2)}m`,x,y+174,350,33,22,C.dark,true);}
 text(s,'沉淀内容：场景布置、通道宽度、路网位置、通行结果与现场图片',75,662,1120,35,22,C.gray);
}
{
 const s=await page('实车场景库建设：S弯与左转','来源同前页。S弯6工况、左转2工况。左转2.13m为边界未通过，2.50m通过，其余6项通过。14张照片为实际测试资料。库包含通过工况及能力边界记录，非14组全部通过。');
 for(let i=0;i<8;i++){const a=sim.real_test_images[i+6],x=75+(i%4)*290,y=170+Math.floor(i/4)*230;await img(s,a.path,x,y,265,180);text(s,`${a.shape} ${a.road_line_position} ${a.width_m.toFixed(2)}m`,x,y+186,280,35,20,C.dark,true);}
 text(s,'本次最小已通过宽度',75,650,310,35,24,C.green,true);text(s,'直线 2.10m    S弯 2.10m    左转 2.50m',410,650,800,35,26);
}

{
 const s=await page('Harness Engineering：用规则约束AI开发','来源：工具/AI/codex工作流/AGENTS.md、代码/planning_sim-A/AGENTS.md、Codex协作开发工作流复盘.md。用户确认以本人设计的AGENTS.md规则推动全流程开发。文字规则配合检查与真实运行证据，非所有约束均由工具强制执行。流程按风险裁剪，失败进入定位修复复验；需求、方案与重大取舍由人确认。');
 text(s,'我定义规则、确认方案和验收标准，AI按固定流程执行',75,156,1120,43,29,C.green,true);
 node(s,'01 接手检查','核对工程、版本与已有状态',75,226,330,105);
 node(s,'02 需求与方案确认','目标、边界、验收条件落盘',480,226,330,105);
 node(s,'03 分阶段开发','按确认范围修改并记录依据',885,226,330,105);
 arrow(s,420,268,43);arrow(s,825,268,43);down(s,1037,348,40);
 node(s,'06 交付与记录','归档证据，留下下次接续入口',75,405,330,105);
 node(s,'05 独立审查','核对需求、改动与原始证据',480,405,330,105);
 node(s,'04 分层验证','单元、集成、真实运行检查',885,405,330,105);
 for(const x of [420,825])s.shapes.add({geometry:'leftArrow',position:{left:x,top:446,width:43,height:20},fill:C.green,line:{fill:'none',width:0}});
 text(s,'未通过：定位原因、修复、复测，再进入审查',480,541,730,42,25,C.amber,true);
 rule(s,599);text(s,'AGENTS.md 管流程',75,624,360,38,25,C.dark,true);text(s,'工程契约管事实与边界',480,624,360,38,25,C.dark,true);text(s,'任务记录保存状态与证据',885,624,330,65,24,C.dark,true);
}
{
 const s=await page('多Agent协作：主线统筹，独立复核','来源：多Agent工程工作流构建讨论稿.md、用户最新Q15确认已实施，覆盖文档尚未实施旧状态。角色按需启动，独立调查可并行，共享模块修改和最终整合验证按依赖串行。ET6实施与验证记录2026-10-16章节有独立审查发现交互状态问题、修复后6项GUI协议检查通过，证明协议层，非6项物理算法通过。');
 text(s,'我：需求确认、方案取舍、验收目标',75,159,1135,42,29,C.green,true);
 node(s,'主Agent','持续沟通、拆分任务、管理依赖、核对结果',300,223,680,102);
 rect(s,639,325,2,25,C.green);rect(s,235,349,821,2,C.green);
 for(const x of [225,635,1045])down(s,x,350,31);
 node(s,'调查Agent','核实资料与源码\n反馈约束和反例',75,391,330,128);
 node(s,'工程Agent','设计、开发与测试\n提交改动及证据',480,391,330,128);
 node(s,'独立审查Agent','核对需求与证据\n发现缺陷后退回修复',885,391,330,128);
 text(s,'调查结果反馈主Agent',75,541,350,40,23,C.gray);
 text(s,'提交实现与测试证据',480,541,350,40,23,C.gray);
 text(s,'发现问题退回工程角色',885,541,350,40,23,C.amber);
 s.shapes.add({geometry:'leftArrow',position:{left:825,top:450,width:43,height:20},fill:C.amber,line:{fill:'none',width:0}});
 rule(s,599);text(s,'实际案例',75,625,170,40,26,C.green,true);text(s,'独立审查发现4类交互问题，修复后6项GUI协议检查通过',260,625,950,64,25);
}
{
 const s=await page('方法产出：独立搭建决策规划仿真工程','来源：用户确认仿真平台从需求、设计、开发到测试全流程AI协作；planning_sim-A/README.md、ET4、ET6实施验证记录。ROS2+CARLA+RViz接入真实规划代码。ET4最终144/144交互样本通过，21对象保存恢复；ET6有限范围2车+2行人。9场景是构建资产，非全部算法通过。');
 text(s,'我负责需求、设计取舍与验收，AI承担实现、检查和修复',75,157,1130,43,28,C.green,true);
 node(s,'RViz 场景编辑与交互','配置道路、障碍和参与者',75,241,330,110);
 node(s,'ROS 规划与仿真适配','接入规划、地图、定位和控制',480,241,330,110);
 node(s,'CARLA 仿真环境','车辆运动与传感器数据',885,241,330,110);
 arrow(s,420,282,43);arrow(s,825,282,43);
 text(s,'场景可编辑',75,412,350,45,31,C.green,true);text(s,'静态障碍位置与尺寸调整\n144项交互样本验证通过',75,478,350,103,25);
 text(s,'参与者可组织',480,412,350,45,31,C.green,true);text(s,'多车、多行人独立路线\n2车+2行人混合验证',480,478,350,103,25);
 text(s,'配置可复用',885,412,330,45,31,C.green,true);text(s,'场景保存、载入和调整\n已构建9类场景预设',885,478,330,103,25);
 rule(s,608);text(s,'工程交付价值：让规划开发具备可重复构建、调试和验证的环境',75,638,1130,45,27,C.dark,true);
}
{
 const s=await page('Skill配备：按角色和任务调用','来源：用户提供11项Skill名称、作用和适用场景；本页为建议的角色配备关系，非新增安装或逐个Skill在仿真工程运行的统计。多Agent已实施据Q15确认。角色可按任务共享Skill；流程配置由主Agent在工程初始化时使用。');
 const rows=[
 ['主Agent','grill-with-docs','开发前澄清需求、边界并留下文档'],
 ['主Agent','grilling','讨论方案，追问遗漏与假设'],
 ['主Agent','domain-modeling','统一术语、概念关系与设计决策'],
 ['主Agent','to-spec','把已确认讨论整理成需求规格'],
 ['主Agent','to-tickets','拆分任务、依赖与验收条件'],
 ['主Agent','setup-matt-pocock-skills','首次接入工程时配置任务与文档规则'],
 ['调查 / 工程','improve-codebase-architecture','检查耦合问题，提出架构改进方案'],
 ['工程Agent','codebase-design','设计模块职责、接口与测试边界'],
 ['调查 / 工程','diagnosing-bugs','复现、定位故障，修复后验证'],
 ['工程Agent','tdd','关键逻辑与易复发问题先写失败测试'],
 ['独立审查','code-review','检查实现偏差、遗漏与代码质量']];
 tab(s,[['配备角色','Skill','适合调用的工作'],...rows],70,163,1140,492,[170,440,530],21);
}

{
 const s=await page('仿真让场景库更容易构建和复用','来源：用户确认现场单人约8小时；已有预设从选文件到可测试10分钟以内，属经验估计。同类场景重复准备对比，首次平台开发与制作预设另计。(480-10)/480=97.9%，节省470分钟。仿真车型和通道尺度与实车不同，是同类场景构建，非精确复现。当前为配置载入能力，未宣称9类算法通过。');
 text(s,'实物场景准备',75,165,430,40,28,C.dark,true);text(s,'约 8 人时',75,219,520,76,54,C.gray,true);
 text(s,'已有仿真预设准备',680,165,500,40,28,C.dark,true);text(s,'≤ 10 分钟',680,219,520,76,54,C.green,true);
 text(s,'约减少 97.9% 场景准备工作量',75,321,1135,61,39,C.green,true);
 for(let i=0;i<3;i++){let x=75+i*390;await img(s,sim.simulation_images[i].image,x,405,350,170);text(s,sim.simulation_images[i].name.slice(3),x,584,350,38,23,C.dark,true);}
 text(s,'实车记录提供测试依据，仿真预设支持反复载入、修改宽度和扩展布置',75,650,1130,43,24);
}
{
 const s=await page('场景库扩展：交通交互场景构建','来源：9类CARLA预设及截图，3窄通道+6交通交互。多车多人自由路线与独立运动验证见ET6。此六图为场景布置，算法结果尚未逐类验证。价值为可配置参与者及路线、保存恢复场景，减少实物布场和人员车辆协调。');
 const labels=['跟车','超车','行人横穿','对向来车','左转遇来车','绕障时后方来车'];
 for(let i=0;i<6;i++){let x=75+(i%3)*390,y=166+Math.floor(i/3)*221;await img(s,sim.simulation_images[i+3].image,x,y,350,170);text(s,labels[i],x,y+176,350,36,24,C.dark,true);}
 text(s,'9类可复用场景预设：3类窄通道 + 6类交通交互',75,639,1130,45,28,C.green,true);
}

{
 const inventory=JSON.parse(await fs.readFile(BUILD+'/knowledge-document-inventory-v2.json','utf8'));
 const s=await page('知识沉淀与文档产出','来源：本次核心文档归档清单，共47份，详见support/deck/knowledge-document-inventory-v2.json。计数为明确列举的归档文档数量，按同内容副本、格式转换和同文档版本合并，按问题阶段独立成文的资料分别计份，不是独立问题数。专利仅计叉车三段式规划申报材料1份。部分加密文档核实了文件存在及名称，未用于推断功能完成。核心文档属于个人知识库归档成果，不等同全部独立原创。9份场景YAML及AI协作模板另计资产，非文档总数。\n'+JSON.stringify(inventory.categories,null,2));
 const rows=[
 ['专利申报材料','1 份','叉车三段式轨迹规划专利'],
 ['设计方案与功能说明','26 份','全局规划故障码设计、叉车插取功能说明\n无人机规划方案、MPC设计与调研'],
 ['测试报告与用例','13 份','叉车样机与分离测试、无人机单元测试\n窄通道实车报告、全局规划联调测试'],
 ['问题分析与修复记录','7 份','起点错接分析、MOVE_BASE崩溃分析\n局部速度规划修复、日志问题记录']
 ];
 const table=s.tables.add({rows:5,columns:3,left:70,top:164,width:1140,height:389,columnWidths:[330,130,680],values:[['输出内容','数量','具体文档举例'],...rows]});
 table.borders.assign({style:'solid',fill:C.white,width:0});
 for(let r=0;r<5;r++){table.rows[r].height=r===0?57:83;for(let c=0;c<3;c++){const cell=table.getCell(r,c);cell.fill=C.white;cell.text.style={typeface:FONT,fontSize:c===2?23:25,bold:r===0||c===1,color:r===0||c===1?C.green:C.dark,verticalAlignment:'middle'};cell.text.insets={left:5,right:8,top:8,bottom:8};}}
 rule(s,553);
 text(s,'9份可复用仿真场景配置',75,582,540,43,28,C.green,true);
 text(s,'1套AI工程协作规范与模板',665,582,540,43,28,C.green,true);
}
{
 const s=await page('下一阶段产品优化与交付改进','来源：用户明年计划与故障恢复三级需求；本页为拟推进优化项，不是全部已完成开发或已确认现场根因。角度搜索由叉车样本支持；输入质量由现场问题台账/玉柴记录支持；其余为交付闭环的工程提案。不得将12个提案计入今年已交付功能数。','以下12项为拟推进改进项；优先级依据复现频次、现场影响和实施成本继续安排。');
 const groups=[['现场交付',['异常自动取证','部署配置校验','版本记录与回退','问题升级与责任流转']],['用户体验',['中文处理指引','重试／重规划入口','取消与转人工入口','条件允许时脱困停车']],['研发测试',['现场输入回放','场景版本与回归集','定位／感知输入校验','叉取安全边界统一']]];
 groups.forEach((g,i)=>{const x=75+i*390;text(s,g[0],x,184,350,48,32,C.green,true);g[1].forEach((v,j)=>{text(s,String(i*4+j+1).padStart(2,'0'),x,270+j*83,55,45,26,C.gray);text(s,v,x+60,270+j*83,300,65,27,C.dark);});});
}
{
 const s=await page('2027现场交付闭环计划','来源：用户Q25至Q27。优先自动记录现场数据，以算法输入回放建立复现与回归，再扩展CARLA场景重建。恢复分为中文原因及指引、用户确认后恢复操作、条件满足的系统自动保底；不具备安全脱困条件时受控停车并反馈。衡量指标是计划采集项，不是既定收益或已达成比例。','目标：常见已知异常可由用户按引导处理；未知异常留存证据并进入研发闭环。');
 flow(s,['现场自动记录','输入回放复现','修复与回归','版本交付确认'],75,180);
 const arr=[['用户看得懂','中文原因、处理指引\n避免无反馈停滞'],['用户能操作','确认后重试、重规划\n取消任务或转人工'],['系统有保底','满足条件时脱困停车\n否则受控停车并反馈']];
 arr.forEach((a,i)=>{let x=75+i*390;text(s,a[0],x,339,350,50,31,C.green,true);text(s,a[1],x,409,350,105,26,C.dark);});
 rule(s,545);text(s,'跟踪指标',75,575,180,40,25,C.dark,true);text(s,'取证完整率、复现率、诊断耗时、部署耗时、用户引导处理比例',280,575,920,65,24,C.gray);
}
{
 const s=await page('2027研发与AI工作流计划','来源：用户确认的软件研发、场景回放和AI工作流方向。以下为建议的阶段门与跨模块接口要求，不是已承诺交付日期或已开发能力。先输入回放，再场景重建；需求确认与方案设计保留人工决策，重复实施工作固定化。部署时间等先建立基线，再约定目标。','验收按可复现任务和真实日志完成；先建立基线，再确定提效目标。');
 step(s,'01','现场数据回放','固定数据包与版本\n还原规划输入\n形成回归用例',75,180,330);
 step(s,'02','仿真场景复现','重建道路与参与者\n场景版本管理\n复测并对比结果',475,180,330);
 step(s,'03','固定AI工作流','人确认需求与方案\nAI实施、检查与修改\n审查及验证后交付',875,180,330);
 rule(s,491);
 text(s,'跨模块需求',75,526,230,42,28,C.green,true);
 text(s,'感知：时间戳与障碍物身份一致\n定位：位姿质量、TF状态与失效标识\n系统：统一日志、故障交互、版本与恢复入口',340,522,850,118,25,C.dark);
}

const N=p.slides.items.length;
await fs.mkdir(BUILD+'/renders-v3',{recursive:true});
for(let i=0;i<N;i++){
 const blob=await p.export({slide:p.slides.items[i],format:'png',scale:1});
 await fs.writeFile(BUILD+'/renders-v3/slide-'+String(i+1).padStart(2,'0')+'.png',new Uint8Array(await blob.arrayBuffer()));
 console.log('Rendered',i+1);
}
await(await PresentationFile.exportPptx(p)).save(BUILD+'/draft-v3.pptx');
await fs.writeFile(BUILD+'/slide-notes-v3.json',JSON.stringify(p.slides.items.map((s,i)=>({slide:i+1,notes:s.speakerNotes.text})),null,2));
console.log('EXPORTED',N);
