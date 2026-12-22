---
format: native
syntax: 1
---
## Axes {#axes}

A date axis, a time-of-day axis, a lane of marks only, and labelled ticks.

```diagram #by-date
kind: timeline
title: Rollout by date
axis: {kind: date, from: 2026-11-13, to: 2026-12-04, ticks: [2026-11-16, {at: 2026-11-23, label: Freeze}, 2026-11-30]}
lanes:
  - label: Build
    bars:
      - {from: 2026-11-13, to: 2026-11-15, label: Schema}
      - {from: 2026-11-24, to: 2026-11-27, label: Review and the deploy window that follows it}
      - {from: 2026-11-30, to: 2026-12-04, label: The release and the long tail of fixes after it}
    marks:
      - {at: 2026-11-13, label: Kickoff}
      - {at: 2026-12-04, label: Ship}
  - label: Announce
    marks:
      - {at: 2026-11-20, label: Draft}
```

```diagram #by-time
kind: timeline
title: One release day
axis: {kind: time, from: 08:00, to: "18:00", ticks: [09:00, 12:00, {at: 15:30, label: Cutoff}]}
lanes:
  - label: Deploy
    bars:
      - {from: 09:30, to: 11:00, label: Canary}
      - {from: 13:00, to: 17:45}
  - label: Checks
    marks:
      - {at: 08:00, label: Open}
      - {at: 18:00, label: Close}
```

```diagram #by-number
kind: timeline
title: Labelled numeric ticks
axis: {unit: weeks, from: 0, to: 8, ticks: [0, {at: 4, label: Midpoint}, 8]}
lanes:
  - label: Milestones
    marks:
      - {at: 0, label: Start}
      - {at: 8, label: End}
```
