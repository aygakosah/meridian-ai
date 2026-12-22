"""Load versioned prompt files from agents/prompts/.

File name: <id>.v<version>.md, with front matter between two '---' lines:

    ---
    id: knowledge-assistant.system
    version: 1
    model: gpt-4.1-mini
    ---
    <prompt text sent to the model>
"""

from dataclasses import dataclass
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[2] / "agents" / "prompts"


class PromptError(ValueError):
    """The prompt file is missing or malformed."""


@dataclass(frozen=True)
class Prompt:
    id: str
    version: int
    model: str
    text: str

    @property
    def label(self) -> str:
        return f"{self.id} v{self.version}"


_loaded: dict[str, str] = {}  # prompt text -> label, for the traces


def label_of(system: str) -> str:
    """Which prompt version is this? A correction may have been added at the end."""
    return next((label for text, label in _loaded.items() if system.startswith(text)), "")


def _parse(raw: str, source: Path) -> tuple[dict[str, str], str]:
    lines = raw.splitlines()
    if not lines or lines[0].strip() != "---":
        raise PromptError(f"{source.name}: must start with '---' front matter")
    try:
        end = lines.index("---", 1)
    except ValueError as err:
        raise PromptError(f"{source.name}: front matter is not closed with '---'") from err

    meta: dict[str, str] = {}
    for line in lines[1:end]:
        key, sep, value = line.partition(":")
        if sep:
            meta[key.strip()] = value.strip()
    body = "\n".join(lines[end + 1 :]).strip()
    return meta, body


def load_prompt(prompt_id: str, version: int, directory: Path = PROMPTS_DIR) -> Prompt:
    path = directory / f"{prompt_id}.v{version}.md"
    if not path.is_file():
        raise PromptError(f"prompt not found: {path}")

    meta, body = _parse(path.read_text(encoding="utf-8"), path)

    # The file name and the front matter must agree, so the version we log is the one we sent.
    if meta.get("id") != prompt_id or meta.get("version") != str(version):
        raise PromptError(f"{path.name}: front matter id/version does not match file name")
    if not body:
        raise PromptError(f"{path.name}: prompt body is empty")

    prompt = Prompt(id=prompt_id, version=version, model=meta.get("model", ""), text=body)
    _loaded[body] = prompt.label
    return prompt
