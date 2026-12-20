import unittest

from app import page


class QueueSmokeTest(unittest.TestCase):
    def test_the_queue_has_a_heading(self):
        self.assertIn("<h1>Work queue</h1>", page("ready"))
