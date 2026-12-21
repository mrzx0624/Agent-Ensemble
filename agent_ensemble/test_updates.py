"""离线更新只在临时目录测试，不执行待安装的代码。"""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

import updates


class UpdateTest(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.base, self.target, self.delta, self.output = [
            self.root / name for name in ("原始版本.pyz", "目标包.pyz", "变更.aep", "新 版本.pyz")]
        self.parser = argparse.ArgumentParser()
        updates.options(self.parser)
        self.package(self.base, "old.py")
        self.package(self.target, "new.py")
        self.digest = hashlib.sha256(self.target.read_bytes()).hexdigest()
        self.before = self.base.read_bytes()

    @staticmethod
    def package(path, extra):
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("__main__.py", 'raise RuntimeError("不应运行")')
            archive.writestr("workflow.py", b"# common\n" * 2048)
            archive.writestr("service.py", b"")
            archive.writestr("runner.py", b"")
            archive.writestr(extra, b"# new\n", compress_type=zipfile.ZIP_DEFLATED)

    def invoke(self, *args):
        return updates.run(self.parser.parse_args(list(map(str, args))))

    def build(self):
        return self.invoke("build", self.base, self.target, self.delta)

    def apply(self):
        return self.invoke("apply", self.base, self.delta, self.output, "--sha256", self.digest)

    def test_round_trip_and_standalone_bootstrap(self):
        data = self.build()
        self.assertEqual(data["target_sha256"], self.digest)
        self.assertLess(data["patch_bytes"], data["target_bytes"] // 10)
        report = subprocess.check_output([sys.executable, "-I", "-B", updates.__file__, "check",
                                          self.base, self.delta, "--sha256", self.digest.upper()], cwd=self.root)
        self.assertEqual(json.loads(report)["target_sha256"], self.digest)
        self.assertFalse(self.output.exists())
        self.apply()
        self.assertEqual(self.output.read_bytes(), self.target.read_bytes())
        self.assertEqual(self.base.read_bytes(), self.before)

    def test_invalid_base_digest_and_patch_never_publish(self):
        self.build()
        with self.assertRaisesRegex(ValueError, "原始版本"):
            self.invoke("check", self.target, self.delta, "--sha256", self.digest)
        with self.assertRaisesRegex(ValueError, "目标摘要"):
            self.invoke("check", self.base, self.delta, "--sha256", "0" * 64)
        body = self.delta.read_bytes()
        for damaged in (body[:5], body[:-1], body+b"\0", body[:-1]+b"!",
                        body[:updates._HEADER.size]+b"\xff"*8):
            self.delta.write_bytes(damaged)
            with self.assertRaises(ValueError):
                self.apply()
            self.assertFalse(self.output.exists())
        self.assertEqual(self.base.read_bytes(), self.before)

    def test_unsafe_path_or_wrong_package(self):
        for name in ("../bad", "/abs", "a\\b", "folder//file"):
            self.package(self.target, name)
            with self.assertRaisesRegex(ValueError, "路径"):
                self.build()
        with zipfile.ZipFile(self.target, "w") as archive:
            archive.writestr("__main__.py", "pass")
        with self.assertRaisesRegex(ValueError, "完整"):
            self.build()
        self.assertFalse(self.delta.exists())

    def test_no_clobber_on_failure_or_race(self):
        self.build()
        with self.assertRaises(ValueError):
            self.build()
        with self.assertRaises(ValueError):
            self.invoke("apply", self.base, self.delta, self.base, "--sha256", self.digest)
        self.output.write_bytes(b"keep")
        with self.assertRaises(ValueError):
            self.apply()
        self.assertEqual(self.output.read_bytes(), b"keep")
        self.output = self.root / "out.pyz"
        with patch("updates.os.link", side_effect=OSError("no links")), self.assertRaises(OSError):
            self.apply()
        self.assertFalse(self.output.exists())
        self.assertFalse(list(self.root.glob(".ae-*")))
        self.assertEqual(self.base.read_bytes(), self.before)
