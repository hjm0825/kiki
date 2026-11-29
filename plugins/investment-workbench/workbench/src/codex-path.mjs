import { accessSync, constants, readdirSync, statSync } from 'node:fs';
import { homedir } from 'node:os';
import path from 'node:path';

// Explorer/desktop launchers do not inherit Codex's terminal PATH.
// Resolve a real executable without invoking a shell or changing the user's PATH.
export function resolveCodexExecutable({env=process.env,platform=process.platform,home=homedir()}={}) {
  const executable=platform==='win32'?'codex.exe':'codex';
  const isExecutable=p=>{try{accessSync(p,platform==='win32'?constants.F_OK:constants.X_OK);return statSync(p).isFile();}catch{return false;}};
  const findOnPath=name=>{
    const value=Object.entries(env).find(([key])=>key.toLowerCase()==='path')?.[1]||'';
    return value.split(platform==='win32'?';':':').filter(Boolean).map(dir=>path.resolve(dir.replace(/^"|"$/g,''),name)).find(isExecutable);
  };
  if(env.WORKBENCH_CODEX){
    const configured=env.WORKBENCH_CODEX;
    const found=path.isAbsolute(configured)?configured:findOnPath(configured);
    if(found&&isExecutable(found))return found;
    throw new Error('找不到 WORKBENCH_CODEX 指定的识图程序，请检查该可执行文件路径后重试。');
  }
  const onPath=findOnPath(executable);
  if(onPath)return onPath;
  if(platform==='win32'){
    const root=path.join(env.LOCALAPPDATA||path.join(home,'AppData','Local'),'OpenAI','Codex','bin');
    let versions=[];
    try{versions=readdirSync(root,{withFileTypes:true}).filter(entry=>entry.isDirectory()).map(entry=>path.join(root,entry.name,executable)).filter(isExecutable).sort((a,b)=>statSync(b).mtimeMs-statSync(a).mtimeMs);}catch{}
    if(versions.length)return versions[0];
  }
  throw new Error('未找到本机 Codex 识图程序。请安装或修复 Codex，或通过 WORKBENCH_CODEX 指定 codex.exe 的完整路径。已上传图片仍保留，可在修复后重试。');
}
