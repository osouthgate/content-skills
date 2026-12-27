def find(pages, word):
    """Return the titles that contain the word."""
    return [title for title in pages if word.lower() in title.lower()]
