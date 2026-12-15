"""The payment service. `send(method, path, body)` does one request and raises ConnectionError when the line drops."""


def call(send, method, path, body=None):
    return send(method, path, body)
