import unittest
from pathlib import Path
from xml.etree import ElementTree

MAIN = Path(__file__).resolve().parents[1] / "guardian-android/app/src/main"
ANDROID = "{http://schemas.android.com/apk/res/android}"


class GuardianPolicy(unittest.TestCase):
    def test_private_components(self):
        application = ElementTree.parse(MAIN / "AndroidManifest.xml").find("application")
        for tag in ("activity", "service", "receiver", "provider", "activity-alias"):
            for component in application.findall(tag):
                name = component.get(ANDROID + "name")
                self.assertEqual(component.get(ANDROID + "exported"),
                                 "true" if name == ".MainActivity" else "false", name)
        for flag in ("allowBackup", "fullBackupContent", "usesCleartextTraffic"):
            self.assertEqual(application.get(ANDROID + flag), "false", flag)
        self.assertEqual(application.get(ANDROID + "dataExtractionRules"),
                         "@xml/data_extraction_rules")

    def test_no_profile_backup_or_transfer(self):
        rules = ElementTree.parse(MAIN / "res/xml/data_extraction_rules.xml")
        domains = {"root", "file", "database", "sharedpref", "external",
                   "device_root", "device_file", "device_database", "device_sharedpref"}
        for transport in ("cloud-backup", "device-transfer"):
            self.assertEqual(len(rules.findall(transport)), 1)
            exclusions = rules.findall(transport + "/exclude")
            self.assertEqual({node.get("domain") for node in exclusions
                              if node.get("path") == "."}, domains)
            self.assertFalse(rules.findall(transport + "/include"))
