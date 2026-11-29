"""Optional native PDF decoder; no OCR/model download, no change to originals."""
import sys,json,io,tempfile,shutil
from pathlib import Path
vendor=Path(__file__).resolve().parents[1]/'vendor'/'docling-parse'
source=Path(sys.argv[1]);pages=json.loads(sys.argv[2])
if not pages or len(pages)>20 or any(not isinstance(i,int) or i<1 for i in pages):raise ValueError('page range invalid')
if source.stat().st_size>30*1024*1024:raise ValueError('document too large')
sys.path.insert(0,str(vendor))
# Native font resources in 7.25 cannot open the Chinese installation path on Windows.
# Copy only the parser package into a unique ASCII temporary directory; cleaned on exit.
temporary=sys.argv[3]
if not temporary.isascii():raise RuntimeError('Docling native decoder requires an ASCII temporary directory')
from importlib.util import find_spec
package = Path(find_spec('docling_parse').origin).parent
shutil.copytree(package,Path(temporary)/'docling_parse')
sys.path.insert(0,temporary)
from docling_parse.pdf_parser import DoclingPdfParser,ContentConfig,ContentLevel
parser=DoclingPdfParser(loglevel='fatal');doc=parser.load(path_or_stream=io.BytesIO(source.read_bytes()),content_config=ContentConfig(line_cells_content_level=ContentLevel.COMPUTE_AND_MATERIALIZE))
result=[]
for number in pages:
    page=doc.get_page(number)
    result.append({'page':number,'text':'\n'.join(cell.text for cell in page.textline_cells),'cells':[cell.model_dump(mode='json') for cell in page.textline_cells]})
# Release native objects before temporary DLL directory cleanup on Windows.
del doc,parser
print(json.dumps({'version':'docling-parse-7.25.0','pages':result},ensure_ascii=True))
