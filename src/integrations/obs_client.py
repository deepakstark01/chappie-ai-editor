import os
import json
import time
import threading
import requests
from typing import Dict, Any
from src.utils.logger import get_logger

logger = get_logger("obs_client")

class OBSClient:
    def __init__(self, host: str = "localhost", port: int = 47999, password: str = None):
        self.host = host
        self.port = port
        self.password = password
        self.base_url = f"http://{host}:{port}/"
        self.is_connected = False

    def connect(self):
        try:
            # OBS WebSocket expects a simple connection check or a call to an endpoint
            response = requests.get(f"{self.base_url}events")
            if response.status_code == 200:
                self.is_connected = True
                logger.info("Connected to OBS WebSocket")
                return True
        except Exception as e:
            logger.error(f"Failed to connect to OBS: {e}")
        return False

    def get_stream_status(self) -> Dict[str, Any]:
        if not self.is_connected:
            return {"status": "disconnected"}
        try:
            # Call getStreamStatus
            payload = {"op": 6, "args": [{"requestType": "GetStreamStatus"}]}
            response = requests.post(f"{self.base_url}events", json=payload)
            return response.json()
        except Exception as e:
            logger.error(f"Error getting stream status: {e}")
            return {"status": "error"}

if __name__ == "__main__":
    client = OBSClient()
    client.connect()
    print(client.get_stream_status())
