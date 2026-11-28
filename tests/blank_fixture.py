"""Loopback fixtures that can delay one request or discard one completed reply."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing, contextmanager
from dataclasses import dataclass, field
from http.client import HTTPConnection, HTTPException, RemoteDisconnected
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from queue import Queue
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event, Lock, Thread
from urllib.error import URLError

from studio.session.http_service import json_request
from tests.support import LocalStudio, ROOT


@dataclass
class Fault:
    mode: str
    method: str | None
    path: str | None
    arrived: Event = field(default_factory=Event)
    release: Event = field(default_factory=Event)
    forwarded: Event = field(default_factory=Event)


class RelayHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _safe_error(self, status):
        try:
            self.send_error(status)
        except OSError:
            pass

    def do_GET(self):
        self.forward()

    def do_POST(self):
        self.forward()

    def forward(self):
        self.close_connection = True
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length) if length else None
        fault = self.server.claim_fault(self.command, self.path)
        if fault is not None:
            fault.arrived.set()
            if fault.mode == "hold" and not fault.release.wait(timeout=4):
                self.send_error(504)
                return
        with self.server.lock:
            target_port = self.server.target_port
        if target_port is None:
            self._safe_error(502)
            return
        headers = {"Content-Type": "application/json"} if body is not None else {}
        try:
            with closing(HTTPConnection("127.0.0.1", target_port, timeout=5)) as connection:
                connection.request(self.command, self.path, body=body, headers=headers)
                with connection.getresponse() as reply:
                    data = reply.read()
                    status = reply.status
                    content_type = reply.getheader("Content-Type", "application/json")
        except (OSError, HTTPException):
            self._safe_error(502)
            return
        if fault is not None:
            fault.forwarded.set()
            if fault.mode == "drop":
                return
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except OSError:
            pass


class Relay(ThreadingHTTPServer):
    def __init__(self):
        super().__init__(("127.0.0.1", 0), RelayHandler)
        self.lock = Lock()
        self.target_port = None
        self.armed = None

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"

    def set_target(self, port):
        with self.lock:
            self.target_port = port

    def claim_fault(self, method, path):
        with self.lock:
            fault = self.armed
            if fault is None or fault.method not in (None, method) or fault.path not in (None, path):
                return None
            self.armed = None
            return fault

    @contextmanager
    def fault(self, mode, method=None, path=None):
        if mode not in ("hold", "drop"):
            raise ValueError("expected hold or drop")
        fault = Fault(mode, method, path)
        with self.lock:
            if self.armed is not None:
                raise RuntimeError("relay already has an armed fault")
            self.armed = fault
        try:
            yield fault
        finally:
            fault.release.set()
            with self.lock:
                if self.armed is fault:
                    self.armed = None

    @contextmanager
    def running(self):
        with self:
            worker = Thread(target=self.serve_forever, daemon=True)
            worker.start()
            try:
                yield self
            finally:
                self.shutdown()
                worker.join()


class LinkedStudio(LocalStudio):
    def __init__(self, path, relays):
        super().__init__(path)
        self.relays = relays

    def start(self, role):
        if role in self.processes:
            raise RuntimeError(f"{role} is already running")
        peer = "listening" if role == "recording" else "recording"
        process = subprocess.Popen(
            [sys.executable, "-B", "studio_runtime.py", "role", role,
             "--db", str(self.paths[role]), "--peer-url", self.relays[peer].url],
            cwd=ROOT, stdout=subprocess.PIPE, text=True, encoding="utf-8",
        )
        self.processes[role] = process
        ready = Queue(maxsize=1)
        Thread(target=lambda: ready.put(process.stdout.readline()), daemon=True).start()
        try:
            prefix, port = ready.get(timeout=15).strip().split()
            if prefix != "READY" or not port.isdecimal() or int(port) <= 0:
                raise RuntimeError(f"{role} did not report a listening port")
            self.urls[role] = f"http://127.0.0.1:{port}"
            self.relays[role].set_target(int(port))
        except BaseException:
            self.stop(role)
            raise

    def stop(self, role):
        self.relays[role].set_target(None)
        super().stop(role)


@contextmanager
def linked_studio(directory):
    with ExitStack() as stack:
        relays = {role: stack.enter_context(Relay().running()) for role in ("recording", "listening")}
        yield stack.enter_context(LinkedStudio(directory, relays))


def check_fixture():
    with TemporaryDirectory(prefix="yuqiao-relay-") as directory, linked_studio(directory) as studio:
        session = studio.open_show()["session_id"]
        take = studio.take(session, 1, 8, 5)
        parts = studio.parts(take)
        relay = studio.relays["listening"]
        assert studio.record("/health")["peer_url"] == relay.url
        destination = relay.url + "/deliveries"
        with relay.fault("drop", "POST", "/deliveries") as dropped:
            try:
                json_request(destination, parts["binding"])
            except (RemoteDisconnected, URLError):
                pass
            else:
                raise AssertionError("expected a lost reply")
            assert dropped.forwarded.is_set(), "reply was lost before the actual request completed"
        with ThreadPoolExecutor(max_workers=1) as pool, relay.fault("hold", "POST", "/deliveries") as held:
            sent = pool.submit(json_request, destination, parts["right"])
            assert held.arrived.wait(timeout=3), "request did not reach the relay"
            assert studio.listen(session, "甲", 1, 1, 202)["first_missing"] == 1
            held.release.set()
            status, accepted = sent.result(timeout=5)
            assert status == 200 and held.forwarded.is_set(), (status, accepted)
        studio.stop("recording")
        studio.restart("listening")
        assert studio.send(parts["right"]) == accepted
        receipt = studio.listen(session, "甲", 1, 1)
        assert receipt["samples"] == [5] and receipt["origins"] == [take["origin"]]
        studio.start("recording")
        archive = studio.archive(session)
        assert archive["program"] == [10] and archive["origins"] == receipt["origins"]
        print(f"fixture verified: listen={receipt['samples']}, program={archive['program']}")


if __name__ == "__main__":
    check_fixture()
