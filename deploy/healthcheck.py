"""Production redirects HTTP unless the proxy's HTTPS header is present.

Only built-in modules: the image's standard library has no .pyc files, so importing urllib
would compile it on every check (1.4 s of CPU on the M1S).
"""

import _socket
import sys

request = f"GET / HTTP/1.0\r\nHost: {sys.argv[1]}\r\nX-Forwarded-Proto: https\r\n\r\n"
response = b""
try:
    sock = _socket.socket()
    sock.settimeout(10)
    sock.connect(("127.0.0.1", 8000))
    sock.sendall(request.encode())
    while b"\r\n" not in response and (chunk := sock.recv(4096)):
        response += chunk
except OSError as error:
    print(error)
    sys.exit(1)
status = response.split(b"\r\n", 1)[0]
if status.split()[1:2] != [b"200"]:
    print(status.decode(errors="replace") or "no response")
    sys.exit(1)
