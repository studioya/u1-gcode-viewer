"""Walls and solid fill for any simple polygon (L shapes, rectangles with tabs, plates with holes).

Standard library only, and it needs nothing else from this package except a writer with
travel() / extrude() / kind(), so it can be copied into another project as it is.

The recipe (research: reports/Solid layer toolpaths for polygons.md):
- Fill lines run parallel to one of the polygon's own edges, never at a fixed 45°. Every edge
  direction is tried, plus that direction turned 90°; the one that gives the fewest separate
  strokes wins, then the least travel, then the fewest lines. An L or a rectangle with a tab
  comes out as one continuous zigzag from the tip of one arm to the tip of the other.
- Neighbouring lines are joined by short links (at most 3 line spacings) that stay inside the
  shape. A link that would cut across a notch or run along a step on top of the next line is
  refused and the stroke ends there. Every start end is tried, so the zigzag turns each inside
  corner on the straight side (the parity rule).
- Spacing comes from Orca's bead model, spacing = width - height x (1 - pi/4). The sweep is cut
  into bands at the height of every corner, each band gets a whole number of lines, and a line sits
  on every cut, so a tab's walls get a line at the right distance too. One line more or less in a
  band (within 15%) is also tried, if that fixes a parity conflict and joins strokes.
- Line ends overlap the innermost wall by `overlap` x spacing (15%, Orca's default).
- Extrusion uses the same bead model, so area = spacing x height (a plain width x height would
  over-extrude a solid layer by about 9% at 0.5 x 0.2 mm).
- Walls are printed before the fill, outer wall first on layer 1 for adhesion.
"""
import math

LINK_MAX = 3.0  # longest link, in line spacings (PrusaSlicer/Orca use 3x for solid fill)


def spacing(w, h):
    """Centre-to-centre distance of touching beads of width w and height h (Orca's flow model)."""
    return w - h * (1 - math.pi / 4)


# ----- polygon helpers -----
def area(poly):
    return 0.5 * sum(poly[i - 1][0] * poly[i][1] - poly[i][0] * poly[i - 1][1] for i in range(len(poly)))


def ccw(poly):
    poly = [tuple(p) for p in poly]
    return poly if area(poly) > 0 else poly[::-1]


def offset(poly, d):
    """Miter-offset a closed polygon by d to the left of its edges (inwards for a counter-clockwise
    outline, outwards from a clockwise hole). Fine for insets smaller than half the narrowest part;
    returns None when the polygon has collapsed."""
    n = len(poly)
    lines = []
    for i in range(n):
        (x0, y0), (x1, y1) = poly[i], poly[(i + 1) % n]
        L = math.hypot(x1 - x0, y1 - y0)
        if L < 1e-9:
            continue
        nx, ny = -(y1 - y0) / L, (x1 - x0) / L
        lines.append(((x0 + nx * d, y0 + ny * d), ((x1 - x0) / L, (y1 - y0) / L)))
    out = []
    for i in range(len(lines)):
        (p, u), (q, v) = lines[i - 1], lines[i]
        cross = u[0] * v[1] - u[1] * v[0]
        if abs(cross) < 1e-9:  # collinear edges
            out.append(q)
            continue
        t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / cross
        out.append((p[0] + u[0] * t, p[1] + u[1] * t))
    a0, a1 = area(poly), area(out) if len(out) >= 3 else 0
    if len(out) < 3 or a0 * a1 <= 0 or (d > 0 and abs(a1) > abs(a0) and a0 > 0):
        return None
    return out


def inside(pt, rings):
    """Even-odd point-in-polygon over an outline and its holes."""
    x, y = pt
    c = False
    for ring in rings:
        for i in range(len(ring)):
            (x0, y0), (x1, y1) = ring[i - 1], ring[i]
            if (y0 > y) != (y1 > y) and x < x0 + (y - y0) * (x1 - x0) / (y1 - y0):
                c = not c
    return c


def rotate(pt, a):
    c, s = math.cos(a), math.sin(a)
    return (pt[0] * c - pt[1] * s, pt[0] * s + pt[1] * c)


def edge_angles(rings):
    """Directions of the polygon's edges (mod 180°), each also turned 90°, longest edges first."""
    seen = {}
    for ring in rings:
        for i in range(len(ring)):
            (x0, y0), (x1, y1) = ring[i - 1], ring[i]
            L = math.hypot(x1 - x0, y1 - y0)
            if L < 1e-6:
                continue
            for a in (math.atan2(y1 - y0, x1 - x0), math.atan2(y1 - y0, x1 - x0) + math.pi / 2):
                k = round(math.degrees(a) % 180, 1) % 180
                seen[k] = seen.get(k, 0) + L
    return [k for k, _ in sorted(seen.items(), key=lambda kv: -kv[1])]


