"""Read downloaded public documents as data. Never evaluate workbook formulas/macros."""
import sys,json,datetime,math
from pathlib import Path
from research_text_quality import broken_text
# Keep the legacy XLS reader with the app so runtime upgrades do not remove it.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "vendor" / "python"))
p=Path(sys.argv[1]); kind=sys.argv[2]
def clean(x):
    if x is None: return None
    if isinstance(x,(datetime.date,datetime.datetime)): return x.isoformat()[:10]
    if isinstance(x,float) and (math.isnan(x) or math.isinf(x)): return None
    if hasattr(x,'item'): return clean(x.item())
    return x if isinstance(x,(str,int,float,bool)) else str(x)
def table(name,rows):
    if len(rows)>100000: raise ValueError('表格超过100000行，须按期间分段下载')
    return {'name':name,'rows':[[clean(x) for x in r] for r in rows]}
if kind in ('xls','xlsx','csv'):
    import pandas as pd
    if kind=='csv':
        try: d=pd.read_csv(p,header=None,encoding='utf-8-sig')
        except UnicodeDecodeError: d=pd.read_csv(p,header=None,encoding='gb18030')
        result={'tables':[table('data',d.values.tolist())]}
    else:
        sheets=pd.read_excel(p,sheet_name=None,header=None,engine='xlrd' if kind=='xls' else 'openpyxl')
        result={'tables':[table(str(k),v.values.tolist()) for k,v in sheets.items()]}
elif kind=='pdf':
    from pypdf import PdfReader
    r=PdfReader(p)
    if len(r.pages)>1500: raise ValueError('PDF页数过多')
    result={'pages':[{'page':i+1,'text':page.extract_text(extraction_mode='layout') or ''} for i,page in enumerate(r.pages)]}
    blank_document = sum(len(page['text'].strip()) for page in result['pages']) < 80
    ocr_indices = [i for i, page in enumerate(result['pages']) if blank_document or broken_text(page['text'])]
    if ocr_indices:
        # Programmatic PDFs with damaged character maps can be decoded without OCR.
        try:
            import subprocess,tempfile
            with tempfile.TemporaryDirectory(prefix='iwb-docling-') as parser_temp:
                command=[sys.executable,str(Path(__file__).with_name('docling-fallback.py')),str(p),json.dumps([i+1 for i in ocr_indices[:20]]),parser_temp]
                decoded=subprocess.run(command,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=60,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),check=True)
            alternate=json.loads(decoded.stdout);repaired=[]
            for row in alternate['pages']:
                text=row['text'];index=row['page']-1
                if len(text.strip())>=80 and not broken_text(text):
                    result['pages'][index].update(originalExtractedText=result['pages'][index]['text'],text=text,extraction='docling-native',doclingCells=row['cells']);repaired.append(row['page'])
            result['nativeFallback']={'version':alternate['version'],'pages':repaired,'note':'文字和坐标提取，不自动认证表格结构、数字口径或业务条件'}
            ocr_indices=[i for i in ocr_indices if i+1 not in repaired]
        except Exception as exc:
            result['nativeFallback']={'status':'unavailable','reason':(getattr(exc,'stderr',None) or str(exc))[-1000:]}
    if ocr_indices:
        for i in ocr_indices:
            result['pages'][i].update(originalExtractedText=result['pages'][i]['text'], text='', extraction='unreadable')
        result['ocr']={'version':3,'pages':[i+1 for i in ocr_indices],'trigger':'image_only' if blank_document else 'broken_character_map','status':'unavailable','method':'Windows.Media.Ocr zh-Hans-CN','note':'OCR识别值须对照原PDF核对，不自动认证数字或交易条件'}
        try:
            if sys.platform != 'win32': raise RuntimeError('当前系统未接入本地中文OCR')
            if len(ocr_indices)>20: raise RuntimeError('待识别页超过20页，需按关键页分段读取')
            import tempfile,subprocess,os
            import pypdfium2 as pdfium
            with tempfile.TemporaryDirectory(prefix='iwb-ocr-') as td:
                pdf=pdfium.PdfDocument(str(p)); images=[]
                try:
                    for i in ocr_indices:
                        page=pdf[i]
                        try:
                            scale=min(2.5,3500/max(page.get_size()))
                            bitmap=page.render(scale=scale)
                            try:
                                image_path=str(Path(td)/('page-'+str(i+1)+'.png'))
                                bitmap.to_pil().save(image_path); images.append(image_path)
                            finally: bitmap.close()
                        finally: page.close()
                finally: pdf.close()
                request=Path(td)/'images.json';request.write_text(json.dumps(images),encoding='utf-8')
                powershell=str(Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe')
                ocr_command=Path(__file__).with_name('read-scanned-pages.ps1').read_text(encoding='utf-8').split('\n',1)[1]
                ocr_command='$ManifestPath = $env:WORKBENCH_OCR_MANIFEST\n'+ocr_command
                ocr_env=dict(os.environ,WORKBENCH_OCR_MANIFEST=str(request))
                output=subprocess.run([powershell,'-NoProfile','-NonInteractive','-Command',ocr_command],env=ocr_env,capture_output=True,text=True,encoding='utf-8',errors='replace',timeout=75,creationflags=subprocess.CREATE_NO_WINDOW,check=True)
                recognized=json.loads(output.stdout)
                if len(recognized)!=len(images): raise RuntimeError('OCR未返回全部页面')
                for i,rec in zip(ocr_indices,recognized):
                    row=result['pages'][i]; row.update(text=rec['text']+'\n[OCR去空格检索副本]\n'+''.join(rec['text'].split()),extraction='ocr',ocrRawText=rec['text'])
                result['ocr']['status']='extracted' if all(result['pages'][i]['ocrRawText'].strip() for i in ocr_indices) else 'partial'
                result['ocr']['unreadablePages']=[i+1 for i in ocr_indices if not result['pages'][i]['ocrRawText'].strip()]
        except Exception as exc:
            result['ocr']['reason']=(getattr(exc,'stderr',None) or getattr(exc,'stdout',None) or str(exc))[-3000:]

else: raise ValueError('不支持的文档类型')
print(json.dumps(result,ensure_ascii=True,allow_nan=False))
