"""Django's native Windows entry point for the locked Uvicorn WSGI adapter."""

from kline.wsgi import application as django_application


def application(environ, start_response):
    def send_headers(status, headers, exc_info=None):
        # Django WSGI emits a leading space from Morsel.output(header="").
        # h11 rejects that padding. Preserve separate cookies and all attributes.
        normalized = [
            (name, value.strip(" \t") if name.lower() == "set-cookie" else value)
            for name, value in headers
        ]
        return start_response(status, normalized, exc_info)

    response = django_application(environ, send_headers)
    try:
        yield from response
    finally:
        # Uvicorn's built-in WSGI adapter iterates without calling close().
        # Django sends request_finished and releases its DB connections here.
        response.close()
