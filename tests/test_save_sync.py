"""저장 뒤 동기화 확인창과, 동기화 뒤 기록 다시 읽기.

git은 돌리지 않는다. gitsync.push를 가로채 '다른 PC의 기록을 받아온' 상황을
임시 기록 파일에 흉내 내고, 다음 저장이 그 내용을 지우지 않는지 본다.
"""

from __future__ import annotations

import dataclasses
import json
import os
import time
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

pytest.importorskip("PySide6")

from PySide6.QtGui import QCloseEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from watchline import gitsync, ui  # noqa: E402

CSV = "종목코드,종목명,1선,2선,3선,기준봉,태그\n'005930,삼성전자,,,,2026-08-07,\n"
SYNC = "기록 동기화"
DISCARD = "원본 파일 삭제"


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app, monkeypatch, tmp_path):
    # 만드는 동안은 동기화를 꺼서 진짜 저장소에 pull하지 않게 한다.
    monkeypatch.setattr(gitsync, "available", lambda cfg=None: (False, "테스트"))
    monkeypatch.setattr(gitsync, "pending_count", lambda cfg=None: 2)
    monkeypatch.setattr(ui.names, "update_from", lambda rows, path=None: 0)
    monkeypatch.setattr(ui, "send2trash", lambda path: None)
    # 뜻하지 않게 동기화가 시작돼도 알림창에서 멈추지 않고 검사가 실패하게 한다.
    fake_push(monkeypatch)
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: None)
    ui.apply_theme(app)
    w = ui.MainWindow()
    w.cfg = dataclasses.replace(
        w.cfg,
        project_root=tmp_path,
        tag_store_file=tmp_path / "tags.json",
        names_file=tmp_path / "names.json",
        kospi_file=tmp_path / "kospi.json",
    )
    w.reload_store(quiet=True)
    w.reload_market(quiet=True)
    w.sync_ready = True
    yield w
    wait_done(w)
    w.dirty = False
    w.sync_ready = False
    w.close()


def wait_done(w, timeout: float = 5.0) -> None:
    end = time.monotonic() + timeout
    while w.syncing and time.monotonic() < end:
        QApplication.processEvents()
        time.sleep(0.005)
    assert not w.syncing


class Ask:
    """확인창마다 답을 정하고, 뜬 순서와 기본 버튼을 남긴다."""

    def __init__(self):
        self.answers = {SYNC: QMessageBox.No, DISCARD: QMessageBox.No}
        self.seen: list[tuple[str, object]] = []

    def question(self, parent, title, text, buttons=None, default=None):
        self.seen.append((title, default))
        return self.answers[title]


@pytest.fixture
def ask(monkeypatch):
    a = Ask()
    monkeypatch.setattr(QMessageBox, "question", a.question)
    return a


def open_csv(win, tmp_path: Path) -> Path:
    src = tmp_path / "in.csv"
    src.write_text(CSV, encoding="cp949")
    win.open_files([str(src)], append=False)
    # 행이 제외되면 빈 표로 저장돼 아래 검사들이 헛돈다.
    assert [r.code for r in win.data.rows] == ["005930"]
    return src


def save_to(win, monkeypatch, path) -> None:
    monkeypatch.setattr(
        ui.QFileDialog, "getSaveFileName", lambda *a, **k: (str(path), "")
    )
    win.on_save()


def fake_push(monkeypatch, action=lambda: None, ok=True):
    calls = []

    def _push(cfg=None, day=None, on_step=None):
        calls.append(cfg)
        action()
        return gitsync.Result(ok=ok, error="" if ok else "push 거부", on_step=on_step)

    monkeypatch.setattr(gitsync, "push", _push)
    return calls


# ────────────────────────────── 저장 뒤 확인창 ──────────────────────────────


def test_yes_starts_sync(win, tmp_path, monkeypatch, ask):
    calls = fake_push(monkeypatch)
    ask.answers[SYNC] = QMessageBox.Yes
    src = open_csv(win, tmp_path)
    save_to(win, monkeypatch, src)
    assert win.syncing  # 버튼과 같은 작업 스레드 경로를 탄다
    wait_done(win)
    assert len(calls) == 1


def test_no_does_not_sync(win, tmp_path, monkeypatch, ask):
    calls = fake_push(monkeypatch)
    src = open_csv(win, tmp_path)
    save_to(win, monkeypatch, src)
    assert [title for title, _ in ask.seen] == [SYNC]
    assert not win.syncing and calls == []


def test_asked_after_discard_with_yes_as_default(win, tmp_path, monkeypatch, ask):
    open_csv(win, tmp_path)
    save_to(win, monkeypatch, tmp_path / "out.csv")
    assert ask.seen == [(DISCARD, QMessageBox.No), (SYNC, QMessageBox.Yes)]


