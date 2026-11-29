import {readFile} from 'node:fs/promises';
const base=process.env.WORKBENCH_URL||'http://127.0.0.1:8787';
const allowed=new URL(base);if(!['127.0.0.1','localhost'].includes(allowed.hostname))throw new Error('对话桥接仅连接本机工作台');
const [command,arg,after]=process.argv.slice(2);
const reads={progress:'/api/team/progress/'+encodeURIComponent(arg||'')+(after===undefined?'':'?after='+encodeURIComponent(after)+'&waitMs=45000'),guide:'/api/team/guide',report:'/api/team/report/'+encodeURIComponent(arg||''),state:'/api/team/state',context:'/api/team/context?conversationId='+encodeURIComponent(arg||''),search:'/api/team/search?q='+encodeURIComponent(arg||''),run:'/api/team/run/'+encodeURIComponent(arg||''),trace:'/api/team/trace/'+encodeURIComponent(arg||'')};
const writes={'price-delivered':'/api/team/price-delivered','observation-reopen':'/api/team/observation-reopen','select-candidates':'/api/team/select-candidates',backup:'/api/team/backup',start:'/api/team/run',resume:'/api/team/run',extract:'/api/team/extract',cancel:'/api/team/cancel',prepare:'/api/team/prepare',confirm:'/api/team/confirm',archive:'/api/team/document',recommendation:'/api/team/recommendation',news:'/api/team/news','news-coverage':'/api/team/news-coverage'};
let response;
if(command==='upload'){
 if(!arg)throw new Error('需要用户提供的截图文件路径');const bytes=await readFile(arg);const ext=arg.split('.').at(-1).toLowerCase(),mime={png:'image/png',jpg:'image/jpeg',jpeg:'image/jpeg',webp:'image/webp'}[ext];if(!mime)throw new Error('仅支持PNG/JPEG/WebP');const bootstrap=await fetch(base+'/api/bootstrap').then(r=>r.json());response=await fetch(base+'/api/upload',{method:'POST',headers:{'content-type':'application/json','x-workbench-token':bootstrap.token},body:JSON.stringify({name:arg.split(/[\\/]/).at(-1),mime,data:bytes.toString('base64')})});
}else if(reads[command])response=await fetch(base+reads[command]);
else if(writes[command]){
 if(!arg)throw new Error('写入需要 UTF-8 JSON 输入文件；先在对话展示变更，用户确认后才能 confirm');
 const payload=JSON.parse(await readFile(arg,'utf8'));
 const bootstrap=await fetch(base+'/api/bootstrap').then(r=>r.json());
 response=await fetch(base+writes[command],{method:'POST',headers:{'content-type':'application/json','x-workbench-token':bootstrap.token},body:JSON.stringify(payload)});
}else throw new Error('命令：guide / report <任务或报告ID> / state / context <对话ID> / search <关键词> / run <任务ID> / trace <决策ID>；写入：observation-reopen / select-candidates / start / resume / cancel / prepare / confirm / archive / recommendation / news / news-coverage <JSON文件>');
const result=await response.json();console.log(JSON.stringify(result,null,2));if(!response.ok)process.exitCode=1;
