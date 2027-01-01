"""Minimal in-memory stand-in for the subset of Motor used by the query-log code."""
import copy
import re
import itertools
from datetime import datetime, timezone

from pymongo.errors import DuplicateKeyError

_ids = itertools.count(1)


def _get(doc, path):
    cur = doc
    for part in path.split("."):
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set(doc, path, value):
    parts = path.split(".")
    for part in parts[:-1]:
        doc = doc.setdefault(part, {})
    doc[parts[-1]] = value


def _unset(doc, path):
    parts = path.split(".")
    for part in parts[:-1]:
        doc = doc.get(part)
        if not isinstance(doc, dict):
            return
    doc.pop(parts[-1], None)


def _norm(v):
    if isinstance(v, datetime):
        return (v if v.tzinfo else v.replace(tzinfo=timezone.utc)).timestamp()
    return v


def _num(a, b):
    a, b = _norm(a), _norm(b)
    if isinstance(a, str) and isinstance(b, str):
        return True
    return isinstance(a, (int, float)) and not isinstance(a, bool) and isinstance(b, (int, float))


def _match_value(val, cond):
    if isinstance(cond, dict) and cond and all(k.startswith("$") for k in cond):
        for op, arg in cond.items():
            if op == "$in":
                if val not in arg:
                    return False
            elif op == "$lt":
                if not (_num(val, arg) and _norm(val) < _norm(arg)):
                    return False
            elif op == "$lte":
                if not (_num(val, arg) and _norm(val) <= _norm(arg)):
                    return False
            elif op == "$gt":
                if not (_num(val, arg) and _norm(val) > _norm(arg)):
                    return False
            elif op == "$gte":
                if not (_num(val, arg) and _norm(val) >= _norm(arg)):
                    return False
            elif op == "$ne":
                if val == arg:
                    return False
            elif op == "$elemMatch":
                if not isinstance(val, list) or not any(_match(item, arg) for item in val if isinstance(item, dict)):
                    return False
            elif op == "$regex":
                flags = re.IGNORECASE if "i" in cond.get("$options", "") else 0
                if not isinstance(val, str) or not re.search(arg, val, flags):
                    return False
            elif op == "$options":
                continue
            elif op == "$exists":
                if (val is not None) != bool(arg):
                    return False
            else:
                raise NotImplementedError(op)
        return True
    return val == cond


def _match(doc, flt):
    for key, cond in (flt or {}).items():
        if key == "$or":
            if not any(_match(doc, f) for f in cond):
                return False
        elif key == "$and":
            if not all(_match(doc, f) for f in cond):
                return False
        elif not _match_value(_get(doc, key), cond):
            return False
    return True


def _project(doc, projection):
    if not projection:
        return copy.deepcopy(doc)
    includes = [k for k, v in projection.items() if v and k != "_id"]
    if not includes:
        out = copy.deepcopy(doc)
        for k, v in projection.items():
            if not v:
                _unset(out, k)
        return out
    out: dict = {}
    for path in includes:
        val = _get(doc, path)
        if val is not None or path in doc:
            _set(out, path, copy.deepcopy(val))
    if projection.get("_id", 1) and "_id" in doc:
        out["_id"] = doc["_id"]
    return out


class FakeCursor:
    def __init__(self, docs, projection=None):
        self._docs = docs
        self._projection = projection
        self._i = 0

    def sort(self, key, direction=1):
        specs = key if isinstance(key, list) else [(key, direction)]
        for field, d in reversed(specs):  # stable sorts, least significant key first
            self._docs = sorted(
                self._docs,
                key=lambda doc, f=field: (_get(doc, f) is None, _norm(_get(doc, f))),
                reverse=d < 0,
            )
        return self

    def skip(self, n):
        self._docs = self._docs[n:]
        return self

    def limit(self, n):
        self._docs = self._docs[:n]
        return self

    async def to_list(self, length=None):
        docs = self._docs if length is None else self._docs[:length]
        return [_project(d, self._projection) for d in docs]

    def __aiter__(self):
        self._i = 0
        return self

    async def __anext__(self):
        if self._i >= len(self._docs):
            raise StopAsyncIteration
        doc = self._docs[self._i]
        self._i += 1
        return _project(doc, self._projection)


