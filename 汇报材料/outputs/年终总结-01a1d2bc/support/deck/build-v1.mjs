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
 rule(s,133);if(foot)text(s,foot,70,659,1080,42,17,C.gray);
 text(s,String(p.slides.items.length).padStart(2,'0'),1166,670,50,25,16,C.gray);
 s.speakerNotes.text=notes;return s;
}
function metric(s,n,label,x,y,w=250){text(s,n,x,y,w,84,64,C.green,true);text(s,label,x,y+89,w,60,23,C.gray);}
function step(s,n,title,body,x,y,w=260){text(s,n,x,y,65,54,36,C.green,true);text(s,title,x,y+65,w,42,28,C.dark,true);text(s,body,x,y+119,w,150,23,C.gray);}
function flow(s,labels,x,y,w=1140){const gap=52,bw=(w-gap*(labels.length-1))/labels.length;labels.forEach((a,i)=>{rect(s,x+i*(bw+gap),y,bw,90);text(s,a,x+18+i*(bw+gap),y+20,bw-36,65,25,C.dark,true);if(i<labels.length-1)arrow(s,x+bw+10+i*(bw+gap),y+34,32);});}
const source=(v)=>ROOT+'/'+v;

// 1. Use the supplied brand artwork, keeping all report text new.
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
// 2
{
 const s=await page('年度贡献概览','来源：用户确认23个项目、叉车现场应用和无人机实飞；故障码设计与代码核查；仿真九场景截图。各指标是不同工作维度，不能相加为工作量。个人贡献以实际承担的优化、适配、验证和工具建设说明，不将提交次数换算工时。','统计范围为本次已核实材料；现场支持、产品功能和验证样本分别计数。');
 metric(s,'23','参与项目',75,183,250);metric(s,'52','全局规划故障码',465,183,300);metric(s,'9','已载入的静态场景',855,183,310);
 rule(s,370);
 const cols=[['现场支持','现场问题分析\n共性问题归纳\n产品改进输入'],['产品研发','全局规划与叉车优化\n无人机局部规划部署\n实车与仿真验证'],['工程积累','场景配置与复用\n技术文档与测试资料\nAI协作研发工作流']];
 cols.forEach((a,i)=>{text(s,a[0],75+i*390,408,350,42,30,C.dark,true);text(s,a[1],75+i*390,468,350,136,27,C.gray);});
}
// 3
{
 const s=await page('23 个项目的经验沉淀与产品改进','来源：用户Q28、Q29确认全部参与及两个重点项目；项目清单。右侧是综合经验沉淀，不表示每个项目都有全局规划改动、故障码部署或已完成闭环。功能优化来源：11月月度计划。','项目数代表参与覆盖范围；问题数、功能数与故障码数分别统计。');
 const names=['惠州胜宏','成都双流','Ashley','深圳机场','南斗六星','比亚迪','知匠','中科所','龙口','协鑫','天门稳健医疗','中储粮','成都士兰','玉柴','广丰','海神','国茂','国家电网','荆州邦','航天16所','立白','凯波','华峰化学'];
 names.forEach((n,i)=>{const x=75+(i%3)*207,y=182+Math.floor(i/3)*52;if(i<2)rect(s,x-8,y-5,190,41);text(s,n,x,y,192,36,24,i<2?C.green:C.dark,i<2);});
 arrow(s,696,361,56);
 text(s,'全局规划功能优化',796,218,400,46,30,C.green,true);
 text(s,'惠州胜宏：前进／后退兼容\n成都双流：回环与转向约束',796,286,400,90,26,C.dark);
 rule(s,398,796,400);
 text(s,'故障诊断标准化',796,440,400,46,30,C.green,true);
 text(s,'统一故障分类与首因记录\n正式用户端中文反馈',796,507,400,90,26,C.dark);
}
// 4: editable issue-to-product matrix.
{
 const s=await page('现场问题与产品同步进展','来源：'+source('工作文档/项目问题文档/碰撞检测与导航问题汇总.xlsx')+'；'+source('11月月度计划.md')+'；'+source('问题汇总/ROS1全局规划起点错接问题分析与最小修复方案.md')+'；'+source('代码/planning_sim-A/project_issues/yuchai-ros1-movebase-20261026/README.md')+'。本页为主题归纳，不是发生次数统计；TF/地图异常的根因不能统一归给规划。','产品接入与现场验证分别记录；共性主题不等同于问题发生次数。');
 const rows=[['路径拓扑与转向约束','成都双流、知匠','回环规划、转向能力约束','2.0已接入'],['单路网双向作业','惠州胜宏','兼容前进与后退','2.0已接入'],['异常原因难以理解','现场问题综合归纳','故障码、首因与中文展示','用户端已接入'],['误停、卡顿与输入异常','Ashley、比亚迪、玉柴等','TF、定位、障碍输入联合诊断','需逐项验证'],['起点错接与接入失败','中科所','根因分析与最小修复方案','完整回放待验证']];
 rows[3][1]='Ashley、比亚迪\n玉柴等';
 const table=s.tables.add({rows:6,columns:4,left:70,top:165,width:1140,height:450,columnWidths:[285,265,385,205],values:[['问题主题','项目来源','处理或沉淀','当前状态'],...rows]});
 table.borders.assign({style:'solid',fill:C.white,width:0});
 for(let r=0;r<6;r++){table.rows[r].height=r===0?60:78;for(let c=0;c<4;c++){const cell=table.getCell(r,c);cell.fill=C.white;cell.text.style={typeface:FONT,fontSize:c===3?21:22,bold:r===0,color:r===0?C.green:(c===3&&r>3?C.amber:C.dark),verticalAlignment:'middle'};cell.text.insets={left:5,right:8,top:8,bottom:8};}rule(s,225+r*78);}
}
// 5
{
 const s=await page('全局规划功能优化','来源：'+source('11月月度计划.md')+'，列明双流/知匠8字回环、双流转向能力约束、胜宏单路网兼容前进后退已接入2.0。个人贡献按用户确认：基于现有模块开展需求分析、功能优化、故障码设计实现及验证。图为功能关系示意，不是现场路径截图。','三项功能在月度记录中标注“2.0已接入”；现场版本验收另行跟踪。');
 const list=[['01','回环路径规划','成都双流、知匠','支持8字回环任务的路径组织'],['02','车辆转向能力约束','成都双流','规划路径考虑车辆转向能力'],['03','前进／后退兼容','惠州胜宏','同一路网支持不同作业方向']];
 list.forEach((r,i)=>{const y=190+i*143;text(s,r[0],75,y,100,70,48,C.green,true);text(s,r[1],185,y+3,350,48,32,C.dark,true);text(s,r[2],185,y+59,350,38,23,C.gray);arrow(s,560,y+36,55);text(s,r[3],666,y+25,520,85,29,C.dark);if(i<2)rule(s,y+117);});
}
// 6
{
 const s=await page('故障码与用户反馈','来源：'+source('工作文档/设计文档/全局规划/全局路径规划故障码设计与上报方案.md')+'及源码核查。8类具体故障数量为3/11/14/4/6/5/3/5，共51个，另有GP8999兜底，OK不计。用户Q13/Q14确认正式用户界面信封入口显示中文。未确认处理建议、重试入口及自动恢复已经实现。','52 = 51 个具体故障码 + 1 个兜底码；分类覆盖不等于现场触发或验证次数。');
 text(s,'52',75,172,240,105,82,C.green,true);text(s,'故障码，归入8类业务诊断',75,277,500,45,26,C.dark);
 const cats=['外部依赖','请求检查','地图检查','路径接入','通用搜索','阿克曼搜索','规则约束','路径输出'],vals=[3,11,14,4,6,5,3,5];
 cats.forEach((n,i)=>{let x=76+(i%2)*255,y=351+Math.floor(i/2)*60;text(s,n,x,y,185,34,24,C.gray);text(s,String(vals[i]),x+185,y,50,36,26,C.green,true);});
 text(s,'保留首因、阶段和诊断证据',675,185,520,48,30,C.dark,true);
 ['规划异常','故障码与中文原因','用户点击信封查看'].forEach((v,i)=>{rect(s,715,285+i*106,430,67);text(s,v,738,301+i*106,390,45,27,C.dark,true);if(i<2)text(s,'↓',911,354+i*106,50,40,27,C.green);});
}
// 7
{
 const s=await page('叉车插取优化与应用验证','来源：用户本轮粘贴的叉车三段式规划样机测试报告，原始样本保存在support/confirmed-evidence-20261113.json；'+source('工作文档/测试文档/叉车/叉车三段式规划分离测试.docx')+'。胜宏样本10次成功、1次规划失败。成功均值43.4s，1段4次27.5s、2段6次54.0s；规划均值1.2448s。旧流程60至120s不是配对基线。龙口1.5t、协鑫3.5t为另外确认的现场应用，不把本页测试数归入两项目。个人贡献是在同事框架上完成后续方案设计开发、接口适配、调参、仿真及现场调试。','总用时含规划与取货，仅统计10次成功样本。旧流程60–120 s为典型区间，非同工况对照。');
 metric(s,'43.4 s','成功样本平均总用时',75,175,460);
 text(s,'承担后续优化设计、接口适配与现场调试',75,310,520,30,20,C.gray);
 text(s,'无起始旋转：27.5 s（4次）',75,350,520,45,27,C.dark,true);
 await img(s,BUILD+'/fork_image9.png',75,397,490,200);
 text(s,'障碍场景的规划分离测试',75,609,490,33,20,C.gray);
 text(s,'胜宏应用验证：10次成功，1次规划失败',625,169,580,48,25,C.dark,true);
 const ch=s.charts.add('bar',{position:{left:610,top:235,width:605,height:310},categories:['1','2','3','4','5','6','7','8','9','10'],series:[{name:'总用时（秒）',values:evidence.forklift.success_samples.map(r=>r[6]),fill:C.green}],hasLegend:false,barOptions:{direction:'column',gapWidth:70},dataLabels:{showValue:true,position:'outEnd',textStyle:{typeface:FONT,fontSize:18}},xAxis:{title:{text:'成功样本序号',textStyle:{typeface:FONT,fontSize:18}},textStyle:{typeface:FONT,fontSize:18}},yAxis:{title:{text:'秒',textStyle:{typeface:FONT,fontSize:18}},min:0,max:80,textStyle:{typeface:FONT,fontSize:18}},chartFill:C.white});
 text(s,'6.35°工况规划失败，用时15.788 s',634,570,560,38,23,C.amber);
 text(s,'优化方向：大角度搜索与失败反馈',634,612,560,33,23,C.gray);
}
// 8
{
 const s=await page('无人机局部规划与厂房实飞','来源：用户Q20至Q23；'+source('视频/normal_video.mp4')+'。基于EGO框架进行局部规划优化开发、部署和测试，已进行工厂实飞。四类任务由用户确认，视频截图仅展示现场及规划界面，不视为每类全部测试的逐项证明。人工指定目标点，不宣称自动探索目标选择。未完成局部目标前视、占据目标调整、多绕行候选、自由末端等优化。','探索建图由人工指定目标点；本页展示实飞环境与规划界面。');
 await img(s,source('汇报材料/无人机视频素材/key_074s.jpg'),75,173,440,440);
 await img(s,source('汇报材料/无人机视频素材/key_143s.jpg'),539,173,282,440);
 text(s,'基于 EGO 完成\n优化、部署与实飞验证',855,177,355,97,29,C.dark,true);
 text(s,'已测试任务',855,313,330,40,26,C.green,true);
 ['定点巡航','人工目标引导建图','障碍物绕行','狭窄区域通行'].forEach((v,i)=>text(s,v,855,374+i*58,355,44,25,C.dark));
}
// 9
{
 const s=await page('窄通道实车验证','来源：'+source('工作文档/测试文档/MPC窄通道/牵引车窄通道可通行能力测试报告.docx')+'。3类场景、7种场景与路网位置组合、14组工况记录，13通过1未通过，不是可靠性统计的重复样本。速度1m/s，RCS2.0.0.6，人员胡津鸣、邱子威。正文未明确算法版本，不作MPC相对旧算法的收益对照。照片对应image2直线2.10、image7 S型2.10、image14左转2.50。','本次最小已通过宽度，不代表通行极限。14组记录中13组通过、1组未通过。');
 const items=[['直线窄通道','mpc_image2.jpeg','2.10 m'],['S型窄通道','mpc_image7.jpeg','2.10 m'],['左转窄通道','mpc_image14.jpeg','2.50 m']];
 for(let i=0;i<3;i++){const x=75+i*390;await img(s,BUILD+'/'+items[i][1],x,182,350,330);text(s,items[i][0],x,533,350,42,28,C.dark,true);text(s,items[i][2],x,582,350,60,38,C.green,true);}
}
// 10
{
 const s=await page('仿真平台与九场景配置','来源：用户确认ROS+CARLA+RViz平台由AI协作全流程构建；'+source('汇报材料/2026仿真九场景包/CARLA俯视图_20261113/说明.txt')+'及图片清单、九张原图。均经原生v6场景恢复载入，任务保持空闲；截图不是动态算法通过证明。前三场景通道为展示而调整为3.10/3.80/4.10m，车型也与实车牵引车不同，不作为等比例现场复现。','静态场景展示。支持配置、保存与载入，后续用于算法验证；未统计替代现场测试的耗时收益。');
 const labels=['直线窄通道','S弯窄通道','左转窄通道','慢车跟随','慢车超越','行人横穿','对向来车','左转遇对向来车','绕障时后方来车'];
 for(let i=0;i<9;i++){const x=75+(i%3)*390,y=151+Math.floor(i/3)*166;await img(s,evidence.simulation_images.directory+'/'+evidence.simulation_images.files[i],x,y,350,140);text(s,labels[i],x+50,y+141,300,29,21,C.dark,true);}
}
// 11
{
 const s=await page('知识资产沉淀','来源：工作文档/成果、工作文档/设计文档、工作文档/测试文档、问题汇总、工具/AI的限定范围核查。2个可读专利主题为叉车三段式规划、基于牵引车历史轨迹的拖车轨迹预测；8类技术主题、7组测试资料、5组问题分析材料为保守下限。发现8组字节级重复，排除10副本。部分文档作者或个人独立贡献未核实，故使用知识库资产口径，不宣称本人独立原创全部。AI模板4份配套文档合并1套。多Agent工作流讨论稿不计已落地自动化系统。','按主题归并的已核实下限；专利材料不等同授权，资料数量不等同已交付功能或个人独立原创量。');
 const vals=[['2','专利主题','叉车三段式规划\n拖车轨迹预测'],['8+','技术主题','全局、局部、叉车\n无人机、MPC等'],['7+','测试资料组','模块、联调与实车\n分阶段留存验证'],['5','问题材料组','起点接入、导航异常\n速度规划与日志诊断']];
 vals.forEach((r,i)=>{let x=75+i*295;metric(s,r[0],r[1],x,190,270);text(s,r[2],x,388,270,106,24,C.gray);});
 rule(s,535);text(s,'1套 AI工程协作模板',75,574,550,50,32,C.green,true);text(s,'AGENTS.md、项目约束与术语配套',630,582,550,45,24,C.dark);
}
// 12
{
 const s=await page('AI协作研发与验证实践','来源：用户Q24：需求、设计、开发、测试全流程AI协作，ROS+CARLA+RViz仿真工程；'+source('代码/planning_sim-A/docs/05_审计与复盘/Codex协作开发工作流复盘.md')+'；'+source('代码/planning_sim-A/docs/02_基础阶段/S4真值输入与控制执行适配实施记录.md')+'；'+source('代码/planning_sim-A/runs/s4/acceptance-summary.json')+'。第三次自动报告通过但实际fault，人工交叉核验撤销通过；第四次识别91帧fault；修正地图校验后359帧accepted、0fault。仅该控制适配验证，不是整个平台或规划算法全部通过。用户运用多Agent、skills；工程协作方案尚不能全部称为已固定流水线。','案例范围：控制适配与场地校验。AI效率暂无人工对照基线，展示实际产出与验证机制。');
 flow(s,['需求与方案确认','AI实现与修改','审查与真实验证'],75,185);
 text(s,'仿真工程产出',75,336,450,44,30,C.green,true);text(s,'ROS + CARLA + RViz',75,398,510,56,36,C.dark,true);text(s,'AGENTS.md约束\n多Agent协作与Skill辅助',75,481,500,95,27,C.gray);
 text(s,'一次漏检的修正过程',675,336,510,44,30,C.green,true);
 text(s,'人工核验撤销“通过”结论\n补充故障帧与地图一致性检查',675,403,510,90,25,C.dark);
 text(s,'91 帧故障被检出',675,514,510,45,30,C.amber,true);
 text(s,'修正后 359 帧控制接受，0 帧故障',675,576,525,43,25,C.green,true);
}
// 13
{
 const s=await page('产品优化项与交付改进方向','来源：用户明年计划与故障恢复三级需求；本页为拟推进优化项，不是全部已完成开发或已确认现场根因。角度搜索由叉车样本支持；输入质量由现场问题台账/玉柴记录支持；其余为交付闭环的工程提案。不得将12个提案计入今年已交付功能数。','以下12项为拟推进改进项；优先级依据复现频次、现场影响和实施成本继续安排。');
 const groups=[['现场交付',['异常自动取证','部署配置校验','版本记录与回退','问题升级与责任流转']],['用户体验',['中文处理指引','重试／重规划入口','取消与转人工入口','条件允许时脱困停车']],['研发测试',['现场输入回放','场景版本与回归集','定位／感知输入校验','叉车大角度搜索优化']]];
 groups.forEach((g,i)=>{const x=75+i*390;text(s,g[0],x,184,350,48,32,C.green,true);g[1].forEach((v,j)=>{text(s,String(i*4+j+1).padStart(2,'0'),x,270+j*83,55,45,26,C.gray);text(s,v,x+60,270+j*83,300,65,27,C.dark);});});
}
// 14
{
 const s=await page('2027现场交付闭环计划','来源：用户Q25至Q27。优先自动记录现场数据，以算法输入回放建立复现与回归，再扩展CARLA场景重建。恢复分为中文原因及指引、用户确认后恢复操作、条件满足的系统自动保底；不具备安全脱困条件时受控停车并反馈。衡量指标是计划采集项，不是既定收益或已达成比例。','目标：常见已知异常可由用户按引导处理；未知异常留存证据并进入研发闭环。');
 flow(s,['现场自动记录','输入回放复现','修复与回归','版本交付确认'],75,180);
 const arr=[['用户看得懂','中文原因、处理指引\n避免无反馈停滞'],['用户能操作','确认后重试、重规划\n取消任务或转人工'],['系统有保底','满足条件时脱困停车\n否则受控停车并反馈']];
 arr.forEach((a,i)=>{let x=75+i*390;text(s,a[0],x,339,350,50,31,C.green,true);text(s,a[1],x,409,350,105,26,C.dark);});
 rule(s,545);text(s,'跟踪指标',75,575,180,40,25,C.dark,true);text(s,'取证完整率、复现率、诊断耗时、部署耗时、用户引导处理比例',280,575,920,65,24,C.gray);
}
// 15
{
 const s=await page('2027研发与AI工作流计划','来源：用户确认的软件研发、场景回放和AI工作流方向。以下为建议的阶段门与跨模块接口要求，不是已承诺交付日期或已开发能力。先输入回放，再场景重建；需求确认与方案设计保留人工决策，重复实施工作固定化。部署时间等先建立基线，再约定目标。','验收按可复现任务和真实日志完成；先建立基线，再确定提效目标。');
 step(s,'01','现场数据回放','固定数据包与版本\n还原规划输入\n形成回归用例',75,180,330);
 step(s,'02','仿真场景复现','重建道路与参与者\n场景版本管理\n复测并对比结果',475,180,330);
 step(s,'03','固定AI工作流','人确认需求与方案\nAI实施、检查与修改\n审查及验证后交付',875,180,330);
 rule(s,491);
 text(s,'跨模块需求',75,526,230,42,28,C.green,true);
 text(s,'感知：时间戳与障碍物身份一致\n定位：位姿质量、TF状态与失效标识\n系统：统一日志、故障交互、版本与恢复入口',340,522,850,118,25,C.dark);
}

