#!/usr/bin/env python3
"""Upload rendered IPO files into an IPO's Drive folder, for Claude Code cloud runs.

Why this exists: in a scheduled cloud run, the Google Drive connector can create
folders, Sheets and small text files, but large binary files (the post and story
PNGs and the note PDF) can't travel through a tool call. This script uploads them
straight to the Drive API instead.

  python3 scripts/drive_upload.py check                    # test the credentials, print the account
  python3 scripts/drive_upload.py upload <folder_id> FILE [FILE ...]
  python3 scripts/drive_upload.py mkdir <parent_id> "<Folder name>"   # optional; the connector can do this too

Rules it keeps:
  * Never overwrites or deletes. If a file of the same name is already in the
    folder, that file is skipped and the run exits 4, so a new version number is needed.
  * Never changes sharing. Files inherit the folder's access, nothing more.

Credentials (environment variables of the cloud environment; see docs/SETUP.md):
  GOOGLE_OAUTH_CLIENT_ID, GOOGLE_OAUTH_CLIENT_SECRET, GOOGLE_OAUTH_REFRESH_TOKEN
     -> acts as the Google account that made the refresh token (files owned by that account)
  or GOOGLE_SERVICE_ACCOUNT_JSON (the key file's JSON text)
     -> acts as the service account; the IPO folder must be shared with it first.

Prints one JSON object: {"uploaded": [{"name", "id", "link"}], "skipped": [...]}.
"""
import json
import mimetypes
import os
import sys
from pathlib import Path

SCOPES = ["https://www.googleapis.com/auth/drive"]


def creds():
    try:
        from google.oauth2.credentials import Credentials
        from google.oauth2 import service_account
    except ImportError:
        sys.exit("Missing packages: pip install google-api-python-client google-auth")
    cid, csec, rtok = (os.environ.get(k) for k in
                       ("GOOGLE_OAUTH_CLIENT_ID", "GOOGLE_OAUTH_CLIENT_SECRET", "GOOGLE_OAUTH_REFRESH_TOKEN"))
    if cid and csec and rtok:
        return Credentials(None, refresh_token=rtok, client_id=cid, client_secret=csec,
                           token_uri="https://oauth2.googleapis.com/token", scopes=SCOPES)
    sa = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if sa:
        return service_account.Credentials.from_service_account_info(json.loads(sa), scopes=SCOPES)
    sys.exit("No Google credentials in the environment (see docs/SETUP.md). Nothing uploaded.")


def service():
    from googleapiclient.discovery import build
    return build("drive", "v3", credentials=creds(), cache_discovery=False)


def existing_names(drv, folder_id):
    names, token = set(), None
    while True:
        res = drv.files().list(q=f"'{folder_id}' in parents and trashed = false",
                               fields="nextPageToken, files(name)", pageSize=200, pageToken=token,
                               supportsAllDrives=True, includeItemsFromAllDrives=True).execute()
        names |= {f["name"] for f in res.get("files", [])}
        token = res.get("nextPageToken")
        if not token:
            return names


def upload(folder_id, paths):
    from googleapiclient.http import MediaFileUpload
    drv = service()
    have = existing_names(drv, folder_id)
    out = {"uploaded": [], "skipped": []}
    for p in map(Path, paths):
        if not p.is_file():
            out["skipped"].append({"name": p.name, "why": "not a file"})
            continue
        if p.name in have:
            out["skipped"].append({"name": p.name, "why": "already in the folder; use the next version"})
            continue
        mime = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        meta = {"name": p.name, "parents": [folder_id]}
        f = drv.files().create(body=meta, media_body=MediaFileUpload(str(p), mimetype=mime, resumable=True),
                               fields="id, name, webViewLink", supportsAllDrives=True).execute()
        out["uploaded"].append({"name": f["name"], "id": f["id"], "link": f["webViewLink"]})
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 4 if out["skipped"] else 0


def mkdir(parent_id, name):
    drv = service()
    q = (f"'{parent_id}' in parents and trashed = false and "
         f"mimeType = 'application/vnd.google-apps.folder' and name = '{name.replace(chr(39), chr(92) + chr(39))}'")
    hit = drv.files().list(q=q, fields="files(id, name, webViewLink)", supportsAllDrives=True,
                           includeItemsFromAllDrives=True).execute().get("files", [])
    if hit:
        print(json.dumps({"existing": hit[0]}, ensure_ascii=False))
        return 0
    f = drv.files().create(body={"name": name, "parents": [parent_id],
                                 "mimeType": "application/vnd.google-apps.folder"},
                           fields="id, name, webViewLink", supportsAllDrives=True).execute()
    print(json.dumps({"created": f}, ensure_ascii=False))
    return 0


def check():
    about = service().about().get(fields="user(emailAddress, displayName)").execute()
    print(json.dumps(about["user"], ensure_ascii=False))
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["check"]:
        sys.exit(check())
    if a[:1] == ["upload"] and len(a) >= 3:
        sys.exit(upload(a[1], a[2:]))
    if a[:1] == ["mkdir"] and len(a) == 3:
        sys.exit(mkdir(a[1], a[2]))
    print(__doc__)
    sys.exit(1)
