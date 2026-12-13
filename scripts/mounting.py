"""Seat real component footprints on the standard breadboard signal fields."""
from collections import Counter, defaultdict
import math
from typing import NamedTuple


PITCH = 2.54
ROW_OFFSETS = (-5.5, -4.5, -3.5, -2.5, -1.5, 1.5, 2.5, 3.5, 4.5, 5.5)
FIT_MM = 0.045


def joined_depth(profile):
    return round(profile["sizeMm"][1] / 2 + profile["joinEdgeMm"], 6)


def footprint(part):
    rows = (part.get("modelEvidence") or {}).get("pinRowsMm")
    if not isinstance(rows, list) or not rows:
        raise ValueError(f"{part['id']}：独立元件必须有能插入面包板的实际脚位 pinRowsMm")
    pegs = []
    for row in rows:
        if (not isinstance(row, list) or len(row) != 5
                or not all(type(n) in (int, float) and math.isfinite(n) for n in row)
                or type(row[4]) is not int or row[4] < 1):
            raise ValueError(f"{part['id']}：排针须给出首脚、步距和实际脚数")
        x, z, dx, dz, count = row
        pegs.extend((round(x + i * dx, 5), round(z + i * dz, 5)) for i in range(count))
    if len(set(pegs)) != len(pegs):
        raise ValueError(f"{part['id']}：多个插脚占用了同一位置")
    return pegs


class Hole(NamedTuple):
    x: float
    z: float
    board: str
    row: int
    column: int

    @property
    def strip(self):
        return self.board, self.row // 5, self.column

    @property
    def address(self):
        return "ABCDEFGHIJ"[self.row] + str(self.column)


def field_holes(boards):
    for board in boards:
        spec = board["spec"]
        for col in range(1, spec["columns"] + 1):
            x = board["x"] + (col - (spec["columns"] + 1) / 2) * PITCH
            for row, offset in enumerate(ROW_OFFSETS):
                z = board["z"] + spec.get("fieldOffset", 0) + offset * PITCH
                yield Hole(x, z, board["id"], row, col)


def board_candidates(profiles, component_count):
    """Try a small board, a long board, then joined fields and additional pairs."""
    for profile in ("STD400", "STD830"):
        yield [{"id": "BB1", "profile": profile}]
    for profile in ("STD400", "STD830"):
        width = profiles[profile]["sizeMm"][0]
        # Remove the facing rail strips, leaving aligned, parallel signal fields.
        pair_spacing = joined_depth(profiles[profile])
        pairs = 1 if profile == "STD400" else max(1, component_count)
        layout = []
        for n in range(pairs):
            for side, sign in (("J", -1), ("A", 1)):
                layout.append(dict(id=f"BB{len(layout)+1}", profile=profile, removeRailSide=side,
                                   x=round(n * width, 6), z=round(sign * pair_spacing / 2, 6)))
            yield list(layout)


def grid_key(x, z):
    return round(2 * x / PITCH), round(2 * z / PITCH)


def rotate_xz(x, z, turn):
    return ((x, z), (z, -x), (-x, -z), (-z, x))[turn]


def anchors(part, pegs, holes):
    width, depth = part["modelEvidence"]["sizeMm"][:2]
    for turn in range(4):
        oriented = [rotate_xz(x, z, turn) for x, z in pegs]
        w, d = (depth, width) if turn % 2 else (width, depth)
        for first in holes:
            yield first, turn, oriented, w, d


def jumper_counts(part, wires, pegs):
    wanted = Counter(pin for wire in wires if wire.get("status") == "confirmed"
                     for key, pin in (wire["from"], wire["to"]) if key == part["id"])
    wanted.update((part.get("powerPins") or {}).keys())
    wanted.update((part.get("railOutputs") or {}).values())
    positions = part["modelEvidence"].get("reviewedPinPositions", {})
    demand = Counter()
    unidentified = 0
    for pin, count in wanted.items():
        if pin not in positions:
            unidentified = max(unidentified, count)
            continue
        for x, z in positions[pin]:
            demand[round(x, 5), round(z, 5)] += count
    return [max(demand[peg], unidentified) for peg in pegs]


def find_mounts(parts, wires, boards):
    """Return a complete placement. Reserve independent strips and accessible jumper holes."""
    holes = sorted(field_holes(boards), key=lambda h: (h.x, h.z))
    grid = {grid_key(h.x, h.z): h for h in holes}
    strips = defaultdict(list)
    for h in holes:
        strips[h.strip].append(h)
    # Automatic candidates tile a rectangle with touching edges.
    limits = [(b["x"] - b["spec"]["sizeMm"][0] / 2, b["z"] - b["spec"]["sizeMm"][1] / 2,
               b["x"] + b["spec"]["sizeMm"][0] / 2, b["z"] + b["spec"]["sizeMm"][1] / 2) for b in boards]
    left, top = min(r[0] for r in limits), min(r[1] for r in limits)
    right, bottom = max(r[2] for r in limits), max(r[3] for r in limits)
    prepared = [(part, footprint(part)) for part in parts if "onboard" not in part]
    prepared.sort(key=lambda pair: (len(pair[1]), math.prod(pair[0]["modelEvidence"]["sizeMm"][:2])), reverse=True)
    bodies, occupied, leads, mounts = [], set(), {}, {}
    for part, pegs in prepared:
        counts = jumper_counts(part, wires, pegs)
        for first, turn, oriented, width, depth in anchors(part, pegs, holes):
            x, z = first.x - oriented[0][0], first.z - oriented[0][1]
            rect = x - width/2, z - depth/2, x + width/2, z + depth/2
            if rect[0] < left-FIT_MM or rect[1] < top-FIT_MM or rect[2] > right+FIT_MM or rect[3] > bottom+FIT_MM:
                continue
            if any(rect[0] < r[2] and r[0] < rect[2] and rect[1] < r[3] and r[1] < rect[3] for r in bodies):
                continue
            seating = []
            for dx, dz in oriented:
                h = grid.get(grid_key(x+dx, z+dz))
                if h is None or h.strip in occupied or math.hypot(h.x-x-dx, h.z-z-dz) >= FIT_MM:
                    break
                seating.append(h)
            if len(seating) != len(pegs) or len({h.strip for h in seating}) != len(pegs):
                continue
            # An added PCB can cover a neighbour's only remaining jumper socket.
            needed = dict(leads)
            needed.update((h.strip, (h, count)) for h, count in zip(seating, counts) if count)
            covers = bodies + [rect]
            if any(sum(h != peg and not any(r[0]-.45 < h.x < r[2]+.45 and r[1]-.45 < h.z < r[3]+.45
                                            for r in covers) for h in strips[strip]) < count
                   for strip, (peg, count) in needed.items()):
                continue
            mount = {"board": first.board, "at": first.address}
            if turn:
                mount["turn"] = turn
            used_boards = list(dict.fromkeys(h.board for h in seating))
            if len(used_boards) > 1:
                mount["allowed"] = used_boards
            mounts[part["id"]] = mount
            occupied.update(h.strip for h in seating)
            bodies.append(rect)
            leads = needed
            break
        else:
            return None
    return mounts