def test_save_is_fully_settled_before_asking(win, tmp_path, monkeypatch, ask):
    src = open_csv(win, tmp_path)
    win.dirty = True
    state = []
    monkeypatch.setattr(win, "offer_sync", lambda: state.append(win.dirty))
    save_to(win, monkeypatch, src)
    assert state == [False]


def test_not_asked_when_nothing_pending(win, tmp_path, monkeypatch, ask):
    monkeypatch.setattr(gitsync, "pending_count", lambda cfg=None: 0)
    save_to(win, monkeypatch, open_csv(win, tmp_path))
    assert ask.seen == []


def test_not_asked_when_git_unavailable(win, tmp_path, monkeypatch, ask):
    win.sync_ready = False
    save_to(win, monkeypatch, open_csv(win, tmp_path))
    assert ask.seen == []


def test_not_asked_when_save_cancelled(win, tmp_path, monkeypatch, ask):
    open_csv(win, tmp_path)
    save_to(win, monkeypatch, "")
    assert ask.seen == []


def _fail(*a, **k):
    raise OSError("디스크 오류")


def test_not_asked_when_csv_save_fails(win, tmp_path, monkeypatch, ask):
    src = open_csv(win, tmp_path)
    monkeypatch.setattr(ui.watchlist, "save", _fail)
    monkeypatch.setattr(QMessageBox, "critical", lambda *a, **k: None)
    save_to(win, monkeypatch, src)
    assert ask.seen == []


def test_not_asked_when_tag_record_save_fails(win, tmp_path, monkeypatch, ask):
    src = open_csv(win, tmp_path)
    monkeypatch.setattr(ui.tagstore, "save", _fail)
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    save_to(win, monkeypatch, src)
    assert ask.seen == []


# ────────────────────────── 동기화 뒤 다시 읽기 ──────────────────────────


def receive_remote(cfg) -> None:
    """다른 PC가 올린 종목과 장 기록이 pull로 들어온 상황."""
    path = cfg.tag_store_file
    raw = json.loads(path.read_text(encoding="utf-8"))
    raw["000660"] = {"date": "2026-08-06", "tags": ["#테마주"]}
    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    cfg.kospi_file.write_text('{"2026-08-06": "up"}', encoding="utf-8")


@pytest.mark.parametrize("ok", [True, False])
def test_next_save_keeps_records_from_other_pc(win, tmp_path, monkeypatch, ask, ok):
    # push만 실패하고 pull은 끝난 경우(ok=False)에도 지켜져야 한다.
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    fake_push(monkeypatch, lambda: receive_remote(win.cfg), ok=ok)
    src = open_csv(win, tmp_path)
    ask.answers[SYNC] = QMessageBox.Yes
    save_to(win, monkeypatch, src)
    wait_done(win)

    ask.answers[SYNC] = QMessageBox.No
    save_to(win, monkeypatch, src)
    raw = json.loads(win.cfg.tag_store_file.read_text(encoding="utf-8"))
    assert set(raw) == {"005930", "000660"}
    assert win.market.states == {"2026-08-06": "up"}


def test_sync_leaves_table_edits_alone(win, tmp_path, monkeypatch, ask):
    fake_push(monkeypatch, lambda: receive_remote(win.cfg))
    save_to(win, monkeypatch, open_csv(win, tmp_path))
    win.data.rows[0].ref_date = "2026-08-10"
    win.dirty = True
    win.on_sync()
    wait_done(win)
    assert win.data.rows[0].ref_date == "2026-08-10"
    assert win.dirty


def test_broken_files_do_not_empty_memory(win, tmp_path, monkeypatch, ask):
    def _break():
        for p in (win.cfg.tag_store_file, win.cfg.kospi_file):
            p.write_text("<<<<<<< HEAD", encoding="utf-8")

    fake_push(monkeypatch, _break)
    save_to(win, monkeypatch, open_csv(win, tmp_path))
    win.market.set("2026-08-06", "up")
    win.on_sync()
    wait_done(win)
    assert win.store.get("005930") is not None
    assert win.market.states == {"2026-08-06": "up"}
    assert win.log.toPlainText().count("다시 읽지 못했습니다") == 2


def test_failed_sync_on_close_also_reloads(win, tmp_path, monkeypatch, ask):
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: None)
    fake_push(monkeypatch, lambda: receive_remote(win.cfg), ok=False)
    save_to(win, monkeypatch, open_csv(win, tmp_path))
    ask.answers[SYNC] = QMessageBox.Yes
    event = QCloseEvent()
    win.closeEvent(event)
    assert not event.isAccepted()
    assert win.store.get("000660") is not None
