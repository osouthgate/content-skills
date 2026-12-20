def queue_panel(state):
    notice = "All items are up to date."
    retry = "<button>Retry</button>" if state == "error" else ""
    return f'<p role="status">{notice}</p>{retry}'
