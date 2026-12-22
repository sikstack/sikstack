---
title: "How a B-tree index finds a row"
format: native
syntax: 1
lang: en
summary: What a database index is made of, why a lookup in a table of a billion rows reads only four pages, and when an index does not help.
---
## The problem an index solves {#problem}

A table is stored as a pile of pages in no useful order. To answer `WHERE customer_id = 4821`, a database with no index has one option: read every page and test every row. That is a **sequential scan**, and its cost grows with the table. At a thousand rows nobody notices. At a hundred million rows the same query takes minutes, and it takes them every time it runs.

An index is a second, much smaller structure that is kept in order. It holds the indexed values and, beside each one, the place of its row in the table. Because it is sorted, the database can search it the way you search a dictionary: open near the middle, see which half the word is in, and repeat. The structure almost every database uses for this is the **B-tree**, described by Bayer and McCreight in 1972 and still the default index in [PostgreSQL](https://www.postgresql.org/docs/current/btree.html), MySQL and SQLite.

> [!NOTE] What this document covers
> The B-tree as PostgreSQL builds it, which is strictly a B+-tree: every row pointer lives in the bottom level. The ideas carry over to other databases; the page size and the plan output are PostgreSQL's.

## The shape of a B-tree {#shape}

A binary search tree has two children a node. A B-tree has hundreds. That one difference is the whole design, and it exists because of how disks and memory are read.

### Pages, not nodes {#pages}

A database reads and writes storage in fixed-size **pages**, 8 kB each in PostgreSQL. Reading one byte of a page costs the same as reading all of it, so a good structure puts as much useful information in each page as it can. A B-tree makes every node exactly one page. An inner page holds a sorted list of separator keys and, between them, pointers to child pages. A leaf page holds the keys themselves, each with a pointer to its row in the table, and a link to the next leaf.

#### Fan-out {#fan-out}

The number of children an inner page points to is its **fan-out**. With an 8 kB page and an integer key, a page holds a few hundred entries, so the fan-out is a few hundred. Wider keys lower it: an index on a long text column fits fewer entries in a page, and the tree grows taller for the same number of rows.

### Why the tree stays shallow {#shallow}

Each level multiplies the number of keys the tree can reach by the fan-out. The height therefore grows with the logarithm of the row count, and the base of that logarithm is large.

```formula #height
tex: 'h \approx \log_{f} N'
alt: h is approximately the logarithm of N to the base f
reading: 'The height of the tree is about the logarithm of the number of keys, taken to the base of the fan-out.'
where:
  - sym: 'h'
    means: 'the height: the number of pages read to reach a leaf'
  - sym: 'f'
    means: 'the fan-out: the children of one inner page'
  - sym: 'N'
    means: 'the number of keys in the index'
```

With a fan-out of 300, three levels reach 27 million keys and four levels reach 8.1 billion. A lookup in a table of a billion rows reads four index pages, and the top two are almost always in memory already.

## Following one lookup {#lookup}

Take the query `WHERE customer_id = 4821`. The database starts at the root page, which is always at a known address. It binary-searches the separator keys in that page, finds the two that 4821 falls between, and follows the pointer between them to a child page. It repeats this on each inner page until it reaches a leaf. In the leaf it finds the entry for 4821, which holds the row's address in the table (the *heap*), and reads that one page.

```diagram #lookup-path
kind: flow
title: One lookup, four page reads
caption: Three index pages, then the table page that holds the row.
direction: right
nodes:
  - {id: root, label: Root page, sub: keys 1 to 9M}
  - {id: inner, label: Inner page, sub: "keys 3,000 to 6,000"}
  - {id: leaf, label: Leaf page, sub: "keys 4,800 to 4,899", tone: accent}
  - {id: heap, label: Table page, sub: the row itself, shape: store, tone: store}
  - {id: next, label: Next leaf, sub: "keys 4,900 to 4,999", tone: muted}
edges:
  - {from: root, to: inner, label: "4821 is under 6,000"}
  - {from: inner, to: leaf, label: "4821 is under 4,900"}
  - {from: leaf, to: heap, label: row address}
  - {from: leaf, to: next, label: range scan, style: dashed}
```

The dashed edge is what makes a B-tree good at ranges. Leaves are linked in key order, so `WHERE customer_id BETWEEN 4800 AND 5200` descends the tree once, then walks sideways from leaf to leaf without climbing back up.

## Index types compared {#compared}

The B-tree is the default because it answers the most kinds of question. PostgreSQL ships other index types for the cases it handles badly.

| Index | Equality | Range | Sorted output | Size | Cost of a write | Use it for |
|:--|:--|:--|:--|:--|:--|:--|
| B-tree | Yes | Yes | Yes | About 2% to 10% of the table a column | Low: one leaf page, sometimes a split | Almost everything: ids, timestamps, names, foreign keys |
| Hash | Yes | No | No | Similar to a B-tree | Low | Equality on long values, where the key itself is too wide to store well |
| GIN | Contains | No | No | Often larger than the column it indexes | High: one row can add many entries | Arrays, `jsonb` and full-text search, where one row holds many values |
| BRIN | Coarse | Coarse | No | A few pages for a table of any size | Very low | Huge append-only tables whose rows arrive in order, such as logs by time |

Read the table by its emptiest row. A hash index cannot return rows in order and cannot answer `<` at all, which is why it is rare. A BRIN index is tiny because it stores only the smallest and largest value of each run of pages, which helps only when nearby rows hold nearby values.

## Reading a query plan {#plan}

An index exists to be used, and the only way to know that it is used is to ask the planner. This statement builds a two-column index and then asks how one query would run.

```sql title="orders.sql"
CREATE INDEX orders_customer_created_idx
    ON orders (customer_id, created_at);

EXPLAIN ANALYZE
SELECT id, total
  FROM orders
 WHERE customer_id = 4821
   AND created_at >= DATE '2026-01-01';
```

The answer, on a sample table of 40 million orders, names the index and shows how little work the query did.

```text title="The plan"
Index Scan using orders_customer_created_idx on orders  (cost=0.56..21.84 rows=9 width=12) (actual time=0.031..0.052 rows=11 loops=1)
  Index Cond: ((customer_id = 4821) AND (created_at >= '2026-01-01'::date))
Planning Time: 0.118 ms
Execution Time: 0.074 ms
```

Three things to read, in this order:

1. **The first words.** `Index Scan` means the tree was descended. `Seq Scan` on a large table means it was not, and the rest of this document is about why.
2. **`Index Cond`.** Both conditions are inside it, so both columns of the index narrowed the search. A condition listed under `Filter` instead was checked row by row after the index had done its part.
3. **`rows`, estimated against actual.** The planner guessed 9 and found 11. When the two differ by a factor of a hundred, the table's statistics are stale and `ANALYZE orders` is the first thing to run.

> [!IMPORTANT] Column order is part of the index
> An index on `(customer_id, created_at)` is sorted by customer first. It answers a query on `customer_id` alone, and it does not answer a query on `created_at` alone: those rows are scattered through every customer's range.

## When an index does not help {#limits}

An index is not free, and it is not always chosen.

- **The query wants most of the table.** If a condition matches a third of the rows, following a pointer for each one is slower than reading the table straight through. The planner knows this and picks the sequential scan on purpose.
- **The column is wrapped in a function.** `WHERE lower(email) = 'a@example.com'` cannot use an index on `email`, because the tree is sorted by the stored value, not by its lower-case form. Index the expression itself.
- **The pattern starts with a wildcard.** `LIKE 'smith%'` is a range and uses the tree. `LIKE '%smith'` has no known first letter to descend by.
- **Every write pays for it.** Each index on a table is one more structure to update on every `INSERT` and on most `UPDATE`s. Ten indexes on a write-heavy table can cost more than they save.

> [!WARNING] An unused index still costs writes
> PostgreSQL counts how often each index is scanned in `pg_stat_user_indexes`. An index whose `idx_scan` stays at zero for a month is paying the write cost and returning nothing.

So measure before adding one. The advice is older than relational databases:

> We should forget about small efficiencies, say about 97% of the time: premature optimization is the root of all evil.
>
> Donald Knuth, *Structured Programming with go to Statements*, 1974

The other 3% is where an index belongs: a query that runs often, on a table that is large, with a condition that keeps few rows.
