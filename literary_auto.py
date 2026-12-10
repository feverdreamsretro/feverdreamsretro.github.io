"""Bounded online literary enrichment. Existing archive is never modified."""
import argparse, json, re, os, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from pathlib import Path
from functools import lru_cache
from enrich_quotes import suggest, source, choose, wiki, AGENT, clean
from literary_pool import pool, author_key, TARGET

STATE=Path('literary_quotes.json')
CUTOFF=1926
ENGLISH='Q1860'

@lru_cache(maxsize=128)
def entity(*, title=None, qid=None):
    if qid is not None and not re.fullmatch(r'Q[1-9][0-9]*',qid):
        return None
    params={'action':'wbgetentities','format':'json','props':'claims|labels|sitelinks','languages':'en','sitefilter':'enwikisource'}
    if qid: params['ids']=qid
    else: params.update(sites='enwikisource',titles=title)
    url='https://www.wikidata.org/w/api.php?'+urllib.parse.urlencode(params)
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*args,**kwargs): raise ValueError('Unexpected metadata redirect')
    req=urllib.request.Request(url,headers={'User-Agent':AGENT,'Accept':'application/json'})
    with urllib.request.build_opener(NoRedirect()).open(req,timeout=15) as resp:
        data=resp.read(2_000_001)
    if len(data)>2_000_000: raise ValueError('Metadata response too large')
    values=json.loads(data).get('entities',{}).values()
    found=[e for e in values if 'missing' not in e and re.fullmatch(r'Q[1-9][0-9]*',e.get('id',''))]
    return found[0] if len(found)==1 else None

def claims(e,p):
    rows=(e or {}).get('claims',{}).get(p,[])
    rows=[x for x in rows if x.get('rank')!='deprecated']
    if any(x.get('rank')=='preferred' for x in rows): rows=[x for x in rows if x.get('rank')=='preferred']
    return [x.get('mainsnak',{}).get('datavalue',{}).get('value') for x in rows]

def ids(e,p):
    return {v['id'] for v in claims(e,p) if isinstance(v,dict) and re.fullmatch(r'Q[1-9][0-9]*',v.get('id',''))}

def years(e,p):
    vals=claims(e,p)
    result=set()
    for v in vals:
        if not isinstance(v,dict) or v.get('precision',0)<9: return set()
        m=re.match(r'^\+([0-9]{4})-',v.get('time',''))
        if not m: return set()
        result.add(int(m[1]))
    return result

def norm(s):
    return re.sub(r'[\W_]+',' ',s.casefold()).strip()

def label(e):
    return clean((e or {}).get('labels',{}).get('en',{}).get('value',''))

def prove(q):
    # Rights tags are necessary but not sufficient. US-only notices alone do not qualify.
    if not q.get('verifiedText') or not any(re.match(r'^PD[-_ ]old(?:[-_ ].*)?\Z',x,re.I) for x in q.get('pdCategories',[])): return None
    source_title=q['work']
    # No prefaces, editorial notes, tables of contents or anonymous translations.
    if re.search(r'(?:^|/)(?:notes|preface|introduction|contents|index|appendix|dedication|foreword)(?:\b|/)',source_title,re.I): return None
    edition=entity(title=source_title)
    if not edition: return None
    # Exact Wikisource sitelink binds the metadata to the selected source.
    if norm(edition.get('sitelinks',{}).get('enwikisource',{}).get('title',''))!=norm(source_title): return None
    parents=ids(edition,'P629')
    if len(parents)>1: return None
    work=entity(qid=next(iter(parents))) if parents else edition
    if not work or ids(work,'P407')!={ENGLISH}: return None
    if ids(edition,'P407') not in ({ENGLISH},set()): return None
    if claims(edition,'P655') or claims(work,'P655'): return None
    author_ids=ids(work,'P50')
    if len(author_ids)!=1: return None
    if ids(edition,'P50') not in (author_ids,set()): return None
    publication=years(work,'P577')
    edition_year=years(edition,'P577')
    if not publication or not edition_year or min(publication)<1000 or max(publication|edition_year)>CUTOFF: return None
    author=entity(qid=next(iter(author_ids)))
    deaths=years(author,'P570')
    if not deaths or max(deaths)>CUTOFF: return None
    name=label(author)
    # Require corroboration by author attribution in the actual source header.
    header=norm(q.get('headerEvidence','').split(' | ')[0])
    if not name or norm(name) not in header or norm(name) not in {norm(x) for x in q.get('authorCandidates',[])}: return None
    title=label(work)
    if not title or len(title)>250: return None
    if len(publication)>1: return None
    return {'text':q['text'],'author':name,'work':title,'year':str(next(iter(publication))),
            'url':q['url'],'approved':True,'verification':{'revision':q['revision'],'workItem':work['id'],'editionItem':edition['id'],'authorItem':author['id'],'authorDeathYear':max(deaths),'editionYear':max(edition_year),'rightsEvidence':q['rightsEvidence']}}

