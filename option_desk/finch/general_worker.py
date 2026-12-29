"""Sequence-guarded Finch general task lifecycle. No network I/O under SQLite locks."""
from option_desk.config import get_settings
from option_desk.finch.general_parse import Draft, parse_turn, question, single_extract
from option_desk.finch.job import OwnedJob
from option_desk.finch.store import INPUT_REQUIRED
from option_desk.finch.text import ft
from option_desk.general.validation import validate_general_request


class GeneralJob(OwnedJob):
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
