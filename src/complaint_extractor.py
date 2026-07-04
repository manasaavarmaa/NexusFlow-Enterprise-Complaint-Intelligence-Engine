import json
import re
import requests
from typing import Dict, Optional
from utils.logger import setup_logger
from config.settings import OLLAMA_BASE_URL, OLLAMA_MODEL

logger = setup_logger(__name__)

class ComplaintExtractor:
    """Extracts structured complaint data using Ollama"""
    
    def __init__(self, model: str = OLLAMA_MODEL):
        self.model = model
        self.base_url = OLLAMA_BASE_URL
        self.prompt_template = """
You are an AI assistant that extracts structured complaint data from emails.

Extract the following information from the email content:
1. ticket_id: Generate a unique ticket ID (format: TKT-YYYYMMDDHHMMSS)
2. priority: Extract priority level (Critical, High, Medium, Low)
3. server: Extract server/system name if mentioned
4. issue: Main issue description
5. customer: Customer or company name
6. status: Current status (Open, In Progress, Closed)

Email Content:
{email_content}

Respond ONLY with valid JSON in this format:
{{
    "ticket_id": "TKT-XXXXXXX",
    "priority": "High",
    "server": "APP-01",
    "issue": "Brief issue description",
    "customer": "Customer Name",
    "status": "Open"
}}

If any field cannot be extracted, use null or appropriate default value.
"""
    
    def extract(self, email_content: str, email_from: str = None, email_subject: str = None) -> Optional[Dict]:
        """Extract complaint data from email"""
        try:
            logger.info("Extracting complaint data using Ollama")
            
            # Prepare prompt
            prompt = self.prompt_template.format(email_content=email_content[:2000])
            
            # Call Ollama
            response = self.call_ollama(prompt)
            
            # Parse JSON response
            complaint_data = self.parse_response(response)
            
            # Add email metadata
            if complaint_data:
                complaint_data['email_from'] = email_from
                complaint_data['email_subject'] = email_subject
            
            return complaint_data
        
        except Exception as e:
            logger.error(f"Error extracting complaint: {str(e)}")
            return None
    
    def call_ollama(self, prompt: str) -> str:
        """Call Ollama API"""
        try:
            url = f"{self.base_url}/api/generate"
            
            payload = {
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "temperature": 0.3,  # Lower temperature for more consistent outputs
            }
            
            response = requests.post(url, json=payload, timeout=60)
            response.raise_for_status()
            
            result = response.json()
            return result.get('response', '')
        
        except requests.exceptions.ConnectionError:
            logger.error(f"Cannot connect to Ollama at {self.base_url}")
            return ""
        except Exception as e:
            logger.error(f"Error calling Ollama: {str(e)}")
            return ""
    
    def parse_response(self, response: str) -> Optional[Dict]:
        """Parse JSON response from Ollama"""
        try:
            # Extract JSON from response
            json_match = re.search(r'\{.*\}', response, re.DOTALL)
            
            if not json_match:
                logger.warning("No JSON found in Ollama response")
                return None
            
            json_str = json_match.group(0)
            complaint_data = json.loads(json_str)
            
            return complaint_data
        
        except json.JSONDecodeError as e:
            logger.error(f"Error parsing JSON: {str(e)}")
            return None