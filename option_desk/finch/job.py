"""Only the worker holding the current database sequence may publish a task result."""
from abc import ABC, abstractmethod

from option_desk.finch.store import EXPIRED, FAILED, INPUT_REQUIRED, QUEUED, WORKING
from option_desk.finch.text import ft


class OwnedJob(ABC):
    def __init__(self, runner, task):
        self.runner = runner
        self.store = runner._store
        self.clock = runner._clock
        self.task = task
        self.task_id = task.merchant_task_id
        self.lang = task.language

    def _expired(self, now):
        if now < self.task.deadline_at:
            return False
        self.store.transition(self.task_id, {WORKING}, expected_sequence=self.task.sequence,
                              now=now, status=EXPIRED, texts=[], params=None, questions=None)
        return True

    def current(self):
        row = self.store.get_task(self.task_id)
        return bool(row and row.status == WORKING and row.sequence == self.task.sequence
                    and not self._expired(self.clock()))

    def update(self, **fields):
        # Waiting for another writer may use up the remaining deadline. Sample
        # the clock under the write lock, then atomically check ownership by CAS.
        with self.store.transaction():
            now = self.clock()
            if self._expired(now):
                return False
            if fields.get("status") == INPUT_REQUIRED and self.task.deadline_at - now <= 30:
                fields = dict(status=FAILED, texts=[], params=None, questions=None,
                              error_code="insufficient_input", error_message=ft(self.lang, "err_input"))
            updated = self.store.transition(self.task_id, {WORKING}, expected_sequence=self.task.sequence,
                                            now=now, **fields)
            if updated:
                self.task = updated
            return bool(updated)

    def fail(self, code="analysis_failed", message=None):
        self.update(status=FAILED, texts=[], params=None, questions=None, error_code=code,
                    error_message=message or ft(self.lang, "err_analysis"))

    def process(self):
        # A resumed analysis is still in the same input round. A new answer
        # explicitly resets progress to zero in TaskService.supplement.
        previous = self.task.progress_percent or 0
        stage = self.task.progress_stage if previous >= 5 else None
        claimed = self.store.transition(self.task_id, {QUEUED}, expected_sequence=self.task.sequence,
                                        now=self.clock(), status=WORKING, progress_percent=max(previous, 5),
                                        progress_stage=stage or ft(self.lang, "stage_starting"))
        if not claimed:
            return
        self.task = claimed
        try:
            if self.current():
                self._resume()
        except Exception:
            # Neither raw user text nor provider diagnostics belong in logs or the poll response.
            self.fail()

    @abstractmethod
    def _resume(self):
        """Run the claimed job without holding the store's write lock."""
