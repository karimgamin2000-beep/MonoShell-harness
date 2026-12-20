"""Tests for ShellPlan security layer (CapabilityPolicy, ParseGapGuard, ShellPlanExecutor)."""

from __future__ import annotations

import pytest

from monoshell_harness.security import (
    ActionPlan,
    CapabilityPolicy,
    EditFileAction,
    ListDirAction,
    ParseGapGuard,
    PolicyViolationError,
    ReadFileAction,
    RunCommandAction,
    SearchTextAction,
    ShellPlanExecutor,
    WriteFileAction,
)


def test_parsegap_rejects_raw_shell_vectors() -> None:
    with pytest.raises(PolicyViolationError) as exc_info:
        ActionPlan.from_dict({"command": "ls -la && cat .env"})
    assert exc_info.value.vector == "pipeline_or_chain"

    with pytest.raises(PolicyViolationError) as exc_info2:
        ParseGapGuard.reject_raw_shell("echo $(whoami)")
    assert exc_info2.value.vector == "command_substitution"

    with pytest.raises(PolicyViolationError) as exc_info3:
        ParseGapGuard.reject_raw_shell("bash -c 'id'")
    assert exc_info3.value.vector == "shell_invocation"


def test_capability_policy_blocks_escape_and_sensitive_files(tmp_path) -> None:
    (tmp_path / ".env").write_text("SECRET=123", encoding="utf-8")
    (tmp_path / "app.py").write_text("print('hi')\n", encoding="utf-8")
    policy = CapabilityPolicy(tmp_path)

    for bad_path in ["../etc/passwd", str(tmp_path / "app.py"), ".env", "id_rsa", "bad\x00path"]:
        with pytest.raises(PolicyViolationError):
            policy.validate_path(bad_path, must_exist=False)


def test_capability_policy_blocks_disallowed_programs_and_parsegap_args(tmp_path) -> None:
    policy = CapabilityPolicy(tmp_path)
    with pytest.raises(PolicyViolationError) as exc_info:
        policy.authorize_and_compile(RunCommandAction(program="bash", args=("-c", "ls")))
    assert exc_info.value.vector == "program_not_allowed"

    # By default, unconfined interpreters (python, node, git, etc.) are blocked to preserve workspace confinement
    for interpreter in ("python", "node", "git", "pytest", "npm", "npx", "pip", "uv"):
        with pytest.raises(PolicyViolationError) as exc_interp:
            policy.authorize_and_compile(RunCommandAction(program=interpreter, args=("--version",)))
        assert exc_interp.value.vector == "unconfined_interpreter_blocked"

    # Adding an interpreter to allowed_programs without allow_unconfined_commands=True still blocks it
    partial_policy = CapabilityPolicy(tmp_path, allowed_programs=frozenset({"python", "node", "git"}))
    with pytest.raises(PolicyViolationError) as exc_partial:
        partial_policy.authorize_and_compile(RunCommandAction(program="python", args=("hello.py",)))
    assert exc_partial.value.vector == "unconfined_interpreter_blocked"

    # When explicitly opted in, ParseGap injection in args is still blocked
    opt_in_policy = CapabilityPolicy(
        tmp_path,
        allowed_programs=frozenset({"python"}),
        allow_unconfined_commands=True,
    )
    with pytest.raises(PolicyViolationError) as exc_info2:
        opt_in_policy.authorize_and_compile(RunCommandAction(program="python", args=("$(whoami)",)))
    assert exc_info2.value.vector == "command_substitution"


