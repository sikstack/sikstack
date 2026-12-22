---
format: native
syntax: 1
title: Drawn layout fixtures
tags: [diagrams, fixtures]
---
## Drawings {#drawings}

Synthetic diagrams for the drawn-layout check and the render.

```diagram #f1
kind: flow
title: "Answering a request"
direction: down
nodes:
  - {id: a, label: "Request in"}
  - {id: b, label: "Check cache"}
  - {id: c, label: "Query index"}
  - {id: d, label: "Ask upstream"}
  - {id: e, label: "Merge answer"}
edges:
  - {from: a, to: b}
  - {from: a, to: c}
  - {from: a, to: d}
  - {from: b, to: e}
  - {from: c, to: e}
  - {from: d, to: e}
```

```diagram #f2
kind: flow
title: "The mail pipeline"
direction: right
nodes:
  - {id: i1, label: "Receive mail"}
  - {id: i2, label: "Strip quoted"}
  - {id: i3, label: "Detect language"}
  - {id: i4, label: "Split parts"}
  - {id: i5, label: "Queue batch"}
  - {id: p1, label: "Extract fields"}
  - {id: p2, label: "Normalise dates"}
  - {id: p3, label: "Resolve names"}
  - {id: p4, label: "Validate shape"}
  - {id: n1, label: "Lookup customer"}
  - {id: n2, label: "Fetch history"}
  - {id: n3, label: "Score risk"}
  - {id: n4, label: "Tag topics"}
  - {id: n5, label: "Attach links"}
  - {id: d1, label: "Rule engine"}
  - {id: d2, label: "Model review"}
  - {id: d3, label: "Human review"}
  - {id: d4, label: "Final verdict"}
  - {id: o1, label: "Write record"}
  - {id: o2, label: "Notify owner"}
  - {id: o3, label: "Send reply"}
  - {id: o4, label: "Archive mail"}
  - {id: o5, label: "Report metrics"}
groups:
  - {id: intake, label: "Intake", nodes: [i1, i2, i3, i4, i5]}
  - {id: parse, label: "Parse", nodes: [p1, p2, p3, p4]}
  - {id: enrich, label: "Enrich", nodes: [n1, n2, n3, n4, n5]}
  - {id: decide, label: "Decide", nodes: [d1, d2, d3, d4]}
  - {id: deliver, label: "Deliver", nodes: [o1, o2, o3, o4, o5]}
edges:
  - {from: i1, to: i2}
  - {from: i2, to: i3}
  - {from: i3, to: i4}
  - {from: i4, to: i5}
  - {from: i5, to: p1}
  - {from: p1, to: p2}
  - {from: p2, to: p3}
  - {from: p3, to: p4}
  - {from: p4, to: n1}
  - {from: n1, to: n2}
  - {from: n2, to: n3}
  - {from: n3, to: n4}
  - {from: n4, to: n5}
  - {from: n5, to: d1}
  - {from: d1, to: d2}
  - {from: d2, to: d3}
  - {from: d3, to: d4}
  - {from: d4, to: o1}
  - {from: o1, to: o2}
  - {from: o2, to: o3}
  - {from: o3, to: o4}
  - {from: o4, to: o5}
  - {from: i3, to: p1, label: "only if text"}
  - {from: p4, to: d3, label: "invalid"}
  - {from: n3, to: d2, label: "high risk"}
  - {from: d1, to: d4, label: "clear"}
  - {from: d2, to: d4, label: "yes"}
  - {from: d3, to: o3, label: "cancel"}
  - {from: i5, to: n1, label: "skip parse"}
```

