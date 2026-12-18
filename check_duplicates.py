"""Read-only FDR photo audit. Only --report with NOTIFY=true may open an issue."""
import argparse
import hashlib
import itertools
import json
import os
from pathlib import Path
import re
from urllib.request import Request, urlopen

import cv2 as cv
import numpy as np

RESULT = Path(os.getenv("RUNNER_TEMP", ".")) / "fdr-pairs.json"
MARKER = re.compile(r"<!-- fdr-pair:([0-9a-f]{64}) -->")
LIMIT = 10


def bits(array):
    return int.from_bytes(np.packbits(array).tobytes(), "big")


def fingerprint(image):
    small = cv.resize(image, (32, 32), interpolation=cv.INTER_AREA)
    freq = cv.dct(small.astype(np.float32))[:8, :8].ravel()[1:]
    grid = cv.resize(image, (9, 8), interpolation=cv.INTER_AREA)
    return bits(freq > np.median(freq)), bits(grid[:, 1:] > grid[:, :-1]), small


def correlation(a, b):
    a, b = a.astype(np.float32), b.astype(np.float32)
    a -= a.mean()
    b -= b.mean()
    return float((a*b).sum() / max(1., np.sqrt((a*a).sum() * (b*b).sum())))


def global_match(a, b):
    p = (a[0] ^ b[0]).bit_count()
    d = (a[1] ^ b[1]).bit_count()
    if min(p, d) > 8 and (p > 13 or d > 13):
        return False
    return correlation(a[2], b[2]) >= .94 and (p <= 6 or d <= 6 or p+d <= 20)


def local_candidates(features):
    # Look up distinctive points across the archive once. Avoid running a
    # separate SIFT comparison on every unrelated pair of photographs.
    active = [i for i, (_, desc) in enumerate(features) if desc is not None and len(desc) >= 8]
    if len(active) < 2:
        return set()
    matcher = cv.FlannBasedMatcher(dict(algorithm=1, trees=4), dict(checks=48))
    matcher.add([features[i][1] for i in active])
    matcher.train()
    pairs = set()
    for i in active:
        votes = {}
        for group in matcher.knnMatch(features[i][1], k=5):
            for m in group:
                j = active[m.imgIdx]
                if i != j and m.distance < 235:
                    votes.setdefault(j, set()).add(m.queryIdx)
        pairs.update(tuple(sorted((i, j))) for j, v in votes.items() if len(v) >= 7)
    return pairs


def aligned_match(a, b, fa, fb):
    # A shared building, border or caption is insufficient. Require several
    # consistent landmarks plus matching tones and detail over a large region.
    matches = cv.BFMatcher().knnMatch(fa[1], fb[1], k=2)
    good = [m for m, n in matches if m.distance < .76*n.distance]
    if len(good) < 8:
        return False
    src = np.float32([fa[0][m.queryIdx] for m in good])
    dst = np.float32([fb[0][m.trainIdx] for m in good])
    transform, mask = cv.estimateAffinePartial2D(src, dst, ransacReprojThreshold=3)
    if transform is None or mask.sum() < max(8, .55*len(good)):
        return False
    scale2 = float(np.linalg.det(transform[:, :2]))
    if scale2 <= 0:
        return False
    size = (b.shape[1], b.shape[0])
    overlap = cv.warpAffine(np.ones_like(a), transform, size)
    valid = cv.erode(overlap, np.ones((7, 7), np.uint8)).astype(bool)
    if valid.sum() < .40*max(b.size, a.size*scale2):
        return False
    warped = cv.warpAffine(a, transform, size)
    if correlation(warped[valid], b[valid]) < .90:
        return False
    def detail(x):
        x = x.astype(np.float32)
        return (x - cv.GaussianBlur(x, (0, 0), 2))[valid]
    return correlation(detail(warped), detail(b)) > .60


