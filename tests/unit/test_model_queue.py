"""Whose turn it is at the model: first sentences first, one reader counts once, nobody starves."""

from __future__ import annotations

import asyncio
import contextvars
import random
import threading
import time

import pytest

from backend.ai_engine.model_queue import LineFull, ModelLine, Place


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


class Model:
    """Writes until it is told to stop: ``answer`` lets one question end, by name."""

    def __init__(self):
        self.asked: list[str] = []
        self._ends: dict[str, threading.Event] = {}

    def question(self, name: str):
        end = self._ends[name] = threading.Event()

        def ask() -> None:
            self.asked.append(name)
            assert end.wait(5), f"nobody let {name} end"

        return ask

    def answer(self, *names: str) -> None:
        for name in names:
            self._ends[name].set()

    async def is_asked(self, *names: str) -> None:
        """All of these by now, and nothing else."""
        while sorted(self.asked) != sorted(names):
            assert set(self.asked) <= set(names), self.asked
            await asyncio.sleep(0.001)


def _told(place: Place) -> tuple[list[int], asyncio.Task]:
    """What the reader of ``place`` is told, as it comes."""
    told: list[int] = []

    async def _reads() -> None:
        async for ahead in place:
            told.append(ahead)

    return told, asyncio.create_task(_reads())


async def _until(condition) -> None:
    while not condition():
        await asyncio.sleep(0.001)


def _async(test):
    """Runs it, and not for ever."""

    def run() -> None:
        asyncio.run(asyncio.wait_for(test(), 10))

    run.__name__, run.__doc__ = test.__name__, test.__doc__
    return run


def _order(*readers: tuple[str, int]) -> str:
    """Who was answered when, everybody being there from the start and one at a time."""
    log: list[str] = []

    async def go() -> None:
        line = ModelLine()

        async def read(place: Place) -> None:
            with place:
                async for _ahead in place:
                    pass

        places = [line.join(name, [lambda name=name: log.append(name)] * n) for name, n in readers]
        await asyncio.gather(*map(read, places))
        assert len(line) == line.waiting == 0

    asyncio.run(asyncio.wait_for(go(), 5))
    return "".join(log)


def test_everybody_gets_a_first_answer_before_anybody_a_second():
    assert _order(("a", 3), ("b", 1), ("c", 2)) == "abc" + "ac" + "a"


def test_one_reader_alone_is_never_held_up():
    assert _order(("a", 5)) == "aaaaa"


def test_two_notices_of_one_reader_count_as_one():
    # a's second notice waits until b has had as many turns as a.
    log = _order(("a", 2), ("a", 2), ("b", 2))
    assert sorted(log[:2]) == ["a", "b"]


@_async
async def test_with_two_slots_two_notices_are_read_at_once():
    line, model = ModelLine(slots=2), Model()
    with (
        line.join("a", [model.question("a1")]),
        line.join("b", [model.question("b1")]),
        line.join("c", [model.question("c1")]) as c,
    ):
        told, reads = _told(c)
        await model.is_asked("a1", "b1")
        await _until(lambda: told == [1])
        model.answer("b1")
        await model.is_asked("a1", "b1", "c1")
        model.answer("a1", "c1")
        await reads
        assert told[:2] == [1, 0]


@_async
async def test_a_notice_with_nobody_behind_it_has_two_questions_asked_at_once():
    line, model = ModelLine(slots=2), Model()
    with line.join("a", [model.question(f"a{n}") for n in (1, 2, 3, 4, 5)]) as a:
        told, reads = _told(a)
        await _until(lambda: told == [0])
        assert model.asked == ["a1"]  # nothing beside the first: it would come later
        model.answer("a1")
        await model.is_asked("a1", "a2", "a3")
        model.answer("a3")  # whichever ends first
        await model.is_asked("a1", "a2", "a3", "a4")
        with line.join("b", [model.question("b1"), model.question("b2")]) as b:
            _told_b, reads_b = _told(b)
            model.answer("a2")
            await model.is_asked("a1", "a2", "a3", "a4", "b1")
            model.answer("a4")  # b has had one turn and a four, but b1 has not ended
            await model.is_asked("a1", "a2", "a3", "a4", "b1", "a5")
            model.answer("b1")
            await model.is_asked("a1", "a2", "a3", "a4", "b1", "a5", "b2")
            model.answer("b2", "a5")
            await reads_b
        await reads


