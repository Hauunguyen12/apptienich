# Backward compatibility forwarder - Real logic is in app.services.scene_service
from app.services.scene_service import (
    extract_scenes,
    create_scenes_zip,
    get_video_info,
    format_timestamp
)
