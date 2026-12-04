import json
import os
from datetime import datetime
from typing import List, Dict, Any
from src.utils.logger import get_logger

logger = get_logger("memory")

class Memory:
    def __init__(self, memory_file: str = "data/memory.json"):
        self.memory_file = memory_file
        self.memories: List[Dict[str, Any]] = []
        self.load_memory()

    def load_memory(self):
        if os.path.exists(self.memory_file):
            try:
                with open(self.memory_file, 'r', encoding='utf-8') as f:
                    self.memories = json.load(f)
            except Exception as e:
                logger.error(f"Failed to load memory: {e}")
                self.memories = []
        else:
            self.memories = []

    def save_memory(self):
        try:
            os.makedirs(os.path.dirname(self.memory_file), exist_ok=True)
            with open(self.memory_file, 'w', encoding='utf-8') as f:
                json.dump(self.memories, f, indent=4, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Failed to save memory: {e}")

    def add_interaction(self, role: str, content: str):
        interaction = {
            "role": role,
            "content": content,
            "timestamp": datetime.now().isoformat()
        }
        self.memories.append(interaction)
        self.save_memory()

    def get_recent_context(self, limit: int = 10) -> List[Dict[str, Any]]:
        return self.memories[-limit:]

if __name__ == "__main__":
    mem = Memory()
    mem.add_interaction("user", "Hello, I am testing the memory system.")
    print(f"Current memory: {mem.get_recent_context()}")
