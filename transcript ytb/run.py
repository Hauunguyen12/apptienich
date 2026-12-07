import os
import sys
import time
import socket
import webbrowser
import threading
import urllib.request
import uvicorn

# Redirect stdout and stderr if running under pythonw to avoid NoneType write errors
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

def is_server_already_running(url: str = "http://127.0.0.1:8765") -> bool:
    """Check if the studio web app is already running and responding."""
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "StudioLauncher"})
        with urllib.request.urlopen(req, timeout=1.2) as resp:
            return resp.status == 200
    except Exception:
        return False

def open_browser(url: str):
    time.sleep(1.0)
    try:
        webbrowser.open(url)
    except Exception:
        pass

def main():
    port = 8765
    app_url = f"http://127.0.0.1:{port}"
    
    # If studio is already running in background, simply open the browser and exit cleanly
    if is_server_already_running(app_url):
        webbrowser.open(app_url)
        sys.exit(0)

    # Launch browser automatically in a background daemon thread
    threading.Thread(target=open_browser, args=(app_url,), daemon=True).start()

    # Start FastAPI server on port 8765
    uvicorn.run("app.main:app", host="127.0.0.1", port=port, log_level="warning", reload=False)

if __name__ == "__main__":
    main()
