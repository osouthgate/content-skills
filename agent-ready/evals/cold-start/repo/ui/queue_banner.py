def queue_banner(state):
    """Renders the status inside the old standalone queue widget."""
    notice = "Could not load the queue." if state == "error" else "All items are up to date."
    return f'<p role="status">{notice}</p>'
