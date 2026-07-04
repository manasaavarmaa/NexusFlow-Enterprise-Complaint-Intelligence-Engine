import time
from agents.complaint_agent import ComplaintProcessingAgent
from utils.logger import setup_logger

logger = setup_logger(__name__)

agent = ComplaintProcessingAgent()

def handle_new_emails(emails: list):
    """Callback fired by GmailListener when new mail arrives"""
    logger.info(f"Push triggered: processing {len(emails)} new email(s)")
    agent.process_email_list(emails)

if __name__ == "__main__":
    import sys

    if len(sys.argv) > 1 and sys.argv[1] == "once":
        # Process current unread emails and exit
        agent.process_emails()
    else:
        # Always-on mode: process existing unread first, then watch for new mail
        logger.info("Starting always-on Gmail listener...")
        agent.process_emails()
        agent.email_listener.start_watch(on_new_email=handle_new_emails)
        logger.info("Listening for new emails. Press Ctrl+C to stop.")
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            logger.info("Listener stopped.")
