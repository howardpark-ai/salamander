"""For a test that answers a route from a stub of fetch: the page's stream (static/live.js) would push the server's own answer
over the stubbed one. This stand-in never opens, so the page asks its routes by itself, as it does when the stream is down."""

NO_STREAM = "window.EventSource = class { static OPEN = 1; static CLOSED = 2; readyState = 0; addEventListener() {} close() {} };\n"
