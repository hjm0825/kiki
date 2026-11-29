import {mkdir,readFile,writeFile,rename,link,copyFile} from 'node:fs/promises';
import path from 'node:path';
const empty=()=>({sources:[],calculations:[],attempts:[]});
const read=async dir=>{try{return JSON.parse(await readFile(path.join(dir,'manifest.json'),'utf8'));}catch(e){if(e.code==='ENOENT')return empty();throw e;}};
export function archiveForResearchRequest(jobs,input){
 const codes=new Set((input.text||'').match(/(?<!\d)\d{6}(?!\d)/g)||[]);
 if(!input.positionId&&!codes.size)return null;
 return [...jobs].reverse().find(j=>j.kind==='research'&&!['running','queued'].includes(j.status)&&j.decision?.sourceCount!==0&&(j.decision?.evidenceJobId||j.verification?.evidenceJobId)&&
  (input.positionId?j.input?.positionId===input.positionId:[...(j.input?.text||'').matchAll(/(?<!\d)\d{6}(?!\d)/g)].some(m=>codes.has(m[0]))))?.id||null;
}
// Content-addressed originals are immutable. Reuse them without redownloading or changing history.
export async function inheritResearchArchive(target,source){
 if(path.resolve(target)===path.resolve(source))return {inherited:0};
 const incoming=await read(source);if(!incoming.sources.length)return {inherited:0};
 await mkdir(target,{recursive:true});const current=await read(target),known=new Set(current.sources.map(s=>s.id));let inherited=0;
 const reuse=async filename=>{try{await link(path.join(source,filename),path.join(target,filename));}catch(e){if(e.code==='EEXIST')return;if(['EXDEV','EPERM','ENOTSUP'].includes(e.code)){try{await copyFile(path.join(source,filename),path.join(target,filename),1);}catch(copyError){if(copyError.code!=='EEXIST')throw copyError;}}else throw e;}};
 for(const s of incoming.sources){
  if(known.has(s.id))continue;if(!/^[a-f0-9]{24}$/.test(s.id))throw Error('历史证据标识无效');
  try{await reuse(s.id+'.json');if(['pdf','html','text','xls','xlsx','csv'].includes(s.kind))await reuse(s.id+'.'+s.kind);}catch(e){if(e.code==='ENOENT')continue;throw e;}
  current.sources.push(s);known.add(s.id);inherited++;
 }
 const calcIds=new Set(current.calculations.map(c=>c.id));for(const c of incoming.calculations){if(!calcIds.has(c.id)&&(c.sourceIds||[]).every(id=>known.has(id))){current.calculations.push(c);calcIds.add(c.id);}}
 const attempts=new Set(current.attempts.map(a=>JSON.stringify(a)));for(const a of incoming.attempts){if(!attempts.has(JSON.stringify(a))){current.attempts.push(a);attempts.add(JSON.stringify(a));}}
 await writeFile(path.join(target,'manifest.inherit.tmp'),JSON.stringify(current));await rename(path.join(target,'manifest.inherit.tmp'),path.join(target,'manifest.json'));
 return {inherited,total:current.sources.length};
}
