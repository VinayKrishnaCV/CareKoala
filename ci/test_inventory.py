import json
import tempfile
import unittest
from pathlib import Path

import inventory


class InventoryTests(unittest.TestCase):
    def test_python_pins(self):
        components = list(inventory.python_inputs())
        packages = {entry["name"] for entry in components}
        self.assertTrue({"fastapi", "easyocr", "torch"} <= packages)
        self.assertEqual(len(components), len(packages))

    def test_android_inventory(self):
        modules = list(inventory.guardian_modules(["org.example:sample:1.0"]))
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "guardian.cdx.json"
            inventory.export(path, modules)
            doc = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(doc["components"][0]["purl"], "pkg:maven/org.example/sample@1.0")
            for invalid in ([], modules * 2):
                with self.assertRaises(ValueError):
                    inventory.export(path, invalid)
