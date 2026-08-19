"""LocalShellBackend 路径穿越安全校验单测（O10 / O4 核心单测）。"""

import os

from agent_infra_infrastructure.compute.sandbox_backends import LocalShellBackend


def _sandbox(workdir: str | None) -> LocalShellBackend:
    return LocalShellBackend(working_dir=workdir)


def test_safe_relative_path_resolves_inside_workdir():
    """相对路径应解析到工作目录内"""
    backend = _sandbox("/tmp/workdir")
    abs_path, err = backend._resolve_safe_path("data/a.txt")
    assert err is None
    assert abs_path == os.path.abspath("/tmp/workdir/data/a.txt")
    assert abs_path.startswith(os.path.abspath("/tmp/workdir"))


def test_traversal_blocked():
    """../ 穿越应被拒绝"""
    backend = _sandbox("/tmp/workdir")
    abs_path, err = backend._resolve_safe_path("../etc/secret")
    assert abs_path is None
    assert err is not None
    assert "越界" in err.error or "工作目录" in err.error


def test_absolute_path_inside_workdir_allowed():
    """绝对路径位于工作目录内时允许"""
    base = os.path.abspath("/tmp/workdir")
    backend = _sandbox(base)
    target = os.path.join(base, "sub", "file.txt")
    abs_path, err = backend._resolve_safe_path(target)
    assert err is None
    assert abs_path == target


def test_absolute_path_outside_workdir_blocked():
    """绝对路径逃出工作目录应被拒绝"""
    backend = _sandbox("/tmp/workdir")
    abs_path, err = backend._resolve_safe_path("/etc/passwd")
    assert abs_path is None
    assert err is not None


def test_relative_blocked_without_workdir():
    """未设置工作目录时相对路径应被拒绝"""
    backend = _sandbox(None)
    abs_path, err = backend._resolve_safe_path("../relative")
    assert abs_path is None
    assert err is not None
