from pathlib import Path
import json
root=Path(__file__).resolve().parent
a=json.loads((root/'archive.json').read_text(encoding='utf-8'))
c=json.loads((root/'collections.json').read_text(encoding='utf-8'))
(root/'data.js').write_text('window.FDR_DATA = '+json.dumps({'archive':a,'curation':c},ensure_ascii=True)+';\n',encoding='utf-8')
