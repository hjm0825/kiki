// Detect broken character maps conservatively; non-Latin languages alone are valid.
export function brokenPdfText(text=''){
 const compact=text.replace(/\s/g,''),controls=(compact.match(/[\x00-\x08\x0b\x0c\x0e-\x1f]/g)||[]).length,mixed=(compact.match(/[\u0700-\u109f]/g)||[]).length,replacements=(compact.match(/\ufffd/g)||[]).length;
 return controls>=3&&mixed>=20&&mixed/Math.max(1,compact.length)>=0.02||replacements>=5&&replacements/Math.max(1,compact.length)>=0.01;
}
