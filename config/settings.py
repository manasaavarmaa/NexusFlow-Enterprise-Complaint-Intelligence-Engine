import os
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()

# Project Root
PROJECT_ROOT = Path(__file__).parent.parent

# Gmail Settings
GMAIL_CREDENTIALS_FILE = os.getenv('GMAIL_CREDENTIALS_FILE', 'credentials.json')
GMAIL_TOKEN_FILE = os.getenv('GMAIL_TOKEN_FILE', 'token.pickle')
GMAIL_SCOPES = ['https://www.googleapis.com/auth/gmail.modify']

# Ollama Settings
OLLAMA_BASE_URL = os.getenv('OLLAMA_BASE_URL', 'http://localhost:11434')
OLLAMA_MODEL = os.getenv('OLLAMA_MODEL', 'llama3.1:8b')

# Database Settings
DB_PATH = os.getenv('DB_PATH', 'data/complaints.db')
EXCEL_PATH = os.getenv('EXCEL_PATH', 'data/complaints.xlsx')

# Application Settings
LOG_LEVEL = os.getenv('LOG_LEVEL', 'INFO')
BATCH_SIZE = int(os.getenv('BATCH_SIZE', '5'))

# Gmail Push Notification Settings
GMAIL_WEBHOOK_PORT = int(os.getenv('GMAIL_WEBHOOK_PORT', '8080'))
GMAIL_PUBSUB_TOPIC = os.getenv('GMAIL_PUBSUB_TOPIC', '')  # e.g. projects/my-project/topics/gmail-push

# Ensure data directory exists
os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)