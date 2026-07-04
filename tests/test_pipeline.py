import unittest
from datetime import datetime
from src.models import ComplaintData
from src.preprocessing import EmailPreprocessor
from src.validator import ComplaintValidator
from utils.helpers import normalize_priority, normalize_status

class TestEmailPreprocessor(unittest.TestCase):
    """Test email preprocessing"""
    
    def setUp(self):
        self.preprocessor = EmailPreprocessor()
    
    def test_remove_html(self):
        html_content = "<p>This is a <b>test</b> email</p>"
        result = self.preprocessor.remove_html(html_content)
        self.assertNotIn("<p>", result)
        self.assertIn("test", result)
    
    def test_remove_signatures(self):
        text_with_sig = "Main content\n--\nSignature line\nMore signature"
        result = self.preprocessor.remove_signatures(text_with_sig)
        self.assertIn("Main content", result)
        self.assertNotIn("Signature", result)

class TestComplaintValidator(unittest.TestCase):
    """Test complaint validation"""
    
    def setUp(self):
        self.validator = ComplaintValidator()
    
    def test_normalize_priority(self):
        self.assertEqual(normalize_priority("critical"), "Critical")
        self.assertEqual(normalize_priority("HIGH"), "High")
        self.assertEqual(normalize_priority("urgent"), "High")
    
    def test_normalize_status(self):
        self.assertEqual(normalize_status("open"), "Open")
        self.assertEqual(normalize_status("resolved"), "Closed")
    
    def test_valid_complaint(self):
        complaint_dict = {
            "ticket_id": "TKT-20240101000000",
            "priority": "high",
            "server": "APP-01",
            "issue": "Application not responding",
            "customer": "ABC Ltd",
            "status": "open"
        }
        
        is_valid, complaint, msg = self.validator.validate(complaint_dict)
        self.assertTrue(is_valid)
        self.assertIsNotNone(complaint)

class TestComplaintModel(unittest.TestCase):
    """Test Pydantic model"""
    
    def test_complaint_creation(self):
        complaint = ComplaintData(
            ticket_id="TKT-20240101000000",
            issue="Test issue",
            priority="High",
            customer="Test Corp"
        )
        
        self.assertEqual(complaint.ticket_id, "TKT-20240101000000")
        self.assertEqual(complaint.issue, "Test issue")
        self.assertEqual(complaint.priority, "High")

if __name__ == "__main__":
    unittest.main()