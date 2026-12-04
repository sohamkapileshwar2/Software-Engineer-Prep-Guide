"""Runs the cron script with a stub `crontab` and Python, so nothing real changes."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "populate_keys_cron.sh"
OTHER_ENTRY = "0 3 * * * /usr/bin/true  # someone else's job"
FAKE_CRONTAB = """#!/bin/bash
if [[ "$1" == "-l" ]]; then
    if [[ -n "${CRONTAB_ERROR:-}" ]]; then echo "$CRONTAB_ERROR" >&2; exit 1; fi
    if [[ ! -f "$CRONTAB_FILE" ]]; then echo "crontab: no crontab for tester" >&2; exit 1; fi
    cat "$CRONTAB_FILE"
else
    cat > "$CRONTAB_FILE"
fi
"""


def write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    path.chmod(0o755)


class CronSandbox:
    def __init__(self, root: Path) -> None:
        # A space in the path checks that the cron line quotes it.
        self.service = root / "key service"
        self.script = self.service / "scripts" / SCRIPT.name
        self.script.parent.mkdir(parents=True)
        shutil.copy(SCRIPT, self.script)
        self.python_calls = root / "python_calls"
        self.crontab_file = root / "crontab"
        write_executable(root / "bin" / "crontab", FAKE_CRONTAB)
        self.set_python_exit_code(0)
        self.env = {
            "PATH": f"{root / 'bin'}:{os.environ['PATH']}",
            "CRONTAB_FILE": str(self.crontab_file),
        }

    def set_python_exit_code(self, code: int) -> None:
        write_executable(
            self.service / ".venv" / "bin" / "python",
            f'#!/bin/bash\necho "$@" >> "{self.python_calls}"\nexit {code}\n',
        )

    def run(self, *arguments: str, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            ["/bin/bash", str(self.script), *arguments],
            env={**self.env, **env},
            capture_output=True,
            text=True,
            timeout=30,
        )

    def entries(self) -> list[str]:
        if not self.crontab_file.exists():
            return []
        return [line for line in self.crontab_file.read_text().splitlines() if line]


@pytest.fixture
def sandbox(tmp_path: Path) -> CronSandbox:
    return CronSandbox(tmp_path)


def test_t3_20_start_runs_the_job_once_and_installs_a_minute_entry(sandbox):
    result = sandbox.run("start")

    assert result.returncode == 0, result.stderr
    assert sandbox.python_calls.read_text() == "-m app.jobs.populate_keys --count 100\n"
    [entry] = sandbox.entries()
    assert entry.startswith(f"* * * * * cd '{sandbox.service}' && ")
    assert "-m app.jobs.populate_keys --count 100 >> " in entry


def test_t3_20_the_installed_command_runs_and_writes_the_log(sandbox):
    sandbox.run("start", "7")
    [entry] = sandbox.entries()
    command = entry.split(maxsplit=5)[5]

    subprocess.run(["/bin/sh", "-c", command], check=True, env=sandbox.env, timeout=30)

    assert sandbox.python_calls.read_text().splitlines()[-1].endswith("--count 7")
    assert (sandbox.service / "populate_keys.log").exists()


def test_t3_20_starting_again_replaces_the_entry_and_keeps_other_entries(sandbox):
    sandbox.crontab_file.write_text(OTHER_ENTRY + "\n")

    sandbox.run("start")
    sandbox.run("start", "500")

    other, ours = sandbox.entries()
    assert other == OTHER_ENTRY
    assert "--count 500" in ours


def test_t3_20_stop_removes_only_this_entry(sandbox):
    sandbox.crontab_file.write_text(OTHER_ENTRY + "\n")
    sandbox.run("start")

    result = sandbox.run("stop")

    assert result.returncode == 0, result.stderr
    assert sandbox.entries() == [OTHER_ENTRY]


def test_t3_20_stop_works_when_there_is_no_crontab(sandbox):
    assert sandbox.run("stop").returncode == 0
    assert sandbox.entries() == []


def test_t3_20_status_reports_whether_the_job_is_installed(sandbox):
    assert "not running" in sandbox.run("status").stdout

    sandbox.run("start")

    assert "--count 100" in sandbox.run("status").stdout


@pytest.mark.parametrize("arguments", [(), ("restart",), ("start", "0"), ("start", "abc")])
def test_t3_20_bad_arguments_change_nothing(sandbox, arguments):
    result = sandbox.run(*arguments)

    assert result.returncode != 0
    assert sandbox.entries() == []
    assert not sandbox.python_calls.exists()


def test_t3_20_a_failing_first_run_installs_nothing(sandbox):
    sandbox.set_python_exit_code(1)

    result = sandbox.run("start")

    assert result.returncode != 0
    assert sandbox.entries() == []


@pytest.mark.parametrize("command", ["start", "stop"])
def test_t3_20_an_unreadable_crontab_is_never_overwritten(sandbox, command):
    sandbox.crontab_file.write_text(OTHER_ENTRY + "\n")

    result = sandbox.run(command, CRONTAB_ERROR="Operation not permitted")

    assert result.returncode != 0
    assert sandbox.entries() == [OTHER_ENTRY]
