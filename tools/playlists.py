"""Crea i omple llistes de reproducció del canal. Llegeix tools/playlists.json.
- Crea les llistes que falten (públiques).
- Cada episodi d'episodes/ va a la llista de tools/playlists.json, o si no hi surt, a la del seu episode.json.
- Si un episodi és en una altra llista gestionada, el treu d'allà. Vídeos que no són episodis: no els toca.
El vídeo es troba per la data de publicació (no pel títol, que pot haver canviat)."""
import json, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from hds import upload

cfg = json.loads((ROOT / "tools/playlists.json").read_text())
override = {slug: pl for pl, slugs in cfg["episodes"].items() for slug in slugs}
want = {}  # data YYYY-MM-DD -> llista
for f in sorted(ROOT.glob("episodes/*/episode.json")):
    ep = json.loads(f.read_text())
    slug = f.parent.name[11:]
    pl = override.get(slug, ep.get("playlist"))
    if pl and ep.get("publish_at"):
        want[ep["publish_at"][:10]] = pl

yt = upload.client()
up = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
ids, req = [], yt.playlistItems().list(part="snippet", playlistId=up, maxResults=50)
while req:
    res = req.execute()
    ids += [i["snippet"]["resourceId"]["videoId"] for i in res.get("items", [])]
    req = yt.playlistItems().list_next(req, res)
by_date = {}
for k in range(0, len(ids), 50):
    for v in yt.videos().list(part="snippet,status", id=",".join(ids[k:k+50])).execute().get("items", []):
        d = (v["status"].get("publishAt") or v["snippet"]["publishedAt"])[:10]
        if d in want:
            by_date.setdefault(d, []).append((v["id"], v["snippet"]["title"]))
target = {}  # videoId -> llista
for d, vids in sorted(by_date.items()):
    if len(vids) > 1:
        print(f"!! {d}: {len(vids)} vídeos amb la mateixa data, no els toco: {[t for _, t in vids]}"); continue
    target[vids[0][0]] = want[d]
for d in sorted(set(want) - set(by_date)):
    print(f"   {d}: encara no hi ha vídeo pujat")

pids, items = {}, {}
for name, desc in cfg["playlists"].items():
    pid = upload.find_playlist(yt, name)
    if not pid:
        pid = yt.playlists().insert(part="snippet,status", body={
            "snippet": {"title": name, "description": desc, "defaultLanguage": "fr"},
            "status": {"privacyStatus": "public"}}).execute()["id"]
        print(f"Llista creada: «{name}» https://www.youtube.com/playlist?list={pid}")
        pids[name], items[name] = pid, []  # acabada de crear: buida (i l'API encara no la troba)
        continue
    pids[name] = pid
    items[name], req = [], yt.playlistItems().list(part="snippet", playlistId=pid, maxResults=50)
    while req:
        res = req.execute()
        items[name] += [(i["id"], i["snippet"]["resourceId"]["videoId"]) for i in res.get("items", [])]
        req = yt.playlistItems().list_next(req, res)

for name in pids:
    for item_id, vid in items[name]:
        if vid in target and target[vid] != name:
            yt.playlistItems().delete(id=item_id).execute()
            print(f"  - tret de «{name}»: {vid}")
for d in sorted(by_date):
    vid = by_date[d][0][0]
    name = target.get(vid)
    if name and name in pids and vid not in {v for _, v in items[name]}:
        yt.playlistItems().insert(part="snippet", body={"snippet": {
            "playlistId": pids[name], "resourceId": {"kind": "youtube#video", "videoId": vid}}}).execute()
        print(f"  + «{name}»: {d} {by_date[d][0][1]}")
for name, pid in pids.items():
    print(f"{name}: https://www.youtube.com/playlist?list={pid}")
