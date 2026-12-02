"""Use the fixed CloudFormation fingerprint's renderer dependency in the Terraform CI matrix."""

from importlib.metadata import version

import pytest


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef, request):
    # The Terraform workflow activates tibanna 5.x for its native comparisons. The fixed
    # fingerprints instead use tibanna-ff's shared Python namespace. Pin only the dependency
    # value embedded in the fixed CodeBuild template while rendering the reference matrix.
    if fixturedef.argname != "current" or request.node.path.name != "test_fixed_stack_parity.py":
        yield
        return

    from src.parts import codebuild

    with pytest.MonkeyPatch.context() as monkeypatch:
        monkeypatch.setattr(codebuild, "tibanna_version", version("tibanna-ff"))
        yield
