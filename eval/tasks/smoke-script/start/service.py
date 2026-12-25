"""A small service. It is ready once the file run/port exists, which holds its port.

It writes its process id to run/pid when it starts. SERVICE_DELAY is the number of seconds it needs before it
is ready. It does not remove its files when it is stopped, and it stops by itself after five minutes.
"""
import http.server
import os
import pathlib
import threading
import time

RUN = pathlib.Path("run")


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(os.environ.get("SERVICE_ANSWER", "ok").encode("utf-8"))

    def log_message(self, *args):
        pass


def main():
    threading.Timer(300, os._exit, (1,)).start()
    RUN.mkdir(exist_ok=True)
    (RUN / "pid").write_text(str(os.getpid()))
    time.sleep(float(os.environ.get("SERVICE_DELAY", "0.5")))
    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    (RUN / "port.new").write_text(str(server.server_port))
    (RUN / "port.new").replace(RUN / "port")
    server.serve_forever()


if __name__ == "__main__":
    main()
