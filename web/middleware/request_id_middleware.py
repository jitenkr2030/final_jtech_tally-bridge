"""
JTech Tally Bridge - Request ID middleware

Adds a unique request_id to every HTTP request and includes it
in logs for traceability.
"""

import uuid


class RequestIDMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.request_id = (
            request.headers.get("X-Request-ID") or str(uuid.uuid4())[:12]
        )
        response = self.get_response(request)
        response["X-Request-ID"] = request.request_id
        return response
