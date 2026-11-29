import {readFile} from 'node:fs/promises';
import path from 'node:path';

async function optionalText(file) {
  try { return await readFile(file,'utf8'); }
  catch(e) { if(e.code==='ENOENT')return null; throw e; }
}
function validate(profile) {
  if(profile.version!==1 || !Array.isArray(profile.noSplitCodes) || !Array.isArray(profile.issuerWatches))
    throw Error('资料库兼容配置格式无效');
  if(!profile.noSplitCodes.every(code=>/^\d{6}$/.test(code)) ||
     !profile.issuerWatches.every(w=>/^\d{6}$/.test(w.fund)&&/^\d{6}$/.test(w.issuer)&&typeof w.observationKey==='string'&&typeof w.name==='string'))
    throw Error('资料库兼容配置中的标的无效');
  return profile;
}
export async function libraryProfile(data,projectRoot) {
  const saved=await optionalText(path.join(data,'investment-library-profile.json'));
  if(saved!==null)return validate(JSON.parse(saved));
  const profile={version:1,noSplitCodes:[],issuerWatches:[]};
  if(!projectRoot)return profile;
  const src=path.join(projectRoot,'资产管理工作台','src');
  // Read literal display settings from the former distribution. Never run project code.
  const brief=await optionalText(path.join(src,'holding-brief.mjs'));
  const rule=brief?.match(/function retainNoSplit\(row\)\s*\{\s*if\(!coversChannel\(row,'(\d{6})'\)/);
  if(rule)profile.noSplitCodes.push(rule[1]);
  const calendar=await optionalText(path.join(src,'team-meeting-calendar.mjs'));
  const list=calendar?.match(/const watches=\[([^\]]*)\];/)?.[1]||'';
  for(const match of list.matchAll(/\{fund:'(\d{6})',observationKey:'([^']+)',issuer:'(\d{6})',name:'([^']+)'\}/g))
    profile.issuerWatches.push({fund:match[1],observationKey:match[2],issuer:match[3],name:match[4]});
  return validate(profile);
}
export function activeProfile(){
  return validate(JSON.parse(process.env.WORKBENCH_LOCAL_PROFILE||'{"version":1,"noSplitCodes":[],"issuerWatches":[]}'));
}
