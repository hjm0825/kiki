// Enforce the report's inner shape at generation time, not only the outer JSON envelope.
const text={type:'string'};
const object=properties=>({type:'object',properties,required:Object.keys(properties),additionalProperties:false});
const list=items=>({type:'array',items});
const strings=list(text);
const necessity={requiredFor:{type:'string',enum:['conclusion','buy_execution','optional_precision']},reason:text};
export const decisionResponseSchema=object({summary:text,questions:strings,data:object({
 priorities:list(object({rank:{type:'integer'},title:text,timing:text,action:text,evidence:text,whyFirst:text,tradeoff:text,reconsiderWhen:text})),
 checks:list(object({...necessity,question:text,answer:text,result:{type:'string',enum:['met','not_met','unresolved','recorded']},evidenceLevel:{type:'string',enum:['published','recalculated','inference','unavailable','local_record']},scope:text,factIds:strings,localEvidenceIds:strings,calculationIds:strings,limitation:text})),
 report:text,verificationNotes:text,metrics:object({}),candidateRules:{type:'array',items:object({}),maxItems:0},
 decision:object({stance:{type:'string',enum:['积极配置','分批参与','持有','暂不新增','减持','回避']},horizon:text,conviction:{type:'string',enum:['低','中','高']},preferenceFit:text,decisiveFactIds:strings,reversalTriggers:strings}),
 facts:list(object({id:text,claim:text,asOf:text,sourceIds:strings,kind:{type:'string',enum:['disclosed','calculated','inference']}})),
 lenses:list(object({key:{type:'string',enum:['fundamentals','market','news','sentiment']},view:text,weight:text,factIds:strings})),
 debate:object({bull:text,bear:text,response:text,verdict:text}),
 gaps:list(object({...necessity,topic:text,cause:{type:'string',enum:['missing_data','methodology','tooling','access']},impact:text,nextStep:text})),
 review:object({checkedFactIds:strings,corrections:strings,recommendationChange:text})
})});
// Older saved responses used a stringified data field and prose notes as lists or sections.
// Preserve their text and labels; never invent a missing verification claim.
export function normalizeVerificationNotes(value,depth=0){
 if(depth>5)throw new Error('核验说明嵌套过深');
 if(typeof value==='string')return value.trim();
 if(Array.isArray(value))return value.map(v=>normalizeVerificationNotes(v,depth+1)).filter(Boolean).join('\n\n');
 if(value&&typeof value==='object'&&Object.prototype.toString.call(value)==='[object Object]')return Object.entries(value).map(([key,v])=>{
  const content=normalizeVerificationNotes(v,depth+1);return content?key+'：'+content:'';
 }).filter(Boolean).join('\n\n');
 throw new Error('核验说明必须有实际文字内容');
}

// One-click verification carries explicit, independently dated criterion evidence.
export const verificationResponseSchema=structuredClone(decisionResponseSchema);
const verificationCheck=verificationResponseSchema.properties.data.properties.checks.items;
verificationCheck.properties.evidenceDate=object({status:{type:'string',enum:['current','latest_complete','unavailable','not_applicable']},asOf:text,requestedAsOf:text,basisFactIds:strings,pendingReason:text});
verificationCheck.required.push('evidenceDate');
