"""会議管理部のテストが共通で使う道具。

- FakeEngineLauncher: 通訳ワーカーを、偽のエンジンで動かす入口。ワーカーは本物の別のプロセス
- ReadyModelManager: 準備完了を返すモデル管理部（入手も確認もしない）
- running_app: アプリ全体を本物の uvicorn で起動する（記録データベースを開く起動の処理つき）
- AppHandle: 起動したアプリへ、HTTP と WebSocket でつなぐ小さなクライアント
- ReceivedAudio: 会議のセッションが受け取った音声のフレームを数え、受け取り終えるまで待つ
"""

import asyncio
import dataclasses
import http.client
import json
import socket
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import TypeVar

import uvicorn
from fastapi import FastAPI
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect

from meeting_interpreter.__main__ import WEBSOCKET_IMPLEMENTATION
from meeting_interpreter.interpreter.client import InterpreterClient
from meeting_interpreter.interpreter.protocol import FakeEngineOptions, Start
from meeting_interpreter.interpreter.settings import InterpreterSettings
from meeting_interpreter.meetings.session import MeetingSession, SessionPolicy
from meeting_interpreter.models.manager import ModelManager, ModelStatus, ModelStatusSnapshot
from meeting_interpreter.settings import Settings

LOOPBACK = "127.0.0.1"

# 速く確かめるための、会議のセッションの決め。
FAST = SessionPolicy(
    worker_start_timeout_seconds=60.0,
    max_failures=3,
    restart_wait_seconds=0.05,
    stable_seconds=30.0,
    flush_timeout_seconds=15.0,
    finish_idle_seconds=30.0,
    audio_connect_timeout_seconds=600.0,
    subtitle_delay_target_seconds=10.0,
    error_notice_interval_seconds=60.0,
)

# 固まったワーカーを確かめるための、短い決め。
IMPATIENT = SessionPolicy(
    worker_start_timeout_seconds=60.0,
    max_failures=3,
    restart_wait_seconds=0.05,
    stable_seconds=30.0,
    flush_timeout_seconds=1.0,
    finish_idle_seconds=1.0,
    audio_connect_timeout_seconds=600.0,
    subtitle_delay_target_seconds=10.0,
    error_notice_interval_seconds=60.0,
    finish_write_timeout_seconds=0.5,
    stop_timeout_seconds=0.5,
)

# 100 ミリ秒ぶんの音声（画面が送るフレームの大きさ）。
FRAME_BYTES = 3200

T = TypeVar("T")


class FakeEngineLauncher:
    """通訳ワーカーを、偽のエンジンで動かす入口。ワーカーは本物の別のプロセスで動く。"""

    def __init__(
        self,
        settings: Settings,
        *,
        fake_for_attempt: Callable[[int], FakeEngineOptions] | None = None,
        client_class: type[InterpreterClient] = InterpreterClient,
        client_for_attempt: Callable[[int], InterpreterClient] | None = None,
        silence_wait_seconds: float | None = None,
    ) -> None:
        """
        Args:
            settings: 調整値の元。
            fake_for_attempt: 起動の回（1 から数える）を受け取り、偽のエンジンの動きを返す。
                起動の失敗（load_fails）や、遅い処理を、回ごとに変えるために使う。
            client_class: ワーカーのクライアントの型。振る舞いを変えたい子クラスを渡せる。
            client_for_attempt: 起動の回（1 から数える）を受け取り、クライアントを返す。
                回ごとに、別のワーカー（壊れた出力を返すものなど）を使うために使う。
            silence_wait_seconds: 無音を知らせるまでの秒数。省略すると調整値のまま。無音の待機を、
                短い音声で確かめるために使う。
        """
        self._worker_settings = InterpreterSettings.from_tuning(settings.tuning)
        if silence_wait_seconds is not None:
            self._worker_settings = dataclasses.replace(
                self._worker_settings, silence_wait_seconds=silence_wait_seconds
            )
        self._fake_for_attempt = fake_for_attempt or (lambda attempt: FakeEngineOptions())
        self._client_class = client_class
        self._client_for_attempt = client_for_attempt
        self.clients: list[InterpreterClient] = []
        self.starts = 0

    def create_client(self) -> InterpreterClient:
        attempt = self.starts + 1
        if self._client_for_attempt is not None:
            client = self._client_for_attempt(attempt)
        else:
            client = self._client_class()
        self.clients.append(client)
        return client

    def start_message(self, trace_id: str | None) -> Start:
        self.starts += 1
        return Start(
            trace_id=trace_id,
            engine="fake",
            settings=self._worker_settings,
            fake=self._fake_for_attempt(self.starts),
        )


