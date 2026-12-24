import json
import os
import tempfile
import unittest
from pathlib import Path
import io
import sqlite3
import subprocess
import sys
from unittest.mock import patch
from projects import catalog, checked_project, create_project, dsh_projects, inspect_project, root_key, select_project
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

    def test_overview_tracks_controls_and_interrupted_runs(self):
        project = self.groups()["projects"][0]
        board = Board(database_path(self.a))
        for action in ("pause", "terminate", "interrupted", "needs_input", "ready"):
            ident = board.invoke("agent_ensemble_create", dict(prompt="分析数据",ref="local",agent="Local"))["id"]
            if action in ("pause","terminate"):
                board.control(ident,1,action)
            else:
                ref = "local" if action=="ready" else "run-1111111111111111"
                for rev,step in enumerate(("claim","release","note"),1):
                    note = "运行停止 · "+("待补充 · 所需地点" if action=="needs_input" else "会话超时")
                    board.invoke("agent_ensemble_step",dict(id=ident,rev=rev,action=step,
                                 note=note if step=="release" else "备注",agent="Local",ref=ref))
        board.control(4,4,"delete")
        board.control(4,5,"restore")
        result = inspect_project(project)
        states = ["ready","needs_input","interrupted","terminated","paused"]
        self.assertEqual(result["counts"],dict.fromkeys(states,1))
        self.assertEqual([t["state"] for t in result["roots"][0]["tasks"]],states)
        self.assertNotIn("所需地点",str(result))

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


