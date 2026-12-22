import json
import os
import tempfile
import unittest
from pathlib import Path
import io
import sqlite3
from unittest.mock import patch
from projects import catalog, dsh_projects, select_project


class DSHProjectsTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.file = self.home / ".dsh/storages/workspace.json"
        self.file.parent.mkdir(parents=True)

    def test_dsh_workspace_order_and_titles(self):
        data = {"global": {"workspaceIds": ["b", "missing", 1, "a", "c", "d", "e"]},
                "tables": {"workspaces": {
                    "a": {"title": " 自定义名称 ", "path": "/Users/local/project one"},
                    "b": {"title": " ", "path": "/Users/local/项目"},
                    "hidden": {"path": "/Users/local/removed"}, "c": {"path": "relative"},
                    "d": {"path": "/unsafe\npath"}, "e": ["invalid"]}}}
        self.file.write_text(json.dumps(data))
        self.assertEqual(list(dsh_projects(self.home)),
                         [("项目", "/Users/local/项目"), ("自定义名称", "/Users/local/project one")])

    def test_dsh_missing_malformed_and_oversized(self):
        self.assertEqual(list(dsh_projects(self.home)), [])
        self.assertFalse(self.file.exists())
        valid = b'{"global":{"workspaceIds":["a"]},"tables":{"workspaces":{"a":{"path":"/tmp"}}}}'
        for raw in (b'\xff', b'{"x":', b'{}', b'null', b'['*1024, valid + b' '*(2*1024*1024)):
            self.file.write_bytes(raw)
            self.assertEqual(list(dsh_projects(self.home)), [])
        self.file.rename(self.home / "other")
        (self.home / "other").write_bytes(valid)
        self.file.symlink_to(self.home / "other")
        self.assertEqual(list(dsh_projects(self.home)), [])
        self.file.unlink()
        os.mkfifo(self.file)
        self.assertEqual(list(dsh_projects(self.home)), [])



class ProjectSelectionTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.root = self.home/".codex"
        self.root.mkdir()
        self.a = self.home/"项目 甲"
        self.b = self.home/"项目 乙"
        self.a.mkdir()
        self.b.mkdir()
        isolate = patch.dict(os.environ, CODEX_HOME=str(self.root))
        isolate.start()
        self.addCleanup(isolate.stop)

    def test_current_catalog_wins_and_never_reads_other_agent(self):
        (self.root/".codex-global-state.json").write_text('{"local-projects":{"stale":{"rootPaths":["/"]}}}')
        db = sqlite3.connect(self.root/"state_10.sqlite")
        db.executescript("""CREATE TABLE projects(id, name, position);
            CREATE TABLE project_roots(project_id, path, position);
            INSERT INTO projects VALUES ('id','同一项目',0);""")
        alias = self.home/"alias"
        alias.symlink_to(self.a)
        db.executemany("INSERT INTO project_roots VALUES('id',?,?)",
                       [(str(p),i) for i,p in enumerate([self.b, self.a, alias, self.home/"缺失"])])
        db.commit()
        db.close()
        with patch("projects.dsh_projects", side_effect=AssertionError), patch("projects._index", side_effect=AssertionError):
            data = catalog("codex", self.home)
        self.assertEqual(data["projects"], [dict(name="同一项目", path=str(p)) for p in (self.b, self.a)])
        self.assertEqual(data["skipped"], 1)
        with patch("sys.stderr", io.StringIO()), patch("sys.stdin", io.StringIO("2\n\n1\n")):
            self.assertEqual(select_project(data), self.a)
            self.assertIsNone(select_project(data))
            self.b.rmdir()
            with self.assertRaises((ValueError, OSError)):
                select_project(data)

    def test_legacy_order_and_manual_selection(self):
        index = dict(local_projects={"a":dict(name="第一",rootPaths=[str(self.a)]),
                                     "b":dict(name="第二",rootPaths=[str(self.b)])})
        data = {"local-projects":index["local_projects"], "project-order":["b","a"]}
        (self.root/".codex-global-state.json").write_text(json.dumps(data))
        self.assertEqual(catalog("codex",self.home)["projects"][0]["path"],str(self.b))
        with self.assertRaises(ValueError):
            catalog(None,self.home)
        with patch("projects.codex_projects", side_effect=AssertionError):
            self.assertEqual(catalog("dsh", self.home)["projects"], [])
        self.assertFalse((self.home/".dsh").exists())
