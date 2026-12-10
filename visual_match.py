"""FDR visual matching. Default is diagnostic; --publish requires the archive workflow.
Drive access remains read-only. Only strongly matched originals enter the existing archive importer.
Never print private file IDs, names or unpublished images.
"""
import argparse
import io
import json
import os
import re
from pathlib import Path

import cv2 as cv
from PIL import Image, ImageOps
import numpy as np

Image.MAX_IMAGE_PIXELS = 60_000_000
TYPES = {"image/jpeg", "image/png", "image/webp"}
MAX_BYTES = 30_000_000
MAX_FILES = 2000

def decode(data):
    if not 0 < len(data) <= MAX_BYTES:
        raise ValueError("Invalid image size")
    with Image.open(io.BytesIO(data)) as src:
        if src.format not in {"JPEG", "PNG", "WEBP"}:
            raise ValueError("Unsupported image")
        return cv.cvtColor(np.asarray(ImageOps.exif_transpose(src).convert("RGB")), cv.COLOR_RGB2BGR)

def auto_grid(screenshot):
    h,w=screenshot.shape[:2]
    if min(h,w)<250 or max(h,w)>18000:
        raise ValueError('Unsupported screenshot dimensions')
    # Bounded geometry image; crops are taken from the original.
    scale=min(1.,1600/max(h,w))
    s=cv.resize(screenshot,(round(w*scale),round(h*scale)),interpolation=cv.INTER_AREA) if scale<1 else screenshot
    sh,sw=s.shape[:2]
    k=max(4,round(min(sh,sw)*.015))
    corners=np.concatenate((s[:k,:k].reshape(-1,3),s[:k,-k:].reshape(-1,3)))
    bg=np.median(corners,axis=0)
    if np.mean(np.max(np.abs(corners.astype('float32')-bg),axis=1)<18)<.8:
        raise ValueError('Cannot identify screenshot background; use manual layout')
    fg=np.max(np.abs(s.astype('float32')-bg),axis=2)>22
    rr=np.flatnonzero(fg.mean(axis=1)>.48)
    if not len(rr): raise ValueError('No grid band found')
    bands=np.split(rr,np.where(np.diff(rr)>max(5,round(sh*.006)))[0]+1)
    band=max(bands,key=len)
    t,b=int(band[0]),int(band[-1])+1
    xs=np.flatnonzero(fg[t:b].mean(axis=0)>.35)
    if not len(xs): raise ValueError('No grid width found')
    l,r=int(xs[0]),int(xs[-1])+1
    width=r-l
    if width<sw*.45 or b-t<sh*.18: raise ValueError('Grid band too small')
    g=cv.cvtColor(s[t:b,l:r],cv.COLOR_BGR2GRAY).astype('float32')
    vx=np.abs(np.diff(g,axis=1)).mean(axis=0)
    vy=np.abs(np.diff(g,axis=0)).mean(axis=1)
    def peak(signal,pos,tol):
        lo=max(0,round(pos)-tol); hi=min(len(signal),round(pos)+tol+1)
        if hi<=lo: return 0.
        return float(signal[lo:hi].max())
    options=[]
    for n in range(2,9):
        tw=width/n; pitch=tw*4/3
        if tw<48: continue
        tol=max(3,round(tw*.025))
        x_scores=[peak(vx,i*tw,tol) for i in range(1,n)]
        if min(x_scores)<max(15.,float(np.median(vx))*3): continue
        rows=min(20,int((b-t+pitch*.035)//pitch))
        if rows<2: continue
        y_scores=[peak(vy,i*pitch,max(4,round(pitch*.035))) for i in range(1,rows)]
        if min(y_scores)<max(15.,float(np.median(vy))*3): continue
        options.append((n,rows,tw,pitch))
    # A coarser harmonic of the same grid may also match. Prefer the
    # finest validated grid only if every competing count divides it.
    if options:
        finest=max(options,key=lambda o:o[0])
        if all(finest[0] % o[0] == 0 for o in options): options=[finest]
    if len(options)!=1: raise ValueError(f'Grid geometry ambiguous ({len(options)} candidates); use manual layout')
    n,rows,tw,pitch=options[0]
    boxes=[]
    for row in range(rows):
        for col in range(n):
            x0=round((l+col*tw)*w/sw); x1=round((l+(col+1)*tw)*w/sw)
            y0=round((t+row*pitch)*h/sh); y1=min(h,round((t+(row+1)*pitch)*h/sh))
            if (y1-y0)/(x1-x0)<1.27: raise ValueError('Incomplete grid row')
            boxes.append((x0,y0,x1,y1))
    return boxes,n,rows

def auto_patches(screenshot):
    boxes,n,rows=auto_grid(screenshot)
    patches=[]
    for x0,y0,x1,y1 in boxes:
        normalized=cv.resize(screenshot[y0:y1,x0:x1],(223,298),interpolation=cv.INTER_AREA)
        p=cv.resize(normalized[6:260,6:217],None,fx=.5,fy=.5,interpolation=cv.INTER_AREA)
        if float(p.std(axis=(0,1)).mean())<12: raise ValueError('Grid contains a blank or low-information tile')
        patches.append(p)
    print(f'Automatic grid: {n} columns x {rows} rows; {len(patches)} tiles',flush=True)
    return patches

def grid_patches(screenshot, top_pct=11.0, rows=4, layout="auto"):
    if layout == "auto":
        return auto_patches(screenshot)
    h, w = screenshot.shape[:2]
    if layout == "desktop_fireshot":
        # Calibrated only against the 1574 x 2480 capture of 2026-12-10.
        # Reject different dimensions rather than silently comparing wrong crops.
        if (w,h) != (1574,2480) or not 1 <= rows <= 4:
            raise ValueError("Desktop preset requires 1574 x 2480 screenshot and 1-4 rows")
        patches = []
        for row in range(rows):
            for col in range(4):
                x = 71 + 346 * col
                y = 635 + 461 * row
                tile = screenshot[y:y+461,x:x+346]
                if tile.shape[:2] != (461,346):
                    raise ValueError("Incomplete desktop tile")
                normalized = cv.resize(tile,(223,298),interpolation=cv.INTER_AREA)
                patch = cv.resize(normalized[6:260,6:217],None,fx=.5,fy=.5,interpolation=cv.INTER_AREA)
                if float(patch.std(axis=(0,1)).mean()) < 12:
                    raise ValueError("Desktop grid contains a blank or low-information tile")
                patches.append(patch)
        print(f"Desktop preset: {len(patches)} tiles extracted",flush=True)
        return patches
    if layout != "mobile":
        raise ValueError("Unknown grid layout")
    if h / w < 1.25 or not 0 <= top_pct <= 70 or not 1 <= rows <= 8:
        raise ValueError("Invalid screenshot geometry")
    s = cv.resize(screenshot, (670, round(h * 670 / w)), interpolation=cv.INTER_AREA)
    top = round(s.shape[0] * top_pct / 100)
    patches = []
    for r in range(rows):
        y = top + r * 298
        if y + 260 > s.shape[0]:
            raise ValueError("Requested grid rows extend beyond screenshot")
        for x in (0, 224, 448):
            patch = s[y+6:y+260, x+6:x+217]
            p = cv.resize(patch, None, fx=.5, fy=.5, interpolation=cv.INTER_AREA)
            if float(p.std(axis=(0,1)).mean()) < 12:
                raise ValueError("Grid contains a blank or low-information tile")
            patches.append(p)
    return patches

def score_image(im, patches):
    h, w = im.shape[:2]
    results = [-1.0] * len(patches)
    for factor in (.95, 1, 1.025, 1.05, 1.1, 1.2, 1.35):
        scale = max(223 / w, 298 / h) * factor * .5
        if max(h,w) * scale > 4000:
            continue
        a = cv.resize(im, None, fx=scale, fy=scale, interpolation=cv.INTER_AREA)
        for i,p in enumerate(patches):
            if a.shape[0] < p.shape[0] or a.shape[1] < p.shape[1]:
                continue
            v = float(cv.minMaxLoc(cv.matchTemplate(a,p,cv.TM_CCOEFF_NORMED))[1])
            results[i] = max(results[i], v)
    return results

def detail_metrics(im, reference):
    # Align an unmodified original to the higher-resolution screenshot crop.
    # Raw color residual distinguishes edits that normalized correlation cannot.
    h,w=im.shape[:2]
    ph,pw=reference.shape[:2]
    ref=cv.GaussianBlur(reference,(3,3),.6).astype(np.float32)
    rg=cv.cvtColor(ref,cv.COLOR_BGR2GRAY)
    def edges(g):
        return cv.magnitude(cv.Sobel(g,cv.CV_32F,1,0,ksize=3),
                            cv.Sobel(g,cv.CV_32F,0,1,ksize=3))
    re=edges(rg)[3:-3,3:-3]
    best=None
    base=max(223/w,298/h)
    if max(h,w)*base*1.37>2200:
        return None
    # Fine scale search; translation is optimized by template matching.
    for factor in np.arange(.94,1.371,.01):
        scale=base*factor
        a=cv.resize(im,None,fx=scale,fy=scale,interpolation=cv.INTER_AREA if scale<1 else cv.INTER_LINEAR)
        if a.shape[0]<ph or a.shape[1]<pw: continue
        _,corr,_,(x,y)=cv.minMaxLoc(cv.matchTemplate(a,reference,cv.TM_CCOEFF_NORMED))
        if not np.isfinite(corr) or corr<.92: continue
        matched=cv.GaussianBlur(a[y:y+ph,x:x+pw],(3,3),.6).astype(np.float32)
        mae=float(np.abs(matched[3:-3,3:-3]-ref[3:-3,3:-3]).mean())
        me=edges(cv.cvtColor(matched,cv.COLOR_BGR2GRAY))[3:-3,3:-3]
        if re.std()<1 or me.std()<1: continue
        edge=float(cv.matchTemplate(me,re,cv.TM_CCOEFF_NORMED)[0,0])
        if not np.isfinite(edge): continue
        result=(mae,float(corr),edge)
        if best is None or result[0]<best[0]: best=result
    return best

def resolve_ambiguous(ranked, reference, loader):
    # Keep the original threshold. Only a second, stricter decision may
    # promote an ambiguous slot. Never choose based on a tiny score difference.
    if len(ranked)<2 or ranked[0][0]<.985:
        return None
    contenders=[(s,k) for s,k in ranked if ranked[0][0]-s<.03]
    if len(contenders)<2 or len(contenders)>5:
        return None
    results=[]
    for primary,key in contenders:
        metrics=detail_metrics(decode(loader(key)),reference)
        if metrics is None: return None
        results.append((metrics,key,primary))
    results.sort(key=lambda x:x[0][0])
    (error,corr,edge),key,primary=results[0]
    rival_error=results[1][0][0]
    # Both stages must agree on the winner. Reject identical or nearly
    # identical edits unless the raw residual is decisively better.
    if (key!=ranked[0][1] or primary<.985 or corr<.985 or edge<.85
            or error>8 or rival_error-error<2 or error>.70*rival_error):
        print(f"Detail review retained: best error {error:.2f}; rival {rival_error:.2f}",flush=True)
        return None
    print(f"Detail review resolved: best error {error:.2f}; rival {rival_error:.2f}; edge {edge:.3f}",flush=True)
    return key,dict(detail_mae=round(error,3),detail_rival_mae=round(rival_error,3),detail_correlation=round(corr,4),detail_edge=round(edge,4))

def detail_self_test():
    rng=np.random.default_rng(1234)
    a=rng.integers(0,225,(298,223,3),dtype=np.uint8)
    a=cv.GaussianBlur(a,(7,7),1.4)
    b=np.clip(a.astype(np.int16)+20,0,255).astype(np.uint8)
    def encode(im):
        ok,buf=cv.imencode(".png",im)
        assert ok
        return buf.tobytes()
    data={"a":encode(a),"b":encode(b),"same":encode(a)}
    ref=a[6:260,6:217].copy()
    assert resolve_ambiguous([(.999,"a"),(.998,"b")],ref,data.__getitem__)[0]=="a"
    assert resolve_ambiguous([(.999,"a"),(.998,"same")],ref,data.__getitem__) is None
    assert resolve_ambiguous([(.999,"b"),(.998,"a")],ref,data.__getitem__) is None
    print("Detail resolver synthetic safety checks passed",flush=True)

def rank_patches(patches, candidates, label):
    best = [[] for _ in patches]
    count = 0
    for key, data in candidates:
        scores = score_image(decode(data), patches)
        count += 1
        for i, score in enumerate(scores):
            best[i].append((score,key))
            best[i].sort(reverse=True)
            del best[i][6:]
        if count % 25 == 0:
            print(f"{label}: {count} images compared", flush=True)
    print(f"{label}: finished comparing {count} images", flush=True)
    return best, count

RECENT_MASTER_LIMIT=50

def recent_confident(ranked):
    return len(ranked)>=2 and ranked[0][0]>=.99 and ranked[0][0]-ranked[1][0]>=.05

def rank_master(patches,candidates,limit=RECENT_MASTER_LIMIT,ranker=rank_patches,verify=None):
    """Try recent originals first, expand only if a slot is not decisive.
    Candidates must be in descending modification order. Never discard the
    first pass when expanding, and never download an original twice to rank it.
    """
    from itertools import islice
    stream=iter(candidates)
    if limit==0:
        best,n=ranker(patches,stream,"Master archive (complete)")
        return best,n,"complete"
    first,n=ranker(patches,islice(stream,limit),"Master archive (recent)")
    if n<limit:
        return first,n,"complete"
    if first and all(recent_confident(x) for x in first) and (verify is None or verify(first)):
        print(f"Recent search sufficient: {n} originals; older archive not scanned",flush=True)
        return first,n,"recent"
    print("Recent search inconclusive; expanding to older originals",flush=True)
    rest,m=ranker(patches,stream,"Master archive (older)")
    combined=[sorted(a+b,reverse=True)[:6] for a,b in zip(first,rest)]
    return combined,n+m,"complete"

def recent_self_test():
    def fake_rank(patches,items,label):
        rows=list(items)
        return [sorted(rows,reverse=True)[:6] for _ in patches],len(rows)
    records=[(.999,"recent"),(.70,"other"),(.30,"older"),(.20,"oldest")]
    ranked,n,scope=rank_master([None],iter(records),2,fake_rank)
    assert n==2 and scope=="recent" and ranked[0][0][1]=="recent"
    ranked,n,scope=rank_master([None],iter(records),2,fake_rank,lambda _:False)
    assert n==4 and scope=="complete"
    records=[(.999,"recent"),(.980,"similar"),(.998,"older"),(.20,"oldest")]
    ranked,n,scope=rank_master([None],iter(records),2,fake_rank)
    assert n==4 and scope=="complete" and ranked[0][1][1]=="older"
    ranked,n,scope=rank_master([None],iter(records),0,fake_rank)
    assert n==4 and scope=="complete"
    print("Recent-first search and full fallback tests passed",flush=True)

def classify(ranked, slot, source):
    s = ranked[0][0] if ranked else -1.0
    runner = ranked[1][0] if len(ranked)>1 else -1.0
    status = "candidate" if s >= .95 and s-runner >= .03 else "review" if s >= .95 else "no_match"
    return dict(slot=slot,score=round(s,4),runner_up=round(runner,4),status=status,source=source)

def evaluate(screenshot, candidates, top_pct, rows, layout='auto'):
    patches = grid_patches(screenshot, top_pct, rows, layout)
    best, count = rank_patches(patches, candidates, "Master archive")
    if not count:
        raise ValueError("Empty candidate archive")
    report = [classify(ranked,i+1,"master") for i, ranked in enumerate(best)]
    return {"images_scanned":count,"site_images_scanned":0,"tiles":report,"mode":"diagnostic_only"}

def site_candidates():
    root=Path(__file__).resolve().parent
    archive=json.loads((root/"archive.json").read_text())
    for record in archive:
        ident=str(record["id"])
        if not re.fullmatch(r"[0-9]{5,30}",ident):
            raise ValueError("Invalid site archive ID")
        rel=f"photographs/full/{ident}.jpg"
        if record["full"] != rel:
            raise ValueError("Unexpected site archive path")
        yield ident,(root/rel).read_bytes()

def evaluate_site_first(screenshot, candidates, top_pct, rows, layout='auto', selected=None, loader=None, master_limit=RECENT_MASTER_LIMIT, review_positions=None):
    patches=grid_patches(screenshot, top_pct, rows, layout)
    site_rank, site_count=rank_patches(patches,site_candidates(),"Published site")
    report={}
    pending=[]
    for i, ranked in enumerate(site_rank):
        item=classify(ranked,i+1,"site")
        # More conservative threshold for skipping a private-archive search.
        if item["score"] >= .97 and item["score"]-item["runner_up"] >= .03:
            item["status"]="already_on_site_candidate"
            report[i]=item
        else:
            pending.append(i)
    print(f"Site pre-check: {len(report)} likely already on site; {len(pending)} need master comparison",flush=True)
    count=0
    scope="not_needed"
    if pending:
        detail_boxes=auto_grid(screenshot)[0] if layout=="auto" and loader is not None else None
        def verify_recent(ranks):
            if detail_boxes is None: return False
            for i,ranked in zip(pending,ranks):
                x0,y0,x1,y1=detail_boxes[i]
                ref=cv.resize(screenshot[y0:y1,x0:x1],(223,298),interpolation=cv.INTER_AREA)[6:260,6:217]
                metrics=detail_metrics(decode(loader(ranked[0][1])),ref)
                if metrics is None: return False
                error,corr,edge=metrics
                if error>8 or corr<.985 or edge<.85: return False
            return True
        master_rank,count,scope=rank_master([patches[i] for i in pending],candidates,master_limit,verify=verify_recent)
        if not count:
            raise ValueError("Empty candidate archive")
        for i, ranked in zip(pending,master_rank):
            item=report[i]=classify(ranked,i+1,"master")
            site_score=site_rank[i][0][0] if site_rank[i] else -1.0
            resolved=None
            if item["status"]=="review" and detail_boxes is not None and site_score<.95:
                x0,y0,x1,y1=detail_boxes[i]
                reference=cv.resize(screenshot[y0:y1,x0:x1],(223,298),interpolation=cv.INTER_AREA)[6:260,6:217]
                resolved=resolve_ambiguous(ranked,reference,loader)
                if resolved:
                    key,metrics=resolved
                    item.update(metrics,status="candidate_resolved",source="master_detail")
            if item["status"]=="review" and review_positions is not None:
                # Positions refer only to the private ordered listing, never raw IDs
                # or image fingerprints. Resolve them using the owner's Drive access.
                item["review_options"]=[dict(position=review_positions[key],score=round(s,4)) for s,key in ranked if ranked[0][0]-s<.03]
                print(f"Manual review slot {i+1}: {item['review_options']}",flush=True)
            if selected is not None and site_score<.95:
                if resolved:
                    selected.append((i+1,resolved[0]))
                elif item["status"]=="candidate" and len(ranked)>=2 and ranked[0][0]>=.98 and ranked[0][0]-ranked[1][0]>=.03:
                    selected.append((i+1,ranked[0][1]))
    return {"images_scanned":count,"site_images_scanned":site_count,"master_scope":scope,"tiles":[report[i] for i in range(len(patches))],"mode":"diagnostic_only"}

def drive_run(top_pct, rows, full_scan=False, layout='auto', publish=False, master_limit=RECENT_MASTER_LIMIT):
    from google.oauth2 import service_account
    from google.auth.transport.requests import AuthorizedSession
    info=json.loads(os.environ["FDR_DRIVE_CREDENTIALS"])
    if info.get("type")!="service_account" or info.get("token_uri")!="https://oauth2.googleapis.com/token":
        raise ValueError("Invalid service account")
    cred=service_account.Credentials.from_service_account_info(info,scopes=["https://www.googleapis.com/auth/drive.readonly"])
    api="https://www.googleapis.com/drive/v3/files"
    with AuthorizedSession(cred) as session:
        def get(url, **kwargs):
            response=session.get(url, timeout=50, allow_redirects=False, **kwargs)
            if response.status_code!=200:
                status=response.status_code
                response.close()
                raise RuntimeError(f"Drive HTTP {status}: verify folder sharing and credentials")
            return response
        def listing(folder, label):
            if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", folder):
                raise ValueError(f"Missing or invalid {label} folder secret")
            with get(api+"/"+folder,params={"fields":"mimeType,trashed,capabilities(canListChildren)","supportsAllDrives":"true"}) as r:
                meta=r.json()
            if meta.get("mimeType")!="application/vnd.google-apps.folder" or meta.get("trashed") or not meta.get("capabilities",{}).get("canListChildren"):
                raise ValueError(f"{label} folder inaccessible")
            result=[]
            token=None
            while True:
                params={"q":f"'{folder}' in parents and trashed = false","fields":"nextPageToken,incompleteSearch,files(id,mimeType,size,modifiedTime,md5Checksum,capabilities(canDownload))","orderBy":"modifiedTime desc","pageSize":100,"supportsAllDrives":"true","includeItemsFromAllDrives":"true"}
                if token: params["pageToken"]=token
                with get(api,params=params) as r: data=r.json()
                if data.get("incompleteSearch"): raise RuntimeError("Incomplete folder listing")
                result.extend(data.get("files",[]))
                if len(result)>MAX_FILES: raise RuntimeError("Archive exceeds diagnostic limit")
                token=data.get("nextPageToken")
                if not token: break
            print(f"{label}: {len(result)} items")
            return [x for x in result if x.get("mimeType") in TYPES]
        def download(f):
            size=int(f.get("size",0))
            if not f.get("capabilities",{}).get("canDownload") or not 0<size<=MAX_BYTES:
                raise ValueError("Unavailable or oversized image")
            ident=f["id"]
            if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}",ident): raise ValueError("Invalid file ID")
            data=bytearray()
            with get(api+"/"+ident,params={"alt":"media","supportsAllDrives":"true"},stream=True) as r:
                for chunk in r.iter_content(65536):
                    data.extend(chunk)
                    if len(data)>MAX_BYTES: raise ValueError("Image too large")
            if len(data)!=size: raise ValueError("Incomplete image")
            if f.get("md5Checksum"):
                import hashlib
                if hashlib.md5(data).hexdigest()!=f["md5Checksum"]: raise ValueError("Image changed during scan")
            return bytes(data)
        screens=listing(os.environ.get("FDR_SCREENSHOTS_FOLDER_ID","").strip(),"Screenshots")
        master=listing(os.environ.get("FDR_MASTER_FOLDER_ID","").strip(),"Master archive")
        # Stable private review order, including deterministic ties.
        master.sort(key=lambda f:(f.get("modifiedTime",""),f["id"]),reverse=True)
        if not screens: raise ValueError("No screenshots found")
        screen=decode(download(screens[0]))
        candidates=((f["id"],download(f)) for f in master)
        if full_scan:
            return evaluate(screen,candidates,top_pct,rows,layout)
        selected=[]
        by_id={f['id']:f for f in master}
        positions={f["id"]:i+1 for i,f in enumerate(master)}
        report=evaluate_site_first(screen,candidates,top_pct,rows,layout,selected if publish else None,lambda key:download(by_id[key]),master_limit,positions)
        if any(t.get("review_options") for t in report["tiles"]):
            import hashlib
            # Aggregate checksum only, to detect a changed listing before manual review.
            report["review_order_checksum"]=hashlib.sha256("\n".join(f["id"] for f in master).encode()).hexdigest()
            report["review_master_count"]=len(master)
        if publish:
            from sync_drive import plan, stable_id, MAX_NEW
            if len(selected)>MAX_NEW:
                raise ValueError("Too many new visual matches; manual review required")
            if len({key for _,key in selected})!=len(selected):
                raise ValueError("One original matched multiple tiles; manual review required")
            import hashlib
            from datetime import datetime, timezone
            by_id={f["id"]:f for f in master}
            entries=[]
            patches=grid_patches(screen,top_pct,rows,layout)
            for slot,key in sorted(selected,reverse=True):
                f=by_id[key]
                data=download(f)
                if not f.get("md5Checksum") or hashlib.md5(data).hexdigest()!=f["md5Checksum"]:
                    raise ValueError("Selected original changed or checksum unavailable")
                if score_image(decode(data),[patches[slot-1]])[0]<.98:
                    raise ValueError("Selected original failed repeat verification")
                entries.append((data,datetime.now(timezone.utc).isoformat()))
                print(f"Approved grid slot {slot}; archive ID {stable_id(data)}; source fingerprint {hashlib.sha256(key.encode()).hexdigest()}",flush=True)
            report["imported"]=plan(entries,apply=True) if entries else 0
            report["mode"]="visual_archive_import"
            report["approved_slots"]=[slot for slot,_ in selected]
            print(f"Visual import: {report['imported']} new archive entries; ambiguous tiles not imported",flush=True)
        return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--top-pct",type=float,default=11.0)
    p.add_argument("--rows",type=int,default=4)
    p.add_argument("--local-screen",type=Path)
    p.add_argument("--local-dir",type=Path)
    p.add_argument("--full-scan",action="store_true")
    p.add_argument("--full-master",action="store_true",help="Search the complete master after the site pre-check")
    p.add_argument("--publish",action="store_true")
    p.add_argument("--self-test",action="store_true")
    p.add_argument("--layout",choices=["auto","mobile","desktop_fireshot"],default="auto")
    a=p.parse_args()
    if a.self_test:
        detail_self_test()
        recent_self_test()
        return
    if a.publish:
        detail_self_test()
        recent_self_test()
    if a.publish and (a.full_scan or a.local_screen or a.local_dir or a.layout!="auto" or os.environ.get("FDR_ALLOW_VISUAL_IMPORT")!="1"):
        p.error("Publishing is restricted to the archive workflow, automatic grid and site-first scan")
    if a.local_screen and a.local_dir:
        candidates=((f.name,f.read_bytes()) for f in sorted(a.local_dir.iterdir()) if f.suffix.lower() in (".jpg",".jpeg",".png",".webp"))
        result=evaluate(decode(a.local_screen.read_bytes()),candidates,a.top_pct,a.rows,a.layout)
    else:
        result=drive_run(a.top_pct,a.rows,a.full_scan,a.layout,a.publish,0 if a.full_master else RECENT_MASTER_LIMIT)
    print(json.dumps(result,indent=2))
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as out:
            out.write("## FDR Visual Match — "+result["mode"]+"\n\n")
            out.write(f"Master images scanned: {result['images_scanned']}; site images scanned: {result['site_images_scanned']}\n\n")
            out.write("| Grid slot | Best score | Runner-up | Status | Source |\n|---:|---:|---:|---|---|\n")
            for t in result["tiles"]:
                out.write(f"| {t['slot']} | {t['score']:.4f} | {t['runner_up']:.4f} | {t['status']} | {t['source']} |\n")
            out.write("\nMaster search scope: "+result.get("master_scope","complete")+"\n")
            for t in result["tiles"]:
                if t.get("review_options"):
                    out.write(f"\nManual review slot {t['slot']}: "+", ".join(f"position {o['position']} ({o['score']:.4f})" for o in t["review_options"])+"\n")
            if result.get("review_order_checksum"):
                out.write(f"\nPrivate listing verification: {result['review_master_count']} images; checksum {result['review_order_checksum']}\n")
            out.write("\nScores are correlations, not probabilities. Drive remains unchanged.\n")
            if a.publish: out.write(f"\nNew archive entries: {result['imported']}; deployment pending.\n")

if __name__=="__main__":
    main()
