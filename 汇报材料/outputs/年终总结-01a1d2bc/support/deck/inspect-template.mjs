import fs from 'node:fs/promises';
import {PresentationFile,FileBlob} from '@oai/artifact-tool';
const root='/home/leador/hjm_ws/决策规划知识库/';
const out=root+'汇报材料/outputs/年终总结-01a1d2bc/support/deck/';
const p=await PresentationFile.importPptx(await FileBlob.load(root+'工作文档/公司行政流程文档/2026年上半年决策规划组年中总结.pptx'));
for(const i of [0,4,8]){const b=await p.export({slide:p.slides.items[i],format:'png',scale:1});await fs.writeFile(out+'template-'+(i+1)+'.png',new Uint8Array(await b.arrayBuffer()));}
console.log('Reference layouts rendered');
