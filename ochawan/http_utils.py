"""HTTP response objects, cookie parsing, JSON helpers, and HTML escaping."""

import html
import json


class Response:
    """Simple HTTP response returned by application.handle_request()."""

    def __init__(self, body=b"", status=200, content_type="text/html; charset=utf-8", headers=None):
        if isinstance(body, str):
            self.body = body.encode("utf-8")
        else:
            self.body = bytes(body or b"")
        self.status = int(status)
        self.content_type = content_type
        self.headers = list(headers or [])


def esc(value):
    return html.escape(str(value if value is not None else ""), True)


def parse_cookies(cookie_header):
    result = {}
    for part in str(cookie_header or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            result[k.strip()] = v.strip()
    return result


def html_response(body, status=200, headers=None):
    return Response(
        body=body,
        status=status,
        content_type="text/html; charset=utf-8",
        headers=headers,
    )


def json_response(data, status=200, headers=None):
    return Response(
        body=json.dumps(data, ensure_ascii=False, default=str),
        status=status,
        content_type="application/json; charset=utf-8",
        headers=headers,
    )


def redirect(location, headers=None):
    all_headers = [("Location", location)] + list(headers or [])
    return Response(
        body=b"",
        status=303,
        content_type="text/plain; charset=utf-8",
        headers=all_headers,
    )


def json_for_script(data):
    return (
        json.dumps(data, ensure_ascii=False, default=str)
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
