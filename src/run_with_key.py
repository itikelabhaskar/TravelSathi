"""Start one local server using a key that is never placed in shell history or a file."""
import getpass
import os
import sys
import warnings


def main() -> None:
    if not sys.stdin.isatty():
        raise SystemExit("Open an interactive terminal to enter your BharatGen key.")
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        key = getpass.getpass("BharatGen embedding API key (hidden): ").strip()
    if not key or any(c.isspace() for c in key) or key.startswith(("hf_", "ghp_")):
        raise SystemExit("Please supply a BharatGen embedding key.")
    os.environ.update(PARAM_BACKEND="api", PARAM_API_KEY=key, HOST="127.0.0.1")
    # A prompt must never send a key to an endpoint left in the shell by another app.
    os.environ.pop("PARAM_API_URL", None)
    from app.__main__ import main as serve
    serve()


if __name__ == "__main__":
    main()
