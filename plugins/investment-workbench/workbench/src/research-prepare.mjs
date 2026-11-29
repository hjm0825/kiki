// Build normalized tables only from archived cells or exact quoted passages; no arbitrary evaluation.
export async function prepareTable(input,{artifact,metadata}){
 const assert=(ok,message)=>{if(!ok)throw new Error(message);};
 assert(Array.isArray(input.columns)&&input.columns.length>0&&input.columns.length<=40,'列定义无效');
 assert(Array.isArray(input.rows)&&input.rows.length>0&&input.rows.length<=5000,'每批最多5000行');
 const origins=new Set(),cache=new Map(),trace=[];let referenceReads=0;
 const doc=async id=>{assert(metadata(id),'原始来源不存在');origins.add(id);referenceReads++;if(!cache.has(id))cache.set(id,await artifact(id));return cache.get(id);};
 const normalize=x=>String(x).replace(/[\s,，]/g,'');
 async function value(cell,depth=0){
  assert(cell&&typeof cell==='object'&&depth<8,'单元格表达式无效');
  if(Object.hasOwn(cell,'literal')){assert(typeof cell.literal==='string'&&cell.literal.length<=1000&&!/^[-+]?\d[\d,.%]*$/.test(cell.literal.trim()),'literal仅能作为日期或文本标签，代码与数值须引用原件');return cell.literal;}
  if(cell.sourceId){
   const d=await doc(cell.sourceId);
   if(Object.hasOwn(cell,'table')){const row=d.tables?.[cell.table]?.rows?.[cell.row];assert(row&&Number.isInteger(cell.column)&&cell.column>=0&&cell.column<row.length,'来源行列不存在');return row[cell.column];}
   assert(typeof cell.quote==='string'&&cell.quote.trim().length>=8,'PDF/正文数值必须附原文引句');
   const text=cell.page?d.pages?.find(p=>p.page===cell.page)?.text:d.text;assert(text&&normalize(text).includes(normalize(cell.quote)),'引句不在指定来源或页码中');
   const match=normalize(cell.value),quote=normalize(cell.quote);const numeric=/^[+-]?[0-9]+(?:\.[0-9]+)?$/.test(match);assert(match&&(numeric?[...quote.matchAll(/[+-]?[0-9]+(?:\.[0-9]+)?/g)].some(m=>Number(m[0])===Number(match)):quote.includes(match)),'提取值不在原文引句中或只是数值的一部分');
   return cell.value;
  }
  if(Object.hasOwn(cell,'constant')){assert(depth>0&&[0,1,10,100,1000,10000,100000000].includes(cell.constant),'常量仅支持明确单位换算');return cell.constant;}
  assert(['divide','multiply','add','subtract','date','code'].includes(cell.op),'不支持的整理操作');
  const args=await Promise.all((cell.args||[]).map(c=>value(c,depth+1)));
  if(cell.op==='date'){assert(args.length===1,'日期只接受一个输入');const s=String(args[0]).slice(0,10),date=/^\d{8}$/.test(s)?s.slice(0,4)+'-'+s.slice(4,6)+'-'+s.slice(6,8):s;assert(/^\d{4}-\d{2}-\d{2}$/.test(date)&&Number.isFinite(Date.parse(date))&&new Date(date).toISOString().slice(0,10)===date,'日期格式无效');return date;}
  if(cell.op==='code'){assert(args.length===1&&/^\d{1,6}$/.test(String(args[0])),'证券代码格式无效');return String(args[0]).padStart(6,'0');}
  assert(args.length===2&&args.every(x=>x!==null&&x!==''&&Number.isFinite(Number(x))),'换算需要两个有效数值');const [a,b]=args.map(Number);assert(cell.op!=='divide'||b!==0,'不能除以零');return {divide:()=>a/b,multiply:()=>a*b,add:()=>a+b,subtract:()=>a-b}[cell.op]();
 }
 const rows=[input.columns.map(String)];
 for(const spec of input.rows){assert(Array.isArray(spec.cells)&&spec.cells.length===input.columns.length,'行的列数不一致');const before=referenceReads;const row=await Promise.all(spec.cells.map(c=>value(c)));assert(referenceReads>before,'每一行必须追溯到实际原件');rows.push(row);trace.push(spec);}
 return {tables:[{name:input.name||'normalized',rows}],provenance:{kind:'derived_unreviewed',sourceIds:[...origins],recipe:{columns:input.columns,rows:trace},note:input.note||'',notice:'仅验证原文引用与单位算术；数据的业务含义、事件覆盖和公司行动仍需审查，整理成功不等于指标已核验。'}};
}
