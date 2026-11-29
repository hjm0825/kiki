"""Whitelisted public data adapter. Original responses retained; no arbitrary code/function names."""
import sys,json,datetime,contextlib,io
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'vendor'/'akshare'))
import akshare as ak
from akshare.utils import http
kind=sys.argv[1]
if kind not in ('gdp','pmi','fund_nav'):raise ValueError('unsupported dataset')
code=sys.argv[2] if len(sys.argv)>2 else ''
if kind=='fund_nav' and (len(code)!=6 or not code.isdigit()):raise ValueError('invalid fund code')
responses=[]
original_get=http.get
def tracked_get(url,*args,**kwargs):
    kwargs['timeout']=25
    r=original_get(url,*args,**kwargs)
    r.raise_for_status()
    if len(r.content)>15*1024*1024:raise ValueError('source too large')
    responses.append({'url':r.url,'status':r.status_code,'text':r.text})
    return r
http.get=tracked_get
with contextlib.redirect_stdout(io.StringIO()):
    frame=ak.macro_china_gdp() if kind=='gdp' else ak.macro_china_pmi() if kind=='pmi' else ak.fund_open_fund_info_em(symbol=code,indicator='单位净值走势')
rows=json.loads(frame.to_json(orient='split',date_format='iso',force_ascii=False))
validation=[]
if kind in ('gdp','pmi'):
    raw=json.loads(responses[-1]['text'])['result']['data']
    mapping={'季度':'TIME','国内生产总值-绝对值':'DOMESTICL_PRODUCT_BASE','国内生产总值-同比增长':'SUM_SAME'} if kind=='gdp' else {'月份':'TIME','制造业-指数':'MAKE_INDEX','非制造业-指数':'NMAKE_INDEX'}
    keyed={str(r['TIME']):r for r in raw}
    for row in rows['data']:
        source=keyed[str(row[0])]
        for col,key in mapping.items():
            value=row[rows['columns'].index(col)]
            if str(value)!=str(source[key]) and value!=source[key]:raise ValueError('AKShare field mismatch: '+key)
    validation=['逐行日期和关键数值与供应方原始响应比对一致']
result={'adapter':'akshare','version':ak.__version__,'dataset':kind,'retrievedAt':datetime.datetime.now(datetime.timezone.utc).isoformat(),'frequency':{'gdp':'季度（累计值，非单季）','pmi':'月度','fund_nav':'交易日披露'}[kind],'unit':{'gdp':'绝对值：亿元；同比：百分比','pmi':'扩散指数；50为扩张收缩分界；同比字段保留供应方口径','fund_nav':'单位净值：元/份；日增长率：百分比'}[kind],'upstream':'东方财富/天天基金（同一供应方，不视为独立多源）','publicationDate':None,'note':'观测期不等于发布日期。供应方可能修订历史；用于历史回测前须另核当时可得版本。基金净值须核对基金管理人原件。','validation':validation,'columns':rows['columns'],'rows':rows['data'],'responses':responses}
print(json.dumps(result,ensure_ascii=True,allow_nan=False))