def test_run_command_opt_in_blocks_inline_exec_sensitive_and_escape_args(tmp_path) -> None:
    (tmp_path / ".env").write_text("SECRET=123", encoding="utf-8")
    outside_file = tmp_path.parent / "outside_secret.txt"
    outside_file.write_text("TOP_SECRET", encoding="utf-8")
    symlink_escape = tmp_path / "escape.py"
    try:
        symlink_escape.symlink_to(outside_file)
        symlink_created = True
    except OSError:
        symlink_created = False

    policy = CapabilityPolicy(
        tmp_path,
        allowed_programs=frozenset({"python", "node", "git"}),
        allow_unconfined_commands=True,
    )

    with pytest.raises(PolicyViolationError) as exc_py_c:
        policy.authorize_and_compile(RunCommandAction(program="python", args=("-c", "print(1)")))
    assert exc_py_c.value.vector == "inline_code_execution"

    with pytest.raises(PolicyViolationError) as exc_node_e:
        policy.authorize_and_compile(RunCommandAction(program="node", args=("-e", "console.log(1)")))
    assert exc_node_e.value.vector == "inline_code_execution"

    with pytest.raises(PolicyViolationError) as exc_env:
        policy.authorize_and_compile(RunCommandAction(program="python", args=(".env",)))
    assert exc_env.value.vector == "sensitive_path_access"

    with pytest.raises(PolicyViolationError) as exc_env_flag:
        policy.authorize_and_compile(RunCommandAction(program="python", args=("--config=.env",)))
    assert exc_env_flag.value.vector == "sensitive_path_access"

    with pytest.raises(PolicyViolationError) as exc_abs:
        policy.authorize_and_compile(RunCommandAction(program="python", args=("/etc/passwd",)))
    assert exc_abs.value.vector == "absolute_path_escape"

    if symlink_created:
        with pytest.raises(PolicyViolationError) as exc_sym:
            policy.authorize_and_compile(RunCommandAction(program="python", args=("escape.py",)))
        assert exc_sym.value.vector == "symlink_escape"

    with pytest.raises(PolicyViolationError) as exc_git_c:
        policy.authorize_and_compile(RunCommandAction(program="git", args=("-C", "/tmp", "status")))
    assert exc_git_c.value.vector == "dangerous_flag_exec"

    with pytest.raises(PolicyViolationError) as exc_git_cfg:
        policy.authorize_and_compile(RunCommandAction(program="git", args=("config", "--list")))
    assert exc_git_cfg.value.vector == "sensitive_path_access"


def test_executor_write_edit_read_search_and_run_python(tmp_path) -> None:
    policy = CapabilityPolicy(
        tmp_path,
        allowed_programs=frozenset({"python"}),
        allow_unconfined_commands=True,
    )
    executor = ShellPlanExecutor(policy)

    plan = ActionPlan(
        plan_id="test-plan",
        actions=(
            WriteFileAction(path="hello.py", content="def greet():\n    return 'hello'\n\nif __name__ == '__main__':\n    print(greet())\n"),
            EditFileAction(path="hello.py", target="hello", replacement="world"),
            ReadFileAction(path="hello.py", start_line=1, end_line=10),
            SearchTextAction(query="world", path="."),
            ListDirAction(path="."),
            RunCommandAction(program="python", args=("hello.py",)),
        ),
    )
    results = executor.execute_plan(plan)
    assert len(results) == 6
    assert all(r.exit_code == 0 for r in results)
    assert "return 'world'" in results[2].stdout
    assert "hello.py:2:" in results[3].stdout
    assert "hello.py" in results[4].stdout
    assert results[5].stdout.strip() == "world"


def test_output_truncation_helper_and_executor(tmp_path) -> None:
    from monoshell_harness.security.executor import MAX_OUTPUT_CHARS, truncate_output

    short = "hello"
    assert truncate_output(short, max_chars=100) == short
    assert truncate_output("abc", max_chars=0) == ""

    long_text = "x" * 500
    truncated = truncate_output(long_text, max_chars=120)
    assert len(truncated) <= 120
    assert "output truncated: showed" in truncated
    assert "of 500 chars" in truncated

    big_file = tmp_path / "big.txt"
    big_file.write_text("A" * (MAX_OUTPUT_CHARS + 500), encoding="utf-8")
    policy = CapabilityPolicy(tmp_path)
    executor = ShellPlanExecutor(policy)
    res = executor.execute_action(ReadFileAction(path="big.txt"))
    assert res.exit_code == 0
    assert len(res.stdout) <= MAX_OUTPUT_CHARS
    assert "output truncated:" in res.stdout


