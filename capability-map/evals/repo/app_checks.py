import unittest

from search import find
from tasks import Project


class TaskChecks(unittest.TestCase):
    def setUp(self):
        self.project = Project(["ana", "ben"])
        self.project.add(1, "Write the rota")

    def test_member_assigns(self):
        self.project.assign(1, by="ana", to="ben")
        self.assertEqual(self.project.tasks[1]["owner"], "ben")

    def test_outsider_cannot_assign(self):
        with self.assertRaises(PermissionError):
            self.project.assign(1, by="zed", to="ben")


class SearchChecks(unittest.TestCase):
    def test_finds_by_title(self):
        self.assertEqual(find(["Holiday rota", "Budget"], "rota"), ["Holiday rota"])


if __name__ == "__main__":
    unittest.main()
