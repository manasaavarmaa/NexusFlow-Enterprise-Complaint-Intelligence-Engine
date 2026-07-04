import sqlite3
import pandas as pd
from datetime import datetime
from utils.logger import setup_logger
from src.models import ComplaintData
from typing import List
import os
import threading

logger = setup_logger(__name__)

DB_COLUMNS = ['ticket_id', 'priority', 'server', 'issue', 'customer',
              'status', 'email_from', 'email_subject', 'created_at']

class StorageManager:
    """Manages storage of complaints in SQLite and Excel with two-way sync"""

    def __init__(self, db_path: str, excel_path: str):
        self.db_path = db_path
        self.excel_path = excel_path
        self._lock = threading.Lock()
        self.init_db()

    def init_db(self):
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                CREATE TABLE IF NOT EXISTS complaints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_id TEXT UNIQUE NOT NULL,
                    priority TEXT NOT NULL,
                    server TEXT,
                    issue TEXT NOT NULL,
                    customer TEXT,
                    status TEXT DEFAULT 'Open',
                    email_from TEXT,
                    email_subject TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            ''')
            for idx in [('idx_ticket_id', 'ticket_id'), ('idx_status', 'status'), ('idx_priority', 'priority')]:
                cursor.execute(f'CREATE INDEX IF NOT EXISTS {idx[0]} ON complaints({idx[1]})')
            conn.commit()
            conn.close()
            logger.info("Database initialized")
        except Exception as e:
            logger.error(f"Error initializing database: {str(e)}")

    def save_complaint(self, complaint: ComplaintData) -> bool:
        with self._lock:
            try:
                conn = sqlite3.connect(self.db_path)
                cursor = conn.cursor()
                cursor.execute('''
                    INSERT INTO complaints (
                        ticket_id, priority, server, issue, customer,
                        status, email_from, email_subject, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (
                    complaint.ticket_id, complaint.priority, complaint.server,
                    complaint.issue, complaint.customer, complaint.status,
                    complaint.email_from, complaint.email_subject, complaint.created_at
                ))
                conn.commit()
                conn.close()

                self._write_excel_from_db()
                logger.info(f"Complaint saved: {complaint.ticket_id}")
                return True

            except sqlite3.IntegrityError:
                logger.warning(f"Complaint already exists: {complaint.ticket_id}")
                return False
            except Exception as e:
                logger.error(f"Error saving complaint: {str(e)}")
                return False

    def sync(self):
        """Two-way sync: Excel changes → SQLite, then rewrite Excel from SQLite as source of truth"""
        with self._lock:
            self._sync_excel_to_db()
            self._write_excel_from_db()

    def _sync_excel_to_db(self):
        """Upsert any rows from Excel that are new or have changed status into SQLite"""
        if not os.path.exists(self.excel_path):
            return
        try:
            df = pd.read_excel(self.excel_path)
            if df.empty or 'ticket_id' not in df.columns:
                return

            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()

            for _, row in df.iterrows():
                ticket_id = str(row.get('ticket_id', '')).strip()
                if not ticket_id:
                    continue

                cursor.execute('SELECT status FROM complaints WHERE ticket_id = ?', (ticket_id,))
                existing = cursor.fetchone()

                if existing is None:
                    # New row in Excel — insert into SQLite
                    cursor.execute('''
                        INSERT OR IGNORE INTO complaints
                        (ticket_id, priority, server, issue, customer, status, email_from, email_subject, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ''', (
                        ticket_id,
                        str(row.get('priority', 'Medium')),
                        str(row.get('server', '')) or None,
                        str(row.get('issue', '')),
                        str(row.get('customer', '')) or None,
                        str(row.get('status', 'Open')),
                        str(row.get('email_from', '')) or None,
                        str(row.get('email_subject', '')) or None,
                        str(row.get('created_at', datetime.now())),
                    ))
                    logger.info(f"Synced new row from Excel to DB: {ticket_id}")
                else:
                    # Row exists — sync status if changed in Excel
                    excel_status = str(row.get('status', existing[0])).strip()
                    if excel_status != existing[0]:
                        cursor.execute('''
                            UPDATE complaints SET status = ?, updated_at = CURRENT_TIMESTAMP
                            WHERE ticket_id = ?
                        ''', (excel_status, ticket_id))
                        logger.info(f"Synced status change from Excel to DB: {ticket_id} → {excel_status}")

            conn.commit()
            conn.close()
        except Exception as e:
            logger.error(f"Error syncing Excel to DB: {str(e)}")

    def _write_excel_from_db(self):
        """Rewrite Excel from SQLite (SQLite is source of truth after sync)"""
        try:
            conn = sqlite3.connect(self.db_path)
            df = pd.read_sql_query('SELECT * FROM complaints ORDER BY created_at DESC', conn)
            conn.close()
            df.to_excel(self.excel_path, index=False)
            logger.debug("Excel refreshed from database")
        except Exception as e:
            logger.warning(f"Error writing Excel: {str(e)}")

    def get_all_complaints(self) -> List[dict]:
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM complaints ORDER BY created_at DESC')
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching complaints: {str(e)}")
            return []

    def get_complaints_by_status(self, status: str) -> List[dict]:
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM complaints WHERE status = ? ORDER BY created_at DESC', (status,))
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching complaints by status: {str(e)}")
            return []

    def get_complaints_by_priority(self, priority: str) -> List[dict]:
        try:
            conn = sqlite3.connect(self.db_path)
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute('SELECT * FROM complaints WHERE priority = ? ORDER BY created_at DESC', (priority,))
            rows = cursor.fetchall()
            conn.close()
            return [dict(row) for row in rows]
        except Exception as e:
            logger.error(f"Error fetching complaints by priority: {str(e)}")
            return []

    def update_complaint_status(self, ticket_id: str, status: str) -> bool:
        try:
            conn = sqlite3.connect(self.db_path)
            cursor = conn.cursor()
            cursor.execute('''
                UPDATE complaints SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE ticket_id = ?
            ''', (status, ticket_id))
            conn.commit()
            conn.close()
            self._write_excel_from_db()
            logger.info(f"Updated status for {ticket_id}: {status}")
            return True
        except Exception as e:
            logger.error(f"Error updating complaint: {str(e)}")
            return False
