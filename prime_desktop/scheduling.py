"""Bounded parallelism and resource exclusion for workspace and desktop operations."""
from contextlib import contextmanager
import threading


class Deferred(RuntimeError):
    """A step was paused/cancelled before it began; it has no side effects."""


def conflict(one, two):
    """Claims are (resource, mode); workspace parents overlap their descendants."""
    left, lm = one
    right, rm = two
    overlap = left == right or left.startswith(right + '/') or right.startswith(left + '/')
    if not overlap or (lm == rm == 'read'):
        return False
    # Independent report writers use unique filenames in a common output folder.
    if left == right and lm == rm == 'append':
        return False
    return True


class ResourceGate:
    def __init__(self):
        self.condition = threading.Condition()
        self.active = {}

    @contextmanager
    def hold(self, claims, *, wait=True, allowed=lambda: True):
        ticket = object()
        with self.condition:
            while True:
                if not allowed():
                    raise Deferred('Task control changed before this step started.')
                blocked = any(conflict(a,b) for a in claims for group in self.active.values() for b in group)
                if not blocked:
                    self.active[ticket] = claims
                    break
                if not wait:
                    from .tools import ToolError
                    raise ToolError('Another task is using that file or app resource. Wait for it to finish, or submit a plan.')
                self.condition.wait(0.1)
        try:
            yield
        finally:
            with self.condition:
                self.active.pop(ticket, None)
                self.condition.notify_all()


class BoundedProvider:
    """One limit covers planning, answers and cloud tools, across all workers."""
    def __init__(self, provider, maximum=3):
        self.provider = provider
        self.slots = threading.BoundedSemaphore(maximum)

    def settings(self):
        return self.provider.settings()

    def complete(self, *args, **kwargs):
        with self.slots:
            return self.provider.complete(*args, **kwargs)
