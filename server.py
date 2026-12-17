"""MCP tools for the simulator and its local knowledge base."""
import argparse
import asyncio
import os
from pathlib import Path
import subprocess
from typing import Literal

from mcp.server.fastmcp import FastMCP, Image
from mcp.types import ToolAnnotations

from camera import view
from memory import Memory, clean, crop_image, database_path
from rover import Action, Simulator

room = Simulator()
server = FastMCP("Alena Rover", host="127.0.0.1", port=8765, stateless_http=True,
                 instructions=Path(__file__).with_name("ROVER_PROMPT.md").read_text(encoding="utf-8"))
read_only = ToolAnnotations(readOnlyHint=True)
memory: Memory
voice = False


def speak(text):
    if not voice or os.name != "nt":
        return False
    # Keep user text out of executable PowerShell source.
    command = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$s.SelectVoiceByHints([System.Speech.Synthesis.VoiceGender]::NotSet,"
        "[System.Speech.Synthesis.VoiceAge]::NotSet,0,[cultureinfo]'ru-RU'); "
        "$s.Speak($env:ROVER_PHRASE)"
    )
    try:
        subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", command],
                       env=dict(os.environ, ROVER_PHRASE=text), timeout=20, check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


@server.tool(annotations=read_only)
def observe() -> Image:
    """See the simulator camera. Green floor marks the goal."""
    with room.lock:
        pose = room.pose
    return Image(data=view(pose), format="png")


@server.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False,
                                         idempotentHint=False, openWorldHint=False))
def step(action: Action) -> dict[str, str | int | bool]:
    """Move one cell, turn 90 degrees or stop. Only actual crossings extend the map."""
    with room.lock:
        before = room.pose
        result = room.step(action)
        try:
            memory.travel(before, room.pose)
        except Exception:
            room.pose = before
            raise
    return {key: result[key] for key in ("mode", "blocked", "at_goal", "moving")}


@server.tool(annotations=read_only)
def recall(query: str = "") -> dict:
    """Get visited links, current place, matching observations (latest first) and profile names."""
    with room.lock:
        return memory.recall(room.pose, query)


@server.tool(annotations=read_only)
def route(destination: str) -> dict:
    """Return shortest known path and distance to a named location without moving."""
    with room.lock:
        return memory.route(room.pose, destination)


@server.tool()
def remember_object(name: str, detail: str) -> str:
    """Record an object seen from the current viewpoint with a landmark or relative position."""
    with room.lock:
        memory.remember_object(room.pose, name, detail)
    return "Наблюдение записано"


@server.tool()
async def say(text: str) -> dict:
    """Speak a short answer if local speech is enabled. Always return a text fallback."""
    phrase = clean(text)
    return {"text": phrase, "spoken": await asyncio.to_thread(speak, phrase)}


@server.tool()
async def ask_owner(kind: Literal["place", "person"], question: str = "",
              box: list[int] | None = None) -> dict:
    """Ask the owner, then wait for a reply. For a person supply [left,top,right,bottom] in pixels."""
    phrase = clean(question or ("Где я сейчас?" if kind == "place" else "Кто это?"))
    with room.lock:
        pose = room.pose
    sample = None
    if kind == "person":
        if box is None or len(box) != 4:
            raise ValueError("Нужны четыре координаты фрагмента")
        sample = crop_image(view(pose), box)
    result = memory.ask(pose, kind, phrase, sample)
    result["spoken"] = await asyncio.to_thread(speak, phrase)
    return result


@server.tool()
def answer_owner(question_id: str, name: str, person_consented: bool = False) -> dict:
    """Save an explicit owner answer. Empty name skips. Require subject consent for a portrait."""
    return memory.answer(question_id, name, person_consented)


@server.tool(annotations=read_only)
def portrait(person_id: str) -> Image:
    """Return a previously consented crop to the chat only on owner request."""
    return Image(data=memory.portrait(person_id), format="png")


@server.tool()
def rename_person(person_id: str, name: str) -> bool:
    """Correct a profile name by ID on owner request."""
    return memory.edit_person(person_id, name)


@server.tool(annotations=ToolAnnotations(destructiveHint=True, readOnlyHint=False))
def forget_person(person_id: str) -> bool:
    """Delete the local profile and image by ID on explicit owner request."""
    return memory.edit_person(person_id, None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--voice", action="store_true", help="Enable Windows speech")
    parser.add_argument("--cell-cm", type=float, help="Optional simulator scale in cm")
    args = parser.parse_args()
    if args.cell_cm is not None and not 0 < args.cell_cm < float("inf"):
        parser.error("--cell-cm must be positive and finite")
    voice = args.voice
    memory = Memory(database_path(), args.cell_cm)
    server.run(transport="streamable-http")
