"""Relay only Groq TLS connections from this machine's WSL instance."""

import argparse
import select
import socket
from ipaddress import IPv4Address
from socketserver import BaseRequestHandler, ThreadingTCPServer
from time import monotonic


GROQ_ADDRESS = ("api.groq.com", 443)
CONNECT_LINES = (b"CONNECT api.groq.com:443 HTTP/1.0", b"CONNECT api.groq.com:443 HTTP/1.1")


class GroqRelayHandler(BaseRequestHandler):
    def handle(self):
        if self.client_address[0] != self.server.allowed_client:
            return
        client = self.request
        try:
            header, initial_data = self.read_connect()
            if header.split(b"\r\n", 1)[0] not in CONNECT_LINES:
                self.reject(b"403 Forbidden")
                return
            try:
                upstream = socket.create_connection(GROQ_ADDRESS, timeout=5)
            except OSError as error:
                print(f"Groq TCP connect failed: {type(error).__name__}", flush=True)
                self.reject(b"502 Bad Gateway")
                return

            with upstream:
                client.settimeout(8)
                upstream.settimeout(8)
                client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                if initial_data:
                    upstream.sendall(initial_data)
                self.forward(client, upstream)
        except OSError:
            # A client abort may close either socket during the transfer.
            return

    def read_connect(self):
        client = self.request
        deadline = monotonic() + 4
        buffer = bytearray()
        while len(buffer) < 4096:
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            client.settimeout(remaining)
            data = client.recv(min(1024, 4096 - len(buffer)))
            if not data:
                break
            buffer.extend(data)
            if b"\r\n\r\n" in buffer:
                header, initial_data = bytes(buffer).split(b"\r\n\r\n", 1)
                return header, initial_data
        return b"", b""

    def reject(self, status):
        self.request.sendall(b"HTTP/1.1 " + status +
                             b"\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")

    @staticmethod
    def forward(client, upstream):
        peers = {client: upstream, upstream: client}
        readers = list(peers)
        while readers:
            readable, _, _ = select.select(readers, [], [], 35)
            if not readable:
                return
            for source in readable:
                data = source.recv(65536)
                if data:
                    peers[source].sendall(data)
                else:
                    peers[source].shutdown(socket.SHUT_WR)
                    readers.remove(source)


class RelayServer(ThreadingTCPServer):
    daemon_threads = True

    def __init__(self, address, allowed_client):
        self.allowed_client = allowed_client
        super().__init__(address, GroqRelayHandler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listen", required=True, type=IPv4Address, help="Windows WSL adapter IP")
    parser.add_argument("--allow", required=True, type=IPv4Address, help="WSL guest IP")
    parser.add_argument("--port", type=int, default=18137)
    args = parser.parse_args()
    if not args.listen.is_private or not args.allow.is_private or args.listen.is_unspecified:
        parser.error("Use the private Windows and WSL interface addresses.")
    with RelayServer((str(args.listen), args.port), str(args.allow)) as relay:
        print(f"Groq relay listening on {args.listen}:{args.port} for {args.allow}", flush=True)
        relay.serve_forever()


if __name__ == "__main__":
    main()
