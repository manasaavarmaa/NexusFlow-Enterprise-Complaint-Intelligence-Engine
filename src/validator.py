from utils.logger import setup_logger
from utils.helpers import normalize_priority, normalize_status, sanitize_string
from src.models import ComplaintData
from typing import Dict, Tuple

logger = setup_logger(__name__)

class ComplaintValidator:
    """Validates and normalizes complaint data"""
    
    REQUIRED_FIELDS = ['ticket_id', 'issue']
    PRIORITY_VALUES = ['Critical', 'High', 'Medium', 'Low']
    STATUS_VALUES = ['Open', 'In Progress', 'Closed']
    
    def validate(self, complaint_dict: Dict) -> Tuple[bool, ComplaintData, str]:
        """Validate complaint data"""
        try:
            # Check required fields
            missing_fields = [f for f in self.REQUIRED_FIELDS if f not in complaint_dict or not complaint_dict[f]]
            
            if missing_fields:
                logger.warning(f"Missing required fields: {missing_fields}")
                return False, None, f"Missing fields: {missing_fields}"
            
            # Normalize values
            complaint_dict = self.normalize(complaint_dict)
            
            # Create Pydantic model (will validate types)
            complaint = ComplaintData(**complaint_dict)
            
            logger.info(f"Complaint validated: {complaint.ticket_id}")
            return True, complaint, "Validation successful"
        
        except Exception as e:
            logger.error(f"Validation error: {str(e)}")
            return False, None, str(e)
    
    def normalize(self, complaint_dict: Dict) -> Dict:
        """Normalize complaint data"""
        
        # Normalize priority
        if 'priority' in complaint_dict:
            complaint_dict['priority'] = normalize_priority(complaint_dict['priority'])
        else:
            complaint_dict['priority'] = 'Medium'
        
        # Normalize status
        if 'status' in complaint_dict:
            complaint_dict['status'] = normalize_status(complaint_dict['status'])
        else:
            complaint_dict['status'] = 'Open'
        
        # Sanitize text fields
        text_fields = ['issue', 'server', 'customer', 'email_subject']
        for field in text_fields:
            if field in complaint_dict and complaint_dict[field]:
                complaint_dict[field] = sanitize_string(complaint_dict[field])
        
        return complaint_dict