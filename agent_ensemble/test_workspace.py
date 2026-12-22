"""只在临时 Git 仓库中演练隔离、范围校验与补丁回放。"""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from workspace import Workspace, baseline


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
        self.assertIn("项目之外", baseline(self.repo, self.repo / "state"))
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
        (self.repo / "new").write_text("dirty")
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
