/**
 * The order of each rank of a flow or state laid out by dagre (`diagram-graph.ts`), chosen to draw the fewest edge
 * crossings this search finds and, among orders that cross as little, the one closest to the author's (the order the
 * nodes are written in). It runs inside dagre, as its `customOrder` step, after dagre's own ordering: it reads the
 * ranks dagre gave every node (its long-edge and edge-label dummies too), writes each node's `order`, and dagre places
 * the drawing in that order.
 *
 * dagre's own step starts from a depth-first walk and keeps the last of its equal sweeps, so an order that is already
 * the best can come back reordered, and a small graph's best order is often missed (five screens to six backends:
 * 14 crossings where 3 is the least). Here:
 *
 * - A rank with dummies only (a label's rank, a long edge's middle) has every node with one line in and one out; its
 *   order follows the ranks around it (by the upper end, then the lower), which puts no crossing there beyond the
 *   ones its neighbours force. The search orders only the other ranks ("levels"), each pair of neighbouring levels
 *   joined by lines (direct, or through such a dummy run).
 * - Two starts: the author's order and dagre's. Each is improved by sweeps, down and up, a level at a time with its
 *   neighbours held: the barycenter order when it is better, then the best order exactly (a dynamic program over
 *   subsets) for a level of up to `EXACT_LEVEL` nodes, or swaps of neighbours for a bigger one.
 * - Where two neighbouring levels are small enough (`PAIR_BUDGET`; five by six is), every order of the smaller is
 *   tried with the best order of the other for it: the least the pair can cross, found exactly.
 * - The result and its mirror cross the same; the closer to the author's wins. Every comparison is crossings first,
 *   then how many pairs of real nodes stand against the author's order; a change is kept only when it is better, so
 *   on every tie the author's order stays.
 *
 * Deterministic: no randomness, no clock; every loop runs in a fixed order. Pure: it touches only the node labels'
 * `order`.
 */

/** The parts of dagre's internal layer graph the search reads (dagre's `customOrder` hands it over). */
export interface LayerGraph {
  nodes(): string[];
  node(v: string): {
    rank?: number;
    order?: number;
    dummy?: string;
    edgeObj?: { v: string; w: string };
  };
  edges(): { v: string; w: string; name?: string }[];
  edge(e: { v: string; w: string; name?: string }): { weight?: number };
  inEdges(v: string): { v: string; w: string; name?: string }[] | void;
  outEdges(v: string): { v: string; w: string; name?: string }[] | void;
}

/** A level of this size or less is ordered exactly (2^n subsets); a bigger one by swaps of neighbours. */
const EXACT_LEVEL = 10;
/** Most work (orders of the smaller level × the other's exact step) a pair of levels is searched exactly with. */
const PAIR_BUDGET = 400_000;
/** Most rounds of sweeps a start is improved by. */
const ROUNDS = 8;

interface Link {
  /** The node at the other level (its index in that level's node list). */
  to: number;
  weight: number;
}

/** A level: its nodes (fixed list) and their order (`pos[i]` is node i's place). */
interface Level {
  ids: string[];
  /** The author's place of each node (null for a dummy). */
  key: (number | null)[];
  up: Link[][];
  down: Link[][];
}

type Orders = number[][]; // per level: node indices, left to right

/**
 * Choose every rank's order of `g` (after dagre's own step has set `order`): fewest crossings, then closest to
 * `written` (a real node's place in the source; null for any other node). True when it differs from dagre's.
 */
