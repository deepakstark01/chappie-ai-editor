import os
import sys
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Add project root to sys.path
project_root = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
if project_root not in sys.path:
    sys.path.insert(0, project_root)

from src.core.queue import JobManager
from src.models.ollama_client import OllamaClient
from src.utils.logger import get_logger

logger = get_logger("test_foundation")

def test_foundation():
    # Test JobManager
    print("Testing JobManager...")
    manager = JobManager()
    job = manager.create_job("Test_Job", "Testing components", priority=1)
    print(f"Created Job: {job.id}")
    
    next_job = manager.next_job()
    print(f"Next Job: {next_job.id} (Status: {next_job.status})")
    
    manager.complete_job(next_job.id)
    print(f"Final Status: {manager.get_job(next_job.id).status}")

    # Test OllamaClient
    print("\nTesting OllamaClient...")
    # Note: This requires Ollama to be running on localhost:11434
    try:
        client = OllamaClient(base_url="http://localhost:11434", model_name="gemma4:12b")
        response = client.chat("What is 2+2?")
        print(f"Ollama Response: {response}")
    except Exception as e:
        print(f"Ollama Connection Failed: {e}")
        print("Ensure Ollama is running and the model is loaded.")

if __name__ == "__main__":
    test_foundation()
