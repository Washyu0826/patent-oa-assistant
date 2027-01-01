"""Whose turn it is at the model.

The model answers ``LLM_SLOTS`` questions at the same time, and a notice has many. Whenever
it has answered one:

* whoever has not had a turn yet goes first, in the order they came;
* the others follow by how many turns they have had, so a notice with 18 claims cannot
  hold up ten short ones. Two notices of one reader count as one;
* nobody waits longer than ``patience`` for the next turn while others are let past. It
  has to be longer than a full line needs for one turn each (40 readers, six seconds):
  with one minute, readers who had their first sentence went ahead of some who had
  nothing, and those waited 314 s instead of 233;
* a notice with nobody behind it may have several questions asked side by side, but only
  when its first answer is there: a second question beside the first makes the model write
  more slowly, and the reader wait longer for the first sentence.

Waiting takes no thread. What the rules read is on the page at once, however many are in
line; before, 40 readers held 40 threads and the last of them waited three minutes for
the deadline.

One line for one process: a second worker would keep a second one.
"""

from __future__ import annotations

import asyncio
import contextvars
import time
from collections import Counter
from collections.abc import Callable, Iterable

from backend.shared.config import settings

Question = Callable[[], None]  # blocks until the model has answered


class LineFull(Exception):
    """So many are waiting that another place in the line would promise nothing."""


class Place:
    """One notice in the line, with its questions. Used as a context and with ``async for``:

    how many are ahead, each time that changes, until its first turn has come; then 0,
    once for that turn and once after every answer. Leaving the context gives the place up,
    however the reading ends. What the model is writing by then it writes to the end, and
    only then does the next one get its turn.
    """

    def __init__(
        self, line: ModelLine, reader: str, number: int, questions: Iterable[Question], over: Callable[[], None]
    ):
        self._line, self._reader, self._number = line, reader, number
        self._questions, self._over = iter(questions), over
        self._request = contextvars.copy_context()  # whose questions these are, and until when
        self._asking = 0  # questions the model is answering now
        self._answers = 0
        self._told: int | None = None
        self._news = self._begun = False
        self._failed: BaseException | None = None
        self._changed = asyncio.Event()
        self._wait()

    def _wait(self) -> None:
        self._next = next(self._questions, None)
        self._since = self._line._clock()

    def _ask(self) -> None:
        question = self._next
        self._wait()
        self._asking += 1
        if not self._begun:
            self._begun = self._news = True
        answered = asyncio.get_running_loop().run_in_executor(None, self._request.copy().run, question)
        answered.add_done_callback(self._answered)

    def _answered(self, question: asyncio.Future) -> None:
        self._asking -= 1
        self._answers += 1
        self._news = True
        self._failed = self._failed or question.exception()
        self._line._next(after=self)

    def __aiter__(self) -> Place:
        return self

    async def __anext__(self) -> int:
        while not self._news:
            if self._next is None and not self._asking:
                raise StopAsyncIteration
            if not self._begun and (ahead := self._line._position(self)) != self._told:
                self._told = ahead
                return ahead
            self._changed.clear()
            await self._changed.wait()
        self._news = False
        if self._failed:
            raise self._failed
        return 0

    def __enter__(self) -> Place:
        return self

    def __exit__(self, *_exc: object) -> None:
        self._line._leave(self)


class ModelLine:
    def __init__(
        self, slots: int = 1, room: int = 40, patience: float = 300.0, clock: Callable[[], float] = time.monotonic
    ):
        self.slots, self.room, self.patience = max(1, slots), room, patience
        self._clock = clock
        self._free = self.slots
        self._arrivals = 0
        self._places: list[Place] = []  # every notice being read
        self._turns: Counter[str] = Counter()  # how many its reader has had

    def __len__(self) -> int:
        return len(self._places)

    @property
    def waiting(self) -> int:
        """The notices of which the model is reading nothing at the moment."""
        return sum(p._next is not None and not p._asking for p in self._places)

    def join(
        self, reader: str, questions: Iterable[Question] = (), over: Callable[[], None] = lambda: None
    ) -> Place:
        """``over`` is called once: when the place is given up and its last question answered."""
        if len(self._places) >= self.room:
            raise LineFull(f"{len(self._places)} notices are being read")
        self._arrivals += 1
        place = Place(self, reader, self._arrivals, questions, over)
        self._places.append(place)
        self._call()
        return place

    def _in_order(self) -> list[Place]:
        now = self._clock()

        def rank(p: Place) -> tuple:
            turns = self._turns[p._reader]
            if turns and now - p._since > self.patience:
                return (0, p._since, p._number)
            return (1, turns, p._number)

        may_ask = (p for p in self._places if p._next and (p._answers or not p._asking))
        return sorted(may_ask, key=rank)

    def _position(self, place: Place) -> int:
        """The turns that end before this one starts: those before it, and one of those now."""
        return self._in_order().index(place) + 1

    def _call(self) -> None:
        while self._free and (order := self._in_order()):
            self._free -= 1
            self._turns[order[0]._reader] += 1
            order[0]._ask()
        for p in self._places:
            p._changed.set()

    def _next(self, after: Place) -> None:
        self._free += 1
        self._call()
        if after not in self._places and not after._asking:
            after._over()

    def _leave(self, place: Place) -> None:
        place._next = None
        self._places.remove(place)
        if not any(p._reader == place._reader for p in self._places):
            del self._turns[place._reader]
        self._call()
        if not place._asking:
            place._over()


LINE = ModelLine(settings.LLM_SLOTS, settings.EXPLAIN_ROOM)
