from pathlib import Path
import json
root=Path(__file__).resolve().parent
a=json.loads((root/'archive.json').read_text(encoding='utf-8'))
c=json.loads((root/'collections.json').read_text(encoding='utf-8'))
state=root/'literary_quotes.json'
if state.exists():
    quotes=json.loads(state.read_text(encoding='utf-8'))['quotes']
    for w in a:
        q=quotes.get(str(w['id']))
        if not w.get('literaryQuote') and q and q.get('approved') is True:
            w['literaryQuote']=q
(root/'data.js').write_text('window.FDR_DATA = '+json.dumps({'archive':a,'curation':c},ensure_ascii=True)+';\n',encoding='utf-8')