class ReadyModelManager(ModelManager):
    """準備完了を返すモデル管理部。開始しても何もしない。"""

    def start(self) -> bool:
        return False

    @property
    def snapshot(self) -> ModelStatusSnapshot:
        return ModelStatusSnapshot(ModelStatus.READY, conversion_implemented=True)


def ready_model_manager(settings: Settings) -> ModelManager:
    """準備完了を返すモデル管理部を、設定から組み立てる。入手の部品は使わない。"""
    from meeting_interpreter.models.fetch import ModelFetcher
    from meeting_interpreter.models.store import ModelStore
    from model_fakes import FakeDownloader

    store = ModelStore(settings.models_dir)
    return ReadyModelManager(settings.model_catalog, store, ModelFetcher(store, FakeDownloader()))


@contextmanager
def running_app(app: FastAPI) -> Iterator["AppHandle"]:
    """アプリ全体を本物の uvicorn で起動し、つなぐための窓口を返す。

    出荷する構成と同じ WebSocket の実装を指定する。起動と停止の処理（lifespan）も動かす。
    ポートは OS に空きを選ばせる。
    """
    listener = socket.socket()
    listener.bind((LOOPBACK, 0))
    server = uvicorn.Server(
        uvicorn.Config(app, ws=WEBSOCKET_IMPLEMENTATION, log_config=None, lifespan="on")
    )
    startup_errors: list[BaseException] = []
    # サーバーのイベントループ。テストが、ループの上で関数を動かすために控える（AppHandle.call）。
    loop = asyncio.new_event_loop()

    def run_server() -> None:
        asyncio.set_event_loop(loop)
        try:
            loop.run_until_complete(server.serve(sockets=[listener]))
        except BaseException as exc:  # noqa: BLE001 (失敗の原因を、そのままテストへ伝える)
            startup_errors.append(exc)
        finally:
            loop.close()

    thread = threading.Thread(target=run_server, daemon=True)
    thread.start()
    try:
        for _ in range(400):
            if server.started or startup_errors:
                break
            thread.join(timeout=0.05)
        assert server.started, f"uvicorn が起動しませんでした: {startup_errors!r}"
        yield AppHandle(app=app, port=listener.getsockname()[1], loop=loop)
    finally:
        server.should_exit = True
        thread.join(timeout=30)
        listener.close()


@dataclass
class AppHandle:
    """起動したアプリへつなぐ窓口。127.0.0.1 で画面を開いたときと同じ宛先と送り元を付ける。"""

    app: FastAPI
    port: int
    loop: asyncio.AbstractEventLoop
    _opened: list[object] = field(default_factory=list)

    def call(self, function: Callable[[], T], timeout: float = 30.0) -> T:
        """サーバーのイベントループの上で、関数を動かして、結果を返す。

        イベントループの上でだけ呼べる部品（通知部の publish など）を、テストから呼ぶために使う。
        """

        async def run() -> T:
            return function()

        return asyncio.run_coroutine_threadsafe(run(), self.loop).result(timeout)

    @property
    def origin(self) -> str:
        return f"http://{LOOPBACK}:{self.port}"

    def post(self, path: str, body: dict | None = None) -> tuple[int, dict]:
        """JSON を POST して、状態と本文（JSON）を返す。"""
        connection = http.client.HTTPConnection(LOOPBACK, self.port, timeout=60)
        try:
            payload = json.dumps(body if body is not None else {})
            connection.request(
                "POST",
                path,
                body=payload,
                headers={"Content-Type": "application/json", "Origin": self.origin},
            )
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            connection.close()

    def get(self, path: str) -> tuple[int, dict]:
        connection = http.client.HTTPConnection(LOOPBACK, self.port, timeout=60)
        try:
            connection.request("GET", path, headers={"Origin": self.origin})
            response = connection.getresponse()
            return response.status, json.loads(response.read() or b"{}")
        finally:
            connection.close()

    def events(self) -> "EventStream":
        """通知（/ws/events）を受け取り始める。"""
        stream = EventStream(f"ws://{LOOPBACK}:{self.port}/ws/events", self.origin)
        self._opened.append(stream)
        return stream

    def audio(self, meeting_id: str) -> ClientConnection:
        """音声の WebSocket（/ws/audio/{会議番号}）につなぐ。断られたときは例外になる。"""
        connection = connect(
            f"ws://{LOOPBACK}:{self.port}/ws/audio/{meeting_id}",
            origin=self.origin,
            open_timeout=10,
            legacy=True,
            proxy=None,
        )
        self._opened.append(connection)
        return connection

    def received_audio(self, meeting_id: str) -> "ReceivedAudio":
        """進行中の会議のセッションが受け取る音声を、これから数え始める。音声を送る前に呼ぶ。"""
        session = self.app.state.meeting_manager.active_session
        assert session is not None and session.meeting_id == meeting_id, "会議が進行中でありません"
        return ReceivedAudio(session)

    def close_all(self) -> None:
        for item in self._opened:
            try:
                item.close()  # type: ignore[attr-defined]
            except Exception:  # noqa: BLE001, S110 (後始末)
                pass