if(p.slides.items.length!==15)throw Error('Expected 15 slides');
await fs.mkdir(BUILD+'/renders',{recursive:true});
for(let i=0;i<p.slides.items.length;i++){
 const s=p.slides.items[i];const blob=await p.export({slide:s,format:'png',scale:1});
 await fs.writeFile(BUILD+'/renders/slide-'+String(i+1).padStart(2,'0')+'.png',new Uint8Array(await blob.arrayBuffer()));
 console.log('Rendered',i+1);
}
const draft=BUILD+'/draft.pptx';await(await PresentationFile.exportPptx(p)).save(draft);
await fs.writeFile(BUILD+'/slide-notes.json',JSON.stringify(p.slides.items.map((s,i)=>({slide:i+1,notes:s.speakerNotes.text})),null,2));
if(!process.argv.includes('--draft-only')){
 const {finalizePresentation}=await import(pathToFileURL(SKILL+'/container_tools/artifact_tool_utils.mjs').href);
 await fs.mkdir(WORK+'/pptx',{recursive:true});
 const final=WORK+'/pptx/2026个人年终总结_初稿v1.pptx';
 const result=await finalizePresentation({workspaceDir:ROOT,candidatePath:draft,finalPath:final,pythonExecutable:PY,integrityValidatorPath:SKILL+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:SKILL+'/container_tools/inspect_presentation_layout_geometry.py',explicitTotalSlideCount:15,requiredNativeChartOwnerSlides:[7],requiredNativeTableOwnerSlides:[4],materializeLiteralChartWorkbooks:true,fontPolicy:{basis:'design',families:[FONT]},layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit','--require-native-table-slide','4'],verifyArtifactToolImport:true,receiptPath:BUILD+'/validation.json'});
 console.log(JSON.stringify(result));
}
