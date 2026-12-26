"""A server on a real socket that behaves badly in a chosen way. For tests only."""

from __future__ import annotations

import socket
import threading
import time
from typing import Self


def http(status: str, body: bytes, *extra: str, length: int | None = None) -> bytes:
    head = [f"HTTP/1.1 {status}", "Content-Type: application/json", "Connection: close",
            f"Content-Length: {len(body) if length is None else length}", *extra]
    return "\r\n".join(head).encode() + b"\r\n\r\n" + body


class FaultServer:
    """`mode` can be changed while it runs: hang, drip_head, drip_body, cut, or raw bytes."""

    def __init__(self, mode: str | bytes) -> None:
        self.mode, self.requests, self._end = mode, [], threading.Event()
        self._socket = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self._socket.getsockname()[1]}"
        threading.Thread(target=self._accept, daemon=True).start()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        self._end.set()
        self._socket.close()

    def _accept(self) -> None:
        while not self._end.is_set():
            try:
                peer, _ = self._socket.accept()
            except OSError:
                return
            threading.Thread(target=self._answer, args=(peer,), daemon=True).start()

    def _answer(self, peer: socket.socket) -> None:
        with peer:
            try:
                asked = b""
                while b"\r\n\r\n" not in asked:
                    piece = peer.recv(65536)
                    if not piece:
                        return
                    asked += piece
                self.requests.append(asked.decode("latin-1"))
                mode = self.mode
                if isinstance(mode, bytes):
                    peer.sendall(mode)
                elif mode == "hang":
                    self._end.wait(30)
                elif mode == "cut":
                    peer.sendall(http("200 OK", b'{"data": [', length=5000))
                else:
                    whole = http("200 OK", b" " * 5000)
                    split = whole.index(b"\r\n\r\n") + 4 if mode == "drip_body" else 1
                    peer.sendall(whole[:split])
                    for n in range(split, len(whole)):
                        if self._end.is_set():
                            return
                        peer.sendall(whole[n:n + 1])
                        time.sleep(0.05)
            except OSError:
                return
