import os
import warnings
from importlib.metadata import version

base_url = "https://api.disband.io"
user_agent = f"disband-python/{version('disband')}"


def resolve_token(token: str | None, api_key: str | None) -> str | None:
    if api_key is not None:
        warnings.warn("api_key is deprecated, use token", DeprecationWarning, stacklevel=3)
    return token or api_key or os.environ.get("DISBAND_KEY") or None
