"""Bounded Gemini retries and explicit pending description state."""
import argparse
import json
import os
import time
import urllib.error
from pathlib import Path
from PIL import Image
from sync_behold import analyze

PENDING_TITLE = "Study Pending"
PENDING_DESCRIPTION = "A visual description of this photograph is awaiting generation."
PENDING_ALT = "Photograph by Fever Dreams Retro"
PENDING = dict(studyTitle=PENDING_TITLE, studyDescription=PENDING_DESCRIPTION, alt=PENDING_ALT, descriptionPending=True)

def pending(w):
    return all(w.get(k)==v for k,v in PENDING.items())

def describe(im, key, analyzer=analyze, pause=time.sleep):
    if not key:
        return None
    for attempt in range(3):
        try:
            title,desc=analyzer(im,key)
            return dict(studyTitle=title,studyDescription=desc,alt=desc)
        except Exception as exc:
            retryable=(isinstance(exc,(urllib.error.URLError,TimeoutError)) or str(exc) in {
                "gemini: HTTP 408","gemini: HTTP 429","gemini: HTTP 500",
                "gemini: HTTP 502","gemini: HTTP 503","gemini: HTTP 504"})
            print(f"Description unavailable (attempt {attempt+1}/3): {type(exc).__name__}",flush=True)
            if not retryable or attempt==2:
                return None
            pause((5,15)[attempt])
    return None

def allowed_change(old,new):
    if old==new:
        return True
    if not pending(old) or "descriptionPending" in new:
        return False
    mutable={"studyTitle","studyDescription","alt","descriptionPending"}
    if {k:v for k,v in old.items() if k not in mutable}!={k:v for k,v in new.items() if k not in mutable}:
        return False
    t,d=new.get("studyTitle"),new.get("studyDescription")
    return (isinstance(t,str) and isinstance(d,str) and 2<=len(t.split())<=6
            and 8<=len(d.split())<=40 and len(t)<=100 and len(d)<=350
            and t!=PENDING_TITLE and d!=PENDING_DESCRIPTION and new.get("alt")==d)

def enrich(root=Path(__file__).resolve().parent, limit=3, analyzer=analyze):
    path=root/"archive.json"
    archive=json.loads(path.read_text(encoding="utf-8"))
    count=0
    for w in sorted(archive,key=lambda w:int(w["code"])):
        if count>=limit: break
        if not pending(w): continue
        ident=str(w["id"])
        if not ident.isdigit() or w["full"]!=f"photographs/full/{ident}.jpg":
            raise ValueError("Invalid archive image path")
        with Image.open(root/w["full"]) as im:
            result=describe(im.convert("RGB"),os.environ.get("GEMINI_API_KEY",""),analyzer)
        if not result:
            print("Description service unavailable; remaining pending studies retained",flush=True)
            break
        new=dict(w,**result)
        del new["descriptionPending"]
        if not allowed_change(w,new): raise ValueError("Invalid description update")
        w.update(result)
        del w["descriptionPending"]
        count+=1
        temp=path.with_suffix(".descriptions.tmp")
        temp.write_text(json.dumps(archive,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        temp.replace(path)
    print(f"Descriptions completed: {count}; pending: {sum(pending(w) for w in archive)}",flush=True)

def self_test():
    from unittest.mock import Mock
    im=Image.new("RGB",(20,20))
    good=("Synthetic Study","This synthetic photograph contains a single flat color across its surface.")
    a=Mock(side_effect=[RuntimeError("gemini: HTTP 503"),good])
    assert describe(im,"test",a,lambda _:None)["studyTitle"]==good[0]
    assert a.call_count==2
    a=Mock(side_effect=RuntimeError("gemini: HTTP 503"))
    assert describe(im,"test",a,lambda _:None) is None and a.call_count==3
    old=dict(id="12345",code=1,**PENDING)
    new=dict(id="12345",code=1,studyTitle=good[0],studyDescription=good[1],alt=good[1])
    assert allowed_change(old,new) and not allowed_change(new,old)
    assert not allowed_change(old,dict(new,code=2))
    print("Description retry and preservation tests passed",flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--limit",type=int,default=3)
    args=p.parse_args()
    if args.self_test: self_test()
    else:
        if not 1<=args.limit<=3: p.error("Limit must be 1-3")
        enrich(limit=args.limit)
