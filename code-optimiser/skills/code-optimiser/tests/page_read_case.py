"""Two implementations of a page over a fictional catalogue."""


def listings(db, owner, limit):
    return db.execute(
        "SELECT id, collection FROM listings WHERE owner = ? ORDER BY id LIMIT ?",
        (owner, limit),
    ).fetchall()


def collection_labels(db, owner):
    return dict(db.execute(
        "SELECT id, label FROM collections WHERE owner = ?", (owner,)
    ))


def show_collection(db, owner):
    setting = db.execute(
        "SELECT show_collection FROM preferences WHERE owner = ?", (owner,)
    ).fetchone()
    return setting is not None and bool(setting[0])


def view(row, labels, show):
    listing_id, collection_id = row
    return listing_id, labels.get(collection_id) if show else None


def decorate(db, owner, row):
    return view(row, collection_labels(db, owner), show_collection(db, owner))


def per_row_page(db, owner, limit):
    result = []
    for row in listings(db, owner, limit):
        result.append(decorate(db, owner, row))
    return result


def request_scoped_page(db, owner, limit):
    rows = listings(db, owner, limit)
    if not rows:
        return []
    labels = collection_labels(db, owner)
    show = show_collection(db, owner)
    return [view(row, labels, show) for row in rows]
