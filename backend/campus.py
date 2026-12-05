"""Campus map, shortest route, schedule lookup and guidance maths.

Everything the phone page and the Arduino device need lives here, so both
behave identically. All coordinates are PLACEHOLDERS: replace them with real
GPS readings taken on your campus (stand at each spot, copy lat/lng from a
phone map app).
"""
import heapq
import math
from datetime import datetime, timedelta, timezone

PH_TZ = timezone(timedelta(hours=8))

# id: (name, lat, lng, floor, kind)   kind: place | stairs | room | gate
NODES = {
    "gate":      ("Main Gate",              7.30000, 125.68000, 1, "gate"),
    "quad":      ("Quadrangle",             7.30030, 125.68020, 1, "place"),
    "lib":       ("Library",                7.30060, 125.68000, 1, "place"),
    "canteen":   ("Canteen",                7.30035, 125.68070, 1, "place"),
    "admin":     ("Admin Office",           7.30010, 125.68060, 1, "place"),
    "ccs_1":     ("CCS Building (Ground)",  7.30070, 125.68040, 1, "place"),
    "ccs_st1":   ("CCS Stairs (Ground)",    7.30072, 125.68046, 1, "stairs"),
    "ccs_st2":   ("CCS Stairs (2nd Floor)", 7.30072, 125.68046, 2, "stairs"),
    "lab1":      ("Computer Lab 1",         7.30068, 125.68038, 2, "room"),
    "is_room":   ("BSIS Room 201",            7.30075, 125.68052, 2, "room"),
    "bsit_room": ("BSIT Room 202",          7.30078, 125.68058, 2, "room"),
}

# undirected links; walking distance is computed from coordinates
LINKS = [
    ("gate", "quad"), ("quad", "lib"), ("quad", "admin"), ("quad", "canteen"),
    ("admin", "canteen"), ("quad", "ccs_1"), ("lib", "ccs_1"),
    ("ccs_1", "ccs_st1"), ("ccs_st2", "lab1"), ("ccs_st2", "is_room"),
    ("ccs_st2", "bsit_room"),
]
STAIRS_LINKS = [("ccs_st1", "ccs_st2")]  # floor change, fixed cost below
STAIRS_COST_M = 12.0

# department -> weekday (0=Mon) -> [(start, end, subject, room node)]
SCHEDULE = {
    "BSIT": {
        0: [("08:00", "10:00", "Web Systems", "lab1"),
            ("13:00", "15:00", "Systems Integration", "bsit_room")],
        2: [("09:00", "12:00", "Database Lab", "lab1")],
        4: [("10:00", "12:00", "Capstone Consult", "bsit_room")],
    },
    "BSIS": {
        0: [("10:00", "12:00", "Info Mgmt", "is_room")],
        1: [("13:00", "16:00", "Business Analytics", "is_room")],
        3: [("08:00", "10:00", "IS Strategy", "is_room")],
    },
}


def haversine(a, b):
    r = 6371000.0
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dp, dl = p2 - p1, math.radians(b[1] - a[1])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def bearing(a, b):
    """Compass bearing in degrees (0 = north) from a to b."""
    p1, p2 = math.radians(a[0]), math.radians(b[0])
    dl = math.radians(b[1] - a[1])
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def pos(node_id):
    n = NODES[node_id]
    return (n[1], n[2])


def _graph():
    g = {k: [] for k in NODES}
    for a, b in LINKS:
        d = haversine(pos(a), pos(b))
        g[a].append((b, d))
        g[b].append((a, d))
    for a, b in STAIRS_LINKS:
        g[a].append((b, STAIRS_COST_M))
        g[b].append((a, STAIRS_COST_M))
    return g


GRAPH = _graph()


def nearest_node(lat, lng, floor=1):
    """Snap a GPS fix to the closest node on the given floor."""
    cands = [k for k, v in NODES.items() if v[3] == floor] or list(NODES)
    return min(cands, key=lambda k: haversine((lat, lng), pos(k)))


def shortest_route(start, goal):
    """Dijkstra. Returns (node ids, total metres) or ([], inf)."""
    dist = {start: 0.0}
    prev = {}
    heap = [(0.0, start)]
    while heap:
        d, u = heapq.heappop(heap)
        if u == goal:
            break
        if d > dist.get(u, math.inf):
            continue
        for v, w in GRAPH[u]:
            nd = d + w
            if nd < dist.get(v, math.inf):
                dist[v] = nd
                prev[v] = u
                heapq.heappush(heap, (nd, v))
    if goal not in dist:
        return [], math.inf
    path = [goal]
    while path[-1] != start:
        path.append(prev[path[-1]])
    return path[::-1], dist[goal]


def describe_route(path):
    """Human steps, calling out stairs."""
    steps = []
    for a, b in zip(path, path[1:]):
        fa, fb = NODES[a][3], NODES[b][3]
        if fa != fb:
            word = "up" if fb > fa else "down"
            steps.append(f"Take the stairs {word} to floor {fb}")
        else:
            steps.append(f"Walk to {NODES[b][0]} ({haversine(pos(a), pos(b)):.0f} m)")
    return steps


def schedule_for(dept, now=None):
    now = now or datetime.now(PH_TZ)
    today = SCHEDULE.get(dept, {}).get(now.weekday(), [])
    hhmm = now.strftime("%H:%M")
    upcoming = next((c for c in today if c[1] > hhmm), None)
    return {
        "dept": dept,
        "today": [dict(start=s, end=e, subject=sub, room=r, room_name=NODES[r][0])
                  for s, e, sub, r in today],
        "next": None if not upcoming else dict(
            start=upcoming[0], end=upcoming[1], subject=upcoming[2],
            room=upcoming[3], room_name=NODES[upcoming[3]][0]),
    }


def guidance(lat, lng, heading, dest, floor=1):
    """The one function both the phone and the Arduino rely on.

    heading: direction the user/device is facing in degrees (0 = north).
    Returns the arrow angle relative to the facing direction (0 = straight
    ahead, positive = turn right), distance to the next waypoint, and a
    beep interval that shrinks as the user gets closer.
    """
    if dest not in NODES:
        return {"error": f"unknown destination {dest}"}
    here = (lat, lng)
    start = nearest_node(lat, lng, floor)
    path, total = shortest_route(start, dest)
    if not path:
        return {"error": "no route"}
    dist_to_dest = haversine(here, pos(dest))
    if dist_to_dest < 6 and len(path) <= 1:
        return {"arrived": True, "dest": dest, "dest_name": NODES[dest][0],
                "arrow": 0, "distance_m": round(dist_to_dest), "beep_ms": 0,
                "steps": [], "path": path}
    # aim at the next node that is not where we already stand
    target = path[1] if len(path) > 1 and haversine(here, pos(start)) < 8 else path[0]
    if target == start and len(path) > 1:
        target = path[1]
    d = haversine(here, pos(target))
    rel = (bearing(here, pos(target)) - heading + 540) % 360 - 180  # -180..180
    beep = int(max(250, min(2000, d * 40)))  # closer = faster
    return {
        "arrived": False,
        "dest": dest, "dest_name": NODES[dest][0],
        "next_waypoint": target, "next_name": NODES[target][0],
        "arrow": round(rel), "distance_m": round(d),
        "total_m": round(total + d), "beep_ms": beep,
        "steps": describe_route(path), "path": path,
        "stairs": [NODES[p][0] for p in path if NODES[p][4] == "stairs"],
    }
