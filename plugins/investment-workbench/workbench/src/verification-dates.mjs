import {assert,today} from './core.mjs';
export const verificationDatePolicy={version:1,mode:'latest_complete_public'};
export const verificationDateInstruction='证据日期策略：逐项采用最新公开且完整、口径一致的数据日期。先检查归档原件及更新来源，选择能够完整核算的最近日期；同一项计算所需权重、价格、支付日窗口必须匹配，不能混用旧权重和新价格冒充完整数据。比如当天权重缺失而最近完整日期权重、价格与实付表齐全，就在该完整日期计算支付日实付指标，保留原阈值；不得用除息口径、估算权重或缺行表代替。各项可以使用不同日期。每条check提供evidenceDate：status=current/latest_complete/unavailable/not_applicable，asOf=实际完整数据日期YYYY-MM-DD，requestedAsOf=本轮核验日期，basisFactIds=支持该日期与完整性的公开事实编号（必须同时列在本项factIds中，对应事实asOf须包含该YYYY-MM-DD日期），pendingReason=当天仍缺的具体数据。latest_complete必须给出明确截至该日的met/not_met结论及完整性依据；当天无法确认只写在pendingReason，不再重复写入gaps或把历史日结果改成unresolved。若所有日期都缺关键证据则unavailable并保留具体gaps，不得声称已补齐。本地设置或账户项用not_applicable（asOf及basisFactIds留空），仍保留原核对日期。未达标不是数据缺失。不得更改原交易条件、月度安排或候选预留，不因为旧日达标认定今天可以买入。';
const validDate=s=>/^\d{4}-\d{2}-\d{2}$/.test(s||'')&&Number.isFinite(Date.parse(s))&&new Date(s).toISOString().slice(0,10)===s;
export function validateVerificationDates(checks,facts,{required=false,requestedAsOf=today()}={}){
 const byId=new Map(facts.map(f=>[f.id,f]));
 for(const c of checks){const d=c.evidenceDate;if(!d){assert(!required,'核验项缺少结构化证据日期');continue;}
 assert(['current','latest_complete','unavailable','not_applicable'].includes(d.status),'证据日期状态无效');
 assert(validDate(d.requestedAsOf)&&d.requestedAsOf===requestedAsOf,'证据请求日期必须为本轮核验日期');
 assert(typeof d.pendingReason==='string'&&Array.isArray(d.basisFactIds),'证据日期缺少依据或说明');
 if(['current','latest_complete'].includes(d.status)){
  assert(validDate(d.asOf)&&d.asOf<=d.requestedAsOf,'实际证据日期无效');
  assert(['met','not_met'].includes(c.result)&&c.evidenceLevel!=='local_record'&&c.evidenceLevel!=='unavailable','完整日期结论必须有明确公开证据');
  assert(d.basisFactIds.length>0&&d.basisFactIds.every(id=>c.factIds.includes(id)&&byId.get(id)?.asOf.includes(d.asOf)),'完整日期必须由本项引用的同日事实支持');
  assert(d.status==='current'?d.asOf===d.requestedAsOf:d.asOf<d.requestedAsOf&&d.pendingReason.trim(),'历史完整日期必须说明当天待确认项');
 }else{
  assert(d.asOf===''&&!d.basisFactIds.length,'无完整数据日期时不能填入确定日期');
  if(d.status==='unavailable')assert(c.result==='unresolved'&&d.pendingReason.trim(),'无完整日期须说明缺项');
  if(d.status==='not_applicable')assert(c.evidenceLevel==='local_record'||c.localEvidenceIds?.length,'公开条件不能绕过日期核验');
 }
 }
}
export function verificationFreshnessGaps(checks=[]){return checks.filter(c=>c.evidenceDate?.status==='latest_complete').map(c=>({topic:c.question+' · 当天数据待确认',cause:'freshness',requiredFor:c.requiredFor||'conclusion',asOf:c.evidenceDate.asOf,requestedAsOf:c.evidenceDate.requestedAsOf,impact:'已按 '+c.evidenceDate.asOf+' 的完整公开数据得出本项结论；不代表 '+c.evidenceDate.requestedAsOf+' 的条件已确认。',nextStep:c.evidenceDate.pendingReason,category:'freshness',categoryLabel:'当天数据待确认'}));}