@unittest.skipUnless(os.name == "posix", "创建项目需要目录描述符")
class NewProjectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.area = Path(tmp.name).resolve()
        self.parent = self.area/"父目录"
        self.parent.mkdir()
        isolate = patch.dict(os.environ, AGENT_ENSEMBLE_HOME=str(self.area/"state"))
        isolate.start()
        self.addCleanup(isolate.stop)

    def cli(self, *args, succeeds=True):
        env = dict(os.environ, AGENT_ENSEMBLE_HOME=str(self.area/"state"), HOME=str(self.area),
                   GIT_DIR=str(self.area/"outside"), GIT_TEMPLATE_DIR=str(self.area))
        command = [sys.executable,"-B",Path(__file__).with_name("cli.py").resolve(),*args]
        proc = subprocess.run(command, cwd=self.area, capture_output=True, env=env, timeout=15)
        self.assertEqual(proc.returncode == 0, succeeds, proc.stderr.decode())
        if succeeds:
            return json.loads(proc.stdout)

    def test_new_git_can_generate_first_patch(self):
        from workspace import Workspace, baseline
        parent = self.cli("--project",self.parent,"new","--check-parent")
        self.assertEqual(parent,dict(project=str(self.parent),root_key=root_key(self.parent)))
        self.assertFalse(list(self.parent.iterdir()))
        folder = self.parent/"项目 一"
        result = self.cli("--project",self.parent,"new","--root-key",parent["root_key"],"--",folder.name)
        self.assertEqual(result,dict(project=str(folder),root_key=root_key(folder),initialized=True))
        self.assertEqual((folder/".git/HEAD").read_text().strip(),"ref: refs/heads/main")
        self.assertNotIn("remote",(folder/".git/config").read_text())
        self.assertFalse((self.area/"outside").exists())
        self.assertFalse((self.area/"state").exists())
        self.assertIsNone(baseline(folder, self.area/"state"))
        work = Workspace(folder,self.area)
        copy = work.fork(scope=["README.md"])
        (copy/"README.md").write_text("new")
        work.merge([(copy,["README.md"])])
        self.assertIn(b"new file mode",work.patch())
        self.assertEqual(list(folder.iterdir()),[folder/".git"])

    def test_directory_only_and_ambiguous_targets(self):
        folder = self.parent/"-docs"
        result = self.cli("--project",self.parent,"new","--directory-only","--",folder.name)
        self.assertEqual(result,dict(project=str(folder),root_key=root_key(folder),initialized=False))
        self.assertFalse(list(folder.iterdir()))
        self.cli("new","implicit",succeeds=False)
        self.cli("--project",".","new","implicit",succeeds=False)
        self.assertFalse((self.area/"implicit").exists())
        for options in ([],["--check-parent","name"],["--check-parent","--open"],
                        ["--check-parent","--directory-only"],["--","../escape"]):
            self.cli("--project",self.parent,"new",*options,succeeds=False)
        self.assertFalse((self.area/"escape").exists())
        self.assertEqual(list(self.parent.iterdir()),[folder])

    def test_refuse_invalid_paths_conflicts_and_replaced_parent(self):
        key = root_key(self.parent)
        (self.parent/"existing").mkdir()
        (self.parent/"file").write_text("keep")
        (self.parent/"alias").symlink_to(self.area)
        (self.parent/"dangling").symlink_to(self.area/"missing")
        protected = self.parent/".Git"/"refs"
        protected.mkdir(parents=True)
        for name in ("", "  ", " x", "y ", ".", "..", ".git", ".codex", "x.", "a:b", "a\\b", "a/b",
                     "../other", str(self.area/"outside"), "a\nb", "字"*86, "existing", "file", "alias", "dangling"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                create_project(self.parent, name, key)
        self.assertFalse(list((self.parent/"existing").iterdir()))
        self.assertEqual((self.parent/"file").read_text(),"keep")
        for parent in (self.parent/"alias", protected):
            with self.assertRaises(ValueError):
                create_project(parent,"new",None)
        self.cli("--project",protected,"new","--check-parent",succeeds=False)
        self.parent.rename(self.area/"before")
        self.parent.mkdir()
        with self.assertRaises(ValueError):
            create_project(self.parent,"new",key)
        self.assertFalse(list(self.parent.iterdir()))
        self.assertFalse((self.area/"new").exists())

    def test_path_bound_state_cannot_be_inherited(self):
        from stdio_mcp import control_path
        key = root_key(self.parent)
        path = self.parent/"new"
        store = control_path(path)
        store.parent.mkdir()
        for marker in (store, store.with_suffix(".service.json")):
            marker.write_text("keep")
            with self.assertRaisesRegex(ValueError,"任务记录"):
                create_project(self.parent, path.name, key)
            self.assertEqual(marker.read_text(),"keep")
            self.assertFalse(path.exists())
            marker.unlink()
        store.with_suffix(".service.lock").touch()
        create_project(self.parent, path.name, key, directory_only=True)
        self.assertEqual(list(path.iterdir()),[])

    def test_rollback_never_removes_unrelated_data(self):
        key = root_key(self.parent)
        project = self.parent/"new"
        real_open = os.open
        with patch("workspace.empty_repository",side_effect=ValueError("Git unavailable")):
            with self.assertRaises(ValueError):
                create_project(self.parent,project.name,key)
            self.assertFalse(project.exists())

        def fail(name, *args, **kwargs):
            if name == trigger:
                if concurrent:
                    (project/"unrelated").write_text("keep")
                raise OSError("write failed")
            return real_open(name,*args,**kwargs)
        for trigger,concurrent in ((project.name,False),("HEAD",False),("HEAD",True)):
            with patch("projects.os.open",side_effect=fail), self.assertRaises(OSError):
                create_project(self.parent,project.name,key)
            if concurrent:
                self.assertEqual(list(project.iterdir()),[project/"unrelated"])
            else:
                self.assertFalse(project.exists())

    def test_open_binds_the_child_without_an_agent(self):
        from cli import cli
        parent_key = root_key(self.parent)
        args = ["cli.py","--project",str(self.parent),"new","--root-key",parent_key,"--open","--","child"]
        with patch("sys.argv",args), patch("service.service",return_value={"url":"local"}) as start:
            self.assertEqual(cli(), {"url":"local"})
        options, project, board = start.call_args.args[:3]
        self.assertEqual(project,self.parent/"child")
        self.assertEqual(options.cmd,"start")
        self.assertEqual(options.root_key,root_key(project))
        self.assertEqual(board.path,database_path(project))