@_async
async def test_one_question_at_a_time_where_there_is_one_slot():
    line, model = ModelLine(), Model()
    with line.join("a", [model.question("a1"), model.question("a2")]) as a:
        told, reads = _told(a)
        await _until(lambda: told == [0])  # its turn
        assert model.asked == ["a1"] and line.waiting == 0
        model.answer("a1")
        await _until(lambda: told == [0, 0])
        await model.is_asked("a1", "a2")
        model.answer("a2")
        await reads
    assert told == [0, 0, 0]  # its turn, and two answers


@_async
async def test_says_how_many_are_ahead_and_only_when_it_changes():
    line, model = ModelLine(), Model()
    with line.join("a", [model.question("a1")]), line.join("c", [model.question("c1")]) as c:
        with line.join("b", [model.question("b1")]) as b:
            (told_b, reads_b), (told_c, reads_c) = _told(b), _told(c)
            await _until(lambda: told_b and told_c)
            assert (told_c, told_b) == ([1], [2])  # c was there first
            assert line.waiting == 2
            model.answer("a1")  # c's turn; for b one less
            await model.is_asked("a1", "c1")
            await _until(lambda: told_b == [2, 1])
            model.answer("c1")
            await reads_c
            model.answer("b1")
            await reads_b
            assert (told_c, told_b) == ([1, 0, 0], [2, 1, 0, 0])


@_async
async def test_who_leaves_the_line_holds_nobody_up():
    line, model = ModelLine(), Model()
    with line.join("a", [model.question("a1")]), line.join("c", [model.question("c1")]) as c:
        with line.join("b", [model.question("b1")]):
            pass
        told, reads = _told(c)
        await _until(lambda: told == [1])
        model.answer("a1")
        await model.is_asked("a1", "c1")
        model.answer("c1")
        await reads


@_async
async def test_what_is_being_written_when_the_reader_leaves_is_written_to_the_end():
    """The model cannot do two things in one place, and what it has written has been spent."""
    line, model, over = ModelLine(), Model(), []
    with line.join("a", [model.question("a1"), model.question("a2")], lambda: over.append("a")):
        await model.is_asked("a1")
    with line.join("b", [model.question("b1")], lambda: over.append("b")) as b:
        told, reads = _told(b)
        await _until(lambda: told == [1])
        assert model.asked == ["a1"] and len(line) == 1 and not over
        model.answer("a1")
        await model.is_asked("a1", "b1")  # and never a2
        assert over == ["a"]
        model.answer("b1")
        await reads
        assert over == ["a"]
    assert over == ["a", "b"]


@_async
async def test_newcomers_cannot_hold_up_for_ever_who_has_begun():
    clock = Clock()
    line, model = ModelLine(patience=60, clock=clock), Model()
    with line.join("long", [model.question(f"long{n}") for n in (1, 2, 3)]):
        await model.is_asked("long1")
        with line.join("new", [model.question("new1")]):
            model.answer("long1")
            await model.is_asked("long1", "new1")  # had no turn yet, so it goes first
            clock.now = 61
            with line.join("newer", [model.question("newer1")]):
                model.answer("new1")  # the long one has waited a minute: its turn
                await model.is_asked("long1", "new1", "long2")
                model.answer("long2")
                await model.is_asked("long1", "new1", "long2", "newer1")
                model.answer("newer1")
                await model.is_asked("long1", "new1", "long2", "newer1", "long3")
                model.answer("long3")


