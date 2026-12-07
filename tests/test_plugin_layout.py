"""Every plugin must sync to claude.ai, which refuses a plugin with a top-level bin/ folder."""
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class PluginLayoutTest(unittest.TestCase):
    def test_no_listed_plugin_ships_a_top_level_bin_folder(self):
        plugins = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())["plugins"]
        self.assertTrue(plugins)
        for plugin in plugins:
            folder = (ROOT / plugin["source"]).resolve()
            self.assertFalse((folder / "bin").exists(), f"{plugin['name']} has a bin/ folder; claude.ai skips it")


if __name__ == "__main__":
    unittest.main()