export function chooseOrder(
  g: LayerGraph,
  written: (v: string) => number | null,
): boolean {
  // --- the ranks, in dagre's order ---------------------------------------------------
  const ranks = new Map<number, string[]>();
  for (const v of g.nodes()) {
    const r = g.node(v).rank;
    if (typeof r !== "number") return false; // not a plain layer graph: keep dagre's order
    const list = ranks.get(r);
    if (list) list.push(v);
    else ranks.set(r, [v]);
  }
  const rankList = [...ranks.keys()].sort((a, b) => a - b);
  const layers = rankList.map((r) =>
    ranks
      .get(r)!
      .slice()
      .sort((a, b) => (g.node(a).order ?? 0) - (g.node(b).order ?? 0)),
  );
  const isDummy = (v: string) => !!g.node(v).dummy;
  const deg = (list: unknown[] | void) => (list ? list.length : 0);
  // a dummy-only rank whose every node has one line in and one out is ordered by its neighbours
  const pure = layers.map((layer) =>
    layer.every(
      (v) => isDummy(v) && deg(g.inEdges(v)) === 1 && deg(g.outEdges(v)) === 1,
    ),
  );
  if (pure[0] || pure[pure.length - 1]) return false; // cannot happen for a dagre graph; keep dagre's order
  const levelOf = new Map<string, [number, number]>(); // node -> [level, index]
  const levelLayers: number[] = [];
  layers.forEach((layer, li) => {
    if (pure[li]) return;
    const k = levelLayers.length;
    levelLayers.push(li);
    layer.forEach((v, i) => levelOf.set(v, [k, i]));
  });
  if (levelLayers.length < 2) return false;
  const levels: Level[] = levelLayers.map((li) => ({
    ids: layers[li],
    key: layers[li].map((v) => (isDummy(v) ? null : written(v))),
    up: layers[li].map(() => []),
    down: layers[li].map(() => []),
  }));
  // lines between neighbouring levels, followed through dummy-only runs
  const weightOf = (e: { v: string; w: string; name?: string }) =>
    g.edge(e).weight ?? 1;
  const chainEnd = new Map<string, string>(); // a pure dummy -> the level node its chain reaches downward
  const downTo = (v: string): string => {
    let x = v;
    while (!levelOf.has(x)) {
      const out = g.outEdges(x)!;
      x = out[0].w;
    }
    return x;
  };
  for (const [k, lvl] of levels.entries()) {
    lvl.ids.forEach((v, i) => {
      for (const e of g.outEdges(v) ?? []) {
        const end = levelOf.has(e.w) ? e.w : downTo(e.w);
        if (!levelOf.has(e.w)) chainEnd.set(e.w, end);
        const [k2, j] = levelOf.get(end)!;
        if (k2 !== k + 1) continue; // a line that skips a level cannot be (dagre normalises every edge)
        const w = weightOf(e);
        lvl.down[i].push({ to: j, weight: w });
        levels[k2].up[j].push({ to: i, weight: w });
      }
    });
  }

  // --- the measure: crossings, then pairs against the author's order -----------------
  const gapCross = (k: number, o: Orders): number => {
    // crossings between level k and k+1
    const posB = new Array<number>(levels[k + 1].ids.length);
    o[k + 1].forEach((n, p) => (posB[n] = p));
    const segs: [number, number, number][] = [];
    o[k].forEach((n, p) => {
      for (const l of levels[k].down[n]) segs.push([p, posB[l.to], l.weight]);
    });
    let c = 0;
    for (let a = 0; a < segs.length; a++)
      for (let b = a + 1; b < segs.length; b++) {
        const [p1, q1, w1] = segs[a];
        const [p2, q2, w2] = segs[b];
        if ((p1 - p2) * (q1 - q2) < 0) c += w1 * w2;
      }
    return c;
  };
  const against = (k: number, order: number[]): number => {
    const key = levels[k].key;
    let n = 0;
    for (let a = 0; a < order.length; a++) {
      const ka = key[order[a]];
      if (ka == null) continue;
      for (let b = a + 1; b < order.length; b++) {
        const kb = key[order[b]];
        if (kb != null && ka > kb) n++;
      }
    }
    return n;
  };
  const measure = (o: Orders): [number, number] => {
    let c = 0;
    let inv = 0;
    for (let k = 0; k < levels.length; k++) {
      if (k + 1 < levels.length) c += gapCross(k, o);
      inv += against(k, o[k]);
    }
    return [c, inv];
  };
  const better = (a: [number, number], b: [number, number]) =>
    a[0] < b[0] - 1e-9 || (Math.abs(a[0] - b[0]) <= 1e-9 && a[1] < b[1]);

  // --- one level with its neighbours held ----------------------------------------
  /**
   * cost[u][v]: what u standing left of v costs: its crossings first, then whether it stands against the author's
   * order, then whether it moves (scaled by P, more than a level's pairs, so each only breaks the one before's tie).
   */
  const pairCost = (k: number, o: Orders, cur: number[]): number[][] => {
    const n = levels[k].ids.length;
    const posUp = k > 0 ? place(o[k - 1]) : null;
    const posDown = k + 1 < levels.length ? place(o[k + 1]) : null;
    const curPos = place(cur);
    const key = levels[k].key;
    const P = n * n + 1;
    const cost: number[][] = Array.from({ length: n }, () =>
      new Array<number>(n).fill(0),
    );
    for (let u = 0; u < n; u++)
      for (let v = 0; v < n; v++) {
        if (u === v) continue;
        let c = 0;
        // u left of v: a line of u to a place right of a line of v crosses it
        if (posUp)
          for (const a of levels[k].up[u])
            for (const b of levels[k].up[v])
              if (posUp[a.to] > posUp[b.to]) c += a.weight * b.weight;
        if (posDown)
          for (const a of levels[k].down[u])
            for (const b of levels[k].down[v])
              if (posDown[a.to] > posDown[b.to]) c += a.weight * b.weight;
        const ku = key[u];
        const kv = key[v];
        const inv = ku != null && kv != null && ku > kv ? 1 : 0;
        const moved = curPos[u] > curPos[v] ? 1 : 0;
        cost[u][v] = c * P * P + inv * P + moved;
      }
    return cost;
  };
  const orderCost = (cost: number[][], order: number[]) => {
    let s = 0;
    for (let a = 0; a < order.length; a++)
      for (let b = a + 1; b < order.length; b++) s += cost[order[a]][order[b]];
    return s;
  };
  /** The order of least cost, exactly: dp over the set of nodes already placed (left). */
  const exact = (cost: number[][], n: number): number[] => {
    const full = (1 << n) - 1;
    const dp = new Float64Array(1 << n).fill(Infinity);
    const from = new Int8Array(1 << n).fill(-1);
    dp[0] = 0;
    for (let mask = 0; mask < full; mask++) {
      const base = dp[mask];
      if (base === Infinity) continue;
      for (let v = 0; v < n; v++) {
        if (mask & (1 << v)) continue;
        let add = 0;
        for (let u = 0; u < n; u++) if (mask & (1 << u)) add += cost[u][v];
        const next = mask | (1 << v);
        if (base + add < dp[next]) {
          dp[next] = base + add;
          from[next] = v;
        }
      }
    }
    const out: number[] = [];
    for (let mask = full; mask; mask &= ~(1 << from[mask]))
      out.push(from[mask]);
    return out.reverse();
  };
  const swaps = (cost: number[][], order: number[]): number[] => {
    const o = order.slice();
    for (let changed = true, guard = 0; changed && guard < 50; guard++) {
      changed = false;
      for (let i = 0; i + 1 < o.length; i++)
        if (cost[o[i + 1]][o[i]] < cost[o[i]][o[i + 1]]) {
          [o[i], o[i + 1]] = [o[i + 1], o[i]];
          changed = true;
        }
    }
    return o;
  };
  const barycenter = (k: number, o: Orders): number[] => {
    const posUp = k > 0 ? place(o[k - 1]) : null;
    const posDown = k + 1 < levels.length ? place(o[k + 1]) : null;
    const cur = place(o[k]);
    const bc = (n: number) => {
      let s = 0;
      let w = 0;
      if (posUp)
        for (const l of levels[k].up[n]) {
          s += posUp[l.to];
          w += 1;
        }
      if (posDown)
        for (const l of levels[k].down[n]) {
          s += posDown[l.to];
          w += 1;
        }
      return w ? s / w : cur[n];
    };
    return o[k].slice().sort((a, b) => bc(a) - bc(b) || cur[a] - cur[b]);
  };
  const stepLevel = (k: number, o: Orders): number[] => {
    const cur = o[k];
    const n = cur.length;
    if (n < 2) return cur;
    let cost = pairCost(k, o, cur);
    let best = cur;
    let bestCost = orderCost(cost, cur);
    const bary = barycenter(k, o);
    const bCost = orderCost(cost, bary);
    if (bCost < bestCost) {
      best = bary;
      bestCost = bCost;
      cost = pairCost(k, o, best);
      bestCost = orderCost(cost, best);
    }
    const next = n <= EXACT_LEVEL ? exact(cost, n) : swaps(cost, best);
    return orderCost(cost, next) < bestCost ? next : best;
  };
  const improve = (start: Orders): Orders => {
    const o = start.map((x) => x.slice());
    let m = measure(o);
    for (let round = 0; round < ROUNDS; round++) {
      const ks = levels.map((_, k) => k);
      for (const k of round % 2 ? ks.reverse() : ks) o[k] = stepLevel(k, o);
      const m2 = measure(o);
      if (!better(m2, m)) break;
      m = m2;
    }
    return o;
  };

  // --- a pair of small neighbouring levels, exactly ---------------------------------
  const pairSearch = (start: Orders): Orders => {
    let best = start.map((x) => x.slice());
    let bestM = measure(best);
    for (let k = 0; k + 1 < levels.length; k++) {
      const a = levels[k].ids.length;
      const b = levels[k + 1].ids.length;
      // enumerate the level with fewer orders; order the other exactly for each
      const [fix, free] = a <= b ? [k, k + 1] : [k + 1, k];
      const nf = levels[fix].ids.length;
      const nn = levels[free].ids.length;
      if (nn > EXACT_LEVEL || nf < 2) continue;
      if (factorial(nf) * (1 << nn) * nn * nn > PAIR_BUDGET) continue;
      for (const perm of permutations(nf)) {
        const o = best.map((x) => x.slice());
        o[fix] = perm;
        o[free] = exact(pairCost(free, o, o[free]), nn);
        const m = measure(o);
        if (better(m, bestM)) {
          best = o;
          bestM = m;
        }
      }
    }
    return best;
  };

  // --- the starts --------------------------------------------------------------------
  const dagreOrder: Orders = levels.map((l) => l.ids.map((_, i) => i));
  const authorOrder: Orders = levels.map((l, k) => {
    // a dummy that passes through a level sits by the middle of its line's two ends (the author's places)
    const mid = l.ids.map((v, i) => {
      if (l.key[i] != null) return l.key[i]!;
      const obj = g.node(v).edgeObj;
      const ends = obj ? [written(obj.v), written(obj.w)] : [];
      const known = ends.filter((x): x is number => x != null);
      return known.length ? known.reduce((s, x) => s + x, 0) / known.length : i;
    });
    return dagreOrder[k].slice().sort((x, y) => mid[x] - mid[y] || x - y);
  });
  let best: Orders = authorOrder;
  let bestM: [number, number] = [Infinity, Infinity];
  /** Keep `o` or its mirror (which crosses the same) when better than the best so far; true when one was kept. */
  const consider = (o: Orders): boolean => {
    let kept = false;
    for (const c of [o, o.map((x) => x.slice().reverse())]) {
      const m = measure(c);
      if (better(m, bestM)) {
        best = c;
        bestM = m;
        kept = true;
      }
    }
    return kept;
  };
  for (const start of [authorOrder, dagreOrder]) consider(improve(start));
  for (let round = 0; round < 3; round++)
    if (!consider(improve(pairSearch(best)))) break;

  // --- write the order back: levels as chosen, dummy-only ranks by their neighbours --
  const pos = new Map<string, number>();
  levelLayers.forEach((li, k) =>
    best[k].forEach((n, p) => pos.set(levels[k].ids[n], p)),
  );
  layers.forEach((layer, li) => {
    if (!pure[li]) return;
    const up = (v: string): number => {
      let x = v;
      while (!pos.has(x) || pure[layerIndex(x)]) x = g.inEdges(x)![0].v;
      return pos.get(x)!;
    };
    const layerIndex = (x: string) =>
      rankList.indexOf(g.node(x).rank as number);
    const down = (v: string) => pos.get(chainEnd.get(v) ?? downTo(v))!;
    // parallel lines keep the order they had a rank above, so they never cross each other
    const prev = (v: string) => pos.get(g.inEdges(v)![0].v)!;
    const sorted = layer
      .map((v, i) => ({ v, i, u: up(v), d: down(v), p: prev(v) }))
      .sort((a, b) => a.u - b.u || a.d - b.d || a.p - b.p || a.i - b.i);
    sorted.forEach((x, p) => pos.set(x.v, p));
  });
  let moved = false;
  for (const [v, p] of pos) {
    if (g.node(v).order !== p) moved = true;
    g.node(v).order = p;
  }
  return moved;
}

function place(order: number[]): number[] {
  const p = new Array<number>(order.length);
  order.forEach((n, i) => (p[n] = i));
  return p;
}

function factorial(n: number): number {
  let f = 1;
  for (let i = 2; i <= n; i++) f *= i;
  return f;
}

/** Every order of 0..n-1, in a fixed sequence (the identity first). */
function permutations(n: number): number[][] {
  const out: number[][] = [];
  const cur: number[] = [];
  const used = new Array<boolean>(n).fill(false);
  const walk = () => {
    if (cur.length === n) {
      out.push(cur.slice());
      return;
    }
    for (let i = 0; i < n; i++) {
      if (used[i]) continue;
      used[i] = true;
      cur.push(i);
      walk();
      cur.pop();
      used[i] = false;
    }
  };
  walk();
  return out;
}
