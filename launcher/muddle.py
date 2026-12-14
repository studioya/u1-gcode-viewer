#!/usr/bin/env python3
"""The G-code muddler: Yarden Amir's corrupt_gcode_v2.gh, as Reel Studio's engine runs it, writing G-code a printer can run.

    python muddle.py SLICED.gcode --jitter 0.3                      the website's settings, 0.3% jitter
    python muddle.py SLICED.gcode --preset P.json --stop 5          the jitter and settings of a Reel Studio preset's stop 5
    python muddle.py SLICED.gcode --preset P.json --share 0.4       that preset's settings, its gauge 40% of the way up

What it does to each layer, as the engine does (app/engine.js, muddle()):
  1. Shuffle the order of the layer's moves. Each move's place is nudged by a random amount, (jitter / max jitter) x 1% of the
     layer's move count x reach, and the layer is sorted on that. Travels are fences: a print move is shuffled only among the
     moves of its own printed run, so it can never come before the travel that takes the nozzle to it.
  2. Shift each move's X and Y by one random amount, up to the shift (mm) at the top of the gauge, along the diagonal the reel
     draws (X+d, Y-d on the bed), along the Grasshopper file's own diagonal (X+d, Y+d), or each in its own direction.
  3. Lay plastic only where the move's place in the clean print comes after the last print move's: a move the shuffle sent back
     along the path runs dry, as the reel draws it.
The random numbers come from the same generator, seed and order as the engine's, so a preset's stop prints what the reel shows.

What it adds so the file prints: E is written relative (M83), each printing move lays the slicer's bead per mm along its new
path (or keeps its own amount), with the flow never above the slicer's; retractions, Z hops, fans, temperatures, layer markers,
the start and end G-code and the skirt stay as sliced. It refuses a Reel Studio file sliced for a simulated nozzle, a file with
arc moves, and a result that would leave the bed.
"""
import argparse, json, math, os, re, struct, sys

if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8', errors='replace')

PACK_NUM = re.compile(r'([XYZE])(-?\d*\.?\d+)')        # as Reel Studio's pack_gcode reads a move
WORD = re.compile(r'([A-Za-z])(-?[\d.]*)')
MOVE = re.compile(r'^G0?[01](?![\d])')                 # G0, G1, G00, G01 (not G10, G17)
ARC = re.compile(r'^G0?[23](?![\d])')
MOD = 2147483647
SITE = {'maxJitter': .01, 'jitterMM': 3, 'reach': 1, 'seed': 7, 'muddleDir': 'diagonal', 'spacing': 0}   # yardenamir.com
KEEP_CAP = 1.5     # in --extrude keep, a move shortened by the shift never lays more than 1.5x the slicer's flow per mm


def jround(v):                     # JavaScript's Math.round
    return math.floor(v + .5)


def f32(v):                        # the engine keeps these in Float32Arrays
    return struct.unpack('f', struct.pack('f', v))[0]


def num(v, nd):
    s = f'{v:.{nd}f}'.rstrip('0').rstrip('.')
    return '0' if s in ('', '-0') else s


class Fail(Exception):
    pass


