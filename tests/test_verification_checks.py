from fast_chimera.engine.options import EngineOptions
from fast_chimera.verification.checks import PytestCheck
from fast_chimera.verification.subprocess_runner import ProcessResult


class FakeRunner:
    def __init__(self, return_code: int | None):
        self.return_code = return_code

    def run(self, command: list[str]) -> ProcessResult:
        return ProcessResult(self.return_code, "pytest output")


def test_final_pytest_is_opt_in_by_default():
    assert EngineOptions().run_tests is False


def test_pytest_check_fails_when_no_tests_are_collected():
    result = PytestCheck(FakeRunner(5)).run()
    assert result.ok is False


def test_pytest_check_passes_only_on_zero_exit_code():
    result = PytestCheck(FakeRunner(0)).run()
    assert result.ok is True