# ----- scan lines and chaining -----
def _rows(ends_rot, ys):
    """Clip horizontal lines at heights ys against the (rotated) line-end boundary."""
    rows = []
    for y in ys:
        xs = []
        for ring in ends_rot:
            for i in range(len(ring)):
                (ax, ay), (bx, by) = ring[i - 1], ring[i]
                if (ay > y) != (by > y):
                    xs.append(ax + (y - ay) * (bx - ax) / (by - ay))
        xs.sort()
        rows.append([(xs[i], xs[i + 1], y) for i in range(0, len(xs) - 1, 2) if xs[i + 1] - xs[i] > 1e-6])
    return rows


def _bands(cuts, s0, bump=None):
    """Line heights: a line on every cut (the height of a corner of the shape, so each wall gets a
    line at its proper distance), and each band between cuts split into whole spacings.
    bump=(band, +1/-1) adds or removes one line in one band, to fix a parity conflict."""
    ys = [cuts[0]]
    for k in range(len(cuts) - 1):
        d = cuts[k + 1] - cuts[k]
        n = max(1, round(d / s0))
        if bump and bump[0] == k:
            n += bump[1]
            if n < 1 or abs(d / n - s0) > 0.15 * s0:
                return None
        ys += [cuts[k] + d * j / n for j in range(1, n + 1)]
    return ys


def _link_ok(p, q, link_rings, s):
    if math.hypot(q[0] - p[0], q[1] - p[1]) > LINK_MAX * s + 1e-9:
        return False
    return all(inside((p[0] + (q[0] - p[0]) * t, p[1] + (q[1] - p[1]) * t), link_rings)
               for t in (0.1, 0.3, 0.5, 0.7, 0.9))


def _chain(rows, start, link_rings, s):
    """Greedy zigzag from start=(row, index, end): follow links to the next row while they are valid,
    otherwise end the stroke and travel to the nearest unprinted line end."""
    left = {(r, i) for r, row in enumerate(rows) for i in range(len(row))}
    strokes, travel = [], 0.0
    r, i, e = start
    pos, linked, step = None, False, 1
    while True:
        a, b, y = rows[r][i]
        p0, p1 = ((a, y), (b, y)) if e == 0 else ((b, y), (a, y))
        if linked:
            strokes[-1] += [p0, p1]
        else:
            if pos is not None:
                travel += math.hypot(p0[0] - pos[0], p0[1] - pos[1])
            strokes.append([p0, p1])
        left.discard((r, i))
        pos = p1
        if not left:
            return strokes, travel
        # next line: a valid link into the next row (same direction first), else the nearest end
        best = None
        for dr in (step, -step):
            rr = r + dr
            if not 0 <= rr < len(rows):
                continue
            for ii, (a2, b2, y2) in enumerate(rows[rr]):
                if (rr, ii) not in left:
                    continue
                for ee, q in ((0, (a2, y2)), (1, (b2, y2))):
                    if _link_ok(pos, q, link_rings, s):
                        d = math.hypot(q[0] - pos[0], q[1] - pos[1])
                        if best is None or d < best[0]:
                            best = (d, rr, ii, ee)
            if best:
                break
        if best:
            _, nr, i, e = best
            step, r, linked = nr - r, nr, True
            continue
        _, r, i, e = min((math.hypot(q[0] - pos[0], q[1] - pos[1]), rr, ii, ee)
                         for rr, ii in left
                         for ee, q in ((0, (rows[rr][ii][0], rows[rr][ii][2])),
                                       (1, (rows[rr][ii][1], rows[rr][ii][2]))))
        linked = False


