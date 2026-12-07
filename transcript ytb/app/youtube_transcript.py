# Backward compatibility forwarder - Real logic is in app.services.transcript_service
from app.services.transcript_service import (
    fetch_youtube_transcript,
    batch_fetch_transcripts,
    clean_vtt_cues,
    cues_to_clean_text,
    cues_to_timestamped,
    cues_to_srt
)
