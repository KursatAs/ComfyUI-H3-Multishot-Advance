# -*- coding: utf-8 -*-
"""Memory-bank data structures for H3 Multishot Advance."""


class _H3ChainBank:
    """Bounded bank containing pinned first entries and a recency tail."""

    def __init__(self, num_fix=1, max_size=3):
        self.num_fix = max(0, int(num_fix))
        self.max_size = max(1, int(max_size))
        self._entries = []

    def add(self, frame):
        self._entries.append(frame)
        # KursatAs 2026-08-23: Retain only entries that frames() can expose.
        keep_fixed = min(self.num_fix, self.max_size)
        keep_tail = self.max_size - keep_fixed
        if len(self._entries) > keep_fixed + keep_tail:
            head = self._entries[:keep_fixed]
            # KursatAs 2026-08-23: A -0 slice returns the full list, not none.
            tail = self._entries[-keep_tail:] if keep_tail > 0 else []
            self._entries = head + tail

    def frames(self):
        fixed = self._entries[:min(self.num_fix, self.max_size)]
        tail = self._entries[len(fixed):]
        keep = self.max_size - len(fixed)
        if keep <= 0:
            return list(fixed)
        return list(fixed) + (list(tail[-keep:]) if keep > 0 else [])

    def latest(self):
        return self._entries[-1] if self._entries else None

    def describe(self):
        fixed = min(self.num_fix, self.max_size, len(self._entries))
        total = len(self.frames())
        return f"{total} slot(s) [{fixed} pinned + {total - fixed} recent]"
