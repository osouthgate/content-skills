class Project:
    def __init__(self, members):
        self.members = set(members)
        self.tasks = {}

    def add(self, task_id, title):
        self.tasks[task_id] = {"title": title, "owner": None, "done": False}

    def assign(self, task_id, by, to):
        if by not in self.members:
            raise PermissionError("only a project member can assign a task")
        self.tasks[task_id]["owner"] = to

    def complete(self, task_id):
        self.tasks[task_id]["done"] = True