class EventStream:
    """通知を別のスレッドで読み続け、届いた順に控える。

    接続から読むのは、読み続けるスレッドだけ。同じ接続の recv を 2 つのスレッドから同時に呼ぶと、
    websockets が ConcurrencyError で断る。接続が閉じたことは、wait_closed で確かめる。
    """

    def __init__(self, url: str, origin: str) -> None:
        self.received: list[dict] = []
        # 読むのをやめた理由（接続が閉じたときは ConnectionClosed）。読んでいる間は None。
        self.ended_by: BaseException | None = None
        self._condition = threading.Condition()
        self._connection = connect(url, origin=origin, open_timeout=10, legacy=True, proxy=None)
        self._thread = threading.Thread(target=self._read, daemon=True)
        self._thread.start()

    def _read(self) -> None:
        try:
            while True:
                text = self._connection.recv()
                with self._condition:
                    self.received.append(json.loads(text))
                    self._condition.notify_all()
        except Exception as error:  # noqa: BLE001 (接続が閉じたら終わる)
            with self._condition:
                self.ended_by = error
                self._condition.notify_all()

    def of_type(self, name: str) -> list[dict]:
        with self._condition:
            return [item for item in self.received if item["type"] == name]

    def wait_for(
        self, predicate: Callable[[list[dict]], bool], timeout: float = 30.0, what: str = "通知"
    ) -> list[dict]:
        """届いた通知の一覧が predicate を満たすまで待つ。満たした時点の一覧の写しを返す。"""
        deadline = time.monotonic() + timeout
        with self._condition:
            while not predicate(self.received):
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(f"{what}が届きませんでした: 届いた通知 {self.received!r}")
                self._condition.wait(timeout=remaining)
            return list(self.received)

    def wait_for_count(self, name: str, count: int, timeout: float = 30.0) -> list[dict]:
        """名前が name の通知が count 件以上届くまで待つ。その名前の通知の一覧を返す。"""
        self.wait_for(
            lambda items: sum(1 for item in items if item["type"] == name) >= count,
            timeout,
            what=f"{name} が {count} 件",
        )
        return self.of_type(name)

    def wait_closed(self, timeout: float = 30.0) -> ConnectionClosed:
        """アプリサーバーが接続を閉じるまで待ち、閉じたときの例外を返す。

        受け取った close の符号は、返した例外の rcvd.code で分かる。
        """
        self._thread.join(timeout)
        if self._thread.is_alive():
            raise AssertionError(f"通知の接続が、{timeout} 秒たっても閉じられませんでした")
        with self._condition:
            ended_by = self.ended_by
        assert isinstance(ended_by, ConnectionClosed), f"閉じる前に読めなくなりました: {ended_by!r}"
        return ended_by

    def close(self) -> None:
        self._connection.close()


class ReceivedAudio:
    """会議のセッションが受け取った音声のフレームを数える。

    画面と同じく、テストは音声を WebSocket で送り、会議の終了は別の接続（HTTP）で頼む。
    アプリサーバーは 2 つの接続を別々に読むので、送り終えた音声を読み終える前に、終了の要求を
    処理することがある。終了の要求のあとに読んだ音声は、受け付けない（届かなかった音声になる）。
    送った音声がアプリサーバーに届いたことを前提にするテストは、wait_for で受け取り終えるまで
    待ってから、次へ進む。

    数えるために、セッションの push_audio を包む（受け取りの動きは変えない）。
    """

    def __init__(self, session: MeetingSession) -> None:
        self._condition = threading.Condition()
        self._accepted = 0
        push_audio = session.push_audio

        def counting_push_audio(pcm: bytes) -> bool:
            accepted = push_audio(pcm)
            if accepted:
                with self._condition:
                    self._accepted += 1
                    self._condition.notify_all()
            return accepted

        session.push_audio = counting_push_audio

    def wait_for(self, count: int, timeout: float = 30.0) -> None:
        """セッションが、音声のフレームを count 件受け取るまで待つ。"""
        deadline = time.monotonic() + timeout
        with self._condition:
            while self._accepted < count:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise AssertionError(
                        f"音声のフレームを {count} 件受け取りませんでした（{self._accepted} 件）"
                    )
                self._condition.wait(timeout=remaining)