class UpdateResult:
    def __init__(self, matched=0, modified=0, upserted=False):
        self.matched_count = matched
        self.modified_count = modified
        self.upserted_id = True if upserted else None


class FakeCollection:
    def __init__(self, docs=None):
        self.docs = []
        self.unique_fields: list[list[str]] = []
        for d in docs or []:
            self._insert(copy.deepcopy(d))

    async def create_index(self, keys, unique=False, **kwargs):
        if unique:
            fields = [keys] if isinstance(keys, str) else [k if isinstance(k, str) else k[0] for k in keys]
            # compound/array-valued indexes (identities.*) are not enforced by the fake
            if all("." not in f for f in fields):
                self.unique_fields.append(fields)

    def _check_unique(self, doc, ignore=None):
        for fields in self.unique_fields:
            key = tuple(_get(doc, f) for f in fields)
            if all(v is None for v in key):
                continue
            for other in self.docs:
                if other is ignore or other is doc:
                    continue
                if tuple(_get(other, f) for f in fields) == key:
                    raise DuplicateKeyError(f"duplicate key on {fields}")

    def _insert(self, doc):
        doc.setdefault("_id", next(_ids))
        self._check_unique(doc)
        self.docs.append(doc)
        return doc

    async def insert_one(self, doc):
        self._insert(copy.deepcopy(doc))

    async def find_one(self, flt=None, projection=None):
        for d in self.docs:
            if _match(d, flt):
                return _project(d, projection)
        return None

    def find(self, flt=None, projection=None):
        return FakeCursor([d for d in self.docs if _match(d, flt)], projection)

    async def count_documents(self, flt=None):
        return sum(1 for d in self.docs if _match(d, flt))

    @staticmethod
    def _apply(target, update):
        before = copy.deepcopy(target)
        for path, value in update.get("$set", {}).items():
            _set(target, path, copy.deepcopy(value))
        for path in update.get("$unset", {}):
            _unset(target, path)
        for path, value in update.get("$push", {}).items():
            current = _get(target, path)
            _set(target, path, (current or []) + [copy.deepcopy(value)])
        for path, cond in update.get("$pull", {}).items():
            current = _get(target, path) or []
            _set(target, path, [item for item in current if not (isinstance(item, dict) and _match(item, cond))])
        return before != target

    async def update_one(self, flt, update, upsert=False):
        target = next((d for d in self.docs if _match(d, flt)), None)
        if target is None:
            if not upsert:
                return UpdateResult()
            target = self._insert({k: v for k, v in flt.items() if not k.startswith("$")})
            self._apply(target, update)
            return UpdateResult(0, 0, upserted=True)
        changed = self._apply(target, update)
        self._check_unique(target)
        return UpdateResult(1, 1 if changed else 0)

    async def update_many(self, flt, update):
        matched = modified = 0
        for d in self.docs:
            if _match(d, flt):
                matched += 1
                modified += 1 if self._apply(d, update) else 0
        return UpdateResult(matched, modified)

    async def delete_one(self, flt):
        for i, d in enumerate(self.docs):
            if _match(d, flt):
                del self.docs[i]
                return

    async def delete_many(self, flt):
        keep = [d for d in self.docs if not _match(d, flt)]
        removed = len(self.docs) - len(keep)
        self.docs = keep
        return removed


class FakeDB:
    def __init__(self, **collections):
        self._c = {name: FakeCollection(docs) for name, docs in collections.items()}

    def __getitem__(self, name):
        return self._c.setdefault(name, FakeCollection())

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)
        return self[name]
