/**
 * Synthetic flow and state fixtures for the graph layout's tests. They reproduce the shapes of real drawings that
 * read badly on the old grid, with made-up labels:
 *
 * - F1: a down-flow, A to B, C and D, each to E (one column of seven crossings on the old grid);
 * - F2: a 23-node right-flow in 5 groups, a chain with 7 labelled skip edges (3,691 px wide on the old grid);
 * - F3: a 14-node down-flow with 19 edges, several labelled skips (20 crossings on the old grid);
 * - F4: a 6-state diagram with labelled back edges (903 px wide on the old grid);
 * - AT: a flow the author placed on the grid (`at`), which keeps the grid layout byte for byte;
 * - G9: a down-flow of five screens, each to two or three of six backends, written in an order that crosses 30 times;
 *   dagre's own order drew it with 14 crossings where some order of the two ranks has 3 (`G9_DAGRE_CROSSINGS`).
 */

import type { GraphSpec } from "../../src/lib/native/diagram-layout";

export interface GraphFixture {
  name: string;
  kind: "flow" | "state";
  spec: GraphSpec;
}

const n = (id: string, label: string) => ({ id, label });
const e = (from: string, to: string, label: string | null = null) => ({
  from,
  to,
  label,
});

export const F1: GraphFixture = {
  name: "F1",
  kind: "flow",
  spec: {
    direction: "down",
    nodes: [
      n("a", "Request in"),
      n("b", "Check cache"),
      n("c", "Query index"),
      n("d", "Ask upstream"),
      n("e", "Merge answer"),
    ],
    edges: [
      e("a", "b"),
      e("a", "c"),
      e("a", "d"),
      e("b", "e"),
      e("c", "e"),
      e("d", "e"),
    ],
  },
};

const F2_GROUPS: [string, string, string[]][] = [
  ["intake", "Intake", ["i1", "i2", "i3", "i4", "i5"]],
  ["parse", "Parse", ["p1", "p2", "p3", "p4"]],
  ["enrich", "Enrich", ["n1", "n2", "n3", "n4", "n5"]],
  ["decide", "Decide", ["d1", "d2", "d3", "d4"]],
  ["deliver", "Deliver", ["o1", "o2", "o3", "o4", "o5"]],
];
const F2_LABELS: Record<string, string> = {
  i1: "Receive mail",
  i2: "Strip quoted",
  i3: "Detect language",
  i4: "Split parts",
  i5: "Queue batch",
  p1: "Extract fields",
  p2: "Normalise dates",
  p3: "Resolve names",
  p4: "Validate shape",
  n1: "Lookup customer",
  n2: "Fetch history",
  n3: "Score risk",
  n4: "Tag topics",
  n5: "Attach links",
  d1: "Rule engine",
  d2: "Model review",
  d3: "Human review",
  d4: "Final verdict",
  o1: "Write record",
  o2: "Notify owner",
  o3: "Send reply",
  o4: "Archive mail",
  o5: "Report metrics",
};
const F2_CHAIN = F2_GROUPS.flatMap((g) => g[2]);

export const F2: GraphFixture = {
  name: "F2",
  kind: "flow",
  spec: {
    direction: "right",
    nodes: F2_CHAIN.map((id) => n(id, F2_LABELS[id])),
    groups: F2_GROUPS.map(([id, label, nodes]) => ({ id, label, nodes })),
    edges: [
      ...F2_CHAIN.slice(1).map((id, i) => e(F2_CHAIN[i], id)),
      e("i3", "p1", "only if text"),
      e("p4", "d3", "invalid"),
      e("n3", "d2", "high risk"),
      e("d1", "d4", "clear"),
      e("d2", "d4", "yes"),
      e("d3", "o3", "cancel"),
      e("i5", "n1", "skip parse"),
    ],
  },
};

const F3_IDS = "s v q x y m r w k t u h f z".split(" ");
const F3_LABELS: Record<string, string> = {
  s: "Start job",
  v: "Validate input",
  q: "Queue work",
  x: "Extract text",
  y: "OCR pages",
  m: "Merge pages",
  r: "Review needed?",
  w: "Wait for human",
  k: "Apply fixes",
  t: "Translate",
  u: "Summarise",
  h: "Hand off",
  f: "Fail job",
  z: "Done",
};

export const F3: GraphFixture = {
  name: "F3",
  kind: "flow",
  spec: {
    direction: "down",
    nodes: F3_IDS.map((id) => n(id, F3_LABELS[id])),
    edges: [
      e("s", "v"),
      e("v", "q", "ok"),
      e("v", "f", "invalid"),
      e("q", "x"),
      e("q", "y", "scanned"),
      e("x", "m"),
      e("y", "m"),
      e("m", "r"),
      e("r", "w", "yes"),
      e("r", "t", "no"),
      e("w", "k"),
      e("k", "t"),
      e("w", "f", "cancel"),
      e("t", "u"),
      e("u", "h"),
      e("h", "z"),
      e("x", "t", "extract, only if short"),
      e("f", "z"),
      e("q", "f", "timeout"),
    ],
  },
};

