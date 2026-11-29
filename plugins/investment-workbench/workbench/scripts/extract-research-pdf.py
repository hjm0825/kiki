"""Extract public report pages; no downloaded code is executed."""
import json, sys
from pypdf import PdfReader

reader = PdfReader(sys.argv[1])
pages = [{"page": i + 1, "text": page.extract_text(extraction_mode="layout") or ""}
         for i, page in enumerate(reader.pages)]
sys.stdout.buffer.write(json.dumps({"pages": pages}, ensure_ascii=False).encode("utf-8"))
