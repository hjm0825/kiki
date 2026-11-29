
export const legacyModes={
 analysis_guide:['查询原引导','call'],analysis_intake:['原信息收集（仅参考）','call'],
 fund_model_rules:['读取原固定规则草案','call'],fund_model_preview_purchase:['原基金申购预览','call'],
 fund_model_input_template:['原基金输入模板','call'],fund_model_market_snapshot:['原基金行情预检','call'],
 fund_model_cashflow_drawdown:['原现金流回撤计算','call'],fund_model_evaluate:['原基金模型计算','call'],
 check_connection:['原服务连接检查','call'],get_tradingagents_config:['原模型与数据配置','call'],
 start_stock_analysis:['用订阅启动四维研究','research'],get_analysis_status:['查看原任务进度','call'],
 get_analysis_report:['读取原研究报告','call'],cancel_analysis:['取消原研究任务','call'],
 list_analysis_jobs:['原任务列表','call'],analysis_portfolio_review:['原报告组合复核','call'],
 analysis_holding_match:['匹配原持仓记录','call'],analysis_stock_holding_update:['在统一账本核对股票持仓','holdings'],
 etf_data_preflight:['原ETF数据预检','call'],investment_run:['原工作流引导','call'],
 fund_account_load:['读取原基金台账','call'],fund_account_history:['读取原台账历史','call'],
 fund_account_update_and_evaluate:['在统一账本录入并检查','holdings'],strategy_list:['查询原候选策略','call'],
 strategy_review:['复核原候选策略（不调用模型）','call'],strategy_save:['保存原报告候选策略','call']
};
export const legacyCallable=Object.entries(legacyModes).filter(([,v])=>v[1]==='call').map(([k])=>k);
export function decorateLegacy(tool){const [label,mode]=legacyModes[tool.name]||[tool.name,'unavailable'];return {...tool,label,mode,parameters:tool.parameters||Object.keys(tool.inputSchema?.properties||{}),writes:['strategy_review','strategy_save','analysis_portfolio_review','investment_run','cancel_analysis'].includes(tool.name)};}
export function unpackLegacy(result){if(result.structuredContent)return result.structuredContent;const text=result.content?.filter(c=>c.type==='text').map(c=>c.text).join('\n');try{return JSON.parse(text);}catch{return {text};}}
export function legacyHoldingDraft(ledger){
 const account=ledger.account||{},calculations=ledger.last_evaluation?.calculations||[];
 const rows=(account.positions||[]).map(p=>{const c=calculations.find(c=>c.code===p.code)||{};return {code:p.code,name:c.name||'',type:'fund',account:'原基金台账（待核对渠道）',shares:p.shares==null?'':String(p.shares),cost:p.cost_basis==null?'':String(p.cost_basis),value:c.market_value==null?'':String(c.market_value),asOf:c.nav_date||'',source:'原Tradingagents台账 revision '+ledger.revision+'；需核对市值日与份额日是否一致',indexVerified:false};});
 if(account.bond_position){const p=account.bond_position,v=account.bond_valuation||{};rows.push({code:p.code,name:'原台账债券基金（请核对名称）',type:'fund',account:'原基金台账（待核对渠道）',shares:p.shares==null?'':String(p.shares),cost:'',value:v.value==null?'':String(v.value),asOf:v.value_date||p.shares_as_of||'',source:'原Tradingagents债基记录；成本待核对',indexVerified:false});}
 return rows;
}
