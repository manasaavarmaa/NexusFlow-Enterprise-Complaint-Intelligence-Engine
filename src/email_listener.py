import pickle
import os
import base64
import json
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient import discovery
from utils.logger import setup_logger
from config.settings import (
    GMAIL_CREDENTIALS_FILE, GMAIL_TOKEN_FILE, GMAIL_SCOPES,
    GMAIL_WEBHOOK_PORT, GMAIL_PUBSUB_TOPIC
)
from typing import List, Dict, Callable

logger = setup_logger(__name__)


class GmailListener:
    """Listens to Gmail via push notifications — triggers callback on new mail"""

    def __init__(self):
        self.service = None
        self.history_id = None
        self._on_new_email: Callable = None
        self.authenticate()

    def authenticate(self):
        creds = None
        if os.path.exists(GMAIL_TOKEN_FILE):
            with open(GMAIL_TOKEN_FILE, 'rb') as token:
                creds = pickle.load(token)

        if not creds or not creds.valid:
            if creds and creds.expired and creds.refresh_token:
                creds.refresh(Request())
            else:
                flow = InstalledAppFlow.from_client_secrets_file(
                    GMAIL_CREDENTIALS_FILE, GMAIL_SCOPES)
                creds = flow.run_local_server(port=0)
            with open(GMAIL_TOKEN_FILE, 'wb') as token:
                pickle.dump(creds, token)

        self.service = discovery.build('gmail', 'v1', credentials=creds)
        logger.info("Authenticated with Gmail API")

    # ------------------------------------------------------------------ #
    #  Push notification setup                                             #
    # ------------------------------------------------------------------ #

    def start_watch(self, on_new_email: Callable):
        """Register Gmail push watch and start local webhook server"""
        self._on_new_email = on_new_email

        if GMAIL_PUBSUB_TOPIC:
            try:
                result = self.service.users().watch(
                    userId='me',
                    body={
                        'labelIds': ['INBOX'],
                        'topicName': GMAIL_PUBSUB_TOPIC
                    }
                ).execute()
                self.history_id = result.get('historyId')
                logger.info(f"Gmail watch registered. historyId={self.history_id}")
            except Exception as e:
                logger.warning(f"Gmail watch failed ({e}). Falling back to polling.")
                self._start_polling(on_new_email)
                return
        else:
            logger.info("No GMAIL_PUBSUB_TOPIC set — using polling fallback")
            self._start_polling(on_new_email)
            return

        # Start webhook HTTP server in background thread
        server = HTTPServer(('0.0.0.0', GMAIL_WEBHOOK_PORT), self._make_handler())
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        logger.info(f"Webhook server listening on port {GMAIL_WEBHOOK_PORT}")

    def _make_handler(self):
        listener = self

        class WebhookHandler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get('Content-Length', 0))
                body = self.rfile.read(length)
                self.send_response(200)
                self.end_headers()
                try:
                    data = json.loads(body)
                    # Pub/Sub wraps the message in base64
                    message = data.get('message', {})
                    payload = json.loads(
                        base64.b64decode(message.get('data', 'e30=')).decode()
                    )
                    new_history_id = payload.get('historyId')
                    if new_history_id:
                        listener._handle_history(new_history_id)
                except Exception as e:
                    logger.error(f"Webhook parse error: {e}")

            def log_message(self, *args):
                pass  # silence default HTTP logs

        return WebhookHandler

    def _handle_history(self, new_history_id: str):
        """Fetch new messages since last historyId and trigger callback"""
        try:
            history = self.service.users().history().list(
                userId='me',
                startHistoryId=self.history_id,
                historyTypes=['messageAdded'],
                labelId='INBOX'
            ).execute()

            self.history_id = new_history_id
            messages_added = []
            for record in history.get('history', []):
                for msg in record.get('messagesAdded', []):
                    messages_added.append(msg['message']['id'])

            if messages_added:
                logger.info(f"Push: {len(messages_added)} new message(s)")
                emails = [self.get_message_details(mid) for mid in messages_added]
                emails = [e for e in emails if e]
                if emails and self._on_new_email:
                    self._on_new_email(emails)

        except Exception as e:
            logger.error(f"Error handling history: {e}")

    # ------------------------------------------------------------------ #
    #  Polling fallback                                                    #
    # ------------------------------------------------------------------ #

    def _start_polling(self, on_new_email: Callable, interval: int = 30):
        """Poll Gmail every `interval` seconds for new unread mail"""
        import time
        self._seen_ids = set()

        def poll():
            logger.info(f"Polling Gmail every {interval}s for new mail...")
            while True:
                try:
                    new_emails = self._poll_new_emails()
                    if new_emails:
                        on_new_email(new_emails)
                except Exception as e:
                    logger.error(f"Polling error: {e}")
                time.sleep(interval)

        thread = threading.Thread(target=poll, daemon=True)
        thread.start()

    def _poll_new_emails(self) -> List[Dict]:
        results = self.service.users().messages().list(
            userId='me', q='is:unread', maxResults=10
        ).execute()
        messages = results.get('messages', [])
        new = [m for m in messages if m['id'] not in self._seen_ids]
        emails = []
        for m in new:
            self._seen_ids.add(m['id'])
            detail = self.get_message_details(m['id'])
            if detail:
                emails.append(detail)
        return emails

    # ------------------------------------------------------------------ #
    #  Shared helpers                                                      #
    # ------------------------------------------------------------------ #

    def get_unread_emails(self, max_results: int = 10) -> List[Dict]:
        """One-shot fetch of unread emails (used for initial run)"""
        try:
            results = self.service.users().messages().list(
                userId='me', q='is:unread', maxResults=max_results
            ).execute()
            messages = results.get('messages', [])
            logger.info(f"Found {len(messages)} unread emails")
            return [self.get_message_details(m['id']) for m in messages]
        except Exception as e:
            logger.error(f"Error fetching emails: {str(e)}")
            return []

    def get_message_details(self, message_id: str) -> Dict:
        try:
            message = self.service.users().messages().get(
                userId='me', id=message_id, format='full'
            ).execute()
            headers = message['payload']['headers']
            return {
                'id': message_id,
                'from': next((h['value'] for h in headers if h['name'] == 'From'), ''),
                'to': next((h['value'] for h in headers if h['name'] == 'To'), ''),
                'subject': next((h['value'] for h in headers if h['name'] == 'Subject'), ''),
                'date': next((h['value'] for h in headers if h['name'] == 'Date'), ''),
                'body': self.extract_body(message['payload'])
            }
        except Exception as e:
            logger.error(f"Error getting message details: {str(e)}")
            return {}

    def extract_body(self, payload: Dict) -> str:
        try:
            if 'parts' in payload:
                for part in payload['parts']:
                    if part['mimeType'] == 'text/plain':
                        data = part['body'].get('data', '')
                        if data:
                            return base64.urlsafe_b64decode(data).decode('utf-8')
            else:
                data = payload['body'].get('data', '')
                if data:
                    return base64.urlsafe_b64decode(data).decode('utf-8')
        except Exception as e:
            logger.error(f"Error extracting body: {str(e)}")
        return ''

    def mark_as_read(self, message_id: str):
        try:
            self.service.users().messages().modify(
                userId='me', id=message_id,
                body={'removeLabelIds': ['UNREAD']}
            ).execute()
        except Exception as e:
            logger.error(f"Error marking as read: {str(e)}")
