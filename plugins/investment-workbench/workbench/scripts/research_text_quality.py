"""Conservative detection of broken PDF character maps, not document language."""
import re
def broken_text(text):
    compact = re.sub(r'\s', '', text or '')
    controls = len(re.findall(r'[\x00-\x08\x0b\x0c\x0e-\x1f]', compact))
    mixed_glyphs = len(re.findall(r'[\u0700-\u109f]', compact))
    replacements = compact.count('\ufffd')
    return ((controls >= 3 and mixed_glyphs >= 20 and mixed_glyphs / max(1, len(compact)) >= 0.02)
            or (replacements >= 5 and replacements / max(1, len(compact)) >= 0.01))
