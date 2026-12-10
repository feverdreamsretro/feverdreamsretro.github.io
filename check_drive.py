"""Read-only pilot for the private FDR Drive publishing queue."""
import io, json, os, re
from pathlib import Path
from PIL import Image, ImageOps
from google.oauth2 import service_account
from google.auth.transport.requests import AuthorizedSession

API = "https://www.googleapis.com/drive/v3/files"
SCOPE = "https://www.googleapis.com/auth/drive.readonly"
MAX_BYTES = 30_000_000
Image.MAX_IMAGE_PIXELS = 60_000_000
TYPES = {"image/jpeg", "image/png", "image/webp"}

def inspect_image(data):
    if not data or len(data) > MAX_BYTES:
        raise ValueError("Invalid image size")
    with Image.open(io.BytesIO(data)) as image:
        if image.format not in {"JPEG", "PNG", "WEBP"}:
            raise ValueError("Unsupported image format")
        image = ImageOps.exif_transpose(image)
        image.load()
        return image.size

def check():
    folder = os.environ.get("FDR_DRIVE_FOLDER_ID", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", folder):
        raise ValueError("Missing or invalid FDR_DRIVE_FOLDER_ID")
    raw = os.environ.get("FDR_DRIVE_CREDENTIALS", "")
    if not raw:
        raise ValueError("Missing FDR_DRIVE_CREDENTIALS")
    info = json.loads(raw)
    if info.get("type") != "service_account" or info.get("token_uri") != "https://oauth2.googleapis.com/token":
        raise ValueError("Invalid service-account credentials")
    credentials = service_account.Credentials.from_service_account_info(info, scopes=[SCOPE])
    with AuthorizedSession(credentials) as session:
        def get(url, **kwargs):
            response = session.get(url, timeout=40, allow_redirects=False, **kwargs)
            if response.status_code != 200:
                response.close()
                raise RuntimeError("Drive API returned HTTP " + str(response.status_code))
            return response
        with get(API + "/" + folder, params={"fields":"id,mimeType,trashed,capabilities(canListChildren)", "supportsAllDrives":"true"}) as resp:
            meta = resp.json()
        if meta.get("mimeType") != "application/vnd.google-apps.folder" or meta.get("trashed") or not meta.get("capabilities", {}).get("canListChildren"):
            raise ValueError("Queue folder is unavailable")
        entries, page = [], None
        for _ in range(100):
            params = {"q": "'" + folder + "' in parents and trashed = false", "fields":"nextPageToken,incompleteSearch,files(id,mimeType,size,capabilities(canDownload))", "pageSize":100, "supportsAllDrives":"true", "includeItemsFromAllDrives":"true"}
            if page:
                params["pageToken"] = page
            with get(API, params=params) as resp:
                result = resp.json()
            if result.get("incompleteSearch"):
                raise RuntimeError("Incomplete folder listing")
            entries.extend(result.get("files", []))
            page = result.get("nextPageToken")
            if not page:
                break
        else:
            raise RuntimeError("Queue pagination exceeded limit")
        eligible = [f for f in entries if f.get("mimeType") in TYPES and f.get("capabilities",{}).get("canDownload") and 0 < int(f.get("size",0)) <= MAX_BYTES]
        print(f"Drive queue access OK. Items: {len(entries)}; supported downloadable images: {len(eligible)}.")
        if not eligible:
            print("No sample image available. Connection verified; download test pending.")
            return
        ident = eligible[0]["id"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{10,200}", ident):
            raise ValueError("Invalid image ID")
        data = bytearray()
        with get(API + "/" + ident, params={"alt":"media","supportsAllDrives":"true"}, stream=True) as resp:
            for block in resp.iter_content(65536):
                data.extend(block)
                if len(data) > MAX_BYTES:
                    raise ValueError("Image exceeds safety limit")
        w,h = inspect_image(data)
        print(f"Sample image decoded successfully: {w}x{h}. No file published or changed.")

if __name__ == "__main__":
    import sys
    if "--self-test" in sys.argv:
        buf = io.BytesIO()
        Image.new("RGB",(1600,900)).save(buf,format="JPEG")
        assert inspect_image(buf.getvalue()) == (1600,900)
        print("Offline image test passed.")
    else:
        try:
            check()
        except Exception as exc:
            # Do not reveal account credentials, private filenames, file IDs or response bodies.
            print("Drive check failed:", type(exc).__name__)
            sys.exit(1)
