"""Sequence-guarded Finch general task lifecycle. No network I/O under SQLite locks."""
from option_desk.config import get_settings
from option_desk.finch.general_parse import Draft, parse_turn, question, single_extract
from option_desk.finch.store import EXPIRED, FAILED, INPUT_REQUIRED, QUEUED, WORKING
from option_desk.finch.text import ft
from option_desk.general.validation import validate_general_request


class GeneralJob:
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

    def _resume(self):
        config = self.runner._config
        data = self.task.params
        if not config.general_enabled or data["version"] != 2 or data["mode"] != "general":
            self.fail()
            return
        if data["phase"] == "parse":
            previous = Draft.model_validate(data["draft"]) if data["draft"] is not None else None
            draft = parse_turn(self.task.texts[-1], previous, limit=config.max_tickers,
                               remaining=self.task.deadline_at - self.clock(),
                               extract=lambda text, seconds: single_extract(
                                   get_settings(), text, min(seconds, self.task.deadline_at - self.clock()))
                               if self.current() else {})
            if not self.current():
                return
            request = draft.request()
            if not request:
                if (self.task.input_rounds >= config.max_input_rounds or
                        self.task.deadline_at - self.clock() <= 30):
                    self.fail("insufficient_input", ft(self.lang, "err_input"))
                    return
                self.update(status=INPUT_REQUIRED, texts=[], input_rounds=self.task.input_rounds + 1,
                            questions=[{"id": "desk_inputs", "question": question(draft)}],
                            params={**data, "draft": draft.model_dump(mode="json")})
                return
            data = {**data, "phase": "analyze", "request": request, "draft": None}
            if not self.update(texts=[], params=data):
                return
        elif data["phase"] != "analyze":
            self.fail()
            return
        request = data["request"]
        names, view = validate_general_request(tickers=request["tickers"], **request["view"])
        if len(names) > config.max_tickers or request["language"] != self.lang:
            self.fail()
            return
        if self.current():
            self.runner._analyze_general(self, names, view)
