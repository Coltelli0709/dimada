"""Desktop entry point. The Electron parent owns the stdin pipe."""
import sys
import threading
from http.server import ThreadingHTTPServer

from tlsim.server import TlsimHandler


def main():
    with ThreadingHTTPServer(("127.0.0.1", 0), TlsimHandler) as server:
        def watch_parent():
            sys.stdin.buffer.read()
            server.shutdown()

        threading.Thread(target=watch_parent, daemon=True).start()
        print(server.server_port, flush=True)
        server.serve_forever(poll_interval=0.2)


if __name__ == "__main__":
    main()
