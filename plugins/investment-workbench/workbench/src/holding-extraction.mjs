// Preserve screenshot facts independently from confirmed ledger totals and dates.
export const holdingExtractionInstruction=`识别用户图片中的持仓，合并同一产品的总览与详情图并去重。只提取明确可见的数据，不用旧账本覆盖新截图。输出JSON的data为持仓数组的JSON字符串，每项含code(六位代码，未知空字符串),name,type(fund/etf/stock),account,shareClass,indexId,indexVerified(false),shares(份额字符串),value(市值元字符串),cost(明确显示的持有成本总额元，未知null),costPrice(持仓成本价/每份成本，元/份，未知null),platformProfit(持有收益元，未知null),platformProfitRate(持有收益率百分数，未知null),cumulativeProfit(累计收益元，未知null),nav(单位净值元/份，未知null),navDateText(图片上的净值日期原文，例如11-04),asOf(图片或用户明确确认的持仓数据完整日期YYYY-MM-DD，未知空字符串),source(图中来源说明)。
必须保存持仓成本价，不能因它不是成本总额而丢弃。持有收益和累计收益分别保存，不混用今日/昨日收益。不用收益倒算已核实成本总额；程序会独立生成有口径说明的参考计算。日期只显示月日时保留navDateText，不得丢掉；sourceMetadata中的文件名日期只用于候选日期依据，不能冒充图中完整日期，也不能用上传日期或今天直接填asOf。summary说明已识别字段，questions最多两个，仅问仍会影响使用的缺项，不要求用户重新上传已经明确可见的成本价、持有收益或月日。`;
function numeric(value){if(value==null||value==='')return null;const n=Number(value);return Number.isFinite(n)?n:null;}
const validDate=d=>/^\d{4}-\d{2}-\d{2}$/.test(d)&&!Number.isNaN(Date.parse(d))&&new Date(d).toISOString().slice(0,10)===d;
export function preserveHoldingEvidence(rows,sources=[]){
 const filenameDates=[...new Set(sources.flatMap(s=>{const m=String(s.name||'').match(/(?:^|\D)(20\d{2})(\d{2})(\d{2})(?:\d{6})?(?=\D|$)/);if(!m)return [];const d=m[1]+'-'+m[2]+'-'+m[3];return validDate(d)?[d]:[];}))];
 return rows.map(row=>{
  const r={...row},price=numeric(r.costPrice),shares=numeric(r.shares),value=numeric(r.value),profit=numeric(r.platformProfit);
  if(price!=null&&price>=0&&shares!=null&&shares>=0&&Number.isSafeInteger(Math.round(price*shares*100)))r.costEstimate={valueYuan:Math.round(price*shares*100)/100,basis:'截图持仓成本价 × 持有份额；成本价显示精度有限，仅为参考成本，不是累计投入或已核实成本总额。'};
  if(value!=null&&profit!=null&&value-profit>=0&&Number.isSafeInteger(Math.round((value-profit)*100)))r.platformCostEstimate={valueYuan:Math.round((value-profit)*100)/100,basis:'截图市值 − 平台持有收益；仅作平台持有收益口径的参考成本，不是累计投入，未自动写入账本。'};
  const raw=String(r.navDateText||'').trim();
  if(!r.asOf&&/^\d{2}-\d{2}$/.test(raw)&&filenameDates.length===1&&filenameDates[0].endsWith('-'+raw))r.dateCandidate={value:filenameDates[0],basis:'图中净值日期 '+raw+'，年份参考原始文件名日期；用于持仓日期前仍需核对。',requiresConfirmation:true};
  return r;
 });
}
