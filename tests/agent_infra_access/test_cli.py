import pytest

from agent_infra_access.cli.main import CLIController


@pytest.mark.asyncio
async def test_cli_controller_init():
    controller = CLIController()
    assert controller.user.id == "cli_user"
    assert controller.current_session_id is None


@pytest.mark.asyncio
async def test_cli_process_message():
    controller = CLIController()
    response = await controller.process_message("Hello!")
    assert "Hello" in response
    assert controller.current_session_id is not None


@pytest.mark.asyncio
async def test_cli_session_switch():
    controller = CLIController()
    await controller.process_message("First message")
    first_session_id = controller.current_session_id

    # Create a new session
    controller.current_session_id = None
    await controller.process_message("Second message")

    # Switch back
    success = await controller.switch_session(first_session_id)
    assert success
    assert controller.current_session_id == first_session_id


@pytest.mark.asyncio
async def test_cli_session_delete():
    controller = CLIController()
    await controller.process_message("Hello")
    session_id = controller.current_session_id

    await controller.delete_session(session_id)
    assert controller.current_session_id is None
    sessions = await controller.list_sessions()
    assert len(sessions) == 0
