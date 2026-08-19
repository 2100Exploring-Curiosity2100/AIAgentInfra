import asyncio
from uuid import UUID

import click
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.prompt import Prompt

from ..config import Settings
from ..converters.cli import CLIMessage
from ..models import ChannelType, User
from ..routing.engine import RoutingEngine
from ..routing.mock_downstream import MockDownstreamService
from ..routing.rule_based_router import RuleBasedRouter
from ..session.manager import SessionManager
from ..session.message_store import InMemoryMessageStore
from ..session.store import InMemorySessionStore

console = Console()


class CLIController:
    def __init__(self):
        self.settings = Settings()
        self.user = User(id="cli_user", name="CLI User")
        self.session_store = InMemorySessionStore()
        self.message_store = InMemoryMessageStore()
        self.router = RuleBasedRouter()
        self.downstream = MockDownstreamService()
        self.session_manager = SessionManager(self.session_store)
        self.engine = RoutingEngine(
            router=self.router,
            downstream=self.downstream,
            session_manager=self.session_manager,
            message_store=self.message_store
        )
        self.current_session_id: UUID | None = None

    async def process_message(self, content: str) -> str:
        cli_message = CLIMessage(content=content)
        response, session = await self.engine.process_channel_message(
            channel_type=ChannelType.CLI,
            channel_message=cli_message,
            user=self.user,
            session_id=self.current_session_id
        )
        self.current_session_id = session.id
        return response.content

    async def list_sessions(self):
        sessions = []
        for session_id in self.session_store._sessions:
            session = await self.session_manager.get_session(session_id)
            if session:
                sessions.append(session)
        return sessions

    async def switch_session(self, session_id: UUID):
        session = await self.session_manager.get_session(session_id)
        if session:
            self.current_session_id = session_id
            return True
        return False

    async def delete_session(self, session_id: UUID):
        await self.session_manager.delete_session(session_id)
        if self.current_session_id == session_id:
            self.current_session_id = None


controller = CLIController()


@click.group()
def cli():
    pass


@cli.command()
@click.argument("message", required=False)
def chat(message: str | None):
    if message:
        asyncio.run(handle_batch_message(message))
    else:
        asyncio.run(handle_interactive_chat())


async def handle_batch_message(message: str):
    response = await controller.process_message(message)
    console.print(Panel(Markdown(f"**Response:** {response}"), title="OpenClaw"))


async def handle_interactive_chat():
    welcome_text = (
        "Welcome to **OpenClaw** CLI! Type your messages below. "
        "Type `exit` to quit, `sessions` to list sessions, "
        "`switch <id>` to switch session, `delete <id>` to delete session."
    )
    console.print(Panel(Markdown(welcome_text), title="OpenClaw - Interactive Mode"))

    while True:
        try:
            user_input = Prompt.ask("[bold blue]You[/bold blue]")
            if user_input.lower() == "exit":
                break
            elif user_input.lower() == "sessions":
                sessions = await controller.list_sessions()
                if not sessions:
                    console.print("[yellow]No sessions found.[/yellow]")
                else:
                    for session in sessions:
                        active = " (active)" if session.id == controller.current_session_id else ""
                        console.print(f"- [bold]{session.id}{active}[/bold] - {session.created_at}")
                continue
            elif user_input.lower().startswith("switch "):
                parts = user_input.split(" ", 1)
                if len(parts) > 1:
                    try:
                        session_id = UUID(parts[1])
                        success = await controller.switch_session(session_id)
                        if success:
                            console.print(f"[green]Switched to session {session_id}.[/green]")
                        else:
                            console.print(f"[red]Session {session_id} not found.[/red]")
                    except ValueError:
                        console.print("[red]Invalid session ID format.[/red]")
                continue
            elif user_input.lower().startswith("delete "):
                parts = user_input.split(" ", 1)
                if len(parts) > 1:
                    try:
                        session_id = UUID(parts[1])
                        await controller.delete_session(session_id)
                        console.print(f"[green]Deleted session {session_id}.[/green]")
                    except ValueError:
                        console.print("[red]Invalid session ID format.[/red]")
                continue

            with console.status("[bold]Processing...[/bold]"):
                response = await controller.process_message(user_input)
            console.print(Panel(Markdown(response), title="Assistant", border_style="green"))
        except KeyboardInterrupt:
            break


if __name__ == "__main__":
    cli()
