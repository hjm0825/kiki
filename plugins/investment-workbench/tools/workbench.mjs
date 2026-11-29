import {libraryProfile} from '../workbench/src/local-profile.mjs';
import {spawn} from 'node:child_process';
import {realpath, stat} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';
import {binding, bind, checkedBinding, optional} from './library.mjs';

const engine=fileURLToPath(new URL('../workbench/',import.meta.url));
const port=Number(process.env.WORKBENCH_PORT||8787);
if (!Number.isInteger(port)||port<1||port>65535) throw Error('本地端口无效');
const url='http://127.0.0.1:'+port;
async function running(library) {
  let health;
  try { health=await fetch(url+'/api/health',{redirect:'error',signal:AbortSignal.timeout(2000)}); }
  catch(e){if(e.cause?.code==='ECONNREFUSED')return null;throw e;}
  if(!health.ok || (await health.json()).app!=='personal-investment-workbench')throw Error('本机端口由其他应用占用。');
  const info=await fetch(url+'/api/bootstrap',{redirect:'error',signal:AbortSignal.timeout(3000)}).then(r=>r.json());
  if(!info.dataDirectory || await realpath(info.dataDirectory)!==library.data)throw Error('端口上运行的是另一资料库；请先关闭它。');
  return url;
}
async function start(library) {
  if(await running(library))return url;
  const projectRoot=library.knowledgeRoot && path.dirname(library.knowledgeRoot)===library.root ? library.root : null;
  const profile=await libraryProfile(library.data,projectRoot);
  const runtimeEnv={...process.env,WORKBENCH_LOCAL_PROFILE:JSON.stringify(profile), WORKBENCH_DATA:library.data, WORKBENCH_PORT:String(port),WORKBENCH_KNOWLEDGE_ROOT:library.knowledgeRoot||library.data};
  // Reuse explicitly bound local Python dependencies when the original project supplies them.
  const vendor=path.join(library.root,'资产管理工作台','vendor');
  const paths=[];
  for(const name of ['python','akshare','docling-parse']){
    const dir=path.join(vendor,name);
    if((await optional(()=>stat(dir)))?.isDirectory())paths.push(dir);
  }
  if(paths.length)runtimeEnv.PYTHONPATH=[...paths,runtimeEnv.PYTHONPATH].filter(Boolean).join(path.delimiter);
  const child=spawn(process.execPath,[path.join(engine,'src','server.mjs')],{cwd:engine,env:runtimeEnv,detached:true,windowsHide:true,stdio:'ignore'});
  let failure;child.once('error',e=>{failure=e;});child.unref();
  for(let i=0;i<100;i++){
    await delay(200);
    if(failure)throw failure;
    if(await running(library))return url;
    if(child.exitCode!==null)throw Error('插件工作台启动失败，退出码 '+child.exitCode);
  }
  throw Error('工作台启动超时');
}
async function main(){
  const [action='status',...args]=process.argv.slice(2);
  if(action==='status')return (await binding())?{status:'bound',...await checkedBinding()}:{status:'choose_library',question:'你有现成的投资资料库吗？可以连接已有资料库，也可以在你选择的位置新建空资料库。'};
  if(['existing','new'].includes(action))return bind(action,args[0]);
  if(!['start','cli'].includes(action))throw Error('命令：status | existing <目录> | new <空目录> | start | cli <业务命令>');
  const library=await checkedBinding();
  const base=await start(library);
  if(action==='start')return {url:base,root:library.root,data:library.data,filename:library.filename};
  const bridge=spawn(process.execPath,[path.join(engine,'scripts','team-cli.mjs'),...args],{stdio:'inherit',windowsHide:true,env:{...process.env,WORKBENCH_URL:base}});
  process.exitCode=await new Promise((resolve,reject)=>{bridge.once('error',reject);bridge.once('exit',code=>resolve(code??1));});
}
try{const result=await main();if(result)console.log(JSON.stringify(result,null,2));}
catch(e){console.error(e.message);process.exitCode=1;}