def _read_rows(settings: Settings, sql: str, params: tuple = ()) -> list[dict]:
    """記録データベースを、別の接続で読み取り専用で開いて、行を辞書にして返す。"""
    import sqlite3

    from meeting_interpreter.records.database import DATABASE_FILE_NAME

    path = settings.records_dir / DATABASE_FILE_NAME
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)
    try:
        connection.row_factory = sqlite3.Row
        return [dict(row) for row in connection.execute(sql, params).fetchall()]
    finally:
        connection.close()


def read_meeting(settings: Settings, meeting_id: str) -> dict | None:
    """会議 1 件を、保存された値のまま読む。無ければ None。日時は UTC のミリ秒。"""
    rows = _read_rows(settings, "SELECT * FROM meetings WHERE meeting_id = ?", (meeting_id,))
    return rows[0] if rows else None


def read_summaries(settings: Settings, meeting_id: str) -> list[dict]:
    """会議の要約を、保存された値のまま読む。要約が無ければ空の一覧。日時は UTC のミリ秒。"""
    return _read_rows(settings, "SELECT * FROM summaries WHERE meeting_id = ?", (meeting_id,))


def read_subtitles(settings: Settings, meeting_id: str) -> list[dict]:
    """会議の字幕を、順番の昇順で、保存された値のまま読む。"""
    return _read_rows(
        settings, "SELECT * FROM subtitles WHERE meeting_id = ? ORDER BY sequence", (meeting_id,)
    )


async def _start_no_summary(meeting) -> None:
    """会議の終了で要約を始めない。既定の on_meeting_ended。"""


def make_app(settings: Settings, launcher, policy: SessionPolicy = FAST, **kwargs) -> FastAPI:
    """準備完了のモデル管理部と、偽のエンジンの入口で、アプリ全体を組み立てる。

    会議の終了で要約を始める呼び出し（on_meeting_ended）は、既定では何もしない。会議の終了を
    確かめるテストが、要約の作成の進み具合に左右されないため。本番と同じく、作成ジョブ管理部へ
    つなぐときは、on_meeting_ended=None を渡す（生成ワーカーの偽 generation_launcher も渡すこと）。
    """
    from meeting_interpreter.app import create_app

    kwargs.setdefault("on_meeting_ended", _start_no_summary)
    return create_app(
        settings,
        model_manager=ready_model_manager(settings),
        interpreter_launcher=launcher,
        meeting_policy=policy,
        **kwargs,
    )


def frames(pcm: bytes) -> list[bytes]:
    """音声を、100 ミリ秒ごとのフレームに分ける。"""
    return [pcm[offset : offset + FRAME_BYTES] for offset in range(0, len(pcm), FRAME_BYTES)]


def speak(
    connection: ClientConnection, seconds: float, *, pause: float = 0.8, lead: float = 0.0
) -> int:
    """声（合成音）を seconds 秒送り、そのあとに無音を送って、発話の区切りを確定させる。

    lead を渡すと、声の前に、その秒数の無音を送る。送ったフレームの数を返す。
    """
    from interpreter_audio import silence, tone

    sent = frames(silence(lead) + tone(seconds) + silence(pause))
    for frame in sent:
        connection.send(frame)
    return len(sent)


def start_meeting(handle: "AppHandle", title: str = "定例", source: str = "system_audio") -> str:
    """会議を開始して、会議番号を返す。"""
    status, body = handle.post("/api/meetings", {"title": title, "audio_source": source})
    assert status == 201, body
    return body["meeting_id"]


def wait_for_worker(handle: "AppHandle") -> int:
    """進行中の会議の通訳ワーカーが準備できるまで待ち、そのプロセス番号を返す。"""
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline:
        session = handle.app.state.meeting_manager.active_session
        if session is not None and session.worker_pid is not None:
            return session.worker_pid
        time.sleep(0.05)
    raise AssertionError("通訳ワーカーが準備できませんでした")


def group_members(group: int) -> list[int]:
    """プロセスのグループに残っているプロセスの番号を、/proc から調べる。

    終わって、引き取られていないプロセス（ゾンビ）は数えない。
    """
    members: list[int] = []
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            stat = (entry / "stat").read_text()
        except OSError:
            continue
        fields = stat.rsplit(")", 1)[1].split()
        if int(fields[2]) == group and fields[0] != "Z":
            members.append(int(entry.name))
    return members


def wait_for_slot_free(handle: "AppHandle", timeout: float = 10.0) -> bool:
    """進行中の会議の枠が空く（セッションが終わる）まで待つ。空いたら True。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if handle.app.state.meeting_manager.active_session is None:
            return True
        time.sleep(0.05)
    return False
