"""Keep the private publication decision separate from the immutable archive."""
import html
import json
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent

def withdrawn(root=ROOT):
    result = json.loads((root / "withdrawn_ids.json").read_text(encoding="utf-8"))
    if not isinstance(result, list) or any(not isinstance(i, str) or not re.fullmatch(r"[0-9]{5,30}", i) for i in result):
        raise ValueError("Invalid withdrawal list")
    return set(result)

def active(archive, root=ROOT):
    blocked = withdrawn(root)
    return [w for w in archive if str(w["id"]) not in blocked]

def withdraw(ident, root=ROOT):
    if not re.fullmatch(r"[0-9]{5,30}", ident):
        raise ValueError("Invalid archive ID")
    archive = json.loads((root / "archive.json").read_text(encoding="utf-8"))
    if ident not in {str(w["id"]) for w in archive}:
        raise ValueError("Photograph not in archive")
    blocked = withdrawn(root)
    if ident in blocked:
        return
    if len(active(archive, root)) <= 1:
        raise ValueError("Cannot withdraw the last published photograph")
    blocked.add(ident)
    path = root / "withdrawn_ids.json"
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(sorted(blocked), indent=2) + "\n", encoding="utf-8")
    temp.replace(path)

def prepare_site(root=ROOT):
    archive = json.loads((root / "archive.json").read_text(encoding="utf-8"))
    visible = active(archive, root)
    if not visible:
        raise ValueError("No photographs to publish")
    site = root / "_site"
    site.mkdir(exist_ok=True)
    if (site / "photographs").exists():
        shutil.rmtree(site / "photographs")
    for w in visible:
        for kind, directory in (("full", "full"), ("thumb", "thumbnails")):
            path = f"photographs/{directory}/{w['id']}.jpg"
            if w[kind] != path:
                raise ValueError("Invalid image path")
            target = site / path
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(root / path, target)
    index = site / "index.html"
    page = index.read_text(encoding="utf-8")
    opening = re.search(r'<figure class="still"><a[^>]*data-work="([0-9]+)"[^>]*>.*?</figure>', page)
    if not opening:
        raise ValueError("Opening photograph not found")
    if opening.group(1) not in {str(w["id"]) for w in visible}:
        w = visible[0]
        code = str(w["code"]).zfill(3)
        ident = str(w["id"])
        alt = html.escape(w.get("alt") or "Photograph by Fever Dreams Retro", quote=True)
        replacement = f'<figure class="still"><a aria-label="View photograph FDR {code}" class="photo" data-scope="archive" data-work="{ident}" href="#work-{code}"><img alt="{alt}" decoding="async" height="{int(w["height"])}" loading="eager" src="{w["full"]}" width="{int(w["width"])}"/></a><figcaption><span>FDR / {code}</span></figcaption></figure>'
        page = page[:opening.start()] + replacement + page[opening.end():]
        index.write_text(page, encoding="utf-8")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--withdraw")
    parser.add_argument("--prepare-site", action="store_true")
    args = parser.parse_args()
    if args.withdraw is not None:
        withdraw(args.withdraw)
    elif args.prepare_site:
        prepare_site()
    else:
        parser.error("Select an action")
