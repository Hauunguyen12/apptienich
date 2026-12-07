# Backward compatibility forwarder - Real logic is in app.services.whisper_service
from app.services.whisper_service import (
    transcribe_audio_whisper,
    extract_audio_from_video
)
