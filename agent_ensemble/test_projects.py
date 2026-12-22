import json
import os
import tempfile
import unittest
from pathlib import Path
import io
import sqlite3
from unittest.mock import patch
from projects import catalog, checked_project, dsh_projects, inspect_project, root_key, select_project
from stdio_mcp import database_path
from workflow import Board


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
                         [("b", "项目", "/Users/local/项目"), ("a", "自定义名称", "/Users/local/project one")])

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
        isolate = patch.dict(os.environ, CODEX_HOME=str(self.root), AGENT_ENSEMBLE_HOME=str(self.home/"state"))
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
        item, = data["projects"]
        self.assertEqual(item["name"], "同一项目")
        self.assertEqual([r["path"] for r in item["roots"] if r["available"]], [str(self.b),str(self.a)])
        self.assertFalse(item["roots"][-1]["available"])
        with patch("sys.stderr", io.StringIO()), patch("sys.stdin", io.StringIO("1\n2\n\n1\n1\n")):
            self.assertEqual(select_project(data)["path"], str(self.a))
            self.assertIsNone(select_project(data))
            self.b.rmdir()
            with self.assertRaises((ValueError, OSError)):
                select_project(data)

    def test_legacy_order_and_manual_selection(self):
        index = dict(local_projects={"a":dict(name="第一",rootPaths=[str(self.a)]),
                                     "b":dict(name="第二",rootPaths=[str(self.b)])})
        data = {"local-projects":index["local_projects"], "project-order":["b","a"]}
        (self.root/".codex-global-state.json").write_text(json.dumps(data))
        self.assertEqual(catalog("codex",self.home)["projects"][0]["roots"][0]["path"],str(self.b))
        with self.assertRaises(ValueError):
            catalog(None,self.home)
        with patch("projects.codex_projects", side_effect=AssertionError):
            self.assertEqual(catalog("dsh", self.home)["projects"], [])
        self.assertFalse((self.home/".dsh").exists())

    def groups(self, name="界面"):
        raw = {"local-projects":{
            "one":dict(name=name,rootPaths=list(map(str, [self.a,self.b,self.b]))),
            "two":dict(name="界面",rootPaths=[str(self.b)])}}
        (self.root/".codex-global-state.json").write_text(json.dumps(raw))
        return catalog("codex", self.home)

    def test_same_names_rename_shared_path_and_no_history_copy(self):
        first, second = self.groups()["projects"]
        self.assertNotEqual(first["id"],second["id"])
        self.assertEqual(first["roots"][1],second["roots"][0])
        renamed = self.groups("改名")["projects"][0]
        self.assertEqual(first["id"],renamed["id"])
        self.assertFalse((self.home/"state").exists())
        store = database_path(self.a)
        board = Board(store)
        board.invoke("agent_ensemble_create",dict(title="界面",check="不在聚合中泄露",ref="local",agent="Local"))
        before = store.read_bytes()
        view = inspect_project(renamed, "检查项目 甲")
        self.assertEqual(view["counts"],{"ready":1})
        self.assertEqual(view["suggested"],[root_key(self.a)])
        self.assertNotIn("不在聚合中泄露",str(view))
        self.assertEqual(store.read_bytes(),before)
        self.assertFalse(database_path(self.b).exists())
        self.assertEqual(inspect_project(second)["counts"],{})

    def test_swap_root_refused_and_new_links_never_followed(self):
        project = self.groups()["projects"][0]
        key = root_key(self.a)
        self.a.rename(self.home/"原位置")
        self.a.mkdir()
        with self.assertRaises(ValueError):
            root_key(self.a,key)
        with self.assertRaises(ValueError):
            checked_project(self.groups(),project["id"],project["stamp"])
        self.a.rmdir()
        self.a.symlink_to(self.b)
        changed = self.groups()["projects"][0]
        self.assertFalse(changed["roots"][0]["available"])
        self.assertNotEqual(changed["stamp"],project["stamp"])
        self.assertIn("error",inspect_project(project)["roots"][0])
        with self.assertRaises(ValueError):
            root_key(self.a)

    def test_linked_source_does_not_add_scope(self):
        one, two = self.groups()["projects"]
        with patch("projects.dsh_projects", return_value=[("a","DSH",str(self.a))]):
            linked = catalog("dsh",self.home)["projects"][0]
        self.assertEqual(inspect_project(one,linked=linked)["linked"]["shared"],[root_key(self.a)])
        with self.assertRaisesRegex(ValueError, "真实目录"):
            inspect_project(two,linked=linked)
