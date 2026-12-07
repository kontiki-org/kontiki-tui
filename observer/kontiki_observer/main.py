from kontiki.runner import cli

from kontiki_observer import __version__
from kontiki_observer.service import Service


def run():
    cli.run(
        Service,
        "Mesh readings.",
        version=__version__,
    )


if __name__ == "__main__":
    run()
