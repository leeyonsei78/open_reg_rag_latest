"""Version graph: bi-temporal validity over document versions and provisions.

Conventions
-----------
* Effective windows are half-open: a version is in force on date d iff
  ``effective_from <= d < effective_to`` (``effective_to=None`` means open ended).
* Dates are ISO strings ``YYYY-MM-DD``; lexicographic order == chronological order.
* ``valid_version_ids(ref_date, event_date)`` returns every version that is
  legally citable for a query: the versions in force at the reference date
  (latest or as-of date) and, when an event date is given (부칙 경과규정),
  the versions in force at the event date (행위 시법).
"""
from __future__ import annotations

from collections import defaultdict

from .schemas import DocumentVersion, Provision


class VersionGraph:
    def __init__(self, versions: list[DocumentVersion], provisions: list[Provision]):
        self.versions: dict[str, DocumentVersion] = {v.version_id: v for v in versions}
        self.provisions: dict[str, Provision] = {p.provision_id: p for p in provisions}
        self.versions_by_doc: dict[str, list[DocumentVersion]] = defaultdict(list)
        for v in versions:
            self.versions_by_doc[v.doc_id].append(v)
        for vs in self.versions_by_doc.values():
            vs.sort(key=lambda v: v.effective_from)
        self.provisions_by_version: dict[str, list[Provision]] = defaultdict(list)
        for p in provisions:
            self.provisions_by_version[p.version_id].append(p)
        for ps in self.provisions_by_version.values():
            ps.sort(key=lambda p: p.provision_id)
        self.children_by_doc: dict[str, list[str]] = defaultdict(list)
        for v in versions:
            if v.parent_doc_id:
                if v.doc_id not in self.children_by_doc[v.parent_doc_id]:
                    self.children_by_doc[v.parent_doc_id].append(v.doc_id)

    # ------------------------------------------------------------------ time
    def in_force(self, version_id: str, date: str) -> bool:
        v = self.versions.get(version_id)
        if v is None:
            return False
        return v.effective_from <= date and (v.effective_to is None or date < v.effective_to)

    def provision_in_force(self, provision_id: str, date: str) -> bool:
        p = self.provisions.get(provision_id)
        if p is None:
            return False
        return p.effective_from <= date and (p.effective_to is None or date < p.effective_to)

    def active_versions(self, doc_id: str, date: str) -> list[DocumentVersion]:
        return [v for v in self.versions_by_doc.get(doc_id, []) if self.in_force(v.version_id, date)]

    def valid_version_ids(self, ref_date: str, event_date: str | None = None) -> set[str]:
        dates = [ref_date] + ([event_date] if event_date else [])
        return {vid for vid in self.versions if any(self.in_force(vid, d) for d in dates)}

    # ------------------------------------------------------------- hierarchy
    def related_doc_ids(self, doc_ids: list[str]) -> set[str]:
        out: set[str] = set()
        for d in doc_ids:
            out.add(d)
            out.update(self.children_by_doc.get(d, []))
            for v in self.versions_by_doc.get(d, []):
                if v.parent_doc_id:
                    out.add(v.parent_doc_id)
        return out

    # ------------------------------------------------------------ comparison
    def comparison_version_ids(self, doc_ids: list[str], ref_date: str) -> set[str]:
        """Versions a conflict/deletion query may legitimately compare against.

        For every doc in the (hierarchy-expanded) scope: the versions in force at
        ``ref_date`` plus the immediately preceding version of the same doc
        (the 'old rule' that an amendment replaced). Returned ids are extras;
        callers treat them as ``comparison`` role, excluded from retrieval drift.
        """
        out: set[str] = set()
        for doc_id in self.related_doc_ids(doc_ids):
            vs = self.versions_by_doc.get(doc_id, [])
            vs_sorted = sorted(vs, key=lambda v: v.effective_from)
            active_idx = [i for i, v in enumerate(vs_sorted) if self.in_force(v.version_id, ref_date)]
            for i in active_idx:
                out.add(vs_sorted[i].version_id)
                if i > 0:
                    out.add(vs_sorted[i - 1].version_id)
        return out

    # ---------------------------------------------------------------- misc
    def doc_provisions(self, doc_ids: list[str], versions: set[str] | None = None) -> list[Provision]:
        docs = self.related_doc_ids(doc_ids)
        out = [p for p in self.provisions.values() if p.doc_id in docs and (versions is None or p.version_id in versions)]
        out.sort(key=lambda p: (p.doc_id, p.effective_from, p.provision_id))
        return out

    def cite(self, provision_id: str) -> tuple[str, str] | None:
        p = self.provisions.get(provision_id)
        if p is None:
            return None
        return (p.version_id, p.provision_id)
