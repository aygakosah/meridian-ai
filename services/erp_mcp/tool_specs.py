"""Load tool names, descriptions and parameter descriptions from the versioned prompt file.

The agent only sees what is in agents/prompts/erp-tools.vN.md, so that file (reviewed, versioned)
is the single source. The code refuses to start if a tool or parameter is missing from it.
"""

import re
from dataclasses import dataclass
from pathlib import Path

PROMPTS = Path(__file__).resolve().parents[2] / "agents" / "prompts"

_NAME = re.compile(r"^name:\s*(\S+)\s*$", re.M)
_DESC = re.compile(r'^description:\s*"(.+)"\s*$', re.M)
_PARAM = re.compile(r"^-\s*(\w+)\s*\(([^)]*)\):\s*(.+)$", re.M)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    params: dict[str, str]  # parameter name -> "(type, ...): description" text for the schema


def load_specs(prompt_id: str, root: Path = PROMPTS) -> dict[str, ToolSpec]:
    text = (root / f"{prompt_id}.md").read_text(encoding="utf-8")
    specs: dict[str, ToolSpec] = {}
    for section in re.split(r"^## Tool \d+.*$", text, flags=re.M)[1:]:
        name, desc = _NAME.search(section), _DESC.search(section)
        if not name or not desc:
            raise ValueError(f"{prompt_id}: a tool section is missing name or description")
        params = {m[1]: f"({m[2].strip()}) {m[3].strip()}" for m in _PARAM.finditer(section)}
        specs[name[1]] = ToolSpec(name[1], desc[1], params)
    return specs


def require(specs: dict[str, ToolSpec], tool: str, params: list[str]) -> ToolSpec:
    """Fail at start-up, not at call time, if the prompt file and the code disagree."""
    if tool not in specs:
        raise ValueError(f"tool {tool!r} is not described in the tools prompt")
    missing = [p for p in params if p not in specs[tool].params]
    if missing:
        raise ValueError(f"tool {tool!r}: parameters {missing} are not described")
    return specs[tool]
