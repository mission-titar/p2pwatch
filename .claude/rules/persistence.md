---
paths:
  - "packages/crawler/src/p2pwatch/adapters/driven/persistence_sqlite/**"
  - "packages/crawler/tests/adapters/driven/persistence_sqlite/**"
---

# SQLite persistence

- Every row is read by column name through `NamedRow`, which refuses a read by index or by unpacking; the SQL console alone keeps positional rows, on a cursor of its own.
- `SqliteDatabaseConnector` opens every connection, the readers' included, through its scopes, a subclass of `ConnectionScope` per kind of connection, in its module, which alone sets their row factory.
- It opens every connection as a scope, entered by `with` or `async with`, whose exit closes it: no other code closes one.
- A scope never entered opens nothing and warns `ResourceWarning` at its destruction, which fails the test that dropped it.
- It migrates both databases, keeping a pre-migration copy beside a database before a migration marked `-- migration: copy-before`, and never deleting one: mark a migration that rewrites rows.
