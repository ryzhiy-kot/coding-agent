from .agents.setup import create_root_agent


def main(argv: list[str] | None = None) -> int:
    from .cli import main as cli_main

    return cli_main(argv)


__all__ = ["create_root_agent", "main"]
