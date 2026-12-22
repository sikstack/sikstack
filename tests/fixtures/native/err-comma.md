---
format: native
syntax: 1
---
An unquoted comma inside a `{…}` value is one problem per value, never an unknown field per fragment.

```diagram #commas
kind: flow
title: Commas
nodes:
  - {id: a, label: Read, sub: links, titles, dates}
  - {id: b, label: "Quoted, so fine", sub: "links, titles"}
  - {id: c, label: Write, sub: one, two}
edges:
  - {from: a, to: b}
```
