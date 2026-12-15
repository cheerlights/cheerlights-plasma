"""The timer that starts the program again after a stray Ctrl-C, with a pretend board and clock."""

import sys
import types
from pathlib import Path

import pytest


@pytest.fixture
def board(monkeypatch):
    board = types.SimpleNamespace(now=0, resets=0, timer=None)

    def timer(period, callback):
        board.period, board.timer = period, callback
        return types.SimpleNamespace(deinit=lambda: setattr(board, "timer", None))

    def reset():
        board.resets += 1

    machine = types.ModuleType("machine")
    machine.Timer, machine.reset = timer, reset
    monkeypatch.setitem(sys.modules, "machine", machine)
    monkeypatch.delitem(sys.modules, "watch", raising=False)
    import watch

    monkeypatch.setattr(watch, "time", types.SimpleNamespace(ticks_ms=lambda: board.now, ticks_diff=lambda a, b: a - b))
    session = types.ModuleType("__main__")
    monkeypatch.setattr(watch, "__main__", session)
    board.session = session
    watch.start()
    session.app = "ours"  # main.py goes on to load the program

    def wait(seconds, drawing):
        for _ in range(seconds * 1000 // board.period):
            board.now += board.period
            watch.frames += drawing
            if board.timer:
                board.timer(None)

    board.wait = wait
    yield board
    sys.modules.pop("watch", None)


def test_a_running_program_is_left_alone(board):
    board.wait(3600, drawing=True)
    assert board.resets == 0


def test_a_stopped_program_starts_again_after_two_minutes(board):
    board.wait(600, drawing=True)
    board.wait(110, drawing=False)
    assert board.resets == 0
    board.wait(10, drawing=False)
    assert board.resets == 1


def test_a_slow_network_is_not_a_stopped_program(board):
    for _ in range(20):
        board.wait(60, drawing=False)
        board.wait(10, drawing=True)
    assert board.resets == 0


def test_a_board_someone_is_using_is_left_alone(board):
    board.wait(60, drawing=True)
    board.session.os = "a module"  # what a tool's "import os" does
    board.wait(3600, drawing=False)
    assert board.resets == 0


def test_someone_at_the_repl_is_warned_once_before_the_restart(board, capsys):
    board.wait(60, drawing=True)
    board.wait(80, drawing=False)
    assert capsys.readouterr().out == ""
    board.wait(10, drawing=False)
    assert "watch.stop()" in capsys.readouterr().out
    board.wait(20, drawing=False)
    assert capsys.readouterr().out == ""
    assert board.resets == 0
    board.wait(10, drawing=False)
    assert board.resets == 1


def test_the_warning_comes_again_after_the_program_runs_again(board, capsys):
    board.wait(100, drawing=False)
    assert "watch.stop()" in capsys.readouterr().out
    board.wait(10, drawing=True)
    board.wait(100, drawing=False)
    assert "watch.stop()" in capsys.readouterr().out


def test_stop_keeps_the_board_stopped(board):
    board.wait(100, drawing=False)
    import watch

    watch.stop()
    watch.stop()  # a second call does nothing
    board.wait(3600, drawing=False)
    assert board.resets == 0


def test_a_stop_before_the_first_frame_counts(board):
    board.wait(120, drawing=False)
    assert board.resets == 1


def test_main_starts_the_watch_before_the_rest_loads():
    text = (Path(__file__).parents[1] / "src/cheerlights_plasma/device/main.py").read_text()
    assert text.index("watch.start()") < text.index("import app")
