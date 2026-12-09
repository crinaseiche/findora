"""Regression tests for `.claude/hooks/guard_secrets.py` (CLAUDE.md, T06A)."""

import json

import pytest

from tests.hooks.conftest import bash_payload, decision_of, load_hook, run_hook

guard = load_hook("guard_secrets")

SAFE_COMPOSE = "FINDORA_ENV_FILE=.env.example docker compose --env-file .env.example config --quiet"

DENIED_EVERYWHERE = [
    "docker compose config",
    "docker compose config --quiet",
    "docker-compose config",
    "docker compose --env-file .env.example config",  # FINDORA_ENV_FILE missing
    "FINDORA_ENV_FILE=.env.example docker compose config",  # --env-file missing
    (
        "FINDORA_ENV_FILE=.env.example docker compose --env-file .env.example "
        "--env-file other.env config"
    ),
    "FINDORA_ENV_FILE=secrets.env docker compose --env-file .env.example config",
    "docker compose -f compose.yaml -p findora config --services",
    "cd /repo && docker compose config | grep KEY",
    "cat .env",
    "cat ./.env",
    "head -5 /home/user/project/.env",
    "grep GEMINI .env.local",
    "source .env && env",
    "ls .env*",
    "docker compose --env-file .env up -d",
    # Review round 1: the assignment must apply to the compose command.
    "echo FINDORA_ENV_FILE=.env.example; docker compose --env-file .env.example config",
]

ENVIRONMENT_DUMPS = [
    "docker inspect findora-app-1",
    "docker container inspect findora-app-1",
    "docker compose exec app env",
    "docker compose exec -T app printenv GEMINI_API_KEY",
    "docker exec findora-app-1 env",
    "docker compose run --rm app env",
    "docker compose exec app cat /proc/1/environ",
]

SAFE_COMMANDS = [
    SAFE_COMPOSE,
    "export FINDORA_ENV_FILE=.env.example; docker compose --env-file .env.example config --quiet",
    (
        "export FINDORA_ENV_FILE=.env.example; C='docker compose --env-file .env.example'; "
        "docker compose --env-file .env.example up -d db"
    ),
    "cat .env.example",
    "cp .env.example $TMPDIR/x",
    "docker compose --env-file .env.example ps",
    "docker compose --env-file .env.example logs migrate",
    "docker compose --env-file .env.example --profile test run --rm test pytest -rs",
    "env -u GEMINI_API_KEY uv run pytest",
    "cat .envrc",
    "uv run pytest tests/test_config.py",
    "git status --short",
    "grep -n env_file compose.yaml",
]


@pytest.mark.parametrize("command", DENIED_EVERYWHERE)
@pytest.mark.parametrize("subagent", [False, True])
def test_secret_exposure_is_denied(command: str, subagent: bool) -> None:
    code, output, _ = run_hook(
        "guard_secrets", json.dumps(bash_payload(command, subagent=subagent))
    )

    assert code == 0
    assert decision_of(output) == "deny"


@pytest.mark.parametrize("command", ENVIRONMENT_DUMPS)
def test_environment_dumps_are_asked_in_main_session(command: str) -> None:
    _, output, _ = run_hook("guard_secrets", json.dumps(bash_payload(command)))

    assert decision_of(output) == "ask"


@pytest.mark.parametrize("command", ENVIRONMENT_DUMPS)
def test_environment_dumps_are_denied_in_subagents(command: str) -> None:
    _, output, _ = run_hook(
        "guard_secrets", json.dumps(bash_payload(command, subagent=True))
    )

    assert decision_of(output) == "deny"


@pytest.mark.parametrize("command", SAFE_COMMANDS)
@pytest.mark.parametrize("subagent", [False, True])
def test_safe_commands_produce_no_output(command: str, subagent: bool) -> None:
    code, output, _ = run_hook(
        "guard_secrets", json.dumps(bash_payload(command, subagent=subagent))
    )

    assert (code, output) == (0, None)


def test_compose_config_reason_names_the_safe_form() -> None:
    decision, reason = guard.check("docker compose config", subagent=False)

    assert decision == "deny"
    assert "--env-file .env.example config --quiet" in reason


def test_malformed_payloads_are_ignored(malformed_payload: str) -> None:
    code, output, stderr = run_hook("guard_secrets", malformed_payload)

    assert (code, output) == (0, None)
    assert "Traceback" not in stderr
