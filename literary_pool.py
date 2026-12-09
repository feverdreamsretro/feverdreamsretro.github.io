"""Backward-compatible pools of at most five verified quotations."""
import re
import unicodedata
from urllib.parse import urlsplit

TARGET=5

def author_key(s):
    s=unicodedata.normalize('NFKD',s.casefold())
    return ''.join(c for c in s if c.isalnum() and not unicodedata.combining(c))

def records(value):
    if isinstance(value,dict): return [value]
    if isinstance(value,list): return value
    return []

def valid(q):
    if not isinstance(q,dict) or q.get('approved') is not True: return False
    if not all(isinstance(q.get(k),str) and q[k].strip() for k in ('text','author','work','year','url')): return False
    try:
        u=urlsplit(q['url'])
        return u.scheme=='https' and u.netloc=='en.wikisource.org' and re.fullmatch(r'/wiki/Special:PermanentLink/[0-9]+',u.path) is not None
    except ValueError: return False

def pool(work, stored=None):
    result=[]; authors=set(); texts=set()
    for q in records(work.get('literaryQuote'))+records(work.get('literaryQuotes'))+records(stored):
        if not valid(q): continue
        author=author_key(q['author']); text=' '.join(q['text'].split())
        if not author or author in authors or text in texts: continue
        result.append(q); authors.add(author); texts.add(text)
        if len(result)>=TARGET: break
    return result

def self_test():
    def q(author,text='An authentic excerpt for the test.'):
        return dict(approved=True,author=author,text=text,work='Test',year='1800',url='https://en.wikisource.org/wiki/Special:PermanentLink/123')
    first=q('Author One')
    w={'literaryQuote':first}
    assert pool(w)==[first]
    assert pool({},first)==[first]
    assert pool(w,[q('AUTHOR ONE','Different passage'),q('Author Two','Second passage')])==[first,q('Author Two','Second passage')]
    assert len(pool(w,[q('Writer '+str(i),'Passage '+str(i)) for i in range(8)]))==5
    assert pool({},[dict(first,approved=False),dict(first,url='https://example.com/')])==[]
    assert len(pool(w,[q('Another author')]))==1
    print('Literary pool compatibility, diversity and cap checks passed')

if __name__=='__main__': self_test()
