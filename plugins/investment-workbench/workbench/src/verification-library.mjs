
import path from 'node:path';
import {readFile} from 'node:fs/promises';
import {hash} from './core.mjs';
import {inheritResearchArchive} from './research-archive.mjs';
export function evidenceArchiveIds(db,target){
 // Deleted conversation text/report bodies are not restored. Only the metadata
 // locating retained public originals is used to find the material library.
 const jobs=[...db.list('job'),...db.list('trash').flatMap(e=>(e.records||[]).filter(r=>r.kind==='job').map(r=>r.data))];
 const match=new RegExp('(^|\\D)'+target.code+'(\\D|$)');
 return [...new Set(jobs.filter(j=>j.kind==='research'&&(target.positionId&&j.input?.positionId===target.positionId||match.test(j.input?.text||'')))
  .map(j=>j.decision?.evidenceJobId||j.verification?.evidenceJobId||j.id).filter(x=>typeof x==='string'&&/^[A-Za-z0-9_-]+$/.test(x)))];
}
export async function prepareVerificationEvidence(db,target,{directory,workspace}){
 const archiveId='library-'+workspace+'-'+hash(target.key).slice(0,24),dest=path.join(directory,archiveId,'verification');
 let inherited=0;const archives=evidenceArchiveIds(db,target);
 for(const archive of archives){if(archive===archiveId)continue;const r=await inheritResearchArchive(dest,path.join(directory,archive,'verification'));inherited+=r.inherited||0;}
 let manifest={sources:[],calculations:[]};
 try{manifest=JSON.parse(await readFile(path.join(dest,'manifest.json'),'utf8'));}catch(e){if(e.code!=='ENOENT')throw e;}
 return {archiveId,sources:manifest.sources.length,calculations:manifest.calculations.length,inherited,archives:archives.length,note:'复用保留的公开原件及计算，原日期不变；不恢复已删除的对话或将旧证据视为最新'};
}
