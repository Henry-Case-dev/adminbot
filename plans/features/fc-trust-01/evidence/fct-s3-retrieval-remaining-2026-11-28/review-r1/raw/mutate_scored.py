import io, sys
p = r"C:\Users\main\.config\opencode\WorkspaceData\worktrees\c742e4de9e92c489\fct-s3-retrieval-remaining-e65dddfd6207-00957d67\services\factcheck_service.py"
s = io.open(p, encoding="utf-8").read()
old = '"evidence_refs": [rid for _s, rid in scored],'
new = '"evidence_refs": [rid for _s, rid in scored[:2]],'
assert s.count(old) == 1, s.count(old)
io.open(p, "w", encoding="utf-8", newline="").write(s.replace(old, new))
print("mut2 applied")
