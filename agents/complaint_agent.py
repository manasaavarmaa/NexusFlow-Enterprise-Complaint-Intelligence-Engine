from typing import TypedDict, Optional, Any
from langgraph.graph import StateGraph, END
from utils.logger import setup_logger
from src.email_listener import GmailListener
from src.preprocessing import EmailPreprocessor
from src.complaint_extractor import ComplaintExtractor
from src.validator import ComplaintValidator
from src.duplicate_detector import DuplicateDetector
from src.storage import StorageManager
from config.settings import DB_PATH, EXCEL_PATH, BATCH_SIZE
from utils.helpers import generate_ticket_id

logger = setup_logger(__name__)


# ── State schema passed between every node ────────────────────────────────────

class EmailState(TypedDict):
    # Input
    email: dict                        # raw email dict from GmailListener

    # Intermediate
    cleaned_body: Optional[str]
    complaint_dict: Optional[dict]
    complaint_obj: Optional[Any]       # ComplaintData pydantic model

    # Control flags
    status: str                        # "ok" | "error" | "duplicate" | "validation_failed"
    error_message: Optional[str]


# ── Node functions ─────────────────────────────────────────────────────────────

def node_preprocess(state: EmailState, preprocessor: EmailPreprocessor) -> EmailState:
    try:
        cleaned = preprocessor.preprocess(state["email"].get("body", ""))
        return {**state, "cleaned_body": cleaned, "status": "ok"}
    except Exception as e:
        return {**state, "status": "error", "error_message": str(e)}


def node_extract(state: EmailState, extractor: ComplaintExtractor) -> EmailState:
    try:
        email = state["email"]
        complaint_dict = extractor.extract(
            email_content=state["cleaned_body"],
            email_from=email.get("from"),
            email_subject=email.get("subject")
        )
        if not complaint_dict:
            return {**state, "status": "error", "error_message": "LLM returned no data"}

        if not complaint_dict.get("ticket_id"):
            complaint_dict["ticket_id"] = generate_ticket_id()

        return {**state, "complaint_dict": complaint_dict, "status": "ok"}
    except Exception as e:
        return {**state, "status": "error", "error_message": str(e)}


def node_check_duplicate(state: EmailState, detector: DuplicateDetector) -> EmailState:
    try:
        cd = state["complaint_dict"]
        is_dup, dup_id = detector.is_duplicate(
            issue=cd.get("issue", ""),
            customer=cd.get("customer")
        )
        if is_dup:
            logger.info(f"Duplicate of {dup_id} — skipping")
            return {**state, "status": "duplicate"}
        return {**state, "status": "ok"}
    except Exception as e:
        return {**state, "status": "error", "error_message": str(e)}


def node_validate(state: EmailState, validator: ComplaintValidator) -> EmailState:
    try:
        is_valid, complaint_obj, msg = validator.validate(state["complaint_dict"])
        if not is_valid:
            return {**state, "status": "validation_failed", "error_message": msg}
        return {**state, "complaint_obj": complaint_obj, "status": "ok"}
    except Exception as e:
        return {**state, "status": "error", "error_message": str(e)}


def node_store(state: EmailState, storage: StorageManager, listener: GmailListener) -> EmailState:
    try:
        saved = storage.save_complaint(state["complaint_obj"])
        if saved:
            listener.mark_as_read(state["email"]["id"])
            logger.info(f"Saved and marked read: {state['complaint_obj'].ticket_id}")
        return {**state, "status": "ok"}
    except Exception as e:
        return {**state, "status": "error", "error_message": str(e)}


# ── Routing helpers ────────────────────────────────────────────────────────────

def route_after_extract(state: EmailState) -> str:
    return "check_duplicate" if state["status"] == "ok" else "end"

def route_after_duplicate(state: EmailState) -> str:
    return "validate" if state["status"] == "ok" else "end"

def route_after_validate(state: EmailState) -> str:
    return "store" if state["status"] == "ok" else "end"