```diagram #f3
kind: flow
title: "A document job"
direction: down
nodes:
  - {id: s, label: "Start job"}
  - {id: v, label: "Validate input"}
  - {id: q, label: "Queue work"}
  - {id: x, label: "Extract text"}
  - {id: y, label: "OCR pages"}
  - {id: m, label: "Merge pages"}
  - {id: r, label: "Review needed?"}
  - {id: w, label: "Wait for human"}
  - {id: k, label: "Apply fixes"}
  - {id: t, label: "Translate"}
  - {id: u, label: "Summarise"}
  - {id: h, label: "Hand off"}
  - {id: f, label: "Fail job"}
  - {id: z, label: "Done"}
edges:
  - {from: s, to: v}
  - {from: v, to: q, label: "ok"}
  - {from: v, to: f, label: "invalid"}
  - {from: q, to: x}
  - {from: q, to: y, label: "scanned"}
  - {from: x, to: m}
  - {from: y, to: m}
  - {from: m, to: r}
  - {from: r, to: w, label: "yes"}
  - {from: r, to: t, label: "no"}
  - {from: w, to: k}
  - {from: k, to: t}
  - {from: w, to: f, label: "cancel"}
  - {from: t, to: u}
  - {from: u, to: h}
  - {from: h, to: z}
  - {from: x, to: t, label: "extract, only if short"}
  - {from: f, to: z}
  - {from: q, to: f, label: "timeout"}
```

```diagram #f4
kind: state
title: "A letter's states"
direction: right
initial: draft
final: [closed]
nodes:
  - {id: draft, label: "Draft"}
  - {id: review, label: "In review"}
  - {id: approved, label: "Approved"}
  - {id: sent, label: "Sent"}
  - {id: failed, label: "Failed"}
  - {id: closed, label: "Closed"}
edges:
  - {from: draft, to: review, label: "submit"}
  - {from: review, to: approved, label: "approve"}
  - {from: review, to: draft, label: "request changes"}
  - {from: approved, to: sent, label: "send"}
  - {from: sent, to: failed, label: "bounce"}
  - {from: failed, to: approved, label: "retry"}
  - {from: failed, to: draft, label: "edit"}
  - {from: sent, to: closed, label: "confirm"}
  - {from: approved, to: draft, label: "reopen"}
  - {from: review, to: closed, label: "withdraw"}
```

```diagram #chain
kind: flow
title: "Seven steps"
direction: right
nodes:
  - {id: n0, label: "Step name 0"}
  - {id: n1, label: "Step name 1"}
  - {id: n2, label: "Step name 2"}
  - {id: n3, label: "Step name 3"}
  - {id: n4, label: "Step name 4"}
  - {id: n5, label: "Step name 5"}
  - {id: n6, label: "Step name 6"}
edges:
  - {from: n0, to: n1}
  - {from: n1, to: n2}
  - {from: n2, to: n3, label: "then"}
  - {from: n3, to: n4}
  - {from: n4, to: n5}
  - {from: n5, to: n6}
```

```diagram #grid
kind: flow
title: "Nine stages on a grid"
direction: right
nodes:
  - {id: g0, label: "Stage 1", at: [0, 0]}
  - {id: g1, label: "Stage 2", at: [0, 1]}
  - {id: g2, label: "Stage 3", at: [0, 2]}
  - {id: g3, label: "Stage 4", at: [0, 3]}
  - {id: g4, label: "Stage 5", at: [0, 4]}
  - {id: g5, label: "Stage 6", at: [0, 5]}
  - {id: g6, label: "Stage 7", at: [0, 6]}
  - {id: g7, label: "Stage 8", at: [0, 7]}
  - {id: g8, label: "Stage 9", at: [0, 8]}
edges:
  - {from: g0, to: g1}
  - {from: g1, to: g2}
  - {from: g2, to: g3}
  - {from: g3, to: g4, label: "hand over"}
  - {from: g4, to: g5}
  - {from: g5, to: g6}
  - {from: g6, to: g7}
  - {from: g7, to: g8}
```

