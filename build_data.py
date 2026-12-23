from pathlib import Path
import json
from literary_pool import pool
from publication import active
root=Path(__file__).resolve().parent
a=active(json.loads((root/'archive.json').read_text(encoding='utf-8')),root)
c=json.loads((root/'collections.json').read_text(encoding='utf-8'))
state=root/'literary_quotes.json'
quotes=json.loads(state.read_text(encoding='utf-8'))['quotes'] if state.exists() else {}
for w in a:
    options=pool(w,quotes.get(str(w['id'])))
    if options:
        w['literaryQuotes']=options
        w['literaryQuote']=options[0]
(root/'data.js').write_text('window.FDR_DATA = '+json.dumps({'archive':a,'curation':c},ensure_ascii=True)+';\n',encoding='utf-8')

