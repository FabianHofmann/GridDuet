"""Talk with the agent by voice. Speech is recognized and spoken on this computer.

It only sends what it hears to the chat, and speaks what the chat answers. To remove it,
see *Remove the voice* in the README.
"""

from gridduet.transport.voice.speech import Speech
from gridduet.transport.voice.talk import VoiceUpdate, serve_voice

__all__ = ["Speech", "VoiceUpdate", "serve_voice"]