```diagram #s5
kind: sequence
title: "A request through five services"
actors:
  - {id: a0, label: "Browser"}
  - {id: a1, label: "Web app"}
  - {id: a2, label: "API server"}
  - {id: a3, label: "Search index"}
  - {id: a4, label: "Mail relay"}
steps:
  - {from: a0, to: a1, label: "step 1: send the request on"}
  - {from: a1, to: a2, label: "step 2: send the request on"}
  - {from: a2, to: a3, label: "step 3: send the request on"}
  - {from: a3, to: a4, label: "step 4: send the request on"}
  - {from: a4, to: a0, label: "step 5: send the request on"}
  - {from: a0, to: a1, label: "step 6: send the request on"}
  - {from: a1, to: a2, label: "step 7: send the request on"}
  - {from: a2, to: a3, label: "step 8: send the request on"}
  - {from: a3, to: a4, label: "step 9: send the request on"}
  - {from: a4, to: a0, label: "step 10: send the request on", note: "a note that is long enough to need wrapping in the figure"}
  - {from: a0, to: a1, label: "step 11: send the request on"}
```

```diagram #t1
kind: timeline
title: Rollout by date
axis: {kind: date, from: 2026-11-13, to: 2026-12-04, ticks: [2026-11-16, {at: 2026-11-23, label: Freeze}, 2026-11-30]}
lanes:
  - label: Build
    bars:
      - {from: 2026-11-13, to: 2026-11-15, label: Schema}
      - {from: 2026-11-24, to: 2026-11-27, label: Review and the deploy window that follows it}
    marks:
      - {at: 2026-11-13, label: Kickoff}
      - {at: 2026-12-04, label: Ship}
```

```diagram #c1
kind: chart
title: Requests by service
type: bar
x: {label: Service, categories: [Search and retrieval, Mail relay, Audit log, Web app]}
y: {label: Requests}
series:
  - {name: Requests, values: [124800, 3200, 870, 56000]}
```

```diagram #g9
kind: flow
title: "Five screens to six backends"
direction: down
nodes:
  - {id: signin, label: "Sign-in screen"}
  - {id: home, label: "Home feed"}
  - {id: search, label: "Search page"}
  - {id: settings, label: "Settings"}
  - {id: checkout, label: "Checkout"}
  - {id: auth, label: "Auth API"}
  - {id: feed, label: "Feed service"}
  - {id: index, label: "Search index"}
  - {id: profile, label: "Profile store"}
  - {id: payments, label: "Payments"}
  - {id: notify, label: "Notifications"}
edges:
  - {from: signin, to: profile}
  - {from: signin, to: index}
  - {from: signin, to: notify}
  - {from: home, to: payments}
  - {from: home, to: feed}
  - {from: home, to: profile}
  - {from: search, to: auth}
  - {from: search, to: payments}
  - {from: settings, to: feed}
  - {from: settings, to: auth}
  - {from: settings, to: payments}
  - {from: checkout, to: profile}
  - {from: checkout, to: notify}
```

```diagram #t7
kind: timeline
title: The incident by the minute
axis: {kind: time, from: "11:00", to: "13:00", ticks: ["11:00", "11:30", "12:00", "12:28", "12:30", "13:00"]}
lanes:
  - label: Pages
    bars:
      - {from: "11:30", to: "12:28", label: Degraded}
    marks:
      - {at: "12:30", label: Fixed}
```

```diagram #t7d
kind: timeline
title: The rollout by date
axis: {kind: date, from: 2026-10-01, to: 2026-12-01, ticks: [2026-10-01, 2026-10-15, 2026-11-01, 2026-11-13, 2026-11-16, 2026-12-01]}
lanes:
  - label: Build
    bars:
      - {from: 2026-10-01, to: 2026-11-13, label: Schema and API}
  - label: Ship
    bars:
      - {from: 2026-11-16, to: 2026-12-01, label: Staged rollout}
```

```diagram #t8
kind: timeline
title: The release week
axis: {kind: number, unit: day, from: 0, to: 100}
lanes:
  - label: Build
    bars:
      - {from: 0, to: 55, label: Implementation}
      - {from: 57, to: 61, label: Deploy freeze window}
  - label: Review
    bars:
      - {from: 20, to: 70, label: Review}
      - {from: 92, to: 96, label: Final sign-off by the owners}
```
