"""shepherd-dispatch: a ledger and launcher for the AI coding sessions one person runs in tmux."""
__version__ = "0.1.1"


def main():
    import sys
    from .cli import main as _main
    sys.exit(_main())
