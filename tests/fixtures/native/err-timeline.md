---
format: native
syntax: 1
---
```diagram #dates
kind: timeline
title: Bad dates
axis: {kind: date, from: 2026-11-13, to: 2026-02-30, ticks: [2026-11-40, {at: 2026-11-20}]}
lanes:
  - label: A
    marks:
      - {at: 2027-01-01, label: Late}
  - label: Empty
```

```diagram #times
kind: timeline
title: Bad times
axis: {kind: time, from: 08:00, to: 25:00}
lanes:
  - label: B
    bars:
      - {from: 9, to: 10:00}
```

```diagram #numbers
kind: timeline
title: A date on a number axis
axis: {unit: days, from: 2026-11-13, to: 10}
lanes:
  - label: C
    bars: []
```
