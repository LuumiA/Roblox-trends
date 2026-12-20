"""Collecteur Roblox : relève les classements publics + stats, et construit l'historique.

Usage : python collect.py <dossier_data>
Sorties dans <dossier_data> :
  latest.json   -> état actuel de tous les jeux suivis (+ série résumée)
  history.json  -> historique compact {universeId: [[timestamp, joueurs, votes+, votes-], ...]}
Aucune dépendance (bibliothèque standard uniquement).
"""
import json
import sys
import time
import uuid
import urllib.request
from pathlib import Path

SORTS = ["top-trending", "up-and-coming", "top-playing-now", "top-revisited", "fun-with-friends"]
KEEP_DAYS_FULL = 14      # points toutes les heures gardés 14 jours
KEEP_DAYS_MAX = 90       # puis 1 point/jour jusqu'à 90 jours
PASS_TOP = 50           # prix des passes relevés pour les N jeux les plus joués
TRACK_DAYS = 30          # un jeu sorti des classements reste suivi 30 jours (pour repérer les flops)
UA = {"User-Agent": "RobloxTrends/1.0 (+analyse publique)"}


def get(url, retries=3):
    for i in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=25) as r:
                return json.loads(r.read().decode())
        except Exception as e:
            if i == retries - 1:
                print(f"  ! échec {url[:90]} : {e}", file=sys.stderr)
                return None
            time.sleep(2 * (i + 1))


def chunks(seq, n):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def main(out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    now = int(time.time())

    def load(name, default):
        try:
            return json.loads((out / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default

    history = load("history.json", {})          # uid -> [[ts, ccu], ...]
    previous = load("latest.json", {}).get("games", {})
    seen_prev = {uid: g.get("lastSeenInList", 0) for uid, g in previous.items()}

    # 1) classements officiels Roblox
    sid = str(uuid.uuid4())
    listed = {}  # uid -> {"name","genre","sorts":{sortId: rank}, "rootPlaceId", "ccu"}
    sort_names = {}
    for sort in SORTS:
        d = get(f"https://apis.roblox.com/explore-api/v1/get-sort-content?sessionId={sid}&sortId={sort}&device=computer&country=all")
        if not d:
            continue
        sort_names[sort] = d.get("sortDisplayName") or sort
        for rank, g in enumerate(d.get("games", []), 1):
            if g.get("isSponsored"):
                continue
            uid = str(g["universeId"])
            e = listed.setdefault(uid, {"name": g["name"], "genre": g.get("genreL1") or "Autre",
                                        "rootPlaceId": g.get("rootPlaceId"), "sorts": {}})
            e["sorts"][sort] = rank
        print(f"{sort}: {len(d.get('games', []))} jeux")
    if not listed:
        sys.exit("Aucun classement récupéré, abandon (l'historique n'est pas modifié).")

    # 2) jeux suivis = listés maintenant + ceux vus récemment (pour détecter les chutes)
    tracked = set(listed)
    for uid, ts in seen_prev.items():
        if now - ts < TRACK_DAYS * 86400:
            tracked.add(uid)
    tracked = sorted(tracked)

    # 3) stats détaillées (joueurs, visites, favoris, votes, icônes)
    stats, votes, icons = {}, {}, {}
    for batch in chunks(tracked, 50):
        ids = ",".join(batch)
        d = get(f"https://games.roblox.com/v1/games?universeIds={ids}")
        for g in (d or {}).get("data", []):
            stats[str(g["id"])] = g
        v = get(f"https://games.roblox.com/v1/games/votes?universeIds={ids}")
        for x in (v or {}).get("data", []):
            votes[str(x["id"])] = x
        i = get(f"https://thumbnails.roblox.com/v1/games/icons?universeIds={ids}&returnPolicy=PlaceHolder&size=150x150&format=Png&isCircular=false")
        for x in (i or {}).get("data", []):
            if x.get("imageUrl"):
                icons[str(x["targetId"])] = x["imageUrl"]

    # 4) historique + état courant
    games = {}
    for uid in tracked:
        s = stats.get(uid)
        old = previous.get(uid, {})
        l = listed.get(uid)
        if not s:
            if old:  # garde l'ancien état si l'API a raté ce jeu
                games[uid] = old
            continue
        ccu = int(s.get("playing", 0))
        h = history.setdefault(uid, [])
        up = votes.get(uid, {}).get("upVotes", 0)
        down = votes.get(uid, {}).get("downVotes", 0)
        h.append([now, ccu, up, down])   # [horodatage, joueurs, votes +, votes -]
        games[uid] = {
            "name": s.get("name") or (l or old).get("name", "?"),
            "genre": (l or {}).get("genre") or old.get("genre") or "Autre",
            "placeId": s.get("rootPlaceId") or (l or old).get("rootPlaceId") or old.get("placeId"),
            "ccu": ccu, "visits": s.get("visits", 0), "fav": s.get("favoritedCount", 0),
            "up": up, "down": down, "maxPlayers": s.get("maxPlayers"),
            "created": (s.get("created") or "")[:10], "updated": (s.get("updated") or "")[:10],
            "creator": (s.get("creator") or {}).get("name", ""),
            "icon": icons.get(uid) or old.get("icon"),
            "sorts": (l or {}).get("sorts", {}),
            "lastSeenInList": now if l else old.get("lastSeenInList", 0),
        }

    # 4b) prix des passes de jeu (top PASS_TOP par joueurs) ; on garde l'ancien relevé si l'API échoue
    top = set(sorted(games, key=lambda u: -games[u].get("ccu", 0))[:PASS_TOP])
    for uid in games:
        if uid not in top:
            games[uid].pop("passes", None)
            games[uid].pop("passCount", None)
            continue
        d = get(f"https://apis.roblox.com/game-passes/v1/universes/{uid}/game-passes?passView=Full&pageSize=100", retries=2)
        if d is None:
            old = previous.get(uid, {})
            if old.get("passes") is not None:
                games[uid]["passes"], games[uid]["passCount"] = old["passes"], old.get("passCount", len(old["passes"]))
            continue
        ps = sorted(([p.get("displayName") or p.get("name") or "?", p["price"]]
                     for p in d.get("gamePasses", []) if p.get("isForSale") and p.get("price")),
                    key=lambda x: -x[1])
        games[uid]["passes"], games[uid]["passCount"] = ps[:15], len(ps)
        time.sleep(0.15)

    # 5) compactage de l'historique (taille maîtrisée)
    for uid in list(history):
        if uid not in games:
            del history[uid]
            continue
        pts = history[uid]
        keep, day_seen = [], set()
        for p in reversed(pts):
            ts = p[0]
            age = (now - ts) / 86400
            if age > KEEP_DAYS_MAX:
                continue
            if age <= KEEP_DAYS_FULL:
                keep.append(p)
            else:
                day = ts // 86400
                if day not in day_seen:
                    day_seen.add(day)
                    keep.append(p)
        history[uid] = keep[::-1]

    (out / "history.json").write_text(json.dumps(history, separators=(",", ":")), encoding="utf-8")
    (out / "latest.json").write_text(json.dumps({
        "generatedAt": now, "sorts": sort_names, "games": games,
    }, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print(f"OK : {len(games)} jeux suivis, {sum(len(v) for v in history.values())} points d'historique")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "data")
