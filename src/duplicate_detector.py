from difflib import SequenceMatcher
from utils.logger import setup_logger
from typing import Optional, Tuple
import sqlite3

logger = setup_logger(__name__)

class DuplicateDetector:
    """Detects duplicate complaints"""
    
    def __init__(self, db_path: str):
        self.db_path = db_path
        self.similarity_threshold = 0.85
    
    def is_duplicate(self, issue: str, customer: str = None) -> Tuple[bool, Optional[str]]:
        """Check if complaint is duplicate"""
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            
            # Get similar issues from database
            cursor.execute("""
                SELECT ticket_id, issue, customer FROM complaints
                WHERE status != 'Closed'
                ORDER BY created_at DESC
                LIMIT 20
            """)
            
            existing_complaints = cursor.fetchall()
            conn.close()
            
            for existing in existing_complaints:
                existing_id, existing_issue, existing_customer = existing
                
                # Check exact match
                if issue.lower() == existing_issue.lower():
                    if customer is None or customer.lower() == existing_customer.lower():
                        logger.info(f"Exact duplicate found: {existing_id}")
                        return True, existing_id
                
                # Check similarity
                similarity = self.calculate_similarity(issue, existing_issue)
                if similarity >= self.similarity_threshold:
                    if customer is None or customer.lower() == existing_customer.lower():
                        logger.info(f"Similar complaint found: {existing_id} (similarity: {similarity})")
                        return True, existing_id
            
            return False, None
        
        except Exception as e:
            logger.error(f"Error checking duplicates: {str(e)}")
            return False, None
    
    def calculate_similarity(self, text1: str, text2: str) -> float:
        """Calculate similarity between two texts"""
        # Take first 100 characters for comparison
        text1 = text1[:100].lower()
        text2 = text2[:100].lower()
        
        matcher = SequenceMatcher(None, text1, text2)
        return matcher.ratio()