# ── Graph builder ──────────────────────────────────────────────────────────────

def build_graph(preprocessor, extractor, detector, validator, storage, listener) -> StateGraph:
    graph = StateGraph(EmailState)

    graph.add_node("preprocess",       lambda s: node_preprocess(s, preprocessor))
    graph.add_node("extract",          lambda s: node_extract(s, extractor))
    graph.add_node("check_duplicate",  lambda s: node_check_duplicate(s, detector))
    graph.add_node("validate",         lambda s: node_validate(s, validator))
    graph.add_node("store",            lambda s: node_store(s, storage, listener))

    graph.set_entry_point("preprocess")
    graph.add_edge("preprocess", "extract")
    graph.add_conditional_edges("extract",         route_after_extract,   {"check_duplicate": "check_duplicate", "end": END})
    graph.add_conditional_edges("check_duplicate", route_after_duplicate, {"validate": "validate", "end": END})
    graph.add_conditional_edges("validate",        route_after_validate,  {"store": "store", "end": END})
    graph.add_edge("store", END)

    return graph.compile()


# ── Agent ──────────────────────────────────────────────────────────────────────

class ComplaintProcessingAgent:
    """Orchestrates the complaint pipeline via a LangGraph StateGraph"""

    def __init__(self):
        self.email_listener    = GmailListener()
        self.preprocessor      = EmailPreprocessor()
        self.extractor         = ComplaintExtractor()
        self.validator         = ComplaintValidator()
        self.duplicate_detector = DuplicateDetector(DB_PATH)
        self.storage           = StorageManager(DB_PATH, EXCEL_PATH)

        self.graph = build_graph(
            self.preprocessor,
            self.extractor,
            self.duplicate_detector,
            self.validator,
            self.storage,
            self.email_listener
        )
        logger.info("LangGraph complaint pipeline compiled and ready")

    def process_emails(self, max_emails: int = BATCH_SIZE) -> dict:
        emails = self.email_listener.get_unread_emails(max_results=max_emails)
        return self.process_email_list(emails)

    def process_email_list(self, emails: list) -> dict:
        results = {
            "total_processed": len(emails),
            "successful": 0,
            "duplicates": 0,
            "validation_failed": 0,
            "errors": 0,
            "complaints": []
        }

        if not emails:
            logger.info("No emails to process")
            return results

        for email in emails:
            logger.info(f"Processing: {email.get('subject')} from {email.get('from')}")

            initial_state: EmailState = {
                "email": email,
                "cleaned_body": None,
                "complaint_dict": None,
                "complaint_obj": None,
                "status": "ok",
                "error_message": None
            }

            final_state = self.graph.invoke(initial_state)

            # Tally results
            status = final_state["status"]
            if status == "ok" and final_state.get("complaint_obj"):
                results["successful"] += 1
                obj = final_state["complaint_obj"]
                results["complaints"].append({
                    "ticket_id": obj.ticket_id,
                    "priority":  obj.priority,
                    "issue":     obj.issue,
                    "status":    obj.status
                })
            elif status == "duplicate":
                results["duplicates"] += 1
            elif status == "validation_failed":
                results["validation_failed"] += 1
                logger.warning(f"Validation failed: {final_state.get('error_message')}")
            else:
                results["errors"] += 1
                logger.error(f"Pipeline error: {final_state.get('error_message')}")

        self._print_summary(results)
        return results

    def _print_summary(self, results: dict):
        logger.info("=" * 50)
        logger.info("COMPLAINT PROCESSING SUMMARY")
        logger.info("=" * 50)
        logger.info(f"Total Processed:   {results['total_processed']}")
        logger.info(f"Successful:        {results['successful']}")
        logger.info(f"Duplicates:        {results['duplicates']}")
        logger.info(f"Validation Failed: {results['validation_failed']}")
        logger.info(f"Errors:            {results['errors']}")
        logger.info("=" * 50)
