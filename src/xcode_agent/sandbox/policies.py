from __future__ import annotations

from xcode_agent.platform.profiles import SandboxProfile

WRITE_COMMAND_MARKERS = {
    ">",
    ">>",
    "del",
    "erase",
    "move",
    "mv",
    "rm",
    "rmdir",
    "set-content",
    "tee",
    "write-output",
}


def is_write_like_command(command: list[str]) -> bool:
    lowered = [part.lower() for part in command]
    joined = " ".join(lowered)
    if any(marker in lowered for marker in WRITE_COMMAND_MARKERS):
        return True
    return any(marker in joined for marker in [" write_text", " open(", " -i "])


def sandbox_allows_command(profile: SandboxProfile, command: list[str]) -> tuple[bool, str | None]:
    if not profile.allow_write and is_write_like_command(command):
        return False, "sandbox.read_only_violation"
    return True, None

