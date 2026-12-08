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
 const s=await page('年度核心成果','来源：用户确认23个项目，独立承担基于EGO的无人机局部规划开发与部署，独立搭建AI协作仿真平台，叉车现场应用为协鑫和龙口。43.4秒为10次成功样本的平均规划加取货用时。3项全局规划功能来自11月月度计划。专利仅为叉车申报材料，不表示授权。');
 const items=[
 ['23 个','项目交付支持','现场分析与调试\n共性问题推动产品改进'],
 ['1 项','无人机局部规划项目','独立承担开发与部署\n完成4类任务实飞验证'],
 ['1 套','独立搭建仿真平台','ROS + CARLA + RViz\n构建实际工况测试场景'],
 ['43.4 s','叉车平均取货用时','10次成功样本\n协鑫、龙口现场应用'],
 ['3 项','全局规划功能升级','回环、转向约束、双向作业\n异常原因直达用户界面'],
 ['1 项','叉车专利方案','三段式轨迹规划\n技术方案形成申报材料']
 ];
 items.forEach((v,i)=>{const x=75+(i%3)*390,y=i<3?170:416;text(s,v[0],x,y,350,72,52,C.green,true);text(s,v[1],x,y+83,355,44,28,C.dark,true);text(s,v[2],x,y+139,355,77,23,C.gray);});
 rule(s,399);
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
 const s=await page('现场问题与产品同步进展','来源：'+source('工作文档/项目问题文档/碰撞检测与导航问题汇总.xlsx')+'；'+source('11月月度计划.md')+'；'+source('问题汇总/ROS1全局规划起点错接问题分析与最小修复方案.md')+'；'+source('代码/planning_sim-A/project_issues/yuchai-ros1-movebase-20261026/README.md')+'。本页为主题归纳。用户最新确认：最后两行所列问题在现场项目已修复。现场修复状态独立于产品线同步状态。TF/地图异常的根因需要跨模块核对。','产品接入与现场验证分别记录；共性主题不等同于问题发生次数。');
 const rows=[['路径拓扑与转向约束','成都双流、知匠','回环规划、转向能力约束','2.0已接入'],['单路网双向作业','惠州胜宏','兼容前进与后退','2.0已接入'],['异常原因难以理解','现场问题综合归纳','故障码、首因与中文展示','用户端已接入'],['误停、卡顿与输入异常','Ashley、比亚迪、玉柴等','TF、定位、障碍输入联合诊断','现场项目已修复'],['起点错接与接入失败','中科所','根因分析与最小修复方案','现场项目已修复']];
 rows[3][1]='Ashley、比亚迪\n玉柴等';
 const table=s.tables.add({rows:6,columns:4,left:70,top:165,width:1140,height:450,columnWidths:[285,265,385,205],values:[['问题主题','项目来源','处理或沉淀','当前状态'],...rows]});
 table.borders.assign({style:'solid',fill:C.white,width:0});
 for(let r=0;r<6;r++){table.rows[r].height=r===0?60:78;for(let c=0;c<4;c++){const cell=table.getCell(r,c);cell.fill=C.white;cell.text.style={typeface:FONT,fontSize:c===3?21:22,bold:r===0,color:r===0?C.green:(c===3&&r>3?C.green:C.dark),verticalAlignment:'middle'};cell.text.insets={left:5,right:8,top:8,bottom:8};}rule(s,225+r*78);}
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
 text(s,'52',75,172,240,105,82,C.green,true);text(s,'51个业务故障 + 1个兜底码\n覆盖8类业务诊断',75,277,530,67,24,C.dark);
 const cats=['外部依赖','请求检查','地图检查','路径接入','通用搜索','阿克曼搜索','规则约束','路径输出'],vals=[3,11,14,4,6,5,3,5];
 cats.forEach((n,i)=>{let x=76+(i%2)*255,y=351+Math.floor(i/2)*60;text(s,n,x,y,185,34,24,C.gray);text(s,String(vals[i]),x+185,y,50,36,26,C.green,true);});
 text(s,'保留首因、阶段和诊断证据',675,185,520,48,30,C.dark,true);
 ['规划异常','故障码与中文原因','用户点击信封查看'].forEach((v,i)=>{rect(s,715,285+i*106,430,67);text(s,v,738,301+i*106,390,45,27,C.dark,true);if(i<2)text(s,'↓',911,354+i*106,50,40,27,C.green);});
}
// 7
{
 const s=await page('叉车取货提效与现场应用','来源：用户提供的叉车三段式规划样机测试报告及最新项目更正，现场应用为协鑫和龙口。总用时为规划与取货合计，成功样本10次均值43.4秒，无起始旋转4次均值27.5秒。原流程典型耗时60至120秒，本页取典型下限60秒作历史参照。耗时缩短分别为(60-43.4)/60=27.7%、(60-27.5)/60=54.2%，属于历史区间参照而非同工况配对试验。现场图片来自汇报材料/IMG_2762.JPG，视频抽帧来自汇报材料/年度贡献概览.mp4的0秒和133.14秒。视频用于展示作业过程，测试统计来自报告。个人贡献：在同事框架下完成后续优化方案设计、开发、接口适配、调参、仿真及现场调试。');
 text(s,'现场应用：协鑫、龙口',75,154,660,40,26,C.green,true);
 await img(s,BUILD+'/fork-start.jpg',75,205,350,197);
 await img(s,source('汇报材料/IMG_2762.JPG'),465,205,350,197);
 await img(s,BUILD+'/fork-loaded.jpg',855,205,350,197);
 text(s,'姿态调整与接入',75,413,350,35,22,C.dark,true);
 text(s,'现场空间与偏差记录',465,413,350,35,22,C.dark,true);
 text(s,'叉取后带货退出',855,413,350,35,22,C.dark,true);
 text(s,'取货耗时与历史参照（秒）',75,465,540,34,24,C.dark,true);
 s.charts.add('bar',{position:{left:68,top:508,width:525,height:145},categories:['原流程典型下限','优化后均值','无起始旋转'],series:[{name:'规划与取货总用时',values:[60,43.4,27.5],fill:C.green}],hasLegend:false,barOptions:{direction:'bar',gapWidth:65},dataLabels:{showValue:true,position:'outEnd',textStyle:{typeface:FONT,fontSize:20}},xAxis:{min:0,max:75,textStyle:{typeface:FONT,fontSize:17}},yAxis:{textStyle:{typeface:FONT,fontSize:20}},chartFill:C.white});
 text(s,'27.7%',660,464,260,73,51,C.green,true);
 text(s,'平均耗时缩短',660,541,260,35,24,C.dark,true);
 text(s,'43.4 s，10次成功样本',660,584,270,56,20,C.gray);
 text(s,'54.2%',965,464,260,73,51,C.green,true);
 text(s,'无起始旋转耗时缩短',965,541,250,35,22,C.dark,true);
 text(s,'27.5 s，4次成功样本',965,584,250,56,20,C.gray);
}
// 8
{
 const s=await page('无人机局部规划与厂房实飞','来源：用户Q20至Q23；'+source('视频/normal_video.mp4')+'。基于EGO框架进行局部规划优化开发、部署和测试，已进行工厂实飞。四类任务由用户确认，视频截图仅展示现场及规划界面，不视为每类全部测试的逐项证明。人工指定目标点，不宣称自动探索目标选择。未完成局部目标前视、占据目标调整、多绕行候选、自由末端等优化。','探索建图由人工指定目标点；本页展示实飞环境与规划界面。');
 await img(s,source('汇报材料/无人机视频素材/key_074s.jpg'),75,173,440,440);
 await img(s,source('汇报材料/无人机视频素材/key_143s.jpg'),539,173,282,440);
 text(s,'独立承担局部规划\n开发、部署与实飞验证',855,177,355,97,29,C.dark,true);
 text(s,'已测试任务',855,313,330,40,26,C.green,true);
 ['定点巡航','人工目标引导建图','障碍物绕行','狭窄区域通行'].forEach((v,i)=>text(s,v,855,374+i*58,355,44,25,C.dark));
}
// 9
{
 const s=await page('窄通道实车验证','来源：'+source('工作文档/测试文档/MPC窄通道/牵引车窄通道可通行能力测试报告.docx')+'。3类场景、7种场景与路网位置组合、14组工况记录，13通过1未通过，不是可靠性统计的重复样本。速度1m/s，RCS2.0.0.6，人员胡津鸣、邱子威。正文未明确算法版本，不作MPC相对旧算法的收益对照。照片对应image2直线2.10、image7 S型2.10、image14左转2.50。','本次最小已通过宽度，不代表通行极限。14组记录中13组通过、1组未通过。');
 const items=[['直线窄通道','mpc_image2.jpeg','2.10 m'],['S型窄通道','mpc_image7.jpeg','2.10 m'],['左转窄通道','mpc_image14.jpeg','2.50 m']];
 for(let i=0;i<3;i++){const x=75+i*390;await img(s,BUILD+'/'+items[i][1],x,182,350,330);text(s,items[i][0],x,533,350,42,28,C.dark,true);text(s,items[i][2],x,582,350,60,38,C.green,true);text(s,'实测通过宽度',x,638,350,28,20,C.gray);}
}
// 10
{
 const s=await page('仿真平台：实际工况场景构建','来源：用户确认ROS+CARLA+RViz平台由AI协作全流程构建；'+source('汇报材料/2026仿真九场景包/CARLA俯视图_20261113/说明.txt')+'及图片清单、九张原图。均经原生v6场景恢复载入，任务保持空闲；截图不是动态算法通过证明。前三场景通道为展示而调整为3.10/3.80/4.10m，车型也与实车牵引车不同，不作为等比例现场复现。','静态场景展示。支持配置、保存与载入，后续用于算法验证；未统计替代现场测试的耗时收益。');
 const labels=['直线窄通道','S弯窄通道','左转窄通道','慢车跟随','慢车超越','行人横穿','对向来车','左转遇对向来车','绕障时后方来车'];
 for(let i=0;i<9;i++){const x=75+(i%3)*390,y=151+Math.floor(i/3)*166;await img(s,evidence.simulation_images.directory+'/'+evidence.simulation_images.files[i],x,y,350,140);text(s,labels[i],x+50,y+141,300,29,21,C.dark,true);}
}
// 11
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
 const s=await page('下一阶段产品优化与交付改进','来源：用户明年计划与故障恢复三级需求；本页为拟推进优化项，不是全部已完成开发或已确认现场根因。角度搜索由叉车样本支持；输入质量由现场问题台账/玉柴记录支持；其余为交付闭环的工程提案。不得将12个提案计入今年已交付功能数。','以下12项为拟推进改进项；优先级依据复现频次、现场影响和实施成本继续安排。');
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
await fs.mkdir(BUILD+'/renders-v2',{recursive:true});
for(let i=0;i<p.slides.items.length;i++){
 const s=p.slides.items[i];const blob=await p.export({slide:s,format:'png',scale:1});
 await fs.writeFile(BUILD+'/renders-v2/slide-'+String(i+1).padStart(2,'0')+'.png',new Uint8Array(await blob.arrayBuffer()));
 console.log('Rendered',i+1);
}
const draft=BUILD+'/draft-v2.pptx';await(await PresentationFile.exportPptx(p)).save(draft);
await fs.writeFile(BUILD+'/slide-notes-v2.json',JSON.stringify(p.slides.items.map((s,i)=>({slide:i+1,notes:s.speakerNotes.text})),null,2));
if(!process.argv.includes('--draft-only')){
 const {finalizePresentation}=await import(pathToFileURL(SKILL+'/container_tools/artifact_tool_utils.mjs').href);
 await fs.mkdir(WORK+'/pptx',{recursive:true});
 const final=WORK+'/pptx/2026个人年终总结_修订v2.pptx';
 const result=await finalizePresentation({workspaceDir:ROOT,candidatePath:draft,finalPath:final,pythonExecutable:PY,integrityValidatorPath:SKILL+'/container_tools/inspect_presentation_package_integrity.py',layoutValidatorPath:SKILL+'/container_tools/inspect_presentation_layout_geometry.py',explicitTotalSlideCount:15,requiredNativeChartOwnerSlides:[7],requiredNativeTableOwnerSlides:[4,11],materializeLiteralChartWorkbooks:true,fontPolicy:{basis:'design',families:[FONT]},layoutArgs:['--expected-slide-size-emu','12192000,6858000','--validate-heading-fit','--require-native-table-slide','4','--require-native-table-slide','11'],verifyArtifactToolImport:true,receiptPath:BUILD+'/validation-v2.json'});
 console.log(JSON.stringify(result));
}
