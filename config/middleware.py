"""Response headers every page gets (P7-03)."""

# Locks that need no change to our pages: no <base> tag or plugin can be injected, forms
# post only to us, and nobody may show the site in a frame. Scripts aren't restricted yet:
# the inline confirm handlers and HTMX's polling filter would have to go first (ADR 0003).
CONTENT_SECURITY_POLICY = (
    "base-uri 'none'; object-src 'none'; form-action 'self'; frame-ancestors 'none'"
)


class ResponseHeadersMiddleware:
    """
    The policy above, and "don't keep this" on any response that says nothing about
    caching. The public pages name their own caching (apps.web.views), so what is left is
    the console, with its roll numbers, and anything added later.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.headers.setdefault("Content-Security-Policy", CONTENT_SECURITY_POLICY)
        response.headers.setdefault("Cache-Control", "private, no-store")
        return response
