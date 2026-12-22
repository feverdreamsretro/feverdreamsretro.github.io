"""Plan imports from an explicitly shared, private Google Drive queue.
Default is read-only: no Gemini calls, no archive writes, no Drive writes.
Only --apply permits new local archive entries. Existing works never change.
"""
import argparse, base64, hashlib, hmac, io, json, os, re
from pathlib import Path
from datetime import datetime, timezone
from PIL import Image, ImageOps, ImageChops, ImageStat
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession
from description_auto import describe, PENDING, pending
ROOT = Path(__file__).resolve().parent
API = "https://www.googleapis.com/drive/v3/files"
MAX_BYTES = 30_000_000
MAX_NEW = 12
# Explicitly withdrawn archive IDs; also applies to visual_match via plan().
WITHDRAWN_IDS = set(json.loads((ROOT/"withdrawn_ids.json").read_text(encoding="utf-8")))
Image.MAX_IMAGE_PIXELS = 60_000_000
TYPES = {"image/jpeg", "image/png", "image/webp"}

def decode(data):
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Image exceeds configured size limit")
    with Image.open(io.BytesIO(data)) as source:
        if source.format not in {"JPEG","PNG","WEBP"}:
            raise ValueError("Unsupported image format")
        return ImageOps.exif_transpose(source).convert("RGB")

def stable_id(data):
    # Reserved 29-digit numeric namespace, compatible with existing archive.
    return "9" + str(int.from_bytes(hashlib.sha256(data).digest()[:16], "big") % 10**28).zfill(28)

def signature(im):
    w,h = im.size
    return w/h, im.resize((48,48), Image.Resampling.LANCZOS)

def near(a,b):
    # Conservative review trigger for similar aspect ratio and pixel layout.
    # Not proof of identity, especially for alternate crops or color treatments.
    if abs(a[0]/b[0]-1) > .05:
        return False
    diff = ImageStat.Stat(ImageChops.difference(a[1],b[1])).mean
    return sum(diff)/3 <= 12

def jpeg(im,limit,quality):
    im=im.copy()
    im.thumbnail((limit,limit),Image.Resampling.LANCZOS)
    out=io.BytesIO()
    im.save(out,format="JPEG",quality=quality,optimize=True)
    return out.getvalue(),im.size

def approval_token(digest, references):
    return hashlib.sha256((digest + ":" + ",".join(sorted(references))).encode()).hexdigest()

def sealed_review(digest, references):
    # Only someone with the exact original bytes (or their private Drive checksum)
    # can read this record. No filenames, Drive IDs or original images leave Drive.
    key=hashlib.sha256(b"FDR-review-key-v1"+bytes.fromhex(digest)).digest()
    lookup=hmac.new(key,b"lookup",hashlib.sha256).hexdigest()
    payload=json.dumps(sorted(references),separators=(",",":")).encode()
    nonce=hmac.new(key,b"nonce:"+payload,hashlib.sha256).digest()[:12]
    encrypted=AESGCM(key).encrypt(nonce,payload,b"FDR-review-v1")
    return {"lookup":lookup,"sealed":base64.b64encode(nonce+encrypted).decode()}

