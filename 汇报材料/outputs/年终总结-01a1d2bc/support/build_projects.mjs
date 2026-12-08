import fs from 'node:fs/promises';
import { Workbook, SpreadsheetFile, FileBlob } from '@oai/artifact-tool';

const root='/home/leador/hjm_ws/决策规划知识库/';
const out=root+'汇报材料/outputs/年终总结-01a1d2bc';
if(process.argv.includes('--update-project-names')) {
 const path=`${out}/2026现场项目盘点.xlsx`;
 const wb=await SpreadsheetFile.importXlsx(await FileBlob.load(path));
 const s=wb.worksheets.getItem('项目清单');
 const before=JSON.stringify(s.getRange('A1:I30').values);
 s.getRange('B12').values=[['成都双流']];
 s.getRange('B14').values=[['惠州胜宏']];
 wb.recalculate();
 const expected=JSON.parse(before);expected[11][1]='成都双流';expected[13][1]='惠州胜宏';
 if(JSON.stringify(s.getRange('A1:I30').values)!==JSON.stringify(expected))throw Error('Unexpected value change');
 if(s.getRange('B4').values[0][0]!==23)throw Error('Project count mismatch');
 console.log((await wb.inspect({kind:'table',range:'项目清单!A12:B14',include:'values',tableMaxRows:3,tableMaxCols:2})).ndjson);
 console.log((await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:20}})).ndjson);
 const png=await wb.render({sheetName:'项目清单',range:'A10:G15',scale:1.3,format:'png'});
 await fs.writeFile(`${out}/support/project-names-updated.png`,new Uint8Array(await png.arrayBuffer()));
 await (await SpreadsheetFile.exportXlsx(wb)).save(path);
 const rows=JSON.parse(await fs.readFile(`${out}/support/project_rows.json`,'utf8'));
 rows.find(r=>r[0]==='P05')[1]='成都双流';rows.find(r=>r[0]==='P07')[1]='惠州胜宏';
 await fs.writeFile(`${out}/support/project_rows.json`,JSON.stringify(rows,null,2));
 process.exit(0);
}
const issueSource='工作文档/项目问题文档/碰撞检测与导航问题汇总.xlsx';
const monthly='11月月度计划.md';
const userSource='本轮用户确认参与全部项目；Q28 补充名单';
const rows=[
 ['P01','Ashley','待补','无故遇障、TF时间同步、move_base崩溃、窄通道及倒车AEB','台账有分析与部分方案，实际处理结果待补','待确认','修复结果、版本、验证记录',null,root+issueSource+'，Sheet1!A2:D8、A12:D12；'+userSource],
 ['P02','深圳机场','待补','check区有障碍物却未停车','台账原因和方案为空','待确认','根因、处理、验证结果',null,root+issueSource+'，Sheet1!A13:D13；'+userSource],
 ['P03','南斗六星','待补','绕障时前方无障碍物却停车','台账记为绕障触发AEB，处理结果待补','待确认','根因确认、处理、验证结果',null,root+issueSource+'，Sheet1!A14:D14；用户两次提及，去重为一个项目'],
 ['P04','比亚迪','待补','绕障过程卡顿','台账记为障碍地图不稳定，处理结果待补','待确认','定位依据、改动、验证结果',null,root+issueSource+'，Sheet1!A15:D15；'+userSource],
 ['P05','成都双流','待补','8字回环路径规划、车辆转向能力约束','月计划记录2.0已接入；现场升级与验收待补','2.0已接入（月计划）','个人处理内容、现场效果、交付版本',null,root+monthly+'，第3–4行；'+userSource],
 ['P06','知匠','待补','8字回环路径规划','月计划记录2.0已接入；现场升级与验收待补','2.0已接入（月计划）','个人处理内容、现场效果、交付版本',null,root+monthly+'，第3行；'+userSource],
 ['P07','惠州胜宏','待补','单路网兼容前进/后退、起点接入、终点绕障','月计划有接入记录；测试表记录9条起点、5条终点用例结果正常','前进/后退兼容已接入2.0','项目问题与测试用例对应、版本、最终验收',null,root+monthly+'，第5行；'+root+'工作文档/测试文档/胜宏/胜宏起点规划测试报告.xlsx；'+userSource],
 ['P08','中科所','待补','ROS1起点错接导致规划失败','文档：根因分析与局部复核完成；源码未修改，完整回放待验证','待确认','后续修复、现场验证、产品同步',null,root+'问题汇总/ROS1全局规划起点错接问题分析与最小修复方案.md；'+userSource],
 ['P09','龙口','1.5t叉车','三段式插取规划优化；扩展姿态、缩短取货时间、提升成功率','用户确认现场使用；负责后续优化设计开发、适配、调参、仿真及现场调试','已现场使用；通用版本待补','前后取货耗时、成功次数/总次数、版本',null,'用户Q15–Q19确认；基于同事框架；原报告数据待用户补充'],
 ['P10','协鑫','3.5t叉车','三段式插取规划优化；扩展姿态、缩短取货时间、提升成功率','用户确认现场使用；负责后续优化设计开发、适配、调参、仿真及现场调试','已现场使用；通用版本待补','前后取货耗时、成功次数/总次数、版本',null,'用户Q15–Q19确认；基于同事框架；原报告数据待用户补充'],
];
const added=['天门稳健医疗','中储粮','成都士兰','玉柴','广丰','海神','国茂','国家电网','荆州邦','航天16所','立白','凯波','华峰化学'];
for(const name of added){
 const id=`P${String(rows.length+1).padStart(2,'0')}`;
 if(name==='玉柴') rows.push([id,name,'待补','move_base退出分析、定位/TF不可用导致导航暂停','报告：分析阶段完成、问题未闭环；退出与重启请求相关，非已确认自发崩溃','待确认','实际根因、处理结果、现场版本',null,root+'代码/planning_sim-A/project_issues/yuchai-ros1-movebase-20261026/README.md；'+userSource]);
 else if(name==='凯波') rows.push([id,name,'待补','充电桩碰撞备忘、全局规划功能开发自测报告线索','充电桩仅有备忘；自测报告当前不可读，未提取结果','待确认','具体功能、问题处理、可读报告与交付版本',null,root+'杂物/杂事.md；'+root+'工作文档/测试文档/终试/V1.4.1.3全局规划凯波功能开发自测报告.docx；'+userSource]);
 else rows.push([id,name,'待补','待补项目工作明细','用户确认参与；本轮未找到名称直接对应的问题材料','待确认','代表问题、个人处理、结果与材料',null,userSource]);
}
if(rows.length!==23 || new Set(rows.map(r=>r[1])).size!==23)throw Error('Project count/dedup mismatch');
const wb=Workbook.create();const s=wb.worksheets.add('项目清单');s.showGridLines=false;s.tabColor='#284A67';
s.getRange('A1:I30').format.font={name:'Noto Sans CJK SC',size:10,color:'#233241'};
s.getRange('A1:I30').format.verticalAlignment='center';
s.getRange('A2').values=[['2026年现场项目盘点']];s.getRange('A2').format.font={size:16,bold:true,color:'#183247'};
s.getRange('A3:G3').format.borders={bottom:{style:'thin',color:'#284A67'}};
s.getRange('A4').values=[['项目数']];s.getRange('B4').formulas=[['=COUNTA(B8:B30)']];s.getRange('B4').setNumberFormat('0');s.getRange('B4').format.font={size:16,bold:true,color:'#183247'};
s.getRange('D4').values=[['参与范围：全部由用户确认']];
s.getRange('A5').values=[['计数口径']];s.getRange('B5').values=[['每个项目计1次；问题数、闭环数另行逐项统计。']];
s.getRange('A6').values=[['填写提示']];s.getRange('B6').values=[['“待补/待确认”表示证据未补齐，不表示没有工作或已经解决。']];
s.getRange('A5:G6').format.font={size:10,color:'#5D6770'};
s.getRange('A7:G7').values=[['编号','项目','车型','已知问题或工作线索','当前状态依据','产品同步','待补信息']];
s.getRange('I7').values=[['资料来源']];s.getRange('A8:I30').values=rows;
s.getRange('A7:G7').format={fill:'#284A67',font:{bold:true,color:'#FFFFFF'},horizontalAlignment:'center',verticalAlignment:'center',rowHeight:29};
s.getRange('I7').format.font={bold:true,color:'#284A67'};
const widths={A:9,B:20,C:16,D:43,E:55,F:29,G:41,H:3,I:115};
for(const [c,w] of Object.entries(widths))s.getRange(`${c}1:${c}30`).format.columnWidth=w;
s.getRange('A8:G30').format.wrapText=true;s.getRange('A8:G30').format.verticalAlignment='top';s.getRange('A8:G30').format.rowHeight=38;
s.getRange('I8:I30').format.wrapText=true;s.getRange('I8:I30').format.verticalAlignment='top';s.getRange('I8:I30').format.font={size:10,color:'#687784'};
for(let row=8;row<=30;row++)if(row%2===0)s.getRange(`A${row}:G${row}`).format.fill='#F2F5F8';
s.getRange('C8:G30').conditionalFormats.add('containsText',{text:'待补',format:{font:{color:'#946200'}}});
s.getRange('C8:G30').conditionalFormats.add('containsText',{text:'待确认',format:{font:{color:'#946200'}}});
s.freezePanes.freezeRows(7);s.freezePanes.freezeColumns(2);
// Summary updates when an existing project name is cleared/restored.
s.getRange('B30').clear({applyTo:'contents'});if(s.getRange('B4').values[0][0]!==22)throw Error('Blank-name count check failed: '+JSON.stringify(s.getRange('B4').values));
s.getRange('B30').values=[['华峰化学']];
wb.recalculate();if(s.getRange('B4').values[0][0]!==23)throw Error('Final project count mismatch');
const errors=await wb.inspect({kind:'match',searchTerm:'#REF!|#DIV/0!|#VALUE!|#NAME\\?|#NUM!|#SPILL!|#CALC!',options:{useRegex:true,maxResults:20},summary:'formula errors'});
console.log(errors.ndjson);
console.log((await wb.inspect({kind:'table',range:'项目清单!A4:F8',include:'values,formulas',tableMaxRows:5,tableMaxCols:6,maxChars:2200})).ndjson);
for(const [name,range] of [['top','A1:G18'],['bottom','A19:G30'],['sources','H7:I17']]){
 const png=await wb.render({sheetName:'项目清单',range,scale:1.3,format:'png'});
 await fs.writeFile(`${out}/support/${name}.png`,new Uint8Array(await png.arrayBuffer()));
}
await fs.writeFile(`${out}/support/project_rows.json`,JSON.stringify(rows,null,2));
const file=await SpreadsheetFile.exportXlsx(wb);await file.save(`${out}/2026现场项目盘点.xlsx`);
console.log(JSON.stringify({projects:rows.length,output:`${out}/2026现场项目盘点.xlsx`}));
