import re
from bs4 import BeautifulSoup
from html2text import html2text
from utils.logger import setup_logger

logger = setup_logger(__name__)

class EmailPreprocessor:
    """Preprocesses email content - removes HTML, signatures, etc."""
    
    def __init__(self):
        self.signature_patterns = [
            r'--\s*\n.*',  # Email signature marker
            r'^\s*Sent from.*',  # Mobile email signatures
            r'^\s*On .*? wrote:',  # Forwarded email marker
            r'___+.*',  # Separator lines
        ]
    
    def preprocess(self, email_body: str) -> str:
        """Main preprocessing function"""
        try:
            # Step 1: Remove HTML tags
            text = self.remove_html(email_body)
            
            # Step 2: Remove signatures
            text = self.remove_signatures(text)
            
            # Step 3: Remove forwarded history
            text = self.remove_forwarded_history(text)
            
            # Step 4: Clean whitespace
            text = self.clean_whitespace(text)
            
            logger.debug("Email preprocessing completed")
            return text
        
        except Exception as e:
            logger.error(f"Error during preprocessing: {str(e)}")
            return email_body
    
    def remove_html(self, text: str) -> str:
        """Remove HTML tags and convert to plain text"""
        try:
            # Use BeautifulSoup to parse HTML
            soup = BeautifulSoup(text, 'html.parser')
            
            # Remove script and style elements
            for script in soup(['script', 'style']):
                script.decompose()
            
            # Get text
            text = soup.get_text(separator=' ')
            
            return text
        except Exception as e:
            logger.warning(f"Error removing HTML: {str(e)}")
            return text
    
    def remove_signatures(self, text: str) -> str:
        """Remove email signatures"""
        lines = text.split('\n')
        cleaned_lines = []
        
        for line in lines:
            # Check if line matches signature pattern
            if any(re.match(pattern, line, re.IGNORECASE) for pattern in self.signature_patterns):
                break
            cleaned_lines.append(line)
        
        return '\n'.join(cleaned_lines)
    
    def remove_forwarded_history(self, text: str) -> str:
        """Remove forwarded email history"""
        # Common forwarded email patterns
        forwarded_patterns = [
            r'^\s*------+ Original Message ------+',
            r'^\s*On .* wrote:',
            r'^\s*>.*',  # Quoted text
        ]
        
        lines = text.split('\n')
        cleaned_lines = []
        in_forwarded = False
        
        for line in lines:
            if any(re.match(pattern, line, re.IGNORECASE) for pattern in forwarded_patterns):
                in_forwarded = True
            
            if not in_forwarded and line.strip():
                cleaned_lines.append(line)
        
        return '\n'.join(cleaned_lines)
    
    def clean_whitespace(self, text: str) -> str:
        """Clean excessive whitespace"""
        # Remove extra blank lines
        text = re.sub(r'\n\s*\n', '\n', text)
        
        # Remove leading/trailing whitespace
        text = text.strip()
        
        return text