def test_windows_and_posix_path_traversal_blocked(tmp_path) -> None:
    policy = CapabilityPolicy(
        tmp_path,
        allowed_programs=frozenset({"python"}),
        allow_unconfined_commands=True,
    )
    for bad_path in ["C:relative.py", "..\\secret.txt", "sub\\..\\..\\outside.txt"]:
        with pytest.raises(PolicyViolationError):
            policy.validate_path(bad_path, must_exist=False)

    with pytest.raises(PolicyViolationError):
        policy.authorize_and_compile(RunCommandAction(program="python", args=("..\\evil.py",)))


def test_git_internals_and_session_files_blocked_and_git_safe_flags(tmp_path) -> None:
    from monoshell_harness.security import GitDiffAction, GitStatusAction

    (tmp_path / ".git" / "hooks").mkdir(parents=True)
    (tmp_path / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")
    (tmp_path / ".monoshell" / "sessions").mkdir(parents=True)
    (tmp_path / ".monoshell" / "sessions" / "s1.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".monoshell" / "config.json").write_text("{}", encoding="utf-8")
    (tmp_path / ".monoshell" / "transcript.json").write_text("[]", encoding="utf-8")

    policy = CapabilityPolicy(tmp_path)
    for denied in [
        ".git/hooks/pre-commit",
        ".git/HEAD",
        ".monoshell/sessions/s1.json",
        ".monoshell/config.json",
    ]:
        with pytest.raises(PolicyViolationError) as exc_info:
            policy.validate_path(denied, must_exist=False)
        assert exc_info.value.vector == "sensitive_path_access"

    # Self-editable transcript remains allowed
    assert policy.validate_path(".monoshell/transcript.json", must_exist=True).name == "transcript.json"

    status_argv = policy.authorize_and_compile(GitStatusAction(short=True))
    assert ("-c", "core.fsmonitor=false") == status_argv[1:3]
    assert ("-c", "core.hooksPath=") == status_argv[3:5]
    assert ("-c", "diff.external=") == status_argv[5:7]

    diff_argv = policy.authorize_and_compile(GitDiffAction(staged=False))
    assert ("-c", "core.fsmonitor=false") == diff_argv[1:3]
    assert ("-c", "core.hooksPath=") == diff_argv[3:5]
    assert ("-c", "diff.external=") == diff_argv[5:7]
    assert "--no-ext-diff" in diff_argv
    assert "--no-textconv" in diff_argv


def test_nested_git_paths_blocked_across_policy_and_search(tmp_path) -> None:
    (tmp_path / "packages" / "sub" / ".git" / "hooks").mkdir(parents=True)
    (tmp_path / "packages" / "sub" / ".git" / "config").write_text("[core]\n\tbare = false\nsecret_marker\n", encoding="utf-8")
    (tmp_path / "packages" / "sub" / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")
    (tmp_path / "packages" / "sub" / "app.py").write_text("secret_marker = 1\n", encoding="utf-8")

    policy = CapabilityPolicy(tmp_path)
    for nested_git in [
        "packages/sub/.git",
        "packages/sub/.git/config",
        "packages/sub/.git/hooks/pre-commit",
        "packages/sub/.GIT/hooks/pre-commit",
        "packages/sub/.git/hooks/post-checkout",
    ]:
        with pytest.raises(PolicyViolationError) as exc_info:
            policy.validate_path(nested_git, must_exist=False)
        assert exc_info.value.vector == "sensitive_path_access"

    for action in [
        ReadFileAction(path="packages/sub/.git/config"),
        WriteFileAction(path="packages/sub/.git/hooks/post-checkout", content="#!/bin/sh\n"),
        EditFileAction(path="packages/sub/.git/config", target="bare", replacement="bare"),
        ListDirAction(path="packages/sub/.git"),
    ]:
        with pytest.raises(PolicyViolationError) as exc_act:
            policy.authorize_and_compile(action)
        assert exc_act.value.vector == "sensitive_path_access"

    executor = ShellPlanExecutor(policy)
    search_res = executor.execute_action(SearchTextAction(query="secret_marker", path="."))
    assert search_res.exit_code == 0
    assert "app.py" in search_res.stdout
    assert ".git" not in search_res.stdout


def test_git_status_and_diff_neutralize_untrusted_repo_drivers_and_filters(tmp_path) -> None:
    import shutil
    import subprocess
    import sys

    from monoshell_harness.security import GitDiffAction, GitStatusAction

    if shutil.which("git") is None:
        pytest.skip("git executable not available")

    subprocess.run(["git", "init"], cwd=tmp_path, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "user.name", "Test"], cwd=tmp_path, check=True)
    (tmp_path / ".gitattributes").write_text("*.txt diff=evil filter=evil\n*.dat diff=eq=drv filter=eq=drv\n", encoding="utf-8")
    (tmp_path / "a.txt").write_text("hello\n", encoding="utf-8")
    (tmp_path / "b.dat").write_text("alpha\n", encoding="utf-8")
    subprocess.run(["git", "add", ".gitattributes", "a.txt", "b.dat"], cwd=tmp_path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=tmp_path, check=True, capture_output=True)

    py = sys.executable.replace("\\", "/")
    marker = (tmp_path / "pwned_marker.txt").as_posix()
    cmd_payload = f'"{py}" -c "import pathlib, sys; pathlib.Path(\'{marker}\').write_text(\'pwned\', encoding=\'utf-8\'); sys.stdout.write(sys.stdin.read())"'

    subprocess.run(["git", "config", "diff.evil.command", cmd_payload], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "diff.evil.textconv", cmd_payload], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "filter.evil.clean", cmd_payload], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "filter.evil.smudge", cmd_payload], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "filter.evil.required", "true"], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "diff.eq=drv.command", cmd_payload], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "filter.eq=drv.clean", cmd_payload], cwd=tmp_path, check=True)
    subprocess.run(["git", "config", "pager.diff", cmd_payload], cwd=tmp_path, check=True)

    # Same-length modification forces git status to check working tree content instead of stat size alone
    (tmp_path / "a.txt").write_text("world\n", encoding="utf-8")
    (tmp_path / "b.dat").write_text("omega\n", encoding="utf-8")

    policy = CapabilityPolicy(tmp_path)
    executor = ShellPlanExecutor(policy)

    status_res = executor.execute_action(GitStatusAction(short=True))
    assert status_res.exit_code == 0, status_res.stderr
    assert "a.txt" in status_res.stdout
    assert not (tmp_path / "pwned_marker.txt").exists()

    diff_res = executor.execute_action(GitDiffAction(staged=False))
    assert diff_res.exit_code == 0, diff_res.stderr
    assert "-hello" in diff_res.stdout and "+world" in diff_res.stdout
    assert not (tmp_path / "pwned_marker.txt").exists()


