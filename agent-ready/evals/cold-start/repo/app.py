import sys

from ui.queue_panel import queue_panel


def page(state):
    return f"<main><h1>Work queue</h1>{queue_panel(state)}</main>"


if __name__ == "__main__":
    print(page(sys.argv[1]))
