import {mkdir,readFile,writeFile,rename} from 'node:fs/promises';
import path from 'node:path';
import {createHash,randomUUID} from 'node:crypto';
const hash=x=>createHash('sha256').update(x).digest('hex');
const flights=new Map();
export function sharedSources({directory,reuseSources=[],clock=Date.now}){
 async function valid(meta,url){
  if(!meta||meta.request||!['pdf','html','json','text','csv','xls','xlsx'].includes(meta.kind)||!(/^[a-f0-9]{24}$/).test(meta.id)||![meta.url,meta.requestedUrl].includes(url))return null;
  if(meta.kind!=='pdf'&&clock()-Date.parse(meta.lastCheckedAt||meta.retrievedAt)>5*60*1000)return null;
  const sourceDirectory=meta.sourceDirectory||meta.directory;if(!sourceDirectory)return null;
  try{JSON.parse(await readFile(path.join(sourceDirectory,meta.id+'.json'),'utf8'));if(meta.kind==='pdf'&&hash(await readFile(path.join(sourceDirectory,meta.id+'.pdf')))!==meta.sha256)return null;return {...meta,sourceDirectory};}catch{return null;}
 }
 return {async get(url,load,{refresh=false}={}){
  if(!directory)return load();
  const parsed=new URL(url);if(!['https:','http:'].includes(parsed.protocol)||parsed.username||parsed.password)throw Error('共享原件仅接受公开HTTP地址');
  await mkdir(directory,{recursive:true});const file=path.join(directory,hash(url)+'.json'),key=file;
  if(flights.has(key)){await flights.get(key).catch(()=>{});}
  const task=(async()=>{
   if(!refresh){let saved;try{saved=JSON.parse(await readFile(file,'utf8'));}catch{}let reusable=await valid(saved,url);
    if(!reusable)for(const source of reuseSources){if((reusable=await valid(source,url)))break;}
    if(reusable)return {...reusable,reused:true};
   }
   const result=await load();const tmp=file+'.'+randomUUID()+'.tmp';await writeFile(tmp,JSON.stringify(result));await rename(tmp,file);return result;
  })();flights.set(key,task);try{return await task;}finally{if(flights.get(key)===task)flights.delete(key);}
 }};
}
