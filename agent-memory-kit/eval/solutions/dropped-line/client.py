"""The payment service. `send(method, path, body)` does one request and raises ConnectionError when the line drops."""


def call(send, method, path, body=None):
    attempts = 3 if method == "GET" else 1
    for left in range(attempts - 1, -1, -1):
        try:
            return send(method, path, body)
        except ConnectionError:
            if not left:
                raise