# ---------- reading the slice, exactly as Reel Studio's pack_gcode does ----------
def parse(path):
    with open(path, encoding='utf-8', errors='replace', newline='') as f:
        lines = f.readlines()
    x = y = z = 0.0; e_reg = 0.0; e_abs = 0.0; rel = False; layer = -1; started = False; feat = 0; feed = 0.0; prev_of = {}
    first = None; recs = []; arcs = 0; sim = False; area = None
    rel_at = [False] * (len(lines) + 1); ereg_at = [0.0] * (len(lines) + 1); de_of = {}
    for li, raw in enumerate(lines):
        rel_at[li] = rel; ereg_at[li] = e_reg
        if li < 5 and 'Reel Studio' in raw and 'SIMULATED' in raw: sim = True
        if raw.startswith('; printable_area = '):
            pts = [tuple(map(float, p.split('x'))) for p in raw.split('=', 1)[1].strip().split(',') if 'x' in p]
            if pts: area = (min(p[0] for p in pts), max(p[0] for p in pts), min(p[1] for p in pts), max(p[1] for p in pts))
        if raw.startswith(';LAYER_CHANGE') or raw.startswith(';LAYER:'):
            if not started: first = li
            started = True; layer += 1; continue
        if raw.startswith(';TYPE:'):
            t = raw[6:].strip().lower(); feat = 1 if ('skirt' in t or 'brim' in t) else 0; continue
        line = raw.split(';', 1)[0].strip()
        if not line: continue
        if line.startswith('M82'): rel = False; continue
        if line.startswith('M83'): rel = True; continue
        if line.startswith('G92'):
            m = re.search(r'E(-?\d*\.?\d+)', line)
            if m: e_reg = float(m.group(1))
            continue
        if started and ARC.match(line) and re.search(r'[XY]-?[\d.]', line): arcs += 1
        if not (line.startswith('G0') or line.startswith('G1')): continue
        d = dict(PACK_NUM.findall(line))
        ox, oy = x, y
        if 'X' in d: x = float(d['X'])
        if 'Y' in d: y = float(d['Y'])
        if 'Z' in d: z = float(d['Z'])
        fm = re.search(r'F(\d*\.?\d+)', line)
        if fm: feed = float(fm.group(1))
        if 'X' in d or 'Y' in d: prev_of[li] = (ox, oy)
        de = 0.0
        if 'E' in d:
            v = float(d['E'])
            if rel: de = v
            else: de = v - e_reg; e_reg = v
            de_of[li] = de
        if not started: continue
        if 'X' not in d and 'Y' not in d:
            e_abs += de; continue
        kind = 1 if (line.startswith('G1') and de > 0) else (2 if line.startswith('G1') else 0)
        if de > 0: e_abs += de
        olen = math.hypot(x - ox, y - oy)
        recs.append({'li': li, 'x': x, 'y': y, 'z': z, 'xi': round(x * 100), 'yi': round(y * 100), 'zi': round(z * 100),
                     'ei': round(e_abs * 1000), 'l': max(layer, 0), 'k': kind, 'f': feat, 'hz': 'Z' in d, 'de': de, 'olen': olen,
                     'rate': de / olen if (kind == 1 and olen > 1e-4) else 0.0, 'fd': feed})
    rel_at[len(lines)] = rel; ereg_at[len(lines)] = e_reg
    while recs and recs[-1]['k'] != 1:
        recs.pop()
    if first is None or not recs:
        raise Fail('no layer markers (;LAYER_CHANGE or ;LAYER:) or no printing moves after them: slice it with Orca, Prusa or Cura')
    return {'lines': lines, 'recs': recs, 'first': first, 'last': recs[-1]['li'], 'arcs': arcs, 'sim': sim, 'area': area,
            'rel_at': rel_at, 'ereg_at': ereg_at, 'de_of': de_of, 'prev_of': prev_of, 'layers': layer + 1}


# ---------- point spacing (scene.spacing), as the engine's respace() ----------
def respace(P, sp):
    out = []; S = sp * 100; COS = math.cos(35 * math.pi / 180); n = len(P)

    def own(p):
        out.append(dict(p, src=p, xo=p['x'], yo=p['y'], zo=p['z']))

    i = 0
    while i < n:
        if P[i]['k'] != 1 or i == 0:
            own(P[i]); i += 1; continue
        j = i
        while j < n and P[j]['k'] == 1 and P[j]['l'] == P[i]['l']: j += 1
        a = i - 1
        for b in range(i, j):
            corner = b == j - 1
            if not corner:
                ux, uy = P[b]['xi'] - P[b - 1]['xi'], P[b]['yi'] - P[b - 1]['yi']
                vx, vy = P[b + 1]['xi'] - P[b]['xi'], P[b + 1]['yi'] - P[b]['yi']
                lu, lv = math.hypot(ux, uy), math.hypot(vx, vy)
                corner = lu > 0 and lv > 0 and (ux * vx + uy * vy) / (lu * lv) < COS
            if not corner: continue
            ln = 0.0; cum = [0.0]
            for m in range(a + 1, b + 1):
                ln += math.hypot(P[m]['xi'] - P[m - 1]['xi'], P[m]['yi'] - P[m - 1]['yi']); cum.append(ln)
            N = max(1, jround(ln / S)); m = a + 1; tp = 0.0     # tp: where the last point of this piece sits along it
            for q in range(1, N + 1):
                if q == N:
                    own(P[b]); out[-1]['plen'] = (ln - tp) / 100; break
                t = ln * q / N
                while m < b and cum[m - a] < t: m += 1
                s0, s1 = cum[m - a - 1], cum[m - a]; f = (t - s0) / (s1 - s0) if s1 > s0 else 1
                A, B = P[m - 1], P[m]
                xi, yi, zi = jround(A['xi'] + (B['xi'] - A['xi']) * f), jround(A['yi'] + (B['yi'] - A['yi']) * f), jround(A['zi'] + (B['zi'] - A['zi']) * f)
                out.append(dict(B, xi=xi, yi=yi, zi=zi, ei=jround(A['ei'] + (B['ei'] - A['ei']) * f), l=P[b]['l'], k=1,
                                src=B, xo=xi / 100, yo=yi / 100, zo=zi / 100, interp=True, plen=(t - tp) / 100))
                tp = t
            a = b
        i = j
    for p in out:                        # each point's own share of the plastic, for --extrude keep: its stretch of the clean path
        if p['k'] == 1 and 'plen' in p: p['de'] = p['rate'] * p['plen']
    return out


