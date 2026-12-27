import shutil
from pathlib import Path

from rich.console import Console
from rich.table import Table

from cogdex.config import get_settings

console = Console()


def profile_hardware() -> dict:
    total_ram_gb = 16
    try:
        import subprocess

        result = subprocess.run(
            ["sysctl", "-n", "hw.memsize"],
            capture_output=True,
            text=True,
            check=True,
        )
        total_ram_gb = int(result.stdout.strip()) // (1024**3)
    except (FileNotFoundError, ValueError, subprocess.CalledProcessError):
        pass

    disk_free_gb = shutil.disk_usage(Path.home()).free // (1024**3)
    return {"ram_gb": total_ram_gb, "disk_free_gb": disk_free_gb}


def run_setup() -> None:
    settings = get_settings()
    profile = profile_hardware()

    table = Table(title="Cogdex Setup (Ollama)")
    table.add_column("Metric")
    table.add_column("Value")
    table.add_row("RAM (GB)", str(profile["ram_gb"]))
    table.add_row("Free disk (GB)", str(profile["disk_free_gb"]))
    table.add_row("Ollama URL", settings.ollama_base_url)
    table.add_row("Chat model", settings.chat_model)
    table.add_row("Embedding model", settings.embedding_model)
    table.add_row("Embedding dim", str(settings.embedding_dim))
    console.print(table)
    console.print(
        "\nEnsure Ollama is running, then pull models:\n"
        f"  ollama pull {settings.chat_model}\n"
        f"  ollama pull {settings.embedding_model}\n"
        "\nNo COGDEX_CHAT_MODEL_PATH needed — chat uses Ollama by default."
    )
