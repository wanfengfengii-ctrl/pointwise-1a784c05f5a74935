"""Run either HTTP role with a configured peer, or start an isolated demo pair."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread

from studio.session import http_service


class RuntimeHandler(http_service.StudioRequestHandler):
    def _get(self):
        if self.path == "/health":
            return 200, {"role": self.server.role, "peer_url": self.server.peer_url}
        return super()._get()


def make_server(role, db, port=0, peer_url=None):
    if role == "recording":
        http_service.initialize_production_store(db)
    else:
        http_service.initialize_listen_store(db)
    server = http_service.StudioHTTPServer(role, db, port)
    server.peer_url = peer_url
    server.RequestHandlerClass = RuntimeHandler
    return server


def address(server):
    return f"http://127.0.0.1:{server.server_port}"


def serve(server):
    print(f"READY {server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def run_pair(port):
    with TemporaryDirectory(prefix="yuqiao-api-") as directory:
        root = Path(directory)
        with (make_server("recording", root / "recording.sqlite", port) as recorder,
              make_server("listening", root / "listening.sqlite") as listener):
            recorder.peer_url = address(listener)
            listener.peer_url = address(recorder)
            worker = Thread(target=listener.serve_forever, daemon=True)
            worker.start()
            try:
                serve(recorder)
            finally:
                listener.shutdown()
                worker.join()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    pair = commands.add_parser("pair")
    pair.add_argument("--host", choices=("127.0.0.1", "localhost"), default="127.0.0.1")
    pair.add_argument("--port", type=int, default=0)
    role = commands.add_parser("role")
    role.add_argument("role", choices=("recording", "listening"))
    role.add_argument("--db", required=True)
    role.add_argument("--port", type=int, default=0)
    role.add_argument("--peer-url")
    args = parser.parse_args()
    if args.mode == "pair":
        run_pair(args.port)
    else:
        with make_server(args.role, args.db, args.port, args.peer_url) as server:
            serve(server)


if __name__ == "__main__":
    main()