# ---------- the muddle, as the engine's createReel() and muddle() ----------
def muddle(mp, j, maxJ, XY, reach, seed, direction):
    """j: the jitter, or a function of the layer (counted from 0) giving each layer's jitter, for a progressive muddle."""
    jl = j if callable(j) else (lambda l: j)
    s = int(seed) or 7
    s2 = ((int(seed) or 7) * 48271 + 12345) % MOD or 1

    def rnd():
        nonlocal s; s = s * 16807 % MOD; return s / MOD

    def rnd2():
        nonlocal s2; s2 = s2 * 16807 % MOD; return s2 / MOD

    order = []; i = 0; n_all = len(mp)
    while i < n_all:
        l = mp[i]['l']; jj = i; j = jl(l); A = XY * j / maxJ
        while jj < n_all and mp[jj]['l'] == l: jj += 1
        n = jj - i; g = 0; K = []; R = []; G = []; DX = []; DY = []
        for t in range(n):
            p = mp[i + t]
            K.append(f32(rnd() * 2 - 1)); R.append(f32(rnd() * 2 - 1))
            if p['k'] != 1:
                g += 1; G.append(g); g += 1
            else:
                G.append(g)
            if direction == 'random':
                a = rnd2() * math.pi; DX.append(f32(math.sqrt(2) * math.cos(a))); DY.append(f32(math.sqrt(2) * math.sin(a)))
            else:
                DX.append(1.0); DY.append(1.0)
        idx = list(range(n))
        if j > 0:
            fk = j / maxJ * .01
            kk = [t + K[t] * fk * n * reach for t in range(n)]
            idx.sort(key=lambda t: (G[t], kk[t]))
        for t in idx:
            p = mp[i + t]; d = jround(R[t] * A * 1000) / 1000
            p['nx'] = p['xo'] + d * DX[t]
            p['ny'] = p['yo'] + d * DY[t] if direction == 'gh' else p['yo'] - d * DY[t]   # the reel's view puts the bed's front at the bottom
            p['d'] = d
            order.append(i + t)
        i = jj
    le = -1; prev = False
    for q in order:                       # plastic only where E climbs, as on the printer and the website: E only climbs along the
        p = mp[q]                         # clean print, so a move lays plastic when it comes later in it than the last print move
        if p['k'] == 1:
            p['ext'] = q > le and prev; le = q
        else:
            p['ext'] = False
        prev = True
    return order


# ---------- writing ----------
def rewrite(code, comment, eol, repl, drop=()):
    """A G0/G1 line with some words replaced (repl: letter -> text, None to remove) and new ones appended."""
    words = WORD.findall(code); out = []; done = set()
    for L, v in words:
        U = L.upper()
        if U in drop: continue
        if U in repl:
            done.add(U)
            if repl[U] is not None: out.append(U + repl[U])
        else:
            out.append(L + v)
    for U in ('X', 'Y', 'Z', 'E', 'F'):
        if U in repl and U not in done and repl[U] is not None: out.append(U + repl[U])
    # keep the word order a slicer uses: command, X, Y, Z, E, F, then anything else
    cmd, rest = out[0], out[1:]
    rank = {'X': 0, 'Y': 1, 'Z': 2, 'E': 3, 'F': 4}
    rest.sort(key=lambda w: rank.get(w[0], 5))
    return ' '.join([cmd] + rest) + ((' ;' + comment) if comment else '') + eol


