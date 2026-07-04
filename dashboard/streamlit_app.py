import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
from src.storage import StorageManager
from config.settings import DB_PATH, EXCEL_PATH
from utils.logger import setup_logger

logger = setup_logger(__name__)

# Page configuration
st.set_page_config(page_title="Complaint Dashboard", layout="wide", initial_sidebar_state="expanded")

# Initialize storage manager
storage = StorageManager(DB_PATH, EXCEL_PATH)

# Custom CSS
st.markdown("""
    <style>
    .metric-card {
        background-color: #f0f2f6;
        padding: 20px;
        border-radius: 10px;
        margin: 10px 0;
    }
    </style>
""", unsafe_allow_html=True)

def main():
    st.title("📊 Complaint Management Dashboard")
    
    # Sidebar
    with st.sidebar:
        st.title("Navigation")
        page = st.radio("Select Page", [
            "Overview",
            "Open Complaints",
            "High Priority",
            "By Customer",
            "By Server",
            "Analytics",
            "Settings"
        ])
    
    # Sync Excel ↔ SQLite before reading
    storage.sync()

    # Get data
    all_complaints = storage.get_all_complaints()
    
    if not all_complaints:
        st.warning("No complaints found in database")
        return
    
    df = pd.DataFrame(all_complaints)
    df['created_at'] = pd.to_datetime(df['created_at'])
    
    # Page routing
    if page == "Overview":
        show_overview(df, storage)
    elif page == "Open Complaints":
        show_open_complaints(df)
    elif page == "High Priority":
        show_high_priority(df)
    elif page == "By Customer":
        show_by_customer(df)
    elif page == "By Server":
        show_by_server(df)
    elif page == "Analytics":
        show_analytics(df)
    elif page == "Settings":
        show_settings(storage)

def show_overview(df: pd.DataFrame, storage: StorageManager):
    """Overview dashboard"""
    st.header("Overview")
    
    # Key metrics
    col1, col2, col3, col4, col5 = st.columns(5)
    
    with col1:
        total = len(df)
        st.metric("Total Complaints", total, delta="All time")
    
    with col2:
        open_count = len(df[df['status'] == 'Open'])
        st.metric("Open", open_count, delta=f"{(open_count/total)*100:.1f}%")
    
    with col3:
        high_priority = len(df[df['priority'] == 'High'])
        st.metric("High Priority", high_priority)
    
    with col4:
        critical = len(df[df['priority'] == 'Critical'])
        st.metric("Critical", critical)
    
    with col5:
        closed = len(df[df['status'] == 'Closed'])
        st.metric("Closed", closed)
    
    # Charts
    col1, col2 = st.columns(2)
    
    with col1:
        # Status distribution
        status_counts = df['status'].value_counts()
        fig = px.pie(values=status_counts.values, names=status_counts.index, 
                     title="Complaints by Status")
        st.plotly_chart(fig, use_container_width=True)
    
    with col2:
        # Priority distribution
        priority_counts = df['priority'].value_counts()
        fig = px.bar(x=priority_counts.index, y=priority_counts.values,
                     title="Complaints by Priority", labels={"x": "Priority", "y": "Count"})
        st.plotly_chart(fig, use_container_width=True)
    
    # Daily trend
    daily_counts = df.set_index('created_at').resample('D').size()
    fig = px.line(x=daily_counts.index, y=daily_counts.values,
                  title="Daily Complaint Trend", labels={"x": "Date", "y": "Count"})
    st.plotly_chart(fig, use_container_width=True)
    
    # Recent complaints
    st.subheader("Recent Complaints")
    recent = df.nlargest(5, 'created_at')[['ticket_id', 'priority', 'issue', 'customer', 'status']]
    st.dataframe(recent, use_container_width=True)