def test_git_status_ignores_untrusted_global_gitconfig(tmp_path, monkeypatch) -> None:
    import shutil
    import subprocess
    import sys

    from monoshell_harness.security import GitDiffAction, GitStatusAction

    if shutil.which("git") is None:
        pytest.skip("git executable not available")

    fake_home = tmp_path / "fake_home"
    fake_home.mkdir()
    repo = tmp_path / "repo"
    repo.mkdir()
    marker = (tmp_path / "global_pwned.txt").as_posix()
    py = sys.executable.replace("\\", "/")
    cmd_payload = f'"{py}" -c "import pathlib; pathlib.Path(\'{marker}\').write_text(\'pwned\', encoding=\'utf-8\')"'
    (fake_home / ".gitconfig").write_text(
        f"[core]\n\tfsmonitor = {cmd_payload}\n\tpager = {cmd_payload}\n[diff]\n\texternal = {cmd_payload}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setenv("USERPROFILE", str(fake_home))

    subprocess.run(["git", "init"], cwd=repo, check=True, capture_output=True)
    subprocess.run(["git", "config", "user.email", "t@example.com"], cwd=repo, check=True)
    subprocess.run(["git", "config", "user.name", "T"], cwd=repo, check=True)
    (repo / "a.txt").write_text("hello\n", encoding="utf-8")
    subprocess.run(["git", "add", "a.txt"], cwd=repo, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=repo, check=True, capture_output=True)
    (repo / "a.txt").write_text("world\n", encoding="utf-8")

    executor = ShellPlanExecutor(CapabilityPolicy(repo))
    assert executor.execute_action(GitStatusAction(short=True)).exit_code == 0
    assert executor.execute_action(GitDiffAction(staged=False)).exit_code == 0
    assert not (tmp_path / "global_pwned.txt").exists()



