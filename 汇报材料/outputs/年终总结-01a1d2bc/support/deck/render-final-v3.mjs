import fs from 'node:fs/promises';
import {PresentationFile,FileBlob} from '@oai/artifact-tool';
const WORK='/home/leador/hjm_ws/决策规划知识库/汇报材料/outputs/年终总结-01a1d2bc';
const p=await PresentationFile.importPptx(await FileBlob.load(WORK+'/pptx/2026个人年终总结_价值重构v3.pptx'));
const out=WORK+'/support/deck/final-renders-v3';
await fs.mkdir(out,{recursive:true});
for(let i=0;i<p.slides.items.length;i++){
 const data=await p.export({slide:p.slides.items[i],format:'png',scale:1});
 await fs.writeFile(out+'/slide-'+String(i+1).padStart(2,'0')+'.png',new Uint8Array(await data.arrayBuffer()));
 console.log('Final slide',i+1);
}
