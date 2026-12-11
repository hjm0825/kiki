"""Completion receipts for synchronous play commands in the TAD v1 coordinator."""
import json
import threading
import time
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit, urlunsplit
from urllib.request import Request, urlopen

import websocket


# Traffic loads and indexes the city XODR during Reset. Step uses its own budget.
TRAFFIC_COMMAND_TIMEOUT_MS = 600_000
SETUP_HTTP_TIMEOUT_S = TRAFFIC_COMMAND_TIMEOUT_MS // 1000 + 120


class NativeCommandRejected(ValueError):
    """Another native workspace owns the coordinator. Leave its scenario intact."""


class NativeReceipt:
    """Only run/resume publish progress and a final command result on this native feed."""
    def __init__(self, coordinator):
        host = urlsplit(coordinator)
        self.socket = websocket.create_connection(urlunsplit(('ws', host.netloc, '/api/data/status', '', '')),
                                                  timeout=3, suppress_origin=True)
        self.socket.settimeout(None)
        self.result = None
        self.last_seen = time.monotonic()
        self.done = threading.Event()
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()

    def read(self):
        try:
            while raw := self.socket.recv():
                status = json.loads(raw)
                self.last_seen = time.monotonic()
                # ec == 0 is CMD_ACCEPTED, including SDK progress and keep-alives.
                if isinstance(status.get('ec'), int) and status['ec'] != 0:
                    self.result = dict(code=status['ec'], msg=status.get('moduleStatus', []))
                    break
        except (OSError, ValueError, websocket.WebSocketException):
            pass
        finally:
            self.done.set()

    def wait(self, deadline):
        while not self.done.wait(.25):
            if time.monotonic() >= (deadline or self.last_seen + 120):
                break
        return self.result

    def close(self):
        try:
            self.socket.abort()
        except OSError:
            pass
        self.reader.join(timeout=1)
        self.socket.shutdown()


def play_command(coordinator, name, payload, timeout):
    req = Request(coordinator + '/api/play/' + name, data=json.dumps(payload).encode(),
                  headers={'Content-Type': 'application/json'})
    deadline = time.monotonic() + timeout if timeout else None
    receipt = None
    if name in ('run', 'resume'):
        try:
            receipt = NativeReceipt(coordinator)
        except (OSError, websocket.WebSocketException):
            pass  # The regular HTTP result is sufficient when the transport remains connected.
    try:
        try:
            with urlopen(req, timeout=timeout) as response:
                result = json.load(response)
        except HTTPError as exc:
            raise ValueError(f'TAD Sim 调度失败 ({exc.code}) {exc.read(4096).decode(errors="replace")}') from exc
        except URLError:
            raise  # Connection refused before a command could be accepted.
        except (OSError, HTTPException) as exc:
            # TAD v1 applies a 10 s write deadline even while it is loading the map.
            # The native async feed reports the same Execute() return code independently.
            result = receipt.wait(deadline) if receipt else None
            if result is None:
                raise ValueError(f'TAD Sim {name} 未收到原生调度完成回执：{exc}') from exc
        if result.get('code') == 10:  # CMD_REJECTED
            raise NativeCommandRejected('原生协调器拒绝了导航命令，请检查当前场景是否正在播放')
        if result.get('code') not in (0, 100, 900):
            if receipt and not result.get('msg'):
                report = receipt.wait(time.monotonic()+1)
                if report and report['code'] == result.get('code'):
                    result = report
            detail = result.get('msg') or ''
            if isinstance(detail, list):
                detail = '，'.join(f"{row.get('name')} ({row.get('ec')}) {row.get('msg', '')}".strip()
                                  for row in detail if row.get('ec'))
            raise ValueError(f"TAD Sim {name} 调度失败 ({result.get('code')}) {detail}".strip())
    finally:
        if receipt:
            receipt.close()
