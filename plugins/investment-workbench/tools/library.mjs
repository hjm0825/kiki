import { DatabaseSync } from 'node:sqlite';
import { mkdir, lstat, readFile, readdir, realpath, stat, writeFile, link, unlink } from 'node:fs/promises';
import { randomUUID } from 'node:crypto';
import { homedir } from 'node:os';
import path from 'node:path';
import { Store } from '../workbench/src/core.mjs';
import { ensureTeamTables } from '../workbench/src/team-schema.mjs';

const configDir = process.env.INVESTMENT_PLUGIN_CONFIG || path.join(homedir(), '.investment-workbench');
const configFile = path.join(configDir, 'library.json');
export async function optional(call) {
  try { return await call(); }
  catch (error) { if (error.code !== 'ENOENT') throw error; return null; }
}
export async function binding() {
  const text = await optional(() => readFile(configFile, 'utf8'));
  return text === null ? null : JSON.parse(text);
}
export async function identify(data) {
  const pointer = await optional(() => readFile(path.join(data, 'active-store.json'), 'utf8'));
  const filename = pointer === null ? 'workbench.sqlite' : JSON.parse(pointer).filename;
  if (!/^[a-zA-Z0-9_-]+\.sqlite$/.test(filename)) throw Error('无效的活跃账本配置');
  const file = path.join(data, filename);
  if (!(await stat(file)).isFile()) throw Error('账本文件不可用');
  const db = new DatabaseSync(file, {readOnly:true});
  try {
    if (!db.prepare("SELECT value FROM metadata WHERE key='schema'").get() ||
        !db.prepare("SELECT name FROM sqlite_master WHERE type='table' AND name='records'").get())
      throw Error('不兼容的账本');
  } finally { db.close(); }
  return filename;
}
export async function locate(input) {
  if (!input || !path.isAbsolute(input)) throw Error('请提供已授权资料库的绝对路径');
  const root = await realpath(input);
  const matches = new Map();
  for (const folder of [root, path.join(root,'工作台数据'), path.join(root,'知识库','工作台数据'), path.join(root,'资产管理工作台','data'),path.join(root,'data')]) {
    const data = await optional(() => realpath(folder));
    if (!data || matches.has(data)) continue;
    const hasPointer = await optional(() => stat(path.join(data,'active-store.json')));
    if (!hasPointer && !await optional(() => stat(path.join(data,'workbench.sqlite')))) continue;
    matches.set(data, {root,data,filename:await identify(data)});
  }
  if (matches.size !== 1) throw Error(matches.size ? '存在多个不同账本，请直接选择正式数据目录。' : '未发现已有账本。请核对位置和活跃账本配置。');
  const result=[...matches.values()][0];
  const parent=path.dirname(result.data);
  if(path.basename(parent)==='知识库' && path.basename(result.data)==='工作台数据' &&
     (root===parent || path.dirname(parent)===root)) result.knowledgeRoot=parent;
  return result;
}
export async function checkedBinding() {
  const saved = await binding();
  if (!saved) throw Error('尚未绑定资料库；请先询问是否已有资料库。');
  const found = await locate(saved.root);
  if (found.data !== saved.data || found.filename !== saved.filename) throw Error('账本位置或活跃文件已变化，请核实绑定。');
  return found;
}
export async function bind(mode,input) {
  if (!input || !path.isAbsolute(input)) throw Error('请提供已确认的绝对路径');
  const saved = await binding();
  if (saved) {
    if (path.resolve(input)!==saved.root && await optional(()=>realpath(input))!==saved.root) throw Error('已绑定另一资料库，不能自动切换。');
    return checkedBinding();
  }
  await mkdir(configDir,{recursive:true});
  const lock = path.join(configDir,'binding.lock');
  await mkdir(lock);
  try {
    if (await binding()) throw Error('另一次绑定已完成，请查看 status');
    if (mode==='new') {
      await mkdir(input,{recursive:true});
      if ((await lstat(input)).isSymbolicLink() || (await readdir(input)).length) throw Error('新资料库需要空目录');
      const db=new Store(path.join(input,'workbench.sqlite'));
      try { ensureTeamTables(db.db); } finally { db.close(); }
    }
    const result=await locate(input);
    const temp=path.join(configDir,randomUUID()+'.json');
    await writeFile(temp,JSON.stringify(result,null,2),{mode:0o600,flag:'wx'});
    try { await link(temp,configFile); } finally { await unlink(temp); }
    return result;
  } finally {
    const {rmdir}=await import('node:fs/promises');
    await rmdir(lock);
  }
}