export const F4: GraphFixture = {
  name: "F4",
  kind: "state",
  spec: {
    direction: "right",
    initial: "draft",
    final: ["closed"],
    nodes: [
      n("draft", "Draft"),
      n("review", "In review"),
      n("approved", "Approved"),
      n("sent", "Sent"),
      n("failed", "Failed"),
      n("closed", "Closed"),
    ],
    edges: [
      e("draft", "review", "submit"),
      e("review", "approved", "approve"),
      e("review", "draft", "request changes"),
      e("approved", "sent", "send"),
      e("sent", "failed", "bounce"),
      e("failed", "approved", "retry"),
      e("failed", "draft", "edit"),
      e("sent", "closed", "confirm"),
      e("approved", "draft", "reopen"),
      e("review", "closed", "withdraw"),
    ],
  },
};

/** An author's grid: every node placed with `at`, a group, a loop, a way back and Hangul labels. */
export const AT: GraphFixture = {
  name: "AT",
  kind: "flow",
  spec: {
    direction: "right",
    nodes: [
      { id: "a", label: "Client", shape: "pill", at: [0, 0] },
      { id: "b", label: "API gateway", sub: "FastAPI", at: [0, 1] },
      { id: "c", label: "저장소", shape: "store", at: [1, 2], tone: "store" },
      { id: "d", label: "Worker", at: [0, 2] },
      {
        id: "e",
        label: "Ledger",
        shape: "entity",
        fields: ["id", "amount"],
        at: [1, 0],
      },
    ],
    groups: [{ id: "g", label: "Edge", nodes: ["a", "b"] }],
    edges: [
      { from: "a", to: "b", label: "request" },
      { from: "b", to: "c", label: "한국어 라벨", style: "dashed" },
      { from: "b", to: "d" },
      { from: "d", to: "d", label: "retry" },
      { from: "c", to: "a", tone: "bad" },
      { from: "c", to: "e", label: "write" },
    ],
  },
};

/** A state machine on the author's grid. */
export const AT_STATE: GraphFixture = {
  name: "AT_STATE",
  kind: "state",
  spec: {
    direction: "down",
    initial: "idle",
    final: ["done"],
    nodes: [
      { id: "idle", label: "Idle", at: [0, 0] },
      { id: "run", label: "Running", at: [1, 0] },
      { id: "wait", label: "Waiting", at: [1, 1] },
      { id: "done", label: "Done", at: [2, 0] },
    ],
    edges: [
      { from: "idle", to: "run", label: "start" },
      { from: "run", to: "wait", label: "block" },
      { from: "wait", to: "run", label: "wake" },
      { from: "run", to: "done", label: "finish" },
    ],
  },
};

/** A plain right-flow of seven steps: too long for either column as written; it wraps into rows. */
export const CHAIN: GraphFixture = {
  name: "CHAIN",
  kind: "flow",
  spec: {
    direction: "right",
    nodes: Array.from({ length: 7 }, (_, i) => n(`n${i}`, `Step name ${i}`)),
    edges: Array.from({ length: 6 }, (_, i) =>
      e(`n${i}`, `n${i + 1}`, i === 2 ? "then" : null),
    ),
  },
};

/** The screens and backends of G9, in the order they are written. */
export const G9_SCREENS = ["signin", "home", "search", "settings", "checkout"];
export const G9_BACKENDS = [
  "auth",
  "feed",
  "index",
  "profile",
  "payments",
  "notify",
];
/** G9's crossings as dagre's own order drew it (before the order search). */
export const G9_DAGRE_CROSSINGS = 14;

export const G9: GraphFixture = {
  name: "G9",
  kind: "flow",
  spec: {
    direction: "down",
    nodes: [
      n("signin", "Sign-in screen"),
      n("home", "Home feed"),
      n("search", "Search page"),
      n("settings", "Settings"),
      n("checkout", "Checkout"),
      n("auth", "Auth API"),
      n("feed", "Feed service"),
      n("index", "Search index"),
      n("profile", "Profile store"),
      n("payments", "Payments"),
      n("notify", "Notifications"),
    ],
    edges: [
      e("signin", "profile"),
      e("signin", "index"),
      e("signin", "notify"),
      e("home", "payments"),
      e("home", "feed"),
      e("home", "profile"),
      e("search", "auth"),
      e("search", "payments"),
      e("settings", "feed"),
      e("settings", "auth"),
      e("settings", "payments"),
      e("checkout", "profile"),
      e("checkout", "notify"),
    ],
  },
};

export const ALL = [F1, F2, F3, F4];
