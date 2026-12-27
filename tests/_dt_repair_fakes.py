"""An in-memory stand-in for the Supabase client that counts the queries it runs:
enough of the builder for ``services.dual_translation.repair`` (select / update with
eq, in_, gte, lte, order, limit)."""

import copy


class _Query:
    def __init__(self, db, table):
        self.db, self.table = db, table
        self.filters, self.fields, self.sort, self.count = [], None, None, None

    def select(self, *_a, **_k):
        return self

    def update(self, fields):
        self.fields = fields
        return self

    def _where(self, test):
        self.filters.append(test)
        return self

    def eq(self, col, value):
        return self._where(lambda r: r.get(col) == value)

    def in_(self, col, values):
        return self._where(lambda r: r.get(col) in list(values))

    def gte(self, col, value):
        return self._where(lambda r: r.get(col) is not None and r[col] >= value)

    def lte(self, col, value):
        return self._where(lambda r: r.get(col) is not None and r[col] <= value)

    def order(self, col, desc=False):
        self.sort = (col, desc)
        return self

    def limit(self, n):
        self.count = n
        return self

    def execute(self):
        self.db.queries.append((self.table, "select" if self.fields is None else "update"))
        rows = [r for r in self.db.tables.get(self.table, []) if all(f(r) for f in self.filters)]
        if self.fields is not None:
            for r in rows:
                r.update(self.fields)
        if self.sort:
            rows.sort(key=lambda r: r[self.sort[0]], reverse=self.sort[1])
        return type("Resp", (), {"data": copy.deepcopy(rows[:self.count])})()


class CountingDB:
    def __init__(self, **tables):
        self.tables, self.queries = tables, []

    def table(self, name):
        return _Query(self, name)
