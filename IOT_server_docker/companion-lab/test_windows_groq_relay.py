import socket
import threading
import unittest
from unittest.mock import patch
from urllib.error import URLError

from lab import LabError, groq
from windows_groq_relay import RelayServer

create_connection = socket.create_connection


class WindowsGroqRelayTests(unittest.TestCase):
    def setUp(self):
        self.server = RelayServer(("127.0.0.1", 0), "127.0.0.1")
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.address = self.server.server_address

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(2)

    def test_other_destinations_are_rejected_before_upstream_dial(self):
        with socket.create_connection(self.address, timeout=2) as client:
            with patch("windows_groq_relay.socket.create_connection") as upstream:
                client.sendall(b"CONNECT other.example:443 HTTP/1.1\r\n\r\n")
                self.assertIn(b" 403 ", client.recv(256))
                upstream.assert_not_called()

    def test_groq_uses_opt_in_relay_not_direct_connection(self):
        proxy = f"http://{self.address[0]}:{self.address[1]}"
        with patch.dict("os.environ", {"MIU_GROQ_HTTPS_PROXY": proxy, "NO_PROXY": ""}), \
             patch("lab.urlopen", side_effect=AssertionError("unexpected direct connection")), \
             patch("windows_groq_relay.socket.create_connection",
                   side_effect=self.dial_without_leaving_host):
            with self.assertRaises(LabError) as error:
                groq("audio/transcriptions", b"test", "audio/wav", "unused-key")
        self.assertIsInstance(error.exception.__cause__, URLError)
        self.assertIn("502", str(error.exception.__cause__))
        self.assertEqual(self.upstream_address, ("api.groq.com", 443))

    def dial_without_leaving_host(self, address, *args, **kwargs):
        if address[0] == "api.groq.com":
            self.upstream_address = address
            raise ConnectionRefusedError("test upstream unavailable")
        return create_connection(address, *args, **kwargs)
