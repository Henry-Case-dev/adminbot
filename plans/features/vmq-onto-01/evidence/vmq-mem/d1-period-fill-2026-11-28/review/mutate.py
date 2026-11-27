import sys, io
path, mode = sys.argv[1], sys.argv[2]
src = io.open(path, encoding="utf-8").read()
OLD = '''        admissible = [row for row in profile_rows
                      if not _prov.is_self_referential_origin(
                          row.get("origin"))]
        if allow_replace and bound and admissible:
            rows = [row for row in rows
                    if not (isinstance(row, dict) and row.get("period_fill"))]
        return self._rag_append_period_rows(rows, admissible, limit)'''
assert src.count(OLD) == 1, src.count(OLD)
if mode == "a":
    NEW = '''        if allow_replace and bound:
            rows = [row for row in rows
                    if not (isinstance(row, dict) and row.get("period_fill"))]
        return self._rag_append_period_rows(rows, profile_rows, limit)'''
elif mode == "b":
    NEW = OLD.replace("if allow_replace and bound and admissible:",
                      "if bound and admissible:")
else:
    raise SystemExit("mode?")
io.open(path, "w", encoding="utf-8", newline="").write(src.replace(OLD, NEW))
print("mutated", mode)