@_async
async def test_a_question_that_breaks_ends_the_reading_and_gives_the_turn_back():
    def breaks() -> None:
        raise ValueError("no such thing")

    line, model = ModelLine(), Model()
    with pytest.raises(ValueError, match="no such thing"), line.join("a", [breaks]) as a:
        async for _ahead in a:
            pass
    with line.join("b", [model.question("b1")]):
        await model.is_asked("b1")
        model.answer("b1")


@_async
async def test_every_question_knows_the_request_it_belongs_to():
    """The turn is given by whoever ends before; the time left is not theirs."""
    request = contextvars.ContextVar("request", default="nobody")
    line, seen, model = ModelLine(slots=2), [], Model()

    async def read(name: str) -> None:
        request.set(name)
        with line.join(name, [lambda: seen.append((name, request.get()))] * 3) as place:
            async for _ahead in place:
                pass

    with line.join("first", [model.question("x")]), line.join("second", [model.question("y")]):
        both = [asyncio.create_task(read(name)) for name in "ab"]
        await _until(lambda: line.waiting == 2)
        model.answer("x", "y")
        await asyncio.gather(*both)
    assert len(seen) == 6 and all(name == known for name, known in seen)


def test_a_full_line_takes_nobody_in_and_opens_again():
    line = ModelLine(room=2)
    with line.join("a"):
        with line.join("b"):
            with pytest.raises(LineFull):
                line.join("c")
        with line.join("c"):
            assert len(line) == 2
    assert len(line) == 0


@pytest.mark.parametrize("slots", [1, 3])
@pytest.mark.parametrize("seed", range(4))
def test_a_crowd_that_comes_and_goes_as_it_likes(seed, slots):
    """Sixty notices, some given up half way, some with a question that breaks: every
    question is asked once, never more than ``slots`` at a time, every notice is paid for
    once and after its last answer, and at the end the line is as it was."""
    chance, line, lock = random.Random(seed), ModelLine(slots=slots, room=60), threading.Lock()
    readers = [f"reader {chance.randrange(40)}" for _ in range(60)]
    now = most = 0

    async def one(n: int) -> None:
        questions, stays, breaks = chance.randrange(9), chance.random() < 0.7, chance.random() < 0.1
        leaves_after, paid = chance.randrange(4), []
        asked: list[int] = []
        ended: list[int] = []

        def ask(k: int, takes: float) -> None:
            nonlocal now, most
            with lock:
                asked.append(k)
                now += 1
                most = max(most, now)
            time.sleep(takes)
            with lock:
                now -= 1
                ended.append(k)
            if breaks and k == questions - 1:
                raise RuntimeError("broke")

        await asyncio.sleep(chance.random() / 50)
        told: list[int] = []
        takes = [chance.random() / 400 for _ in range(questions)]
        work = (lambda k=k, t=t: ask(k, t) for k, t in enumerate(takes))
        try:
            with line.join(readers[n], work, lambda: paid.append(len(ended))) as place:
                async for ahead in place:
                    told.append(ahead)
                    if not stays and len(told) > leaves_after:
                        break
        except RuntimeError:
            assert breaks
        else:
            assert not (stays and breaks and questions), "a question that broke was not told"
        await _until(lambda: paid)

        assert sorted(asked) == sorted(ended) == list(range(len(asked))) and paid == [len(asked)], n
        if stays:
            assert len(asked) == questions
        waited = [a for a in told if a]
        assert told == waited + [0] * (len(told) - len(waited))
        if readers.count(readers[n]) == 1:  # a second notice of one reader may be overtaken
            assert waited == sorted(set(waited), reverse=True)

    async def crowd() -> None:
        await asyncio.wait_for(asyncio.gather(*(one(n) for n in range(60))), 20)

    asyncio.run(crowd())
    assert most == slots and now == 0
    assert (len(line), line.waiting, line._free, +line._turns) == (0, 0, slots, {})