def plan(entries, root=ROOT, apply=False, describer=None, hold_review=False, review_report=None):
    path=root/"archive.json"
    archive=json.loads(path.read_text(encoding="utf-8"))
    known={str(x["id"]) for x in archive}
    code=max((x["code"] for x in archive),default=0)
    refs=[]
    for x in archive:
        with Image.open(root/x["thumb"]) as im:
            refs.append((x["code"],str(x["id"]),signature(im.convert("RGB"))))
    candidates=[]
    reviewed=0
    repeated=0
    for entry in entries:
        data,created=entry[:2]
        approval=entry[2] if len(entry)==3 and hold_review else ""
        ident=stable_id(data)
        if ident in WITHDRAWN_IDS:
            print("Withdrawn photograph skipped")
            continue
        if ident in known:
            repeated+=1
            continue
        im=decode(data)
        sig=signature(im)
        matches=[(c,r) for c,r,s in refs if near(sig,s)]
        digest=hashlib.sha256(data).hexdigest()
        references=[r for c,r in matches]
        if matches and not hmac.compare_digest(approval,approval_token(digest,references)):
            print("Review required: possible match with FDR "+", ".join(str(c) for c,r in matches))
            if review_report is not None:
                review_report.append(sealed_review(digest,references))
            reviewed+=1
            continue
        known.add(ident)
        refs.append((code+len(candidates)+1,ident,sig))
        candidates.append((ident,im,created))
        # The Drive queue is ordered by creation time. Stop after a bounded
        # batch of new, distinct photos; unconsumed files stay in Drive.
        # Already imported IDs do not consume batch slots on the next run.
        if apply and len(candidates)==MAX_NEW:
            print(f"Batch limit reached ({MAX_NEW}); any remaining entries will be checked next run",flush=True)
            break
    print(f"Drive plan: {len(candidates)} new; {repeated} already imported; {reviewed} for review")
    if not apply:
        return 0
    if reviewed and not hold_review:
        raise ValueError("Resolve possible duplicates before applying")
    if reviewed:
        print(f"Review pending: {reviewed} suspect image(s) retained in Drive; proceeding only with distinct candidates.", flush=True)
    if not candidates:
        return 0
    new=[]
    encoded=[]
    service_available=True
    for ident,im,created in candidates:
        full=f"photographs/full/{ident}.jpg"
        thumb=f"photographs/thumbnails/{ident}.jpg"
        full_data,(w,h)=jpeg(im,1000,88)
        thumb_data,_=jpeg(im,400,84)
        with Image.open(io.BytesIO(full_data)) as web:
            if describer is not None:
                title,desc=describer(web)
                metadata=dict(studyTitle=title,studyDescription=desc,alt=desc)
            elif service_available:
                metadata=describe(web,os.environ.get("GEMINI_API_KEY",""))
            else:
                metadata=None
        if metadata is None:
            metadata=dict(PENDING)
            service_available=False
            print("Description deferred; photograph remains eligible for publication",flush=True)
        code+=1
        new.append(dict(id=ident,code=code,date=created,caption="",width=w,height=h,full=full,thumb=thumb,title="",**metadata))
        encoded.extend([(full,full_data),(thumb,thumb_data)])
    for rel,data in encoded:
        target=root/rel
        if target.exists():
            raise ValueError("Refusing to overwrite image")
    for rel,data in encoded:
        target=root/rel
        target.parent.mkdir(parents=True,exist_ok=True)
        target.write_bytes(data)
    temp=path.with_suffix(".tmp")
    temp.write_text(json.dumps(list(reversed(new))+archive,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    temp.replace(path)
    return len(new)

def approval_withdrawn(data, props):
    marker=(props or {}).get("fdrPublicationWithdrawn","")
    return isinstance(marker,str) and hmac.compare_digest(marker,hashlib.sha256(data).hexdigest())

def read_queue():
    folder=os.environ.get("FDR_DRIVE_FOLDER_ID","").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}",folder):
        raise ValueError("Missing queue folder ID")
    info=json.loads(os.environ["FDR_DRIVE_CREDENTIALS"])
    if info.get("type")!="service_account" or info.get("token_uri")!="https://oauth2.googleapis.com/token":
        raise ValueError("Invalid credentials")
    cred=service_account.Credentials.from_service_account_info(info,scopes=["https://www.googleapis.com/auth/drive.readonly"])
    with AuthorizedSession(cred) as session:
        def get(url,**kwargs):
            resp=session.get(url,timeout=40,allow_redirects=False,**kwargs)
            if resp.status_code!=200:
                code=resp.status_code
                resp.close()
                raise RuntimeError(f"Drive HTTP {code}")
            return resp
        with get(API+"/"+folder,params={"fields":"mimeType,trashed,capabilities(canListChildren)","supportsAllDrives":"true"}) as resp:
            meta=resp.json()
        if meta.get("mimeType")!="application/vnd.google-apps.folder" or meta.get("trashed") or not meta.get("capabilities",{}).get("canListChildren"):
            raise ValueError("Queue inaccessible")
        page=None
        files=[]
        for _ in range(100):
            params={"q":"'"+folder+"' in parents and trashed = false","fields":"nextPageToken,incompleteSearch,files(id,mimeType,size,createdTime,properties,capabilities(canDownload))","orderBy":"createdTime","pageSize":100,"supportsAllDrives":"true","includeItemsFromAllDrives":"true"}
            if page:
                params["pageToken"]=page
            with get(API,params=params) as resp:
                result=resp.json()
            if result.get("incompleteSearch"):
                raise RuntimeError("Incomplete queue listing")
            files.extend(result.get("files",[]))
            page=result.get("nextPageToken")
            if not page:
                break
        else:
            raise RuntimeError("Pagination limit")
        print(f"Queue contains {len(files)} items")
        for f in files:
            if f.get("mimeType") not in TYPES:
                continue
            if not f.get("capabilities",{}).get("canDownload") or not 0<int(f.get("size",0))<=MAX_BYTES:
                raise ValueError("Queue contains an unavailable or oversized image")
            ident=f["id"]
            if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}",ident):
                raise ValueError("Invalid file ID")
            data=bytearray()
            with get(API+"/"+ident,params={"alt":"media","supportsAllDrives":"true"},stream=True) as resp:
                for chunk in resp.iter_content(65536):
                    data.extend(chunk)
                    if len(data)>MAX_BYTES:
                        raise ValueError("Image exceeds limit")
            if len(data)!=int(f["size"]):
                raise ValueError("Incomplete image")
            # Recheck the exact queued file after download. A user may have
            # withdrawn approval while the importer was reading the batch.
            try:
                with get(API+"/"+ident,params={"fields":"parents,trashed,size,sha256Checksum,properties","supportsAllDrives":"true"}) as resp:
                    latest=resp.json()
            except RuntimeError as exc:
                if str(exc)=="Drive HTTP 404":
                    print("Queue file no longer accessible; skipped")
                    continue
                raise
            if latest.get("trashed") or folder not in latest.get("parents",[]):
                print("Photograph removed from queue; skipped")
                continue
            if int(latest.get("size",0))!=len(data):
                raise ValueError("Queued photograph changed during download")
            if latest.get("sha256Checksum") and not hmac.compare_digest(latest["sha256Checksum"].lower(),hashlib.sha256(data).hexdigest()):
                raise ValueError("Queued photograph changed during download")
            props=latest.get("properties") or {}
            if approval_withdrawn(data,props):
                print("Publication approval withdrawn; skipped")
                continue
            yield bytes(data),f.get("createdTime",datetime.now(timezone.utc).isoformat()),props.get("fdrDuplicateApproval","")

