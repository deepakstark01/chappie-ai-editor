import yaml
import os

config = {
    'ollama': {
        'base_url': os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434'),
        'model': os.getenv('MODEL_NAME', 'gemma4:12b')
    },
    'paths': {
        'workspace': os.getcwd(),
        'logs': 'logs',
        'data': 'data'
    }
}

with open('configs/config.yaml', 'w') as f:
    yaml.dump(config, f)
