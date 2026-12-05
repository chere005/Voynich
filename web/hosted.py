"""Run one read-only workspace request under CGI."""

import os
import sys
from http import HTTPStatus

from voynich import Research

from .__main__ import WorkspaceRoutes, _headers, _HOSTED_MOUNT


class HostedRequest(WorkspaceRoutes):
    base_path = _HOSTED_MOUNT

    def __init__(self, environment, output, research=None):
        self.command = environment.get("REQUEST_METHOD", "GET")
        request_path = environment.get("REQUEST_URI", "").partition("?")[0]
        query = environment.get("QUERY_STRING", "")
        self.path = request_path + ("?" + query if query else "")
        self.wfile = output
        self.research = research if research is not None else Research()

    def _head(self, status: int, mime: str, size: int, **extra) -> None:
        headers = [f"Status: {status} {HTTPStatus(status).phrase}"]
        headers.extend(f"{key}: {value}" for key, value in _headers(mime, size, extra).items())
        self.wfile.write(("\r\n".join(headers) + "\r\n\r\n").encode("ascii"))


def main():
    HostedRequest(os.environ, sys.stdout.buffer).dispatch()


if __name__ == "__main__":
    main()