def self_test():
    import tempfile
    payload=b"original"
    marker={"fdrPublicationWithdrawn":hashlib.sha256(payload).hexdigest()}
    assert approval_withdrawn(payload,marker)
    assert not approval_withdrawn(b"edited",marker)
    assert not approval_withdrawn(payload,{})
    assert not approval_withdrawn(payload,{"fdrPublicationWithdrawn":None})
    print("Content-bound withdrawal test passed")
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        (root/"archive.json").write_text("[]")
        image=Image.new("RGB",(1600,900),(50,100,150))
        data,_=jpeg(image,1600,95)
        entry=(data,"2026-01-01T00:00:00Z")
        assert plan([entry],root)==0
        assert json.loads((root/"archive.json").read_text())==[]
        from unittest.mock import patch
        with patch(__name__+".WITHDRAWN_IDS",{stable_id(data)}):
            assert plan([entry],root,True)==0
        assert json.loads((root/"archive.json").read_text())==[]
        assert plan([entry],root,True,lambda im:("Synthetic Test","An image contains one color over the whole area."))==1
        old=(root/"archive.json").read_bytes()
        assert plan([entry],root,True)==0
        assert (root/"archive.json").read_bytes()==old
        image2=Image.new("RGB",(1600,900),(51,101,151))
        data2,_=jpeg(image2,1600,95)
        try:
            plan([(data2,entry[1])],root,True)
        except ValueError:
            pass
        else:
            raise AssertionError("Similar image must block apply")
        assert (root/"archive.json").read_bytes()==old
    # Drive must retain suspect images while importing safe entries, including
    # when the reference is another new candidate in the same batch.
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        (root/"archive.json").write_text("[]")
        describe_test=lambda im: ("Synthetic Test","A solid color test image.")
        distinct,_=jpeg(Image.new("RGB",(1600,900),(240,20,30)),1600,95)
        entries=[entry,(data2,entry[1]),(distinct,entry[1])]
        assert plan(entries,root,True,describe_test,hold_review=True)==2
        records=json.loads((root/"archive.json").read_text())
        assert {r["id"] for r in records}=={stable_id(data),stable_id(distinct)}
        assert not (root/"photographs/full"/(stable_id(data2)+".jpg")).exists()
        snapshot=(root/"archive.json").read_bytes()
        assert plan(entries,root,True,describe_test,hold_review=True)==0
        assert (root/"archive.json").read_bytes()==snapshot
        # A pending suspect of a previously published photo must also leave
        # the next distinct candidate eligible for publication.
        extra,_=jpeg(Image.new("RGB",(1600,900),(20,230,30)),1600,95)
        assert plan([(data2,entry[1]),(extra,entry[1])],root,True,describe_test,hold_review=True)==1
        assert all(r["id"]!=stable_id(data2) for r in json.loads((root/"archive.json").read_text()))
        digest=hashlib.sha256(data2).hexdigest()
        report=[]
        assert plan([(data2,entry[1],"wrong")],root,True,describe_test,hold_review=True,review_report=report)==0
        assert len(report)==1
        key=hashlib.sha256(b"FDR-review-key-v1"+bytes.fromhex(digest)).digest()
        raw=base64.b64decode(report[0]["sealed"])
        refs=json.loads(AESGCM(key).decrypt(raw[:12],raw[12:],b"FDR-review-v1"))
        assert refs==[stable_id(data)]
        assert plan([(data2,entry[1],approval_token(digest,refs))],root,True,describe_test,hold_review=True)==1
        assert any(r["id"]==stable_id(data2) for r in json.loads((root/"archive.json").read_text()))
        print("Drive review isolation and exact approval passed")
    # A failed description service must not block safe import or alter old images.
    from unittest.mock import patch
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        (root/"archive.json").write_text("[]")
        with patch(__name__+".describe",return_value=None):
            assert plan([entry],root,True)==1
        records=json.loads((root/"archive.json").read_text())
        assert len(records)==1 and pending(records[0])
        assert all((root/records[0][k]).is_file() for k in ("full","thumb"))
        assert plan([entry],root,True)==0
    # A backlog must drain in bounded FIFO batches even if the app has not
    # yet moved already-published copies out of the queue.
    from itertools import product
    with tempfile.TemporaryDirectory() as d:
        root=Path(d)
        (root/"archive.json").write_text("[]")
        backlog=[]
        for i,color in enumerate(list(product((0,85,170,255),repeat=3))[:30]):
            payload,_=jpeg(Image.new("RGB",(80,60),color),80,95)
            backlog.append((payload,f"2026-01-01T00:{i:02d}:00Z"))
        expected=[stable_id(payload) for payload,_ in backlog]
        assert len(set(expected))==30
        describe_test=lambda im: ("Synthetic Batch","A solid color test image.")
        def records():
            return json.loads((root/"archive.json").read_text())
        assert plan(iter(backlog),root)==0
        assert records()==[]
        assert plan(iter(backlog),root,True,describe_test)==12
        assert [x["id"] for x in reversed(records())]==expected[:12]
        first=records()
        old_images={x[k]:(root/x[k]).read_bytes() for x in first for k in ("full","thumb")}
        assert plan(iter(backlog),root,True,describe_test)==12
        assert [x["id"] for x in reversed(records())]==expected[:24]
        assert plan(iter(backlog),root,True,describe_test)==6
        assert [x["id"] for x in reversed(records())]==expected
        assert [x["code"] for x in reversed(records())]==list(range(1,31))
        assert records()[-12:]==first
        assert all((root/rel).read_bytes()==payload for rel,payload in old_images.items())
        old=(root/"archive.json").read_bytes()
        assert plan(iter(backlog),root,True,describe_test)==0
        assert (root/"archive.json").read_bytes()==old
        print("Backlog test passed: 12 + 12 + 6 + 0; no duplicate or changed records")
    print("Drive import offline tests passed")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--self-test",action="store_true")
    args=parser.parse_args()
    if args.self_test:
        self_test()
    else:
        try:
            report=[]
            print("Imported:",plan(read_queue(),apply=args.apply,hold_review=True,review_report=report))
            if args.apply:
                unique={r["lookup"]:r for r in report}
                (ROOT/"duplicate_review.json").write_text(json.dumps(
                    {"version":1,"reviews":[unique[k] for k in sorted(unique)]},
                    separators=(",",":"))+"\n",encoding="utf-8")
        except Exception as exc:
            print("Drive import failed:",type(exc).__name__)
            raise SystemExit(1)


