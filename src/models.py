from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime

class ComplaintData(BaseModel):
    """Structured complaint data model"""
    ticket_id: str = Field(..., description="Unique ticket identifier")
    priority: str = Field(default="Medium", description="Priority level")
    server: Optional[str] = Field(default=None, description="Server/System name")
    issue: str = Field(..., description="Issue description")
    customer: Optional[str] = Field(default=None, description="Customer name")
    status: str = Field(default="Open", description="Current status")
    email_from: Optional[str] = Field(default=None, description="Email sender")
    email_subject: Optional[str] = Field(default=None, description="Email subject")
    created_at: datetime = Field(default_factory=datetime.now)
    
    class Config:
        json_schema_extra = {
            "example": {
                "ticket_id": "TKT-20240101120000",
                "priority": "High",
                "server": "APP-01",
                "issue": "Application is not responding",
                "customer": "ABC Ltd",
                "status": "Open",
                "email_from": "user@example.com",
                "email_subject": "Production Issue",
                "created_at": "2024-01-01 12:00:00"
            }
        }