def scan(records, root=Path(".")):
    cv.setNumThreads(1)
    cv.setRNGSeed(42)
    sift = cv.SIFT_create(nfeatures=180, contrastThreshold=.025)
    images, digests, prints, features = [], [], [], []
    for item in records:
        ident = str(item["id"])
        if (not re.fullmatch("[0-9]+", ident) or type(item["code"]) is not int
                or item["full"] != f"photographs/full/{ident}.jpg"
                or item["thumb"] != f"photographs/thumbnails/{ident}.jpg"):
            raise ValueError("Unexpected archive entry")
        data = (root/item["full"]).read_bytes()
        digests.append(hashlib.sha256(data).hexdigest())
        img = cv.imdecode(np.frombuffer(data, np.uint8), cv.IMREAD_GRAYSCALE)
        if img is None or not (root/item["thumb"]).is_file():
            raise ValueError(f"Invalid image or missing thumbnail for FDR {item['code']}")
        ratio = min(1., 480/max(img.shape))
        img = cv.resize(img, None, fx=ratio, fy=ratio, interpolation=cv.INTER_AREA)
        images.append(img)
        prints.append(fingerprint(img))
        points, desc = sift.detectAndCompute(img, None)
        features.append(([p.pt for p in points], desc))
    candidates = local_candidates(features)
    found = []
    for i, j in itertools.combinations(range(len(records)), 2):
        if digests[i] == digests[j]:
            reason = "Arquivos idênticos"
        elif global_match(prints[i], prints[j]):
            reason = "Composição muito semelhante"
        elif (i, j) in candidates and aligned_match(images[i], images[j], features[i], features[j]):
            reason = "Detalhes coincidentes após alinhar as imagens"
        else:
            continue
        a, b = sorted((records[i], records[j]), key=lambda r: r["code"])
        key = hashlib.sha256("|".join(sorted([str(a["id"]), str(b["id"])])).encode()).hexdigest()
        pair = dict(key=key, reason=reason, codes=[a["code"], b["code"]])
        for field in ("full", "thumb"):
            pair[field] = [a[field], b[field]]
        found.append(pair)
        print(f"FDR {a['code']:04d} / FDR {b['code']:04d} | {reason}")
    n = len(records)
    print(f"{n} fotografias, {n*(n-1)//2} pares, {len(found)} para revisar.")
    return dict(count=n, pairs=found)


def api(path, payload=None):
    headers = {"Authorization": "Bearer " + os.environ["GH_TOKEN"],
               "Accept": "application/vnd.github+json", "User-Agent": "FDR-photo-audit"}
    data = None if payload is None else json.dumps(payload).encode()
    if data:
        headers["Content-Type"] = "application/json"
    req = Request("https://api.github.com/repos/" + os.environ["GITHUB_REPOSITORY"] + path,
                  data=data, headers=headers)
    with urlopen(req, timeout=45) as resp:
        return json.load(resp)


def previous():
    seen = set()
    for page in itertools.count(1):
        issues = api(f"/issues?state=all&per_page=100&page={page}")
        for issue in issues:
            if "pull_request" not in issue and issue["user"]["login"] == "github-actions[bot]":
                seen.update(MARKER.findall(issue.get("body") or ""))
        if len(issues) < 100:
            return seen


def table(pair, base):
    a, b = pair["codes"]
    cells = [f"[![FDR {c:04d}]({base}/{t})]({base}/{f})"
             for c, t, f in zip(pair["codes"], pair["thumb"], pair["full"])]
    return (f"### {pair['reason']}\n\n| FDR {a:04d} | FDR {b:04d} |\n"
            f"| --- | --- |\n| {cells[0]} | {cells[1]} |\n")


def report(result, notify):
    repo = os.environ["GITHUB_REPOSITORY"]
    base = f"https://raw.githubusercontent.com/{repo}/{os.environ['GITHUB_SHA']}"
    pairs, n = result["pairs"], result["count"]
    seen = previous()
    new = [p for p in pairs if p["key"] not in seen]
    summary = (f"## Fever Dreams Retro\n\n{n} fotografias conferidas em {n*(n-1)//2} pares. "
               f"Pares sinalizados: {len(pairs)}. Novos: {len(new)}.\n\n")
    if not notify:
        summary += "Somente relatório. Nenhuma Issue criada.\n\n"
    elif new:
        batch = new[:LIMIT]
        body = ("Abra as miniaturas para comparar as versões maiores. Nenhuma foto foi alterada. "
                "Após revisar, feche esta Issue. Os pares registrados aqui não serão avisados novamente.\n\n")
        for pair in batch:
            body += f"<!-- fdr-pair:{pair['key']} -->\n" + table(pair, base) + "\n"
        issue = api("/issues", {"title": f"FDR | Conferir possíveis repetições ({len(batch)})",
                                "body": body})
        summary += f"[Abrir comparação]({issue['html_url']})\n\n"
        if len(new) > LIMIT:
            summary += "Os demais pares serão comunicados nas próximas execuções.\n\n"
    print(summary)
    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
        out.write(summary)
        for pair in pairs[:100]:
            out.write(table(pair, base) + "\n")
        if len(pairs) > 100:
            out.write("A lista completa de códigos está no log da conferência.\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--report", action="store_true")
    if parser.parse_args().report:
        report(json.loads(RESULT.read_text()), os.getenv("NOTIFY") == "true")
    else:
        records = json.loads(Path("archive.json").read_text(encoding="utf-8"))
        if not records:
            raise ValueError("Empty archive")
        RESULT.write_text(json.dumps(scan(records)))