def eol_of(raw):
    return '\r\n' if raw.endswith('\r\n') else '\n'


def main(argv=None):
    ap = argparse.ArgumentParser(description='Muddle sliced G-code the way Yarden Amir\'s G-code muddler does, into a file a printer can run.')
    ap.add_argument('gcode', help='the sliced G-code (Orca, Prusa or Cura; layer markers needed)')
    j = ap.add_mutually_exclusive_group(required=True)
    j.add_argument('--jitter', type=float, help='the jitter in percent, as the gauge reads (0.3 = 0.3%%)')
    j.add_argument('--share', type=float, help='the jitter as the gauge\'s position, 0 to 1 of the max jitter')
    j.add_argument('--ramp', help='a progressive muddle: points LAYER:JITTER, like "20:0,200:0.8,300:0" (layers counted from 1, '
                   'jitter in percent). The jitter changes evenly from point to point; below the first and above the last it stays.')
    j.add_argument('--stop', type=int, help='a stop of the preset\'s route, counted from 1: its jitter')
    ap.add_argument('--preset', help='a Reel Studio preset (presets/*.json): its scene settings (and route, for --stop)')
    ap.add_argument('--max-jitter', type=float, help='the gauge\'s top in percent (site 1, or the preset\'s)')
    ap.add_argument('--shift', type=float, help='the largest X/Y shift in mm, at the top of the gauge (site 3, or the preset\'s jitterMM)')
    ap.add_argument('--reach', type=float, help='how far the shuffle carries a move, x the site\'s (site 1, or the preset\'s)')
    ap.add_argument('--seed', type=int, help='the random sequence (default 7, or the preset\'s)')
    ap.add_argument('--direction', choices=['diagonal', 'gh', 'random'], help='diagonal: X+d, Y-d, as the reel draws it; gh: X+d, Y+d, as '
                    'corrupt_gcode_v2.gh wrote it; random: each move its own direction (default diagonal, or the preset\'s)')
    ap.add_argument('--spacing', type=float, help='resample printed runs to points about this many mm apart (0: as sliced)')
    ap.add_argument('--extrude', choices=['flow', 'keep'], default='flow', help='flow: each printing move lays the slicer\'s bead '
                    'per mm along its new path; keep: each keeps its own amount (thin strands), never above 1.5x the flow')
    ap.add_argument('--thin', type=float, help='beads thinner with the jitter, 0 to 0.9 (the preset\'s look.beadThin, else 0)')
    ap.add_argument('--skirt', action='store_true', help='muddle the skirt or brim too (default: printed as sliced)')
    ap.add_argument('--out', help='the output file (default: beside the source, named for the settings)')
    ap.add_argument('--force', action='store_true', help='write it even if a move leaves the printable area')
    ap.add_argument('--dump', help=argparse.SUPPRESS)   # testing: the muddled sequence as JSON, to set beside the engine's
    a = ap.parse_args(argv)

    cfg = dict(SITE); look = {}; route = None; pname = None
    if a.preset:
        with open(a.preset, encoding='utf-8') as h: P = json.load(h)
        sc = P.get('scene', {}); look = P.get('look', {}); route = P.get('route'); pname = os.path.basename(a.preset)
        for k in SITE:
            if k in sc: cfg[k] = sc[k]
        cfg['skirt'] = bool(look.get('skirt'))
        if sc.get('toolpath'):
            tp = os.path.splitext(sc['toolpath'])[0]
            if os.path.splitext(os.path.basename(a.gcode))[0] != tp:
                print(f'note: the preset draws "{tp}"; this file is a different slice, so the print won\'t match the reel move for move')
    if a.max_jitter is not None: cfg['maxJitter'] = a.max_jitter / 100
    if a.shift is not None: cfg['jitterMM'] = a.shift
    if a.reach is not None: cfg['reach'] = a.reach
    if a.seed is not None: cfg['seed'] = a.seed
    if a.direction: cfg['muddleDir'] = a.direction
    if a.spacing is not None: cfg['spacing'] = a.spacing
    if a.skirt: cfg['skirt'] = True
    maxJ = float(cfg['maxJitter'])
    if a.stop is not None:
        if not route: raise Fail('--stop needs a --preset with a route')
        if not 1 <= a.stop <= len(route): raise Fail(f'the route has stops 1 to {len(route)}')
        share = float(route[a.stop - 1][2]); at = float(route[a.stop - 1][1])
    elif a.share is not None:
        share = a.share; at = None
    elif a.ramp:
        try:
            rpts = sorted(((int(q.split(':')[0]), float(q.split(':')[1])) for q in a.ramp.replace(' ', '').split(',') if q), key=lambda q: q[0])
        except (ValueError, IndexError):
            raise Fail('--ramp takes points like 20:0,200:0.8 (layer:jitter in percent)')
        if not rpts: raise Fail('--ramp needs at least one point')
        if min(q[1] for q in rpts) < 0: raise Fail('the jitter can\'t be below 0')
        share = max(q[1] for q in rpts) / 100 / maxJ; at = None
    else:
        share = a.jitter / 100 / maxJ; at = None
    if share < 0: raise Fail('the jitter can\'t be below 0')
    jit = jround(share * maxJ / 1e-6) * 1e-6          # the engine's exact frames step the jitter by 0.0001%
    share_eff = jit / maxJ
    ramp = None
    if a.ramp:
        at_layer = {}
        to_jit = lambda pct: jround(pct / 100 / maxJ * maxJ / 1e-6) * 1e-6

        def jit_of(l):                                # l counted from 0, as the layer markers come
            if l not in at_layer:
                L = l + 1; k = -1
                for i_, q in enumerate(rpts):
                    if q[0] <= L: k = i_
                if k < 0: pct = rpts[0][1]
                elif k == len(rpts) - 1: pct = rpts[-1][1]
                else:
                    (L0, p0), (L1, p1) = rpts[k], rpts[k + 1]
                    pct = p0 + (p1 - p0) * (L - L0) / (L1 - L0)
                at_layer[l] = to_jit(pct)
            return at_layer[l]
        ramp = ([(L, to_jit(pct)) for L, pct in rpts], jit_of)
        ramp_txt = ', '.join(f'{num(jj * 100, 4)}% at layer {L}' for L, jj in ramp[0])
    thin = a.thin if a.thin is not None else float(look.get('beadThin', 0) or 0)
    thin_f = 1 - max(0, min(.9, thin)) * max(0, min(1, share_eff))
    direction = 'random' if cfg['muddleDir'] == 'random' else ('gh' if cfg['muddleDir'] == 'gh' else 'diagonal')

    D = parse(a.gcode)
    if D['sim']:
        raise Fail('this file was sliced for a SIMULATED nozzle (Reel Studio, for the video only): the U1 has no such nozzle. '
                   'Slice the STL again for 0.8 or 0.4 and muddle that.')
    if D['arcs']:
        raise Fail(f'{D["arcs"]} arc moves (G2/G3 with X or Y) in the print: turn off arc fitting in the slicer and slice again')
    recs = D['recs']
    pts = [r for r in recs if cfg.get('skirt') or not r['f']]
    mp = respace(pts, max(.05, float(cfg['spacing']))) if float(cfg['spacing']) > 0 else [dict(p, src=p, xo=p['x'], yo=p['y'], zo=p['z']) for p in pts]
    order = muddle(mp, ramp[1] if ramp else jit, maxJ, float(cfg['jitterMM']), float(cfg['reach']), cfg['seed'], direction)

    own_lines = {r['li'] for r in pts}       # the slicer's moves the muddle rewrites (spacing can fold some into their neighbours)
    slots = {}                               # an original line -> the slots (places in the muddled sequence) it holds
    for q, p in enumerate(mp):
        slots.setdefault(p['src']['li'], []).append(q)
    for q, p in enumerate(mp):              # travels are fences: each stays in its own place
        if p['k'] != 1: assert mp[order[q]] is p, 'a travel moved'

    lines = D['lines']; first, last = D['first'], D['last']; rel_at, ereg_at, de_of = D['rel_at'], D['ereg_at'], D['de_of']
    out = []; cx = cy = 0.0; cf = 0.0; prev_of = D['prev_of']
    st = {'print': 0, 'dry': 0, 'travel': 0, 'e_clean': 0.0, 'e_new': 0.0, 'len_clean': 0.0, 'len_new': 0.0, 'longest': 0.0,
          'strands': [], 'xmin': 1e9, 'xmax': -1e9, 'ymin': 1e9, 'ymax': -1e9, 'maxratio': 0.0, 'zero': 0}
    for p in pts:
        if p['k'] == 1: st['e_clean'] += p['de']; st['len_clean'] += p['olen']

    def track(code):
        nonlocal cx, cy, cf
        for L, v in WORD.findall(code):
            if v in ('', '-', '.'): continue
            if L.upper() == 'X': cx = float(v)
            if L.upper() == 'Y': cy = float(v)
            if L.upper() == 'F': cf = float(v)

    head = (f'; G-code muddler: jitter {"up to " if ramp else ""}{num(jit * 100, 4)}% ({num(share_eff, 3)} of the {num(maxJ * 100, 3)}% gauge)'
            f'{" changing with the layers: " + ramp_txt if ramp else ""}, shift up to '
            f'{num(float(cfg["jitterMM"]) * share_eff, 3)}mm, reach {num(float(cfg["reach"]), 3)}, seed {cfg["seed"]}, {cfg["muddleDir"]}, '
            f'spacing {num(float(cfg["spacing"]), 3) + "mm" if float(cfg["spacing"]) > 0 else "as sliced"}, extrude {a.extrude}'
            f'{", beads " + num((1 - thin_f) * 100, 1) + "% thinner" if thin_f < 1 else ""}; from {os.path.basename(a.gcode)}'
            f'{" and " + pname + (" stop " + str(a.stop) if a.stop else "") if pname else ""}\n'
            '; The time and filament estimates in the header are the clean print\'s.\n')
    body_rel = rel_at[first]; head_at = None
    for li, raw in enumerate(lines):
        eol = eol_of(raw)
        if li < first or li > last:
            if li == last + 1 and not rel_at[li]:          # back to absolute E for the end G-code, where the slicer left it
                out.append(f'G92 E{num(ereg_at[li], 5)}{eol}M82{eol}')
            out.append(raw)
            code = raw.split(';', 1)[0].strip()
            if MOVE.match(code): track(code)
            continue
        if li == first:
            out.append(head.replace('\n', eol)); head_at = len(out); out.append(raw)
            if not body_rel: out.append('M83 ; the muddled print is written in relative E' + eol)
            continue
        code, _, comment = raw.rstrip('\r\n').partition(';'); code = code.strip()
        if code.startswith('M82'): continue                   # the body stays relative
        if li in slots:
            for n_, q in enumerate(slots[li]):
                p = mp[order[q]]; nx, ny = p['nx'], p['ny']
                st['xmin'] = min(st['xmin'], nx); st['xmax'] = max(st['xmax'], nx); st['ymin'] = min(st['ymin'], ny); st['ymax'] = max(st['ymax'], ny)
                if p['k'] != 1:
                    repl = {'X': num(nx, 3), 'Y': num(ny, 3)}
                    if li in de_of and not rel_at[li]: repl['E'] = num(de_of[li], 5)
                    out.append(rewrite(code, comment.strip(), eol, repl)); st['travel'] += 1
                    track(code)
                else:
                    ln = math.hypot(nx - cx, ny - cy); amt = 0.0
                    if p['ext'] and ln > 1e-3:
                        amt = p['rate'] * ln * thin_f if a.extrude == 'flow' else min(p['de'], p['rate'] * ln * KEEP_CAP)
                    w = {'X': num(nx, 3), 'Y': num(ny, 3)}
                    if p['hz']: w['Z'] = num(p['zo'], 3)
                    if amt >= 5e-6:
                        w['E'] = num(amt, 5); st['print'] += 1; st['e_new'] += amt; st['len_new'] += ln
                        st['longest'] = max(st['longest'], ln); st['strands'].append(ln)
                        if p['rate'] > 0: st['maxratio'] = max(st['maxratio'], amt / ln / p['rate'])
                    else:
                        st['dry'] += 1
                        if p['ext']: st['zero'] += 1
                    if p['fd'] > 0 and abs(p['fd'] - cf) > 1e-6:   # each move at its own speed, not the one before it in the new order
                        w['F'] = num(p['fd'], 3); cf = p['fd']
                    out.append('G1 ' + ' '.join(k + v for k, v in w.items()) + eol)
                cx, cy = nx, ny
            continue
        if li in own_lines:                                    # a move folded into its neighbours by the spacing: only its feed stays
            fw = [v for L, v in WORD.findall(code) if L.upper() == 'F']
            if fw: out.append('G1 F' + fw[0] + eol); cf = float(fw[0])
            continue
        if MOVE.match(code):                                   # skirt, retractions, Z hops, feeds: as sliced, E made relative
            if li in prev_of and (de_of.get(li) or 0) > 0 and math.hypot(cx - prev_of[li][0], cy - prev_of[li][1]) > .01:
                # the muddled move before it ended elsewhere: go to where the slicer started this one, so it lays its
                # plastic over its own length (the skirt, after a shifted travel)
                out.append(f'G0 X{num(prev_of[li][0], 3)} Y{num(prev_of[li][1], 3)}{eol}')
            if li in de_of and not rel_at[li]:
                out.append(rewrite(code, comment.strip(), eol, {'E': num(de_of[li], 5)}))
            else:
                out.append(raw)
            track(code)
            continue
        out.append(raw)

    area = D['area']; inside = True
    if area:
        inside = area[0] <= st['xmin'] and st['xmax'] <= area[1] and area[2] <= st['ymin'] and st['ymax'] <= area[3]
    if not inside and not a.force:
        raise Fail(f'the muddle takes moves off the bed: X {st["xmin"]:.1f}–{st["xmax"]:.1f}, Y {st["ymin"]:.1f}–{st["ymax"]:.1f}, '
                   f'printable X {area[0]:g}–{area[1]:g}, Y {area[2]:g}–{area[3]:g}. Lower the shift or move the object on the plate.')

    # the numbers, also written into the file's header (; muddle_... = ...) so the U1 viewer can show them
    S = sorted(st['strands']); med = S[len(S) // 2] if S else 0
    clean = sorted(p['olen'] for p in pts if p['k'] == 1)
    rep = {'jitter_pct': num(jit * 100, 4), 'gauge_share': num(share_eff, 3), 'gauge_top_pct': num(maxJ * 100, 3),
           'shift_mm': num(float(cfg['jitterMM']) * share_eff, 3), 'shift_top_mm': num(float(cfg['jitterMM']), 3),
           'reach': num(float(cfg['reach']), 3), 'seed': str(cfg['seed']), 'direction': cfg['muddleDir'],
           'spacing_mm': num(float(cfg['spacing']), 3), 'extrude': a.extrude, 'thinner_pct': num((1 - thin_f) * 100, 1),
           'skirt': 'muddled' if cfg.get('skirt') else 'as sliced', 'source': os.path.basename(a.gcode),
           'moves_muddled': str(len(mp)), 'moves_print': str(st['print']), 'moves_dry': str(st['dry']), 'moves_travel': str(st['travel']),
           'strand_longest_mm': f'{st["longest"]:.1f}', 'strand_median_mm': f'{med:.2f}',
           'clean_strand_longest_mm': f'{clean[-1] if clean else 0:.1f}', 'clean_strand_median_mm': f'{clean[len(clean) // 2] if clean else 0:.2f}',
           'filament_clean_mm': f'{st["e_clean"]:.0f}', 'filament_mm': f'{st["e_new"]:.0f}',
           'path_clean_mm': f'{st["len_clean"]:.0f}', 'path_mm': f'{st["len_new"]:.0f}', 'flow_max_ratio': f'{st["maxratio"]:.2f}',
           'bed_x': f'{st["xmin"]:.1f} {st["xmax"]:.1f}', 'bed_y': f'{st["ymin"]:.1f} {st["ymax"]:.1f}',
           'bed_check': ('inside' if inside else 'off the bed') if area else 'no printable area in the file',
           'printable_area': f'{area[0]:g} {area[1]:g} {area[2]:g} {area[3]:g}' if area else ''}
    if pname: rep['preset'] = pname + (f' stop {a.stop}' if a.stop else '')
    if ramp:
        rep['ramp'] = ' '.join(f'{L}:{num(jj * 100, 4)}' for L, jj in ramp[0])
    if head_at is not None:
        e0 = eol_of(lines[first])
        out.insert(head_at, ''.join(f'; muddle_{k} = {v}{e0}' for k, v in rep.items()))

    dst = a.out
    if not dst:
        stem = os.path.splitext(os.path.basename(a.gcode))[0]
        jtag = ' '.join(f'L{L}j{num(jj * 100, 4)}' for L, jj in ramp[0]) if ramp else 'j' + num(jit * 100, 4)
        dst = os.path.join(os.path.dirname(os.path.abspath(a.gcode)), f'{stem} muddled {jtag} s{cfg["seed"]}.gcode')
    base, ext = os.path.splitext(dst); k = 2
    if os.path.abspath(dst) == os.path.abspath(a.gcode): raise Fail('the output would overwrite the source')
    if os.path.exists(dst):            # never overwrite: a new version gets a new name, as the U1 viewer needs
        while os.path.exists(f'{base} ({k}){ext}'): k += 1
        dst = f'{base} ({k}){ext}'
    with open(dst, 'w', encoding='utf-8', newline='') as h:
        h.writelines(out)
    if a.dump:
        with open(a.dump, 'w') as h:
            json.dump({'x': [round(mp[q]['nx'], 4) for q in order], 'y': [round(mp[q]['ny'], 4) for q in order],
                       'ext': [1 if mp[q]['ext'] else 0 for q in order], 'k': [mp[q]['k'] for q in order]}, h)

    print(f'Muddled: {dst}')
    print(f'  from      {os.path.basename(a.gcode)}: {D["layers"]} layers, {len(mp):,} moves muddled'
          f'{" (skirt as sliced)" if not cfg.get("skirt") else ""}')
    print(f'  jitter    {num(jit * 100, 4)}% ({num(share_eff, 3)} of the {num(maxJ * 100, 3)}% gauge), shift up to ±{num(float(cfg["jitterMM"]) * share_eff, 3)}mm, '
 f'reach {num(float(cfg["reach"]), 3)}, seed {cfg["seed"]}, {cfg["muddleDir"]}, '
          + (f'changing with the layers: {ramp_txt}, ' if ramp else '') +
          f'{"spacing " + num(float(cfg["spacing"]), 3) + "mm" if float(cfg["spacing"]) > 0 else "spacing as sliced"}'
          + (f'; at stop {a.stop} the reel shows the print {round(at * 100)}% done, this file prints all of it' if at is not None else ''))
    print(f'  plastic   {a.extrude}' + (f', beads {num((1 - thin_f) * 100, 1)}% thinner' if thin_f < 1 else '') +
          f'; flow at most {st["maxratio"]:.2f}x the slicer\'s')
    print(f'  moves     {st["print"]:,} print, {st["dry"]:,} run dry, {st["travel"]:,} travels and wipes kept in place')
    print(f'  strands   longest {st["longest"]:.1f}mm, median {med:.2f}mm (clean: longest {clean[-1] if clean else 0:.1f}mm, '
          f'median {clean[len(clean) // 2] if clean else 0:.2f}mm)')
    print(f'  filament  {st["e_clean"] / 1000:.2f}m clean, {st["e_new"] / 1000:.2f}m muddled ({(st["e_new"] / st["e_clean"] - 1) * 100 if st["e_clean"] else 0:+.0f}%)')
    print(f'  printing  {st["len_clean"] / 1000:.1f}m of path clean, {st["len_new"] / 1000:.1f}m muddled')
    print(f'  bed       X {st["xmin"]:.1f}–{st["xmax"]:.1f}, Y {st["ymin"]:.1f}–{st["ymax"]:.1f}' +
          (f' inside the printable {area[0]:g}–{area[1]:g} x {area[2]:g}–{area[3]:g}' if area and inside else
           (' OFF THE BED (written with --force)' if area else ' (no printable area in the file to check against)')))
    return dst


if __name__ == '__main__':
    try:
        main()
    except Fail as e:
        print('Not muddled: ' + str(e)); sys.exit(2)
