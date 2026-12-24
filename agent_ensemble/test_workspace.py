"""只在临时目录和临时 Git 仓库中演练隔离、范围校验与补丁回放。"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace import Workspace, baseline, plain_directory


@unittest.skipUnless(os.name == "posix", "普通目录隔离需要目录描述符")
class PlainWorkspaceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.source, self.area = self.root/"docs", self.root/"temp"
        self.source.mkdir()
        self.area.mkdir()

    def workspace(self):
        return Workspace(self.source, self.area, allow_plain=True)

    def test_managed_history_and_sessions_are_not_plain_input(self):
        from stdio_mcp import database_path, project_dir
        (self.source/"notes.md").write_text("ok")
        head = self.workspace().head
        store = database_path(self.source)
        self.assertIsNone(baseline(self.source, store, allow_plain=True))
        private = project_dir(self.source)
        self.assertEqual(private, self.source/".agent-ensemble")
        (private/"chat.md").write_text("history")
        with tempfile.TemporaryDirectory(dir=private, prefix="ensemble-run-") as root:
            with patch("workspace._ENTRY_LIMIT", 1):
                work = Workspace(self.source, Path(root), allow_plain=True)
                self.assertEqual(work.head, head)
                self.assertEqual([p.name for p in work.fork().iterdir()], ["notes.md"])
                (private/"message.md").write_text("more")
                work.check()
            with self.assertRaises(ValueError):
                plain_directory(work.base)
            with self.assertRaises(ValueError):
                Workspace(self.source, private, allow_plain=True)

    def test_empty_source_needs_opt_in_and_never_writes_or_discovers_git(self):
        (self.root/".git").mkdir()
        (self.root/"other.py").write_text("outside")
        self.assertTrue(plain_directory(self.source))
        self.assertIsNotNone(baseline(self.source, self.area))
        with self.assertRaises(ValueError):
            Workspace(self.source, self.area)
        with patch("workspace._git",side_effect=AssertionError), patch("shutil.which",return_value=None):
            self.assertIsNone(baseline(self.source, self.area, allow_plain=True))
            self.assertIsNotNone(baseline(self.source, self.source/"state", allow_plain=True))
            work = self.workspace()
            self.assertTrue(work.plain)
            self.assertEqual(work.head,self.workspace().head)
            copy = work.fork()
            self.assertFalse(list(copy.iterdir()))
            work.merge([(copy, [])])
            work.restore(b"", [])
            work.check()
            self.assertFalse(work.patch())
        self.assertFalse(list(self.source.iterdir()))

    def test_allowlist_links_binary_credentials_ignored_and_nested_repositories(self):
        for name in ("README","文档/API.md","pkg/main.py","ignored.py","tmp/out.js","pkg/omit.py","secret.py",
                     "API_KEY.md","logs.txt","store.json",".env","credentials/hello.md","node_modules/a.js",
                     "build/a.swift",".hidden/x.py","child/src/x.py","hard.md","pkg/.env.py"):
            path = self.source/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        (self.source/"child/.git").write_text("gitdir: elsewhere")
        (self.source/".gitignore").write_text("ignored.py\ntmp/\n")
        (self.source/"pkg/.ignore").write_text("omit.py\n")
        (self.source/"blob.md").write_bytes(b"\xff\x00")
        (self.source/"client.py").write_text('API_KEY = "private-fixture-value"')
        (self.source/"big.md").write_bytes(b"x"*524289)
        (self.source/"link.md").symlink_to(self.root/"external.md")
        (self.source/"link").symlink_to(self.root)
        os.link(self.source/"hard.md",self.root/"alias")
        os.mkfifo(self.source/"pipe.py")
        work = self.workspace()
        copy = work.fork(scope=[])
        self.assertEqual({p.relative_to(copy).as_posix():p.read_text() for p in copy.rglob("*") if p.is_file()},
                         {name:name for name in ("README","文档/API.md","pkg/main.py")})
        work.merge([(copy, [])])
        work.check()

    def test_plain_permissions_and_source_changes(self):
        path = self.source/"main.py"
        path.write_text("old")
        work = self.workspace()
        with self.assertRaises(ValueError):
            work.fork(scope=["main.py"])
        with self.assertRaises(ValueError):
            work.restore(b"patch",["main.py"])
        for allowed in ([], None, ["main.py"]):
            copy = work.fork()
            (copy/"main.py").write_text("changed")
            with self.assertRaises(ValueError):
                work.merge([(copy, allowed)])
        self.assertEqual(path.read_text(),"old")
        path.write_text("new")
        self.assertNotEqual(work.head,self.workspace().head)
        with self.assertRaises(ValueError):
            work.check()
        work = self.workspace()
        self.source.rename(self.root/"original")
        self.source.mkdir()
        path.write_text("new")
        with self.assertRaises(ValueError):
            work.check()

    def test_no_fallback_for_suspicious_git_or_ignore_file(self):
        marker = self.source/".git"
        marker.symlink_to(self.area/"missing")
        self.assertFalse(plain_directory(self.source))
        self.assertIsNotNone(baseline(self.source, self.area, allow_plain=True))
        with self.assertRaises(ValueError):
            self.workspace()
        marker.unlink()
        (self.source/"a.py").write_text("untrusted")
        (self.source/".gitignore").symlink_to(self.area/"missing")
        self.assertFalse(list(self.workspace().fork().iterdir()))

    def test_collection_limits_and_source_change(self):
        (self.source/"a.py").write_text("abcd")
        with patch("workspace._BYTE_LIMIT",3):
            self.assertIsNotNone(baseline(self.source,self.area,allow_plain=True))
        with patch("workspace._ENTRY_LIMIT",0), self.assertRaises(ValueError):
            self.workspace()
        nested = self.source.joinpath(*["src"]*9)
        nested.mkdir(parents=True)
        (nested/"x.js").write_text("too deep")
        work = self.workspace()
        self.assertEqual([p.name for p in work.fork().iterdir()],["a.py"])
        (self.source/".git").mkdir()
        with self.assertRaises(ValueError):
            work.check()

    def test_file_replaced_with_link_between_stat_and_read(self):
        original = self.source/"code.py"
        original.write_text("old")
        outside = self.area/"external.py"
        outside.write_text("outside")
        real_open = os.open
        def replace(name, *args, **kwargs):
            if name == "code.py" and not original.is_symlink():
                original.unlink()
                original.symlink_to(outside)
            return real_open(name,*args,**kwargs)
        with patch("workspace.os.open",side_effect=replace), self.assertRaises(ValueError):
            self.workspace()
        self.assertFalse(list(self.area.glob("base-*/code.py")))


class WorkspaceTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.repo, self.area = root / "样例 项目", root / "temp"
        self.repo.mkdir()
        self.area.mkdir()
        self.git("init", "-q", "--template=")
        self.git("remote", "add", "origin", "https://example.invalid")
        (self.repo / ".gitignore").write_text("cache/\n")
        (self.repo / "code").write_bytes(b"v1\n")
        (self.repo / "tool").write_bytes(b"tool\n")
        (self.repo / "tool").chmod(0o755)
        self.commit()
        (self.repo / "gone").write_text("old")
        self.commit()

    def git(self, *args, cwd=None, data=None):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        return subprocess.check_output(["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                                        "-c", "core.hooksPath=" + os.devnull, "-c", "commit.gpgSign=false", *args],
                                       input=data, cwd=cwd or self.repo, env=env)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-qm", "fixture")

    def test_preflight_never_refreshes_the_index_or_runs_project_helpers(self):
        (self.repo / ".gitattributes").write_text("code filter=sample\n")
        self.commit()
        marker = self.area / "unexpected"
        self.git("config", "filter.sample.clean", f'touch "{marker}"; cat')
        self.git("config", "core.fsmonitor", f'touch "{marker}"')
        local = self.repo / "cache/git"
        local.parent.mkdir()
        local.write_text(f'#!/bin/sh\ntouch "{marker}"\n')
        local.chmod(0o700)
        os.utime(self.repo / "code", (1, 1))
        index = self.repo / ".git/index"
        before = index.read_bytes(), index.stat().st_mtime_ns
        with patch.dict(os.environ, PATH="cache"+os.pathsep+os.environ["PATH"]):
            self.assertIsNone(baseline(self.repo, self.area))
        self.assertFalse(marker.exists())
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)
        self.assertEqual(list(self.area.iterdir()), [])
        with patch.dict(os.environ, PATH=str(local.parent)+os.pathsep+os.environ["PATH"]):
            workspace = Workspace(self.repo, self.area)
            workspace.check()
            self.assertNotIn(b"filter.sample", (workspace.fork()/".git/config").read_bytes())
        self.assertFalse(marker.exists())
        self.assertEqual((index.read_bytes(), index.stat().st_mtime_ns), before)

    def test_repository_config_and_history_are_excluded(self):
        old = self.git("rev-parse", "HEAD^").strip()
        head = self.git("rev-parse", "HEAD").decode().strip()
        self.git("pack-refs", "--all")
        self.git("repack", "-ad")
        (self.repo/".git/config").write_text("[broken config\n")
        self.assertIsNone(baseline(self.repo, self.area))
        workspace = Workspace(self.repo, self.area)
        self.assertEqual(workspace.head, head)
        self.assertEqual(self.git("cat-file", "--batch-check", cwd=workspace.fork(), data=old+b"\n"),
                         old+b" missing\n")
        (self.repo/".git/HEAD").write_text(head+"\n")
        workspace.check()

    def test_git_metadata_cannot_borrow_another_directory(self):
        meta = self.repo/".git"
        def blocked():
            self.assertIsNotNone(baseline(self.repo, self.area))
            with self.assertRaises(ValueError):
                Workspace(self.repo, self.area)
        for target in (meta, meta/"refs", meta/"HEAD", meta/"objects", meta/"index"):
            with self.subTest(target=target.name):
                saved = self.area/"saved"
                target.rename(saved)
                target.symlink_to(saved)
                blocked()
                target.unlink()
                saved.rename(target)
        alternate = meta/"objects/info/alternates"
        alternate.parent.mkdir(exist_ok=True)
        alternate.write_text(str(self.area)+"\n")
        blocked()
        alternate.unlink()
        meta.rename(self.area/"outside.git")
        meta.write_text("gitdir: "+str(self.area/"outside.git")+"\n")
        blocked()

    def test_tracked_hardlinks_and_redirected_subdirectories_are_rejected(self):
        package = self.repo/"pkg"
        package.mkdir()
        (package/"example").write_text("example")
        self.commit()
        workspace = Workspace(self.repo, self.area)
        outside = self.area/"alias"
        os.link(package/"example", outside)
        with self.assertRaisesRegex(ValueError, "硬链接"):
            workspace.check()
        self.assertIsNotNone(baseline(self.repo, self.area))
        outside.unlink()
        package.rename(outside)
        package.symlink_to(outside)
        with self.assertRaisesRegex(ValueError, "软链接"):
            workspace.check()
        with self.assertRaisesRegex(ValueError, "软链接"):
            Workspace(self.repo, self.area)

    def test_preflight_project_limits(self):
        def check():
            return baseline(self.repo, self.area)
        self.assertIn("根目录", baseline(self.area, self.repo))
        self.assertIn(".agent-ensemble", baseline(self.repo, self.repo / "state"))
        (self.repo / ".git/info/exclude").parent.mkdir(exist_ok=True)
        (self.repo / ".git/info/exclude").write_text("local\n")
        (self.repo / "local").write_text("ignored")
        self.assertIsNone(check())
        (self.repo / "new").write_text("untracked")
        self.assertIn("改动", check())
        self.git("add", "new")
        self.assertIn("改动", check())
        self.commit()
        (self.repo / "new").write_text("modified")
        self.assertIn("改动", check())
        (self.repo / ".env").write_text("private")
        self.commit()
        self.assertIn("受保护", check())
        (self.repo / ".env").unlink()
        (self.repo / "shortcut").symlink_to("code")
        self.commit()
        self.assertIn("软链接", check())

    def test_managed_git_checks_isolation_and_patch_never_use_system_temp(self):
        from stdio_mcp import database_path, project_dir
        store = database_path(self.repo)
        private = project_dir(self.repo)
        self.assertEqual(private, self.repo/".agent-ensemble")
        self.assertEqual((private/".gitignore").read_bytes(), b"*\n")
        (private/"answer.md").write_text("history")
        run = subprocess.run
        def check_git(cmd, **kwargs):
            self.assertTrue(Path(kwargs["env"]["TMPDIR"]).is_relative_to(private))
            self.assertTrue(Path(kwargs["cwd"]).is_relative_to(private))
            return run(cmd, **kwargs)
        with patch("workspace.tempfile.gettempdir", side_effect=AssertionError), \
                patch("workspace.subprocess.run", side_effect=check_git):
            self.assertIsNone(baseline(self.repo, store))
            with tempfile.TemporaryDirectory(dir=private, prefix="ensemble-run-") as root:
                work = Workspace(self.repo, Path(root))
                session = work.fork(scope=["code"])
                self.assertFalse((session/".agent-ensemble").exists())
                self.assertFalse((session/"xcrun_db").exists())
                (session/"code").write_text("new")
                work.merge([(session, ["code"])])
                work.check()
                self.assertIn(b"+new", work.patch())
                self.assertNotIn(b".agent-ensemble", work.patch())
                self.assertIsNone(baseline(self.repo, store))
        self.assertEqual((self.repo/".gitignore").read_bytes(), b"cache/\n")
        self.assertEqual(self.git("status", "--porcelain"), b"")
        self.assertFalse(list(private.glob("ensemble-*")))

    def test_managed_state_is_reserved_even_if_ignored_or_tracked(self):
        from stdio_mcp import database_path, project_dir
        private = project_dir(self.repo)
        with tempfile.TemporaryDirectory(dir=private, prefix="ensemble-run-") as root:
            work = Workspace(self.repo, Path(root))
            for name in (".agent-ensemble/chat.md", "sub/.AGENT-ENSEMBLE/a.py"):
                with self.assertRaises(ValueError):
                    work.fork(scope=[name])
                copy = work.fork()
                (copy/name).parent.mkdir(parents=True)
                (copy/name).write_text("no")
                with self.assertRaises(ValueError):
                    work.merge([(copy, None)])
        self.git("add", "-f", ".agent-ensemble/.gitignore")
        self.git("commit", "-qm", "tracked state")
        self.assertIn("受保护", baseline(self.repo, database_path(self.repo)))

    def test_run_location_rejects_aliases_and_replacements(self):
        from stdio_mcp import project_dir
        private = project_dir(self.repo)
        run = private/"ensemble-run-test"
        run.mkdir(mode=0o700)
        alias = private/"ensemble-run-other"
        alias.symlink_to(self.area)
        paths = [private, private/".."/private.name/run.name, alias, self.repo]
        alternate = self.repo.parent.with_name(self.repo.parent.name.upper())/self.repo.name
        if alternate.exists() and alternate.samefile(self.repo):
            paths.append(alternate)
            self.assertIsNotNone(baseline(self.repo, alternate))
        for path in paths:
            with self.assertRaises(ValueError):
                Workspace(self.repo, path)
        self.assertFalse(list(self.area.iterdir()))
        work = Workspace(self.repo, run)
        child = work.fork()
        marker = private/".gitignore"
        marker.write_text("changed\n")
        with self.assertRaises(ValueError):
            work.fork()
        marker.write_text("*\n")
        run.rename(private/"saved")
        run.mkdir(mode=0o700)
        for op in (work.check, work.fork, lambda: work.restart(child), lambda: work.merge([(child, [])])):
            with self.assertRaises(ValueError):
                op()
        self.assertFalse(list(run.iterdir()))

    def test_patch(self):
        (self.repo / "cache").mkdir()
        (self.repo / "cache/token").write_text("ignored")
        w = Workspace(self.repo, self.area)
        a, b = w.fork(), w.fork()
        self.assertEqual(w.head, self.git("rev-parse", "HEAD").decode().strip())
        self.assertEqual(self.git("rev-list", "--count", "HEAD", cwd=a), b"1\n")
        self.assertEqual(self.git("remote", cwd=a), b"")
        self.assertFalse((a / "cache").exists())
        self.assertTrue(os.access(a / "tool", os.X_OK))
        self.assertEqual(w.patch(), b"")
        (a / "code").write_bytes(b"v2\n")
        (a / "gone").unlink()
        (b / "folder").mkdir()
        (b / "folder/数据").write_bytes(b"x\0y")
        self.assertEqual((b / "code").read_bytes(), b"v1\n")
        w.merge([(a, ["code", "gone"]), (b, ["folder/数据"])])
        patch = w.patch()
        self.assertIn(b"GIT binary patch", patch)
        self.git("apply", "--check", "-", data=patch)
        other = w.fork()
        self.git("status", "--porcelain", cwd=other)
        self.assertIn(b"+v2", self.git("diff", "HEAD", cwd=other))
        self.assertEqual((other / "folder/数据").read_bytes(), b"x\0y")
        self.assertFalse((other / "gone").exists())
        (other / "cache").mkdir()
        (other / "cache/data").write_bytes(b"ignored")
        w.merge([(other, [])])
        self.assertEqual(w.patch(), patch)
        self.assertEqual((self.repo / "code").read_bytes(), b"v1\n")
        w.check()

    def test_read_only_index_refresh(self):
        w = Workspace(self.repo, self.area)
        reader = w.fork()
        os.utime(reader / "code", (1, 1))  # 仅时间不同，git status 会刷新副本的 index。
        index = reader / ".git/index"
        before = index.read_bytes()
        self.assertEqual(self.git("status", "--porcelain", cwd=reader), b"")
        self.assertNotEqual(index.read_bytes(), before)
        self.assertEqual(self.git("diff", "HEAD", cwd=reader), b"")
        w.merge([(reader, [])])
        self.assertEqual(w.patch(), b"")

    def test_scope_and_overlap(self):
        w = Workspace(self.repo, self.area)
        a, b = w.fork(), w.fork()
        for folder in (a, b):
            (folder / "code").write_text("changed")
        for items in ([(a, [])], [(a, ["tool"])], [(a, ["../code"])], [(a, None), (b, None)],
                      [(self.repo, None)]):
            with self.assertRaises(ValueError):
                w.merge(items)
            self.assertEqual(w.patch(), b"")
        w.merge([(a, None)])
        with self.assertRaises(ValueError):
            w.merge([(b, None)])

    def test_parallel_forks_keep_only_independent_scopes(self):
        w = Workspace(self.repo, self.area)
        other, reader = w.fork(scope=["tool"]), w.fork(scope=[])
        stale = [w.fork(), w.fork(scope=["code"]), w.fork(scope=["CODE/nested"])]
        a = w.fork(scope=["code"])
        (a / "code").write_text("changed")
        w.merge([(a, ["code"])])
        for path, allowed in zip(stale, (["tool"], ["code"], ["CODE/nested"])):
            with self.assertRaisesRegex(ValueError, "过期"):
                w.merge([(path, allowed)])
        with self.assertRaisesRegex(ValueError, "范围"):
            w.merge([(other, ["code", "tool"])])
        (other / "tool").write_text("new")
        w.merge([(other, ["tool"])])
        w.merge([(reader, [])])
        self.assertEqual((w.base / "code").read_text(), "changed")
        self.assertEqual((w.base / "tool").read_text(), "new")
        self.git("apply", "--check", "-", data=w.patch())

    def test_untrusted_fork(self):
        w = Workspace(self.repo, self.area)
        for path in (".git/config", ".codex/config.toml", "child/.git/config", ".mcp.json"):
            a = w.fork()
            file = a / path
            file.parent.mkdir(exist_ok=True, parents=True)
            file.write_text("invalid")
            with self.assertRaises(ValueError):
                w.merge([(a, None)])
        a = w.fork()
        (a / "link").symlink_to(self.repo)
        with self.assertRaises(ValueError):
            w.merge([(a, None)])
        self.assertEqual(w.patch(), b"")
        (w.base / ".git/config").write_text("changed")
        with self.assertRaises(ValueError):
            w.fork()

    def test_source_guards(self):
        w = Workspace(self.repo, self.area)
        self.assertFalse(Workspace(self.repo, self.area, allow_plain=True).plain)
        (self.repo / "new").write_text("dirty")
        self.assertIsNotNone(baseline(self.repo,self.area,allow_plain=True))
        with self.assertRaises(ValueError):
            Workspace(self.repo,self.area,allow_plain=True)
        with self.assertRaises(ValueError):
            w.check()
        with self.assertRaises(ValueError):
            Workspace(self.repo, self.area)
        self.commit()
        with self.assertRaises(ValueError):
            w.check()
        (self.repo / "link").symlink_to("tool")
        self.commit()
        with self.assertRaises(ValueError):
            Workspace(self.repo, self.area)

    def test_special_inputs(self):
        config = self.repo / ".codex/config.toml"
        config.parent.mkdir()
        config.write_text("# local configuration")
        self.commit()
        with self.assertRaisesRegex(ValueError, "配置"):
            Workspace(self.repo, self.area)
        config.unlink()
        self.commit()
        self.git("update-index", "--add", "--cacheinfo", "160000," + self.git("rev-parse", "HEAD").decode().strip() + ",nested")
        self.git("commit", "-qm", "submodule")
        with self.assertRaisesRegex(ValueError, "子模块"):
            Workspace(self.repo, self.area)
        self.assertIn("子模块", baseline(self.repo, self.area))
        self.git("rm", "--cached", "nested")
        self.assertIn("改动", baseline(self.repo, self.area))

    def test_oversize(self):
        w = Workspace(self.repo, self.area)
        a = w.fork()
        (a / "large").write_bytes(b"x" * (5 * 1024 * 1024))
        with self.assertRaises(ValueError):
            w.merge([(a, None)])
        self.assertEqual(w.patch(), b"")
