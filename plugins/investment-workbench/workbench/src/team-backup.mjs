import {activeProfile,libraryProfile} from './local-profile.mjs';
import {mkdir,readdir,readFile,writeFile,copyFile,realpath,stat} from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {DatabaseSync} from 'node:sqlite';
import {Store,assert,hash,now} from './core.mjs';
const digest=bytes=>createHash('sha256').update(bytes).digest('hex');
const inside=(root,file)=>file===root||file.startsWith(root+path.sep);
async function emptyDirectory(dir){await mkdir(dir,{recursive:true});assert(!(await readdir(dir)).length,'目标目录必须为空，禁止覆盖现有备份或账本');}
async function filesIn(dir){const out=[];for(const entry of await readdir(dir,{withFileTypes:true})){assert(!entry.isSymbolicLink(),'备份不递归跟随目录联接');const file=path.join(dir,entry.name);if(entry.isDirectory())out.push(...await filesIn(file));else if(entry.isFile())out.push(file);}return out;}
export async function createTeamBackup({db,dataDirectory,destination,knowledgeDirectory=process.env.WORKBENCH_KNOWLEDGE_ROOT,projectRoot}){
 assert(!db.list('team_run').some(r=>['queued','running'].includes(r.status))&&!db.list('job').some(r=>['queued','running'].includes(r.status)),'备份前请结束活跃任务');
 const dataRoot=await realpath(dataDirectory),dest=path.resolve(destination);assert(!inside(dataRoot,dest)||!dest.includes(path.sep+'research'+path.sep),'备份不能放在研究原件目录内');await emptyDirectory(dest);
 const snapshot=path.join(dest,'workbench.sqlite');db.db.exec("VACUUM INTO '"+snapshot.replaceAll("'","''")+"'");
 const manifest={version:1,created:now(),sourceDataRoot:dataRoot,files:[],locations:[]};
 const knowledgeRoot=knowledgeDirectory?await realpath(knowledgeDirectory):dataRoot;
 assert(inside(knowledgeRoot,dataRoot),'资料根不在授权知识库内');
 const artifactPath=file=>{
  if(inside(dataRoot,file))return path.relative(dataRoot,file);
  assert(inside(knowledgeRoot,file),'原件在授权知识库之外');
  return path.join('linked-archives',path.relative(knowledgeRoot,file));
 };
 manifest.localProfile=process.env.WORKBENCH_LOCAL_PROFILE?activeProfile():await libraryProfile(dataRoot,projectRoot);
 const fileSet=new Set();for(const source of db.list('source')){assert(path.basename(source.filename)===source.filename,'凭证文件名无效');fileSet.add(path.join(dataDirectory,'uploads',source.filename));}
 const hasDocs=db.db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='team_documents'").get();
 const docs=hasDocs?db.db.prepare("SELECT body FROM team_documents WHERE kind IN ('source','legacy_research')").all().map(d=>JSON.parse(d.body)):[];
 for(const doc of docs){const original=doc.directory||(doc.manifestPath?path.dirname(doc.manifestPath):null);if(!original)continue;
  const mapped=db.get('team_archive_location',hash(original))?.directory||original,actual=await realpath(mapped);assert(inside(knowledgeRoot,actual)&&!inside(actual,dest),'来源在授权范围之外或包含备份目标');
  const relative=artifactPath(actual);if(!manifest.locations.some(l=>l.original===original))manifest.locations.push({original,relative});for(const file of await filesIn(actual))fileSet.add(file);
 }
 for(const input of fileSet){const file=await realpath(input);const relative=artifactPath(file);assert(!relative.startsWith('..')&&!path.isAbsolute(relative),'备份相对路径无效');const target=path.join(dest,'artifacts',relative);await mkdir(path.dirname(target),{recursive:true});await copyFile(file,target);const bytes=await readFile(target);manifest.files.push({relative,bytes:bytes.length,sha256:digest(bytes)});}
 manifest.database={bytes:(await stat(snapshot)).size,sha256:digest(await readFile(snapshot))};await writeFile(path.join(dest,'manifest.json'),JSON.stringify(manifest,null,2));return manifest;
}
export async function restoreTeamBackup({backupDirectory,destination}){
 const backup=path.resolve(backupDirectory),dest=path.resolve(destination);assert(!inside(backup,dest)&&!inside(dest,backup),'恢复目录与备份目录不能互相包含');const manifest=JSON.parse(await readFile(path.join(backup,'manifest.json'),'utf8'));assert(manifest.version===1,'备份版本不支持');
 const database=await readFile(path.join(backup,'workbench.sqlite'));assert(digest(database)===manifest.database.sha256,'数据库备份校验失败');
 for(const f of manifest.files){const source=path.resolve(backup,'artifacts',f.relative);assert(inside(path.join(backup,'artifacts'),source)&&!path.isAbsolute(f.relative),'备份原件路径无效');const bytes=await readFile(source);assert(bytes.length===f.bytes&&digest(bytes)===f.sha256,'原件备份校验失败：'+f.relative);}
 await emptyDirectory(dest);await writeFile(path.join(dest,'workbench.sqlite'),database);
 for(const f of manifest.files){const target=path.resolve(dest,f.relative);assert(inside(dest,target),'恢复路径无效');await mkdir(path.dirname(target),{recursive:true});await copyFile(path.join(backup,'artifacts',f.relative),target);}
 if(manifest.localProfile)await writeFile(path.join(dest,'investment-library-profile.json'),JSON.stringify(manifest.localProfile,null,2));
 const db=new Store(path.join(dest,'workbench.sqlite'));try{
  for(const location of manifest.locations){const directory=path.resolve(dest,location.relative);assert(inside(dest,directory),'来源恢复路径无效');db.put('team_archive_location',{id:hash(location.original),original:location.original,directory});}
  const snapshot=db.snapshot();db.audit('portable_restore','main',{backup,restoredAt:now(),files:manifest.files.length});return {destination:dest,positions:snapshot.positions.length,files:manifest.files.length,originalDocumentsPreserved:true};
 }finally{db.close();}
}
