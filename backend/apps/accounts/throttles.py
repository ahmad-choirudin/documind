from rest_framework.throttling import AnonRateThrottle


class AuthRateThrottle(AnonRateThrottle):
    """Stricter limit for login/register to slow brute-force attempts."""

    scope = "auth"