def read_state():
    if not STATE.exists(): return {'quotes':{},'attempts':{}}
    s=json.loads(STATE.read_text(encoding='utf-8'))
    if not isinstance(s.get('quotes'),dict) or not isinstance(s.get('attempts'),dict): raise ValueError('Invalid literary state')
    return s

def save_state(s):
    tmp=STATE.with_suffix('.tmp')
    tmp.write_text(json.dumps(s,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    tmp.replace(STATE)

def self_test():
    # No network. Fail closed for missing metadata, recent dates or translation.
    import unittest.mock as mock
    def snak(v): return [{'rank':'normal','mainsnak':{'datavalue':{'value':v}}}]
    def year(y): return snak({'time':f'+{y:04d}-01-01T00:00:00Z','precision':9})
    w={'id':'Q1','labels':{'en':{'value':'Old poem'}},'sitelinks':{'enwikisource':{'title':'Old poem'}},'claims':{'P50':snak({'id':'Q2'}),'P407':snak({'id':ENGLISH}),'P577':year(1800)}}
    a={'id':'Q2','labels':{'en':{'value':'Test Writer'}},'claims':{'P570':year(1850)}}
    q={'verifiedText':True,'pdCategories':['PD-old'],'work':'Old poem','headerEvidence':'Old poem by Test Writer','authorCandidates':['Test Writer'],'text':'This is an exact line from an old poem.','url':'https://en.wikisource.org/wiki/Special:PermanentLink/123','revision':123,'rightsEvidence':[]}
    with mock.patch(__name__+'.entity',side_effect=lambda **kw: a if kw.get('qid')=='Q2' else w):
        assert prove(q)['author']=='Test Writer'
        a['claims']['P570']=year(1990)
        assert prove(q) is None
        a['claims']['P570']=year(1850)
        w['claims']['P655']=snak({'id':'Q3'})
        assert prove(q) is None
        del w['claims']['P655']
        w['claims']['P407']=snak({'id':'Q150'})
        assert prove(q) is None
    with mock.patch(__name__+'.entity',return_value=None): assert prove(q) is None
    print('Literary metadata checks passed',flush=True)


@lru_cache(maxsize=32)
def verified_edition(rev):
    # Fetch the exact previously reviewed revision, never a guessed text or new edition.
    from bs4 import BeautifulSoup
    p=wiki(action='parse',oldid=rev,prop='text|revid')['parse']
    if p.get('revid')!=rev: return []
    soup=BeautifulSoup(p['text'],'html.parser')
    for el in soup.select('table, .ws-header, #headerContainer, #headercontainer, .header-container, .licenseContainer, .ws-license, .mw-editsection, .reference, .references, .reflist, .noprint, .navbox, .toc, .pagenum, script, style, sup, .sister-projects'):
        if el.parent: el.decompose()
    return [clean(el.get_text(' ',strip=True).replace('\u200b','').replace('\ufeff',''))
            for el in soup.select('p, .poem') if not (el.name=='p' and el.find_parent(class_='poem'))]

def fallback(work, reviewed, used):
    # Reuse source metadata only, not the previously assigned quotation.
    # The existing reviewed excerpt must occur in the same pinned revision.
    candidates=[]
    seen=set()
    for q in reviewed:
        m=re.fullmatch(r'https://en\.wikisource\.org/wiki/Special:PermanentLink/([0-9]+)',q.get('url',''))
        if q.get('approved') is not True or not m or not all(q.get(k) for k in ('text','author','work','year')): continue
        rev=int(m[1])
        if rev in seen: continue
        seen.add(rev)
        try:
            blocks=verified_edition(rev)
        except Exception as e:
            print('Reviewed edition unavailable:',type(e).__name__,flush=True)
            continue
        if not any(clean(q['text']) in block for block in blocks): continue
        # Choose complete sentences or clauses; exact substring, never generated prose.
        for block in blocks:
            for sentence in re.split(r'(?<=[.!?;])\s+',block):
                excerpt=clean(sentence)
                if not 8<=len(excerpt.split())<=25 or excerpt in used or excerpt==q['text']: continue
                if not re.search(r'[.!?;]["”’\']?\Z',excerpt): continue
                if not re.search(r'[A-Za-z]',excerpt): continue
                candidates.append((q,excerpt,rev))
    if not candidates: return None
    # Rank broad thematic overlap, allowing a distant association when overlap is zero.
    stop={'the','and','with','that','from','this','their','there','have','into','upon','were','stands','seen','view','beside','above','beneath'}
    keywords=set(re.findall(r'[a-z]{4,}',(work.get('studyTitle','')+' '+work.get('studyDescription','')).lower()))-stop
    def rank(item):
        q,excerpt,rev=item
        words=set(re.findall(r'[a-z]{4,}',excerpt.lower()))-stop
        return (len(keywords&words),-abs(len(excerpt.split())-16))
    q,excerpt,rev=max(candidates,key=rank)
    return {'text':excerpt,'author':q['author'],'work':q['work'],'year':q['year'],'url':q['url'],'approved':True,
            'verification':{'revision':rev,'method':'exact excerpt from previously reviewed edition','anchorQuote':q['text']}}


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--limit',type=int,default=2)
    p.add_argument('--self-test',action='store_true')
    a=p.parse_args()
    if a.self_test:
        self_test()
        from literary_pool import self_test as test_pool
        test_pool()
        return
    if not 1<=a.limit<=3: raise SystemExit('Limit must be 1–3')
    archive=json.loads(Path('archive.json').read_text(encoding='utf-8'))
    s=read_state()
    now=int(time.time())
    pools={str(w['id']):pool(w,s['quotes'].get(str(w['id']))) for w in archive}
    reviewed=[q for options in pools.values() for q in options]
    used={q['text'] for q in reviewed}
    import subprocess
    old=json.loads(subprocess.check_output(['git','show','HEAD:archive.json']))
    old_ids={str(w['id']) for w in old}
    def options(w): return pools[str(w['id'])]
    def last(w): return int(s['attempts'].get(str(w['id']),{}).get('at',0))
    eligible=[w for w in archive if not w.get('descriptionPending') and w.get('studyDescription') and len(options(w))<TARGET]
    new=[w for w in eligible if str(w['id']) not in old_ids and not options(w)]
    recent=sorted([w for w in eligible if str(w['id']) in old_ids and not options(w) and int(w['code'])>171],key=lambda w:(last(w),-int(w['code'])))
    backlog=sorted([w for w in eligible if not options(w) and int(w['code'])<=171 and now-last(w)>=7*86400],key=lambda w:(last(w),-int(w['code'])))
    # Reserve one rotation for already visible studies. Once a photograph has
    # a quote, add one different author per later run, never replacing its pool.
    variants=sorted([w for w in eligible if options(w) and now-last(w)>=5*3600],key=lambda w:(len(options(w)),last(w),-int(w['code'])))
    queue=new+recent[:a.limit]+variants[:1]+backlog[:a.limit]
    seen=set(); count=0
    deadline=time.monotonic()+300
    for w in queue:
        if time.monotonic()>deadline:
            print('Literary time budget reached; remaining work stays queued',flush=True)
            break
        ident=str(w['id'])
        if ident in seen: continue
        seen.add(ident)
        current=options(w)
        excluded=[q['author'] for q in current]
        blocked={author_key(name) for name in excluded}
        approved=None
        status='no_verified_match'
        try:
            sources=[]
            for title in (suggest(w,excluded) if time.monotonic()<deadline-120 else []):
                if time.monotonic()>deadline-60: break
                try:
                    item=source(title)
                    if item and item['revision'] not in {x['revision'] for x in sources} and not any(author_key(name) in blocked for name in item['authors']):
                        sources.append(item)
                except Exception as e:
                    print('Source skipped:',type(e).__name__,flush=True)
            # Try another source when the best literary choice lacks evidence.
            while sources and time.monotonic()<deadline-30:
                q=choose(w,sources,used)
                if not q: break
                candidate=prove(q)
                if candidate and author_key(candidate['author']) not in blocked:
                    approved=candidate
                    status='published'
                    break
                status='metadata_incomplete'
                sources=[x for x in sources if x['revision']!=q['revision']]
        except Exception as e:
            status='temporary_error'
            print('Literary attempt failed:',type(e).__name__,flush=True)
        if not approved:
            try:
                approved=fallback(w,[q for q in reviewed if author_key(q['author']) not in blocked],used)
                if approved: status='published_fallback'
            except Exception as e:
                print('Literary fallback failed:',type(e).__name__,flush=True)
        if approved:
            merged=pool(w,current+[approved])
            if len(merged)>len(current):
                s['quotes'][ident]=merged
                pools[ident]=merged
                used.add(approved['text'])
                reviewed.append(approved)
                count+=1
            else: status='duplicate_rejected'
        s['attempts'][ident]={'at':now,'status':status}
        save_state(s)
        print('Literary FDR',w['code'],status,'options:',len(pools[ident]),flush=True)
    print('New verified quotes:',count,'complete five-author pools:',sum(len(v)==TARGET for v in pools.values()),flush=True)

if __name__=='__main__': main()
