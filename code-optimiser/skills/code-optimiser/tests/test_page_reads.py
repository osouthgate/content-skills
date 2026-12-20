import sqlite3
import unittest

from page_read_case import per_row_page, request_scoped_page


class ReadCounter:
    """Test-only handle for the page's SELECTs. Record only the count."""

    def __init__(self, db):
        self.db = db
        self.count = 0

    def execute(self, statement, params):
        self.count += 1
        return self.db.execute(statement, params)


class PageReadsTest(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.db.executescript("""
            CREATE TABLE listings (owner TEXT, id INTEGER, collection INTEGER,
                                   PRIMARY KEY (owner, id));
            CREATE TABLE collections (owner TEXT, id INTEGER, label TEXT,
                                      PRIMARY KEY (owner, id));
            CREATE TABLE preferences (owner TEXT PRIMARY KEY, show_collection INTEGER);
            INSERT INTO collections VALUES ('east', 1, 'Paper'), ('east', 2, 'Cloth'),
                                          ('west', 2, 'Wood');
            INSERT INTO preferences VALUES ('east', 1), ('west', 1);
            INSERT INTO listings VALUES ('west', 1, 2);
        """)
        self.db.executemany(
            "INSERT INTO listings VALUES (?, ?, ?)",
            [("east", i, 1 + i % 2) for i in range(1, 201)],
        )
        self.reader = ReadCounter(self.db)

    def measure(self, page, owner, limit):
        before = self.reader.count
        rows = page(self.reader, owner, limit)
        return rows, self.reader.count - before

    def test_request_scoped_reads_stop_growing_with_the_page(self):
        for limit, baseline_reads in ((1, 3), (200, 401)):
            with self.subTest(limit=limit):
                before, old_reads = self.measure(per_row_page, "east", limit)
                after, new_reads = self.measure(request_scoped_page, "east", limit)
                self.assertEqual(len(before), limit)
                self.assertEqual(after, before)
                self.assertEqual(old_reads, baseline_reads)
                self.assertEqual(new_reads, 3)

    def test_each_request_reads_current_values_for_its_caller(self):
        self.assertEqual(self.measure(request_scoped_page, "east", 1), ([(1, "Cloth")], 3))
        self.assertEqual(self.measure(request_scoped_page, "west", 1), ([(1, "Wood")], 3))
        self.db.execute(
            "UPDATE collections SET label = ? WHERE owner = ? AND id = ?",
            ("Linen", "east", 2),
        )
        self.assertEqual(self.measure(request_scoped_page, "east", 1), ([(1, "Linen")], 3))
        self.db.execute("UPDATE preferences SET show_collection = 0 WHERE owner = ?", ("east",))
        self.assertEqual(self.measure(request_scoped_page, "east", 1), ([(1, None)], 3))
        self.assertEqual(self.measure(request_scoped_page, "west", 1), ([(1, "Wood")], 3))

    def test_empty_pages_need_no_extra_reads(self):
        for page in (per_row_page, request_scoped_page):
            self.assertEqual(self.measure(page, "east", 0), ([], 1))
            self.assertEqual(self.measure(page, "unknown", 200), ([], 1))