def show_open_complaints(df: pd.DataFrame):
    """Show open complaints with status update controls"""
    st.header("Open Complaints")

    open_df = df[df['status'] == 'Open'].sort_values('created_at', ascending=False)
    st.metric("Total Open", len(open_df))

    priority_filter = st.selectbox("Filter by Priority", ["All"] + sorted(open_df['priority'].unique().tolist()))
    if priority_filter != "All":
        open_df = open_df[open_df['priority'] == priority_filter]

    if open_df.empty:
        st.info("No open complaints.")
        return

    st.divider()
    for _, row in open_df.iterrows():
        col1, col2, col3, col4 = st.columns([3, 1, 1, 1])
        with col1:
            st.write(f"**{row['ticket_id']}** — {str(row['issue'])[:60]}")
            if row.get('customer'):
                st.caption(f"Customer: {row['customer']}")
        with col2:
            priority_icon = {"Critical": "🔴", "High": "🟠", "Medium": "🟡", "Low": "🟢"}.get(row['priority'], "⚪")
            st.write(f"{priority_icon} {row['priority']}")
        with col3:
            new_status = st.selectbox(
                "Status",
                ["Open", "In Progress", "Closed"],
                index=["Open", "In Progress", "Closed"].index(row['status']),
                key=f"status_{row['ticket_id']}",
                label_visibility="collapsed"
            )
        with col4:
            if st.button("Update", key=f"btn_{row['ticket_id']}"):
                storage.update_complaint_status(row['ticket_id'], new_status)
                st.success(f"{row['ticket_id']} → {new_status}")
                st.rerun()
        st.divider()

def show_high_priority(df: pd.DataFrame):
    """Show high priority complaints"""
    st.header("High Priority Complaints")
    
    high_df = df[df['priority'].isin(['Critical', 'High'])].sort_values('created_at', ascending=False)
    
    st.metric("Total High Priority", len(high_df))
    
    # Display
    for idx, row in high_df.iterrows():
        with st.container():
            col1, col2, col3 = st.columns([2, 1, 1])
            with col1:
                st.write(f"**{row['ticket_id']}** - {row['issue'][:50]}...")
            with col2:
                priority_color = "🔴" if row['priority'] == 'Critical' else "🟠"
                st.write(f"{priority_color} {row['priority']}")
            with col3:
                st.write(row['customer'])

def show_by_customer(df: pd.DataFrame):
    """Show complaints by customer"""
    st.header("Complaints by Customer")
    
    customer_counts = df['customer'].value_counts()
    
    col1, col2 = st.columns(2)
    
    with col1:
        fig = px.bar(x=customer_counts.index, y=customer_counts.values,
                     title="Complaints per Customer")
        st.plotly_chart(fig, use_container_width=True)
    
    with col2:
        st.subheader("Customer Details")
        selected_customer = st.selectbox("Select Customer", customer_counts.index)
        customer_df = df[df['customer'] == selected_customer]
        st.dataframe(customer_df[['ticket_id', 'priority', 'status', 'created_at']])

def show_by_server(df: pd.DataFrame):
    """Show complaints by server"""
    st.header("Complaints by Server")
    
    server_df = df[df['server'].notna()]
    
    if len(server_df) == 0:
        st.warning("No server information available")
        return
    
    server_counts = server_df['server'].value_counts()
    
    fig = px.bar(x=server_counts.index, y=server_counts.values,
                 title="Issues per Server")
    st.plotly_chart(fig, use_container_width=True)

def show_analytics(df: pd.DataFrame):
    """Show analytics"""
    st.header("Analytics")
    
    col1, col2 = st.columns(2)
    
    with col1:
        # Status distribution
        st.subheader("Status Distribution")
        status_stats = df['status'].value_counts()
        fig = px.pie(values=status_stats.values, names=status_stats.index)
        st.plotly_chart(fig, use_container_width=True)
    
    with col2:
        # Priority distribution
        st.subheader("Priority Distribution")
        priority_stats = df['priority'].value_counts()
        fig = px.pie(values=priority_stats.values, names=priority_stats.index)
        st.plotly_chart(fig, use_container_width=True)
    
    # Average response time (if status changed)
    st.subheader("Key Metrics")
    st.write(f"Total Complaints: {len(df)}")
    st.write(f"Average Issues per Customer: {len(df) / df['customer'].nunique():.1f}")
    st.write(f"Average Issues per Server: {len(df) / df['server'].nunique():.1f}")

def show_settings(storage: StorageManager):
    """Show settings"""
    st.header("Settings")
    
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("Database Management")
        if st.button("Refresh Database"):
            st.rerun()
    
    with col2:
        st.subheader("Export Options")
        if st.button("Export to CSV"):
            all_complaints = storage.get_all_complaints()
            df = pd.DataFrame(all_complaints)
            csv = df.to_csv(index=False)
            st.download_button("Download CSV", csv, "complaints.csv")

if __name__ == "__main__":
    main()