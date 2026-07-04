import re
from datetime import datetime
from typing import Dict, Any

def normalize_priority(priority: str) -> str:
    """Normalize priority to standard format"""
    priority_map = {
        'critical': 'Critical',
        'urgent': 'High',
        'high': 'High',
        'medium': 'Medium',
        'low': 'Low',
        'info': 'Low'
    }
    
    normalized = priority_map.get(priority.lower().strip(), 'Medium')
    return normalized

def normalize_status(status: str) -> str:
    """Normalize status values"""
    status_map = {
        'open': 'Open',
        'closed': 'Closed',
        'resolved': 'Closed',
        'in_progress': 'In Progress',
        'pending': 'Open'
    }
    
    return status_map.get(status.lower().strip(), 'Open')

def extract_email_domain(email: str) -> str:
    """Extract domain from email"""
    try:
        return email.split('@')[1]
    except:
        return "unknown"

def sanitize_string(text: str) -> str:
    """Remove special characters and extra whitespace"""
    text = re.sub(r'\s+', ' ', text).strip()
    return text

def generate_ticket_id() -> str:
    """Generate unique ticket ID"""
    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    return f"TKT-{timestamp}"

def format_date(date_obj) -> str:
    """Format datetime object to string"""
    if isinstance(date_obj, str):
        return date_obj
    return date_obj.strftime('%Y-%m-%d %H:%M:%S')