// Monetary inputs are integer cents; shares are millionths. This is a simple
// contributed-capital return, not a time-weighted or annualised performance figure.
export function observationPerformance(position,trades=[]){
 const confirmed=trades.filter(t=>t.positionId===position.id&&t.status==='confirmed');
 const buy=confirmed.filter(t=>t.type==='buy').reduce((n,t)=>n+t.amount+t.fee,0);
 const sales=confirmed.filter(t=>t.type==='sell').reduce((n,t)=>n+t.amount-t.fee,0);
 const dividends=confirmed.filter(t=>t.type==='dividend').reduce((n,t)=>n+t.amount-t.fee,0);
 const capital=position.value+buy;
 const valid=[position.value,position.marketValue,buy,sales,dividends,capital].every(Number.isSafeInteger)&&position.marketValue!=null&&capital>0&&position.valueDate&&
  confirmed.every(t=>(t.confirmationDate||t.date)<=position.valueDate);
 const profit=valid?position.marketValue+sales+dividends-capital:null;
 return {basis:'opening_value_plus_external_buys',startDate:position.asOf||null,asOf:position.valueDate||null,
  openingValue:position.value??null,capital:Number.isSafeInteger(capital)?capital:null,buyOutlay:buy,saleProceeds:sales,cashDividends:dividends,
  profit:Number.isSafeInteger(profit)?profit:null,returnPercent:valid&&Number.isSafeInteger(profit)?profit/capital*100:null,
  status:valid?'calculated':'unknown',note:'以已保存起点加后续确认买入总支出为分母；盈亏包含赎回净收回和现金分红，红利再投不重复计为外部投入。非历史成本收益率、非年化收益率，也不等于本轮止盈收益率。'};
}