def plan_fill(outline, w, h, walls=2, holes=(), overlap=0.15, angle=None):
    """Plan a solid layer. outline: [(x, y), ...] (either winding); holes: list of such rings.
    walls: how many wall loops surround the fill (0 = fill to the edge).
    angle: line direction in degrees, or None to choose from the polygon's edges.
    Returns dict(walls=[loops, outer first], strokes=[[pts]], angle=deg, spacing=s, travel=mm)."""
    s0 = spacing(w, h)
    angle = None if angle is None else angle % 180
    outer = ccw(outline)
    hole_rings = [ccw(hh)[::-1] for hh in holes]  # clockwise, so offset() moves away from the hole
    rings = [outer] + hole_rings

    def inset(d):
        out = [offset(r, d) for r in rings]
        return None if out[0] is None else [r for r in out if r is not None]

    loops = []
    for k in range(walls):
        ring = inset(w / 2 + k * s0)
        if ring is None:
            break
        loops.append(ring)
    if walls:
        wc = w / 2 + (len(loops) - 1) * s0
        row_d, end_d = wc + s0, wc + (1 - overlap) * s0
    else:
        row_d = end_d = w / 2
    ends = inset(end_d)
    rows_ring = inset(row_d)
    link_rings = inset(end_d - 0.3 * s0)
    if ends is None or rows_ring is None:
        return dict(walls=loops, strokes=[], angle=angle, spacing=s0, travel=0.0)

    best = None
    for ang in ([angle] if angle is not None else edge_angles(rings)):
        a = -math.radians(ang)
        er = [[rotate(p, a) for p in r] for r in ends]
        lr = [[rotate(p, a) for p in r] for r in link_rings]
        cuts = sorted(rotate(p, a)[1] for r in rows_ring for p in r)
        merged = [cuts[0]]
        for c in cuts[1:]:
            if c - merged[-1] > 0.5 * s0:
                merged.append(c)
        merged[-1] = cuts[-1]
        bumps = [None] + [(k, d) for k in range(len(merged) - 1) for d in (1, -1)]
        for bump in bumps:
            ys = _bands(merged, s0, bump) if len(merged) > 1 else [merged[0]]
            if ys is None:
                continue
            # nudge lines lying exactly on a corner's height so clipping never hits a vertex
            ys = [min(max(y, merged[0] + 1e-6), merged[-1] - 1e-6) for y in ys]
            rows = [row for row in _rows(er, ys) if row]
            if not rows:
                continue
            s = (ys[-1] - ys[0]) / (len(ys) - 1) if len(ys) > 1 else s0
            starts = {(r, i, e) for r in (0, len(rows) - 1) for i in range(len(rows[r])) for e in (0, 1)}
            # also every line that is a tip of a branch (no neighbour on one side)
            for r, row in enumerate(rows):
                for i, (a1, b1, _) in enumerate(row):
                    for rr in (r - 1, r + 1):
                        if 0 <= rr < len(rows) and not any(a2 < b1 and b2 > a1 for a2, b2, _ in rows[rr]):
                            starts |= {(r, i, 0), (r, i, 1)}
            for st in starts:
                strokes, travel = _chain(rows, st, lr, s)
                score = (len(strokes), round(travel, 1), len(rows), bump is not None)
                if best is None or score < best[0]:
                    best = (score, ang, s, strokes, travel)
    if best is None:
        return dict(walls=loops, strokes=[], angle=angle, spacing=s0, travel=0.0)
    _, ang, s, strokes, travel = best
    a = math.radians(ang)
    strokes = [[rotate(p, a) for p in st] for st in strokes]
    return dict(walls=loops, strokes=strokes, angle=ang, spacing=s, travel=travel)


def solid_layer(g, outline, w, h, speed, walls=2, holes=(), wall_speed=None, overlap=0.15,
                angle=None, first_layer=True):
    """Print one solid layer of a polygon with writer g: walls, then fill. Returns the plan
    (its 'angle' + 90 is the direction for the next solid layer, as slicers alternate)."""
    plan = plan_fill(outline, w, h, walls, holes, overlap, angle)
    s = spacing(w, h)
    order = plan["walls"] if first_layer else plan["walls"][::-1]  # outer first on layer 1
    for k, rings in enumerate(order):
        is_outer = rings is plan["walls"][0]
        g.kind("Outer wall" if is_outer else "Inner wall", w)
        for ring in rings:
            g.travel(*ring[0])
            for q in ring[1:] + [ring[0]]:
                g.extrude(q[0], q[1], s, h, wall_speed or speed)
    g.kind("Bottom surface" if first_layer else "Solid infill", w)
    for st in plan["strokes"]:
        g.travel(*st[0])
        for q in st[1:]:
            g.extrude(q[0], q[1], plan["spacing"], h, speed)
    return plan


def l_shape(x, y, a, b, t):
    """An L with its corner at (x, y): arms a (along X) and b (along Y) long, t thick."""
    return [(x, y), (x + a, y), (x + a, y + t), (x + t, y + t), (x + t, y + b), (x, y + b)]
