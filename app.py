import streamlit as st
import os
from dotenv import load_dotenv
import pymongo
from pymongo import MongoClient
import bcrypt
import jwt
from datetime import datetime, timedelta, timezone
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
import re
from bson import ObjectId
import pandas as pd
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score
import plotly.express as px
import plotly.graph_objects as go
import random
import time

# Load environment variables
load_dotenv()

# Configuration
MONGODB_URI = os.getenv("MONGODB_URI")
MONGODB_DB = os.getenv("MONGODB_DB")
APP_SECRET = os.getenv("APP_SECRET", "your-secret-key-change-in-production")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD")
SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASS = os.getenv("SMTP_PASS")
FROM_EMAIL = os.getenv("FROM_EMAIL")
RESET_BASE_URL = os.getenv("RESET_BASE_URL", "http://localhost:8501")

# Initialize MongoDB connection
@st.cache_resource
def init_connection():
    try:
        if not MONGODB_URI:
            st.error("MongoDB URI not configured. Please set MONGODB_URI in your .env file.")
            st.stop()
        
        client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=5000)
        client.admin.command("ping")
        return client[MONGODB_DB]
    except Exception as e:
        st.error(f"Database connection failed: {e}")
        st.stop()

# Initialize database
db = init_connection()

# Helper Functions
def hash_password(password):
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')

def verify_password(password, hashed):
    try:
        return bcrypt.checkpw(password.encode('utf-8'), hashed.encode('utf-8'))
    except:
        return False

def validate_email(email):
    pattern = r'^[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}$'
    return re.match(pattern, email) is not None

def create_jwt_token(username, role):
    payload = {
        'username': username,
        'role': role,
        'exp': datetime.utcnow() + timedelta(hours=24)
    }
    return jwt.encode(payload, APP_SECRET, algorithm='HS256')

def verify_jwt_token(token):
    try:
        payload = jwt.decode(token, APP_SECRET, algorithms=['HS256'])
        return payload
    except:
        return None

def send_reset_email(email, reset_link, full_name):
    try:
        if not all([SMTP_USER, SMTP_PASS, FROM_EMAIL]):
            return False, "Email not configured"
        
        msg = MIMEMultipart('alternative')
        msg['From'] = FROM_EMAIL
        msg['To'] = email
        msg['Subject'] = "Password Reset - BroadConnect"
        
        html_body = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <style>
                body {{ font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; }}
                .header {{ background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 30px; text-align: center; border-radius: 10px 10px 0 0; }}
                .content {{ background: white; padding: 30px; border: 1px solid #ddd; }}
                .button {{ display: inline-block; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; text-decoration: none; padding: 15px 30px; border-radius: 5px; font-weight: bold; }}
                .footer {{ background: #f8f9fa; padding: 20px; text-align: center; border-radius: 0 0 10px 10px; }}
            </style>
        </head>
        <body>
            <div class="header">
                <h1>Password Reset Request</h1>
                <p>BroadConnect - Premium Broadband Services</p>
            </div>
            <div class="content">
                <h2>Hello {full_name},</h2>
                <p>We received a request to reset your password for your BroadConnect account.</p>
                <p>Click the button below to reset your password:</p>
                <p style="text-align: center; margin: 30px 0;">
                    <a href="{reset_link}" class="button">Reset My Password</a>
                </p>
                <p><strong>Important:</strong> This link will expire in 2 hours for security reasons.</p>
                <p>If you didn't request this password reset, please ignore this email.</p>
                <p>Link: {reset_link}</p>
            </div>
            <div class="footer">
                <p>BroadConnect Team<br>Premium Broadband Services</p>
            </div>
        </body>
        </html>
        """
        
        msg.attach(MIMEText(html_body, 'html'))
        
        with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
            server.starttls()
            server.login(SMTP_USER, SMTP_PASS)
            server.send_message(msg)
        
        return True, "Email sent successfully"
    except Exception as e:
        return False, str(e)

# URL Navigation Helper Functions
def navigate_to(page, **params):
    """Navigate to a page and update URL parameters"""
    # Clear existing query params first
    st.query_params.clear()
    
    # Set the page parameter
    st.query_params["page"] = page
    
    # Add any additional parameters
    for key, value in params.items():
        if value:
            st.query_params[key] = str(value)
    
    # Update session state
    st.session_state.page = page
    for key, value in params.items():
        st.session_state[key] = value
    
    st.rerun()

def get_current_page():
    """Get current page from URL parameters or session state"""
    query_params = st.query_params
    
    # Check URL first
    if "page" in query_params:
        page = query_params["page"]
        st.session_state.page = page
        return page
    
    # Fall back to session state
    return st.session_state.get('page', 'home')

def sync_url_with_session():
    """Synchronize URL parameters with session state"""
    query_params = st.query_params
    
    # Handle reset token
    if "reset_token" in query_params:
        st.session_state.reset_token = query_params["reset_token"]
        if get_current_page() != "reset_password":
            navigate_to("reset_password", reset_token=query_params["reset_token"])
    
    # Handle other parameters
    for key in ["page"]:
        if key in query_params:
            st.session_state[key] = query_params[key]

# Initialize database with sample data
def init_database():
    # Create admin user
    if db.users.count_documents({"role": "admin"}) == 0:
        db.users.insert_one({
            "username": ADMIN_USERNAME,
            "full_name": "System Administrator",
            "email": "admin@broadconnect.com",
            "password_hash": hash_password(ADMIN_PASSWORD),
            "role": "admin",
            "active": True,
            "created_at": datetime.utcnow()
        })
    
    # Create demo user
    if db.users.count_documents({"username": "demo"}) == 0:
        db.users.insert_one({
            "username": "demo",
            "full_name": "Demo User",
            "email": "demo@example.com",
            "password_hash": hash_password("demo123"),
            "role": "user",
            "active": True,
            "created_at": datetime.utcnow()
        })
    
    # Create sample plans
    if db.plans.count_documents({}) == 0:
        plans = [
            {
                "name": "Basic",
                "description": "Perfect for light browsing and email",
                "speed": 50,
                "data_limit": "100 GB",
                "price": 29.99,
                "features": ["Email Support", "Web Browsing", "Basic Streaming"],
                "active": True,
                "created_at": datetime.utcnow()
            },
            {
                "name": "Standard",
                "description": "Great for streaming and working from home",
                "speed": 200,
                "data_limit": "500 GB",
                "price": 49.99,
                "features": ["HD Streaming", "Video Calls", "Online Gaming"],
                "active": True,
                "created_at": datetime.utcnow()
            },
            {
                "name": "Premium",
                "description": "Ultimate experience for heavy users",
                "speed": 500,
                "data_limit": "1 TB",
                "price": 79.99,
                "features": ["4K Streaming", "Multiple Devices", "Priority Support"],
                "active": True,
                "created_at": datetime.utcnow()
            },
            {
                "name": "Ultra",
                "description": "Unlimited everything for power users",
                "speed": 1000,
                "data_limit": "Unlimited",
                "price": 99.99,
                "features": ["Gigabit Speed", "Unlimited Data", "Dedicated Support"],
                "active": True,
                "created_at": datetime.utcnow()
            }
        ]
        db.plans.insert_many(plans)
    
    # Create sample tickets
    if db.tickets.count_documents({}) == 0:
        demo_user = db.users.find_one({"username": "demo"})
        if demo_user:
            tickets = [
                {
                    "user_id": demo_user["_id"],
                    "subject": "Internet connection issues",
                    "description": "My internet keeps disconnecting every few minutes",
                    "status": "Open",
                    "priority": "High",
                    "created_at": datetime.utcnow(),
                    "updated_at": datetime.utcnow()
                },
                {
                    "user_id": demo_user["_id"],
                    "subject": "Billing question",
                    "description": "I was charged twice this month",
                    "status": "In Progress",
                    "priority": "Medium",
                    "created_at": datetime.utcnow(),
                    "updated_at": datetime.utcnow()
                }
            ]
            db.tickets.insert_many(tickets)
    
    # Create sample system config
    if db.system_config.count_documents({}) == 0:
        config_data = {
            "smtp_host": SMTP_HOST,
            "smtp_port": SMTP_PORT,
            "smtp_user": SMTP_USER,
            "reset_base_url": RESET_BASE_URL,
            "company_name": "BroadConnect",
            "support_email": "support@broadconnect.com",
            "created_at": datetime.utcnow(),
            "updated_at": datetime.utcnow()
        }
        db.system_config.insert_one(config_data)

# CSS Styling
def inject_css():
    st.markdown("""
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&display=swap');
    
    * {
        font-family: 'Inter', sans-serif;
    }
    
    .main .block-container {
        padding-top: 0rem;
        padding-bottom: 0rem;
        max-width: 100%;
    }
    
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    header {visibility: hidden;}
    .stDeployButton {visibility: hidden;}
    
    /* Hero Section */
    .hero-container {
        background-image: linear-gradient(rgba(0,0,0,0.4)),
                      url("https://img.freepik.com/premium-photo/wifi-network-digital-connection-modern-wireless-technology_1363766-474.jpg");
        height: 40vh;
        display: flex;
        align-items: center;
        justify-content: center;
        color: white;
        text-align: center;
        margin: 0 -1rem;
        position: relative;
        overflow: hidden;
    }
    
    .hero-container::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        bottom: 0;
        background: linear-gradient(45deg, transparent 30%, rgba(255,255,255,0.1) 50%, transparent 70%);
        animation: shimmer 3s infinite;
    }
    
    @keyframes shimmer {
        0% { transform: translateX(-100%); }
        100% { transform: translateX(100%); }
    }
    
    .hero-title {
        font-size: 4rem;
        font-weight: 700;
        margin-bottom: 1rem;
        text-shadow: 0 4px 20px rgba(0,0,0,0.3);
        z-index: 1;
        position: relative;
    }
    
    .hero-subtitle {
        font-size: 1.5rem;
        margin-bottom: 2rem;
        opacity: 0.9;
        z-index: 1;
        position: relative;
    }
    
    /* Auth Container */
    .auth-container {
        max-width: 450px;
        margin: 2rem auto;
        background: rgba(255, 255, 255, 0.98);
        backdrop-filter: blur(20px);
        border-radius: 20px;
        padding: 3rem;
        box-shadow: 0 25px 50px rgba(0,0,0,0.15);
    }
    
    .auth-title {
        text-align: center;
        font-size: 2.5rem;
        font-weight: 700;
        margin-bottom: 0.5rem;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        -webkit-background-clip: text;
        -webkit-text-fill-color: transparent;
    }
    
    .auth-subtitle {
        text-align: center;
        color: #666;
        margin-bottom: 2rem;
        font-size: 1.1rem;
    }
    
    /* Form Elements */
    .stTextInput > div > div > input {
        border: 2px solid #e1e5e9;
        border-radius: 12px;
        padding: 0.8rem 1rem;
        font-size: 1rem;
        background: #fafbfc;
        transition: all 0.3s ease;
    }
    
    .stTextInput > div > div > input:focus {
        border-color: #667eea;
        box-shadow: 0 0 0 3px rgba(102, 126, 234, 0.1);
        background: white;
    }
    
    .stButton > button {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        border: none;
        border-radius: 12px;
        padding: 0.8rem 1.5rem;
        font-size: 1rem;
        font-weight: 600;
        width: 100%;
        transition: all 0.3s ease;
        margin-top: 0.5rem;
    }
    
    .stButton > button:hover {
        transform: translateY(-2px);
        box-shadow: 0 8px 25px rgba(102, 126, 234, 0.3);
    }
    
    /* Alerts */
    .success-alert {
        background: linear-gradient(135deg, #d4edda 0%, #c3e6cb 100%);
        color: #155724;
        padding: 1rem;
        border-radius: 10px;
        border-left: 4px solid #28a745;
        margin: 1rem 0;
        font-weight: 500;
    }
    
    .error-alert {
        background: linear-gradient(135deg, #f8d7da 0%, #f5c6cb 100%);
        color: #721c24;
        padding: 1rem;
        border-radius: 10px;
        border-left: 4px solid #dc3545;
        margin: 1rem 0;
        font-weight: 500;
    }
    
    .info-alert {
        background: linear-gradient(135deg, #d1ecf1 0%, #bee5eb 100%);
        color: #0c5460;
        padding: 1rem;
        border-radius: 10px;
        border-left: 4px solid #17a2b8;
        margin: 1rem 0;
        font-weight: 500;
    }
    
    /* Background for auth pages */
    .auth-background {
        min-height: 100vh;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        display: flex;
        align-items: center;
        justify-content: center;
        margin: 0 -1rem;
        padding: 2rem 0;
    }
    
    /* Enhanced Sidebar */
    .enhanced-sidebar {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        padding: 1.5rem;
        border-radius: 15px;
        margin-bottom: 1rem;
        box-shadow: 0 10px 30px rgba(102, 126, 234, 0.3);
    }
    
    .sidebar-header {
        display: flex;
        flex-direction: column;
        align-items: center;
        margin-bottom: 2rem;
        text-align: center;
        padding: 1.5rem;
        background: rgba(255, 255, 255, 0.1);
        border-radius: 10px;
        backdrop-filter: blur(10px);
    }
    
    .sidebar-avatar {
        width: 60px;
        height: 60px;
        border-radius: 50%;
        background: linear-gradient(135deg, #ff9a9e 0%, #fecfef 100%);
        display: flex;
        align-items: center;
        justify-content: center;
        font-size: 24px;
        margin-bottom: 0.5rem;
        box-shadow: 0 4px 15px rgba(0,0,0,0.2);
    }
    
    .sidebar-name {
        font-size: 1.2rem;
        font-weight: 600;
        margin: 0;
    }
    
    .sidebar-role {
        font-size: 0.9rem;
        opacity: 0.8;
        margin: 0;
    }
    
    /* Enhanced Cards */
    .enhanced-card {
        background: white;
        border-radius: 20px;
        padding: 2rem;
        box-shadow: 0 15px 35px rgba(0,0,0,0.1);
        margin-bottom: 2rem;
        border: 1px solid rgba(0,0,0,0.05);
        transition: all 0.3s ease;
        position: relative;
        overflow: hidden;
    }
    
    .enhanced-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 4px;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    }
    
    .enhanced-card:hover {
        transform: translateY(-5px);
        box-shadow: 0 20px 40px rgba(0,0,0,0.15);
    }
    
    /* Stats Cards */
    .stats-grid {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(250px, 1fr));
        gap: 1.5rem;
        margin-bottom: 2rem;
    }
    
    .stats-card {
        background: white;
        border-radius: 15px;
        padding: 1.5rem;
        box-shadow: 0 10px 25px rgba(0,0,0,0.1);
        text-align: center;
        transition: all 0.3s ease;
        border-left: 4px solid;
    }
    
    .stats-card.users { border-left-color: #667eea; }
    .stats-card.plans { border-left-color: #764ba2; }
    .stats-card.tickets { border-left-color: #f093fb; }
    .stats-card.revenue { border-left-color: #f5576c; }
    
    .stats-card:hover {
        transform: translateY(-3px);
        box-shadow: 0 15px 30px rgba(0,0,0,0.15);
    }
    
    .stats-icon {
        font-size: 2.5rem;
        margin-bottom: 0.5rem;
        opacity: 0.8;
    }
    
    .stats-number {
        font-size: 2rem;
        font-weight: 700;
        color: #333;
        margin: 0;
    }
    
    .stats-label {
        font-size: 0.9rem;
        color: #666;
        margin: 0;
    }
    
    /* Status badges */
    .status-badge {
        display: inline-block;
        padding: 0.25rem 0.75rem;
        border-radius: 20px;
        font-size: 0.8rem;
        font-weight: 600;
        margin-left: 0.5rem;
    }
    
    .status-active { background: #d4edda; color: #155724; }
    .status-inactive { background: #f8d7da; color: #721c24; }
    .status-open { background: #f8d7da; color: #721c24; }
    .status-in-progress { background: #fff3cd; color: #856404; }
    .status-closed { background: #d4edda; color: #155724; }
    
    .priority-high { background: #f8d7da; color: #721c24; }
    .priority-medium { background: #fff3cd; color: #856404; }
    .priority-low { background: #d1ecf1; color: #0c5460; }
    
    /* Animations */
    .fade-in {
        animation: fadeIn 0.5s ease-in-out;
    }
    
    @keyframes fadeIn {
        from { opacity: 0; transform: translateY(10px); }
        to { opacity: 1; transform: translateY(0); }
    }
    
    /* Table styles */
    .enhanced-table {
        width: 100%;
        border-collapse: collapse;
        margin-top: 1rem;
    }
    
    .enhanced-table th, .enhanced-table td {
        padding: 1rem;
        text-align: left;
        border-bottom: 1px solid #e1e5e9;
    }
    
    .enhanced-table th {
        background: #f8f9fa;
        font-weight: 600;
        color: #333;
    }
    
    .enhanced-table tr:hover {
        background: #f8f9fa;
    }
    
    /* Chatbot styles */
    .chat-container {
        position: fixed;
        bottom: 20px;
        right: 20px;
        z-index: 9999;
    }
    
    .chat-toggle {
        width: 60px;
        height: 60px;
        border-radius: 50%;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        border: none;
        font-size: 24px;
        cursor: pointer;
        box-shadow: 0 4px 20px rgba(102, 126, 234, 0.4);
        transition: all 0.3s ease;
    }
    
    .chat-toggle:hover {
        transform: scale(1.1);
        box-shadow: 0 6px 25px rgba(102, 126, 234, 0.6);
    }
    
    .chat-window {
        position: absolute;
        bottom: 70px;
        right: 0;
        width: 350px;
        height: 500px;
        background: white;
        border-radius: 15px;
        box-shadow: 0 10px 30px rgba(0,0,0,0.2);
        display: none;
        flex-direction: column;
        overflow: hidden;
    }
    
    .chat-header {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        padding: 1rem;
        display: flex;
        justify-content: space-between;
        align-items: center;
    }
    
    .chat-title {
        font-size: 1.2rem;
        font-weight: 600;
        margin: 0;
    }
    
    .chat-close {
        background: none;
        border: none;
        color: white;
        font-size: 1.5rem;
        cursor: pointer;
    }
    
    .chat-messages {
        flex: 1;
        padding: 1rem;
        overflow-y: auto;
        display: flex;
        flex-direction: column;
        gap: 1rem;
    }
    
    .chat-message {
        max-width: 80%;
        padding: 0.75rem 1rem;
        border-radius: 15px;
        word-wrap: break-word;
    }
    
    .chat-user {
        background: #f0f2f5;
        align-self: flex-end;
        border-bottom-right-radius: 5px;
    }
    
    .chat-bot {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        align-self: flex-start;
        border-bottom-left-radius: 5px;
    }
    
    .chat-input {
        padding: 1rem;
        border-top: 1px solid #e0e0e0;
        display: flex;
    }
    
    .chat-text {
        flex: 1;
        border: 1px solid #e0e0e0;
        border-radius: 20px;
        padding: 0.5rem 1rem;
        margin-right: 0.5rem;
    }
    
    .chat-send {
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
        color: white;
        border: none;
        border-radius: 50%;
        width: 40px;
        height: 40px;
        display: flex;
        align-items: center;
        justify-content: center;
        cursor: pointer;
    }
    
    /* Plan Card Styles */
    .plan-card {
        background: white;
        border-radius: 15px;
        padding: 1.5rem;
        box-shadow: 0 10px 25px rgba(0,0,0,0.1);
        margin-bottom: 1.5rem;
        border: 1px solid rgba(0,0,0,0.05);
        transition: all 0.3s ease;
        position: relative;
        overflow: hidden;
    }
    
    .plan-card.active-plan {
        border: 2px solid #28a745;
    }
    
    .plan-card::before {
        content: '';
        position: absolute;
        top: 0;
        left: 0;
        right: 0;
        height: 4px;
        background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
    }
    
    .plan-card:hover {
        transform: translateY(-5px);
        box-shadow: 0 15px 30px rgba(0,0,0,0.15);
    }
    
    .plan-header {
        display: flex;
        justify-content: space-between;
        align-items: center;
        margin-bottom: 1rem;
    }
    
    .plan-name {
        font-size: 1.5rem;
        font-weight: 600;
        color: #667eea;
        margin: 0;
    }
    
    .plan-price {
        font-size: 1.5rem;
        font-weight: 700;
        color: #764ba2;
        margin: 0;
    }
    
    .plan-description {
        color: #666;
        margin-bottom: 1rem;
    }
    
    .plan-features {
        display: grid;
        grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
        gap: 1rem;
        margin-bottom: 1rem;
    }
    
    .plan-feature {
        text-align: center;
        padding: 1rem;
        background: #f8f9fa;
        border-radius: 10px;
    }
    
    .plan-feature-icon {
        font-size: 1.8rem;
        margin-bottom: 0.5rem;
    }
    
    .plan-feature-name {
        font-weight: 600;
    }
    
    .plan-status {
        display: inline-block;
        padding: 0.25rem 0.75rem;
        border-radius: 20px;
        font-size: 0.8rem;
        font-weight: 600;
    }
    
    /* Fixed Sidebar Styles */
    [data-testid="stSidebar"] {
        min-width: 300px !important;
        max-width: 300px !important;
    }
    
    button[title="View sidebar"] {
        display: none !important;
    }
    
    .css-1lcbmhc.e1fqkh3o4 {
        display: none !important;
    }
    </style>
    """, unsafe_allow_html=True)

# AI Chatbot Functions
def get_chatbot_response(message):
    responses = {
        "hello": "Hello! Welcome to BroadConnect! How can I assist you today?",
        "hi": "Hi there! I'm here to help with any questions about our broadband services.",
        "plans": "We offer 4 main plans: Basic (50 Mbps, $29.99), Standard (200 Mbps, $49.99), Premium (500 Mbps, $79.99), and Ultra (1000 Mbps, $99.99). Which one interests you?",
        "pricing": "Our plans start from $29.99/month for Basic up to $99.99/month for Ultra. All plans include reliable connection and 24/7 support.",
        "speed": "We offer speeds from 50 Mbps up to 1 Gbps depending on your plan. What speed do you need?",
        "support": "Our support team is available 24/7. You can raise a ticket through your dashboard or contact us directly.",
        "installation": "Installation is typically completed within 2-3 business days. Our technicians will coordinate with you for the best time.",
        "billing": "Billing is monthly in advance. You can view and manage your billing through your dashboard.",
        "upgrade": "You can upgrade your plan anytime through your dashboard. The change takes effect immediately.",
        "downgrade": "Downgrades are processed at the end of your current billing cycle to ensure you get full value.",
        "data": "Most of our plans come with generous data allowances. Our Ultra plan includes unlimited data.",
        "coverage": "We provide coverage in most metropolitan areas. Enter your address in our coverage checker.",
        "contract": "We offer both contract and no-contract options. No-contract plans have slightly higher monthly rates.",
        "equipment": "We provide a modern router/modem combo with all plans. Installation includes setup and configuration.",
        "outage": "If you're experiencing an outage, please check our status page or raise a support ticket for assistance.",
        "cancel": "You can cancel your service anytime. Contract customers may be subject to early termination fees.",
        "payment": "We accept all major credit cards, bank transfers, and automatic payments for your convenience.",
        "thank": "You're welcome! Is there anything else I can help you with today?",
        "bye": "Thank you for choosing BroadConnect! Have a great day!"
    }
    
    message_lower = message.lower()
    
    for key in responses:
        if key in message_lower:
            return responses[key]
    
    return "I'm sorry, I didn't understand that. Could you please rephrase your question? I can help with plans, pricing, installation, billing, and technical support."

# AI Prediction Functions
def predict_churn_risk(user_data):
    # Simulate churn prediction based on user behavior patterns
    factors = []
    
    # Days since last login (simulated)
    days_inactive = random.randint(0, 30)
    factors.append(days_inactive * 0.02)
    
    # Ticket frequency (simulated)
    ticket_count = len(list(db.tickets.find({"user_id": user_data.get("_id", ObjectId())})))
    factors.append(ticket_count * 0.1)
    
    # Plan satisfaction (simulated based on plan price)
    current_plan = get_user_current_plan(user_data.get("_id"))
    if current_plan:
        if current_plan['price'] < 40:
            factors.append(0.3)  # Higher churn for basic plans
        else:
            factors.append(0.1)
    
    # Random component for demo
    factors.append(random.uniform(0, 0.4))
    
    risk_score = min(sum(factors), 1.0)
    return risk_score

def get_plan_recommendations(user_data):
    # AI-based plan recommendation
    plans_cursor = db.plans.find({"active": True})
    plans = list(plans_cursor)  # Convert cursor to list
    if not plans:
        return []
    
    # Simulate user preference scoring
    user_id = user_data.get("_id")
    current_plan = get_user_current_plan(user_id)
    
    scored_plans = []
    for plan in plans:
        score = 0
        
        # Price preference (simulated)
        if current_plan:
            price_diff = abs(plan['price'] - current_plan['price'])
            if price_diff < 20:
                score += 0.3
        else:
            if plan['price'] < 50:
                score += 0.3
        
        # Speed preference (simulated)
        if plan['speed'] >= 200:
            score += 0.3
        
        # Feature matching (simulated)
        if 'Streaming' in str(plan.get('features', [])):
            score += 0.2
        
        # Random component
        score += random.uniform(0, 0.2)
        
        scored_plans.append((plan, score))
    
    # Sort by score and return top 3
    scored_plans.sort(key=lambda x: x[1], reverse=True)
    return [plan for plan, score in scored_plans[:3]]

def get_user_current_plan(user_id):
    # In a real app, this would fetch from subscriptions table
    # For demo, we'll simulate a current plan
    plans_cursor = db.plans.find({"active": True})
    plans = list(plans_cursor)  # Convert cursor to list
    if plans:
        return random.choice(plans)
    return None

# Render Chatbot
def render_chatbot():
    # Initialize chat messages in session state
    if 'chat_messages' not in st.session_state:
        st.session_state.chat_messages = []
    
    # Initialize chat visibility
    if 'chat_visible' not in st.session_state:
        st.session_state.chat_visible = False
    
    # Chatbot container
    if st.session_state.chat_visible:
        with st.expander("💬 Chat with BroadConnect Assistant", expanded=True):
            # Display chat messages
            for msg in st.session_state.chat_messages:
                if msg['role'] == 'user':
                    st.markdown(f"<div style='text-align: right; margin: 10px 0;'><span style='background-color: #e6f7ff; padding: 8px 12px; border-radius: 18px; display: inline-block; max-width: 70%;'>{msg['content']}</span></div>", unsafe_allow_html=True)
                else:
                    st.markdown(f"<div style='text-align: left; margin: 10px 0;'><span style='background-color: #f0f0f0; padding: 8px 12px; border-radius: 18px; display: inline-block; max-width: 70%;'>{msg['content']}</span></div>", unsafe_allow_html=True)
            
            # Input form
            with st.form("chat_form", clear_on_submit=True):
                user_input = st.text_input("Type your message here...", key="chat_input")
                submit_button = st.form_submit_button("Send")
                
                if submit_button and user_input:
                    # Add user message to chat
                    st.session_state.chat_messages.append({"role": "user", "content": user_input})
                    
                    # Get bot response
                    bot_response = get_chatbot_response(user_input)
                    st.session_state.chat_messages.append({"role": "bot", "content": bot_response})
                    
                    # Rerun to update the chat
                    st.rerun()
    else:
        # Chat toggle button
        if st.button("💬 Chat with Assistant", key="chat_toggle"):
            st.session_state.chat_visible = True
            st.rerun()

# Render Admin Sidebar
def render_admin_sidebar(user):
    with st.sidebar:
        st.markdown(f"""
        <div class="enhanced-sidebar">
            <div class="sidebar-header">
                <div class="sidebar-avatar">
                    {user["full_name"][0]}
                </div>
                <h3 class="sidebar-name">{user["full_name"]}</h3>
                <p class="sidebar-role">Administrator</p>
            </div>
        </div>
        """, unsafe_allow_html=True)
        
        st.markdown("---")  # Add a separator
        
        # Dashboard button
        if st.button("📊 Dashboard", key="admin_dashboard", use_container_width=True):
            navigate_to("dashboard")
        
        # User Management button
        if st.button("👥 User Management", key="admin_user_management", use_container_width=True):
            navigate_to("user_management")
        
        # Plan Management button
        if st.button("📋 Plan Management", key="admin_plan_management", use_container_width=True):
            navigate_to("plan_management")
        
        # Ticket Management button
        if st.button("🎫 Ticket Management", key="admin_ticket_management", use_container_width=True):
            navigate_to("ticket_management")
        
        # Analytics button
        if st.button("📈 Analytics", key="admin_analytics", use_container_width=True):
            navigate_to("analytics")
        
        # System Config button
        if st.button("⚙️ System Config", key="admin_system_config", use_container_width=True):
            navigate_to("system_config")
        
        st.markdown("---")  # Add a separator
        
        # Logout button
        if st.button("Logout", use_container_width=True):
            st.session_state.user = None
            st.session_state.token = None
            navigate_to("home")

# Render User Sidebar
def render_user_sidebar(user):
    with st.sidebar:
        st.markdown(f"""
        <div class="enhanced-sidebar">
            <div class="sidebar-header">
                <div class="sidebar-avatar">
                    {user["full_name"][0]}
                </div>
                <h3 class="sidebar-name">{user["full_name"]}</h3>
                <p class="sidebar-role">Customer</p>
            </div>
        </div>
        """, unsafe_allow_html=True)
        
        st.markdown("---")  # Add a separator
        
        # Dashboard button
        if st.button("🏠 Dashboard", key="user_dashboard", use_container_width=True):
            navigate_to("dashboard")
        
        # Browse Plans button
        if st.button("📋 Browse Plans", key="user_browse_plans", use_container_width=True):
            navigate_to("browse_plans")
        
        # Manage Plans button
        if st.button("🔄 Manage Plans", key="user_manage_plans", use_container_width=True):
            navigate_to("manage_plans")
        
        # My Tickets button
        if st.button("🎫 My Tickets", key="user_my_tickets", use_container_width=True):
            navigate_to("my_tickets")
        
        # Usage Analytics button
        if st.button("📊 Usage Analytics", key="user_analytics", use_container_width=True):
            navigate_to("user_analytics")
        
        st.markdown("---")  # Add a separator
        
        # Logout button
        if st.button("Logout", use_container_width=True):
            st.session_state.user = None
            st.session_state.token = None
            navigate_to("home")

# Simple plan display function
def display_plan_simple(plan, is_recommended=False, is_current=False):
    with st.container():
        st.markdown("---")
        if is_recommended:
            st.markdown("### 🎯 Recommended for You")
        elif is_current:
            st.markdown("### Your Current Plan")
        else:
            st.markdown(f"### {plan['name']}")
        
        col1, col2 = st.columns([3, 1])
        with col1:
            st.markdown(f"**Description:** {plan['description']}")
            st.markdown(f"**Speed:** {plan['speed']} Mbps")
            st.markdown(f"**Data Limit:** {plan['data_limit']}")
            st.markdown(f"**Features:** {', '.join(plan.get('features', []))}")
            st.markdown(f"**Status:** {'Active' if plan.get('active', True) else 'Inactive'}")
        with col2:
            st.markdown(f"## ${plan['price']}/mo")
            if is_current:
                st.success("Current Plan")
            elif is_recommended:
                st.button("Select This Plan", key=f"select_recommended_{plan['_id']}", type="primary")
            else:
                st.button("Select Plan", key=f"select_{plan['_id']}", type="primary")

# Enhanced Page Functions
def show_home_page():
    st.markdown("""
    <div class="hero-container">
        <div>
            <h1 class="hero-title">BroadConnect</h1>
            <h2 class="hero-subtitle">Lightning-Fast Internet for Everyone</h2>
            <p style="font-size: 1.1rem; margin-bottom: 3rem; opacity: 0.8;">
                Experience the future of connectivity with our premium fiber broadband services.
            </p>
        </div>
    </div>
    """, unsafe_allow_html=True)
    
    # Navigation buttons
    col1, col2, col3 = st.columns([1,1,1])
    with col1:
        if st.button("Get Started Today", key="get_started", use_container_width=True):
            navigate_to("signup")
    
    with col2:
        if st.button("Sign In", key="signin_btn", use_container_width=True):
            navigate_to("signin")
    
    with col3:
        if st.button("View Plans", key="view_plans", use_container_width=True):
            navigate_to("browse_plans")
    
    # Features section
    st.markdown("<br><br>", unsafe_allow_html=True)
    st.markdown("## Why Choose BroadConnect?")
    
    col1, col2, col3, col4 = st.columns(4)
    
    features = [
        ("⚡", "Ultra-Fast Speeds", "Up to 1 Gbps download speeds for seamless streaming and gaming."),
        ("🌐", "Unlimited Data", "No data caps, no throttling. Use as much internet as you need."),
        ("🛡", "Reliable Connection", "99.9% uptime guarantee with redundant network infrastructure."),
        ("🎧", "24/7 Support", "Round-the-clock technical support from our expert team.")
    ]
    
    for i, (icon, title, desc) in enumerate(features):
        with [col1, col2, col3, col4][i]:
            st.markdown(f"""
            <div class="enhanced-card fade-in" style="text-align: center;">
                <div style="font-size: 3rem; margin-bottom: 1rem;">{icon}</div>
                <h3>{title}</h3>
                <p>{desc}</p>
            </div>
            """, unsafe_allow_html=True)
    
    # Add chatbot for homepage visitors
    render_chatbot()

def show_signin_page():
    col1, col2, col3 = st.columns([1,2,1])
    with col1:
        if st.button("← Back to Home"):
            navigate_to("home")
    
    col1, col2, col3 = st.columns([1,2,1])
    with col2:
        st.markdown("""
        <div class="auth-container">
            <h1 class="auth-title">Welcome Back</h1>
            <p class="auth-subtitle">Sign in to your BroadConnect account</p>
        </div>
        """, unsafe_allow_html=True)
        
        with st.form("signin_form"):
            username = st.text_input("Username or Email", placeholder="Enter your username or email")
            password = st.text_input("Password", type="password", placeholder="Enter your password")
            
            col_btn1, col_btn2 = st.columns([1,1])
            with col_btn1:
                submit_signin = st.form_submit_button("Sign In", use_container_width=True, type="primary")
            with col_btn2:
                forgot_btn = st.form_submit_button("Forgot Password?", use_container_width=True)
            
            if submit_signin:
                if not username or not password:
                    st.markdown('<div class="error-alert">Please fill in all fields</div>', unsafe_allow_html=True)
                else:
                    user = db.users.find_one({"$or": [{"username": username}, {"email": username}]})
                    if user and verify_password(password, user["password_hash"]):
                        st.session_state.user = user
                        st.session_state.token = create_jwt_token(user["username"], user["role"])
                        st.markdown('<div class="success-alert">Welcome back!</div>', unsafe_allow_html=True)
                        navigate_to("dashboard")
                    else:
                        st.markdown('<div class="error-alert">Invalid credentials</div>', unsafe_allow_html=True)
            
            if forgot_btn:
                navigate_to("forgot_password")
        
        st.markdown("---")
        if st.button("Create New Account", use_container_width=True):
            navigate_to("signup")

def show_signup_page():
    col1, col2, col3 = st.columns([1,2,1])
    with col1:
        if st.button("← Back to Home"):
            navigate_to("home")
    
    col1, col2, col3 = st.columns([1,2,1])
    with col2:
        st.markdown("""
        <div class="auth-container">
            <h1 class="auth-title">Join BroadConnect</h1>
            <p class="auth-subtitle">Create your account and get connected today</p>
        </div>
        """, unsafe_allow_html=True)
        
        with st.form("signup_form"):
            full_name = st.text_input("Full Name", placeholder="Enter your full name")
            username = st.text_input("Username", placeholder="Choose a unique username")
            email = st.text_input("Email Address", placeholder="your.email@example.com")
            password = st.text_input("Password", type="password", placeholder="Create a strong password")
            confirm_password = st.text_input("Confirm Password", type="password", placeholder="Confirm your password")
            
            agree_terms = st.checkbox("I agree to the Terms of Service and Privacy Policy")
            
            submit_signup = st.form_submit_button("Create Account", use_container_width=True, type="primary")
            
            if submit_signup:
                if not all([full_name, username, email, password, confirm_password]):
                    st.markdown('<div class="error-alert">Please fill in all required fields</div>', unsafe_allow_html=True)
                elif password != confirm_password:
                    st.markdown('<div class="error-alert">Passwords do not match</div>', unsafe_allow_html=True)
                elif len(password) < 6:
                    st.markdown('<div class="error-alert">Password must be at least 6 characters long</div>', unsafe_allow_html=True)
                elif not validate_email(email):
                    st.markdown('<div class="error-alert">Invalid email format</div>', unsafe_allow_html=True)
                elif not agree_terms:
                    st.markdown('<div class="error-alert">Please accept the Terms of Service</div>', unsafe_allow_html=True)
                else:
                    # Check if user exists
                    if db.users.find_one({"$or": [{"username": username}, {"email": email}]}):
                        st.markdown('<div class="error-alert">Username or email already exists</div>', unsafe_allow_html=True)
                    else:
                        # Create user
                        db.users.insert_one({
                            "username": username,
                            "full_name": full_name,
                            "email": email,
                            "password_hash": hash_password(password),
                            "role": "user",
                            "active": True,
                            "created_at": datetime.utcnow()
                        })
                        st.markdown('<div class="success-alert">Account created successfully! Please sign in.</div>', unsafe_allow_html=True)
                        st.balloons()
                        navigate_to("signin")
        
        st.markdown("---")
        if st.button("Sign In Instead", use_container_width=True):
            navigate_to("signin")

def show_forgot_password_page():
    col1, col2, col3 = st.columns([1,2,1])
    with col1:
        if st.button("← Back to Sign In"):
            navigate_to("signin")
    
    col1, col2, col3 = st.columns([1,2,1])
    with col2:
        st.markdown("""
        <div class="auth-container">
            <div style="text-align: center; font-size: 4rem; margin-bottom: 1rem;">🔐</div>
            <h1 class="auth-title">Forgot Password?</h1>
            <p class="auth-subtitle">No worries! We'll send you a reset link</p>
        </div>
        """, unsafe_allow_html=True)
        
        with st.form("forgot_password_form"):
            st.markdown('<div class="info-alert">Enter your username or email address below. We\'ll send you a link to reset your password.</div>', unsafe_allow_html=True)
            
            username_or_email = st.text_input("Username or Email", placeholder="Enter your username or email address")
            
            submit_reset = st.form_submit_button("Send Reset Link", use_container_width=True, type="primary")
            
            if submit_reset:
                if not username_or_email:
                    st.markdown('<div class="error-alert">Please enter your username or email address</div>', unsafe_allow_html=True)
                else:
                    user = db.users.find_one({"$or": [{"username": username_or_email}, {"email": username_or_email}]})
                    if not user:
                        st.markdown('<div class="error-alert">User not found</div>', unsafe_allow_html=True)
                    elif not user.get("email"):
                        st.markdown('<div class="error-alert">User has no email address registered</div>', unsafe_allow_html=True)
                    else:
                        # Clean up old tokens
                        db.password_resets.delete_many({"username": user["username"]})
                        
                        # Create reset token
                        now = datetime.now(timezone.utc)
                        token_payload = {
                            "sub": user["username"],
                            "type": "password_reset",
                            "iat": int(now.timestamp()),
                            "exp": int((now + timedelta(hours=2)).timestamp())
                        }
                        
                        reset_token = jwt.encode(token_payload, APP_SECRET, algorithm='HS256')
                        
                        # Store token
                        db.password_resets.insert_one({
                            "username": user["username"],
                            "token": reset_token,
                            "created_at": now,
                            "used": False
                        })
                        
                        reset_link = f"{RESET_BASE_URL}?page=reset_password&reset_token={reset_token}"
                        
                        # Send email
                        success, message = send_reset_email(user["email"], reset_link, user["full_name"])
                        
                        if success:
                            st.markdown('<div class="success-alert">Password reset email sent! Check your inbox.</div>', unsafe_allow_html=True)
                        else:
                            st.markdown(f'<div class="error-alert">Failed to send email: {message}</div>', unsafe_allow_html=True)
        
        st.markdown("---")
        col_a, col_b = st.columns(2)
        with col_a:
            if st.button("Sign In", use_container_width=True):
                navigate_to("signin")
        with col_b:
            if st.button("Create Account", use_container_width=True):
                navigate_to("signup")

def show_reset_password_page():
    col1, col2, col3 = st.columns([1,2,1])
    with col1:
        if st.button("← Back to Sign In"):
            # Clear reset token and navigate to signin
            st.session_state.reset_token = None
            navigate_to("signin")
    
    # Get token from URL first, then fallback to session state
    query_params = st.query_params
    reset_token = query_params.get("reset_token", st.session_state.get("reset_token", ""))
    
    if not reset_token:
        st.markdown('<div class="error-alert">No reset token found. Please use the link from your email.</div>', unsafe_allow_html=True)
        col1, col2, col3 = st.columns([1,2,1])
        with col2:
            if st.button("Request New Reset", use_container_width=True):
                navigate_to("forgot_password")
    else:
        if "reset_token" in query_params:
            st.session_state.reset_token = reset_token
        
        col1, col2, col3 = st.columns([1,2,1])
        with col2:
            st.markdown("""
            <div class="auth-container">
                <div style="text-align: center; font-size: 4rem; margin-bottom: 1rem;">🔒</div>
                <h1 class="auth-title">Reset Password</h1>
                <p class="auth-subtitle">Choose a new secure password</p>
            </div>
            """, unsafe_allow_html=True)
            
            with st.form("reset_password_form"):
                st.markdown('<div class="info-alert">Please enter your new password below. Make sure it\'s secure and easy to remember.</div>', unsafe_allow_html=True)
                
                new_password = st.text_input("New Password", type="password", placeholder="Enter your new password")
                confirm_new_password = st.text_input("Confirm New Password", type="password", placeholder="Confirm your new password")
                
                submit_reset = st.form_submit_button("Reset Password", use_container_width=True, type="primary")
                
                if submit_reset:
                    if not new_password or not confirm_new_password:
                        st.markdown('<div class="error-alert">Please enter both password fields</div>', unsafe_allow_html=True)
                    elif new_password != confirm_new_password:
                        st.markdown('<div class="error-alert">Passwords do not match</div>', unsafe_allow_html=True)
                    elif len(new_password) < 6:
                        st.markdown('<div class="error-alert">Password must be at least 6 characters long</div>', unsafe_allow_html=True)
                    else:
                        try:
                            # Decode token
                            payload = jwt.decode(reset_token, APP_SECRET, algorithms=['HS256'])
                            username = payload.get("sub")
                            
                            # Check if token exists and hasn't been used
                            reset_record = db.password_resets.find_one({
                                "username": username,
                                "token": reset_token,
                                "used": {"$ne": True}
                            })
                            
                            if not reset_record:
                                st.markdown('<div class="error-alert">Reset link not found or already used</div>', unsafe_allow_html=True)
                            else:
                                # Update password
                                db.users.update_one(
                                    {"username": username},
                                    {"$set": {"password_hash": hash_password(new_password)}}
                                )
                                
                                # Mark token as used
                                db.password_resets.update_one(
                                    {"_id": reset_record["_id"]},
                                    {"$set": {"used": True, "used_at": datetime.now(timezone.utc)}}
                                )
                                
                                st.markdown('<div class="success-alert">Password reset successfully!</div>', unsafe_allow_html=True)
                                st.balloons()
                                st.session_state.reset_token = None
                                navigate_to("signin")
                        
                        except jwt.ExpiredSignatureError:
                            st.markdown('<div class="error-alert">Reset link has expired. Please request a new one.</div>', unsafe_allow_html=True)
                        except jwt.InvalidTokenError:
                            st.markdown('<div class="error-alert">Invalid reset link</div>', unsafe_allow_html=True)
                        except Exception as e:
                            st.markdown(f'<div class="error-alert">Password reset failed: {str(e)}</div>', unsafe_allow_html=True)
            
            st.markdown("---")
            if st.button("Cancel Reset", use_container_width=True):
                st.session_state.reset_token = None
                navigate_to("signin")

# Enhanced Admin Dashboard Functions
def show_admin_dashboard():
    if 'user' not in st.session_state or not st.session_state.user or st.session_state.user['role'] != 'admin':
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_admin_sidebar(user)
    
    st.title("Admin Dashboard")
    st.markdown('<div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">You are logged in as Administrator with full system access.</div>', unsafe_allow_html=True)
    
    # Enhanced Stats Cards
    col1, col2, col3, col4 = st.columns(4)
    
    total_users = db.users.count_documents({"role": "user"})
    active_plans = db.plans.count_documents({"active": True})
    open_tickets = db.tickets.count_documents({"status": "Open"})
    revenue = active_plans * 49.99
    
    stats = [
        (col1, "users", "👥", "Total Users", total_users),
        (col2, "plans", "📋", "Active Plans", active_plans),
        (col3, "tickets", "🎫", "Open Tickets", open_tickets),
        (col4, "revenue", "💰", "Monthly Revenue", f"${revenue:,.2f}")
    ]
    
    for col, card_type, icon, label, value in stats:
        with col:
            st.markdown(f"""
            <div class="stats-card {card_type} fade-in">
                <div class="stats-icon">{icon}</div>
                <h2 class="stats-number">{value}</h2>
                <p class="stats-label">{label}</p>
            </div>
            """, unsafe_allow_html=True)
    
    # Quick Actions
    st.markdown("## Quick Actions")
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        if st.button("👥 Manage Users", use_container_width=True):
            navigate_to("user_management")
    with col2:
        if st.button("📋 Manage Plans", use_container_width=True):
            navigate_to("plan_management")
    with col3:
        if st.button("🎫 Handle Tickets", use_container_width=True):
            navigate_to("ticket_management")
    with col4:
        if st.button("📈 View Analytics", use_container_width=True):
            navigate_to("analytics")
    
    # Recent Activity
    st.markdown("## Recent Activity")
    
    tab1, tab2, tab3 = st.tabs(["New Users", "Recent Tickets", "System Stats"])
    
    with tab1:
        recent_users = list(db.users.find({"role": "user"}, sort=[("created_at", -1)], limit=5))
        if recent_users:
            for user in recent_users:
                st.markdown(f"""
                <div class="enhanced-card">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <div>
                            <h4 style="margin: 0;">{user["full_name"]}</h4>
                            <p style="margin: 0; color: #666;">@{user["username"]} • {user["email"]}</p>
                        </div>
                        <div>
                            <span class="status-badge status-{'active' if user['active'] else 'inactive'}">
                                {'Active' if user['active'] else 'Inactive'}
                            </span>
                            <p style="margin: 0; font-size: 0.9rem; color: #888;">
                                {user["created_at"].strftime("%Y-%m-%d %H:%M")}
                            </p>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("No recent users found")
    
    with tab2:
        recent_tickets = list(db.tickets.find({}, sort=[("created_at", -1)], limit=5))
        if recent_tickets:
            for ticket in recent_tickets:
                user = db.users.find_one({"_id": ticket["user_id"]})
                st.markdown(f"""
                <div class="enhanced-card">
                    <div style="display: flex; justify-content: space-between; align-items: center;">
                        <div style="flex: 1;">
                            <h4 style="margin: 0;">{ticket["subject"]}</h4>
                            <p style="margin: 0; color: #666;">By: {user["username"] if user else "Unknown"}</p>
                            <p style="margin: 0.5rem 0; font-size: 0.9rem;">{ticket["description"][:100]}...</p>
                        </div>
                        <div style="text-align: right;">
                            <span class="status-badge status-{ticket['status'].lower().replace(' ', '-')}">{ticket["status"]}</span>
                            <span class="status-badge priority-{ticket['priority'].lower()}">{ticket["priority"]}</span>
                            <p style="margin: 0; font-size: 0.9rem; color: #888;">
                                {ticket["created_at"].strftime("%Y-%m-%d %H:%M")}
                            </p>
                        </div>
                    </div>
                </div>
                """, unsafe_allow_html=True)
        else:
            st.info("No recent tickets found")
    
    with tab3:
        # System performance metrics
        col1, col2 = st.columns(2)
        
        with col1:
            # User growth chart
            users_by_month = {}
            all_users = list(db.users.find({"role": "user"}))
            
            for user in all_users:
                month = user["created_at"].strftime("%Y-%m")
                users_by_month[month] = users_by_month.get(month, 0) + 1
            
            if users_by_month:
                months = sorted(users_by_month.keys())
                counts = [users_by_month[month] for month in months]
                
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=months,
                    y=counts,
                    mode='lines+markers',
                    name='New Users',
                    line=dict(color='#667eea', width=3),
                    marker=dict(size=8)
                ))
                
                fig.update_layout(
                    title='User Registration Trend',
                    xaxis_title='Month',
                    yaxis_title='New Users',
                    height=400
                )
                
                st.plotly_chart(fig, use_container_width=True)
        
        with col2:
            # Ticket status pie chart
            ticket_status = {}
            all_tickets = list(db.tickets.find({}))
            
            for ticket in all_tickets:
                status = ticket["status"]
                ticket_status[status] = ticket_status.get(status, 0) + 1
            
            if ticket_status:
                fig = go.Figure(data=[go.Pie(
                    labels=list(ticket_status.keys()),
                    values=list(ticket_status.values()),
                    hole=0.3,
                    marker_colors=['#667eea', '#764ba2', '#f093fb', '#f5576c']
                )])
                
                fig.update_layout(
                    title='Ticket Status Distribution',
                    height=400
                )
                
                st.plotly_chart(fig, use_container_width=True)
    
    render_chatbot()

def show_user_management():
    if 'user' not in st.session_state or not st.session_state.user or st.session_state.user['role'] != 'admin':
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_admin_sidebar(user)
    
    st.title("User Management")
    st.markdown('<div style="background: #e3f2fd; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Manage all users registered with BroadConnect.</div>', unsafe_allow_html=True)
    
    # Add new user button
    if st.button("➕ Add New User", key="add_new_user", use_container_width=True):
        st.session_state.show_add_user_form = True
    
    # Add new user form
    if st.session_state.get('show_add_user_form', False):
        with st.form("add_user_form"):
            st.markdown("### Add New User")
            col1, col2 = st.columns(2)
            with col1:
                new_username = st.text_input("Username", key="new_username")
                new_full_name = st.text_input("Full Name", key="new_full_name")
            with col2:
                new_email = st.text_input("Email", key="new_email")
                new_password = st.text_input("Password", type="password", key="new_password")
            
            col1, col2 = st.columns(2)
            with col1:
                new_role = st.selectbox("Role", ["user", "admin"], key="new_role")
            with col2:
                new_active = st.checkbox("Active", value=True, key="new_active")
            
            col1, col2 = st.columns(2)
            with col1:
                submit_add = st.form_submit_button("Create User", type="primary")
            with col2:
                cancel_add = st.form_submit_button("Cancel")
            
            if submit_add:
                if not all([new_username, new_full_name, new_email, new_password]):
                    st.error("All fields are required")
                elif db.users.find_one({"$or": [{"username": new_username}, {"email": new_email}]}):
                    st.error("Username or email already exists")
                else:
                    user_data = {
                        "username": new_username,
                        "full_name": new_full_name,
                        "email": new_email,
                        "password_hash": hash_password(new_password),
                        "role": new_role,
                        "active": new_active,
                        "created_at": datetime.utcnow()
                    }
                    db.users.insert_one(user_data)
                    st.success("User created successfully")
                    st.session_state.show_add_user_form = False
                    st.rerun()
            
            if cancel_add:
                st.session_state.show_add_user_form = False
                st.rerun()
    
    # Search and filter
    col1, col2, col3 = st.columns([2,1,1])
    with col1:
        search_term = st.text_input("Search users", placeholder="Search by name, username, or email")
    with col2:
        filter_status = st.selectbox("Filter by status", ["All", "Active", "Inactive"])
    with col3:
        filter_role = st.selectbox("Filter by role", ["All", "user", "admin"])
    
    # Fetch users with filters
    query = {}
    if filter_status != "All":
        query["active"] = filter_status == "Active"
    if filter_role != "All":
        query["role"] = filter_role
    
    users_cursor = db.users.find(query)
    users = list(users_cursor)  # Convert cursor to list to fix len() issue
    
    # Filter by search term
    if search_term:
        users = [u for u in users if search_term.lower() in u['full_name'].lower() or 
                search_term.lower() in u['username'].lower() or 
                search_term.lower() in u['email'].lower()]
    
    st.markdown(f"**Total Users Found: {len(users)}**")
    
    # User table
    if users:
        # Pagination
        users_per_page = 10
        total_pages = (len(users) - 1) // users_per_page + 1
        
        if 'user_page' not in st.session_state:
            st.session_state.user_page = 1
        
        col1, col2, col3 = st.columns([1,2,1])
        with col1:
            if st.button("← Previous", disabled=st.session_state.user_page == 1):
                st.session_state.user_page -= 1
                st.rerun()
        with col2:
            st.markdown(f"<div style='text-align: center;'>Page {st.session_state.user_page} of {total_pages}</div>", unsafe_allow_html=True)
        with col3:
            if st.button("Next →", disabled=st.session_state.user_page == total_pages):
                st.session_state.user_page += 1
                st.rerun()
        
        # Display users for current page
        start_idx = (st.session_state.user_page - 1) * users_per_page
        end_idx = start_idx + users_per_page
        page_users = users[start_idx:end_idx]
        
        for user_data in page_users:
            with st.expander(f"{user_data['full_name']} (@{user_data['username']})"):
                col1, col2 = st.columns([2,1])
                
                with col1:
                    st.markdown(f"""
                    **Email:** {user_data['email']}  
                    **Status:** {'Active' if user_data['active'] else 'Inactive'}  
                    **Role:** {user_data['role'].title()}  
                    **Joined:** {user_data['created_at'].strftime('%Y-%m-%d %H:%M')}
                    """)
                    
                    # User's tickets
                    user_tickets = list(db.tickets.find({"user_id": user_data["_id"]}))
                    st.markdown(f"**Total Tickets:** {len(user_tickets)}")
                
                with col2:
                    # Action buttons
                    if st.button(f"{'Deactivate' if user_data['active'] else 'Activate'}", 
                               key=f"toggle_{user_data['_id']}"):
                        db.users.update_one(
                            {"_id": user_data["_id"]},
                            {"$set": {"active": not user_data["active"]}}
                        )
                        st.success(f"User {'deactivated' if user_data['active'] else 'activated'}")
                        st.rerun()
                    
                    if st.button("Reset Password", key=f"reset_{user_data['_id']}"):
                        new_password = "temp123"
                        db.users.update_one(
                            {"_id": user_data["_id"]},
                            {"$set": {"password_hash": hash_password(new_password)}}
                        )
                        st.success(f"Password reset to: {new_password}")
                    
                    if user_data['role'] != 'admin' and st.button("Delete User", key=f"delete_{user_data['_id']}"):
                        if st.session_state.get(f'confirm_delete_{user_data["_id"]}'):
                            db.users.delete_one({"_id": user_data["_id"]})
                            st.success("User deleted")
                            st.rerun()
                        else:
                            st.session_state[f'confirm_delete_{user_data["_id"]}'] = True
                            st.warning("Click again to confirm deletion")
    else:
        st.info("No users found matching the criteria")
    
    render_chatbot()

def show_plan_management():
    if 'user' not in st.session_state or not st.session_state.user or st.session_state.user['role'] != 'admin':
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_admin_sidebar(user)
    
    st.title("Plan Management")
    st.markdown('<div style="background: #e8f5e8; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Manage all broadband plans offered by BroadConnect.</div>', unsafe_allow_html=True)
    
    # Tabs for different operations
    tab1, tab2, tab3 = st.tabs(["View Plans", "Add Plan", "Edit Plan"])
    
    # View Plans Tab
    with tab1:
        plans_cursor = db.plans.find({})
        plans = list(plans_cursor)  # Convert cursor to list
        
        if plans:
            col1, col2 = st.columns([3,1])
            with col2:
                show_inactive = st.checkbox("Show inactive plans")
            
            display_plans = [p for p in plans if show_inactive or p.get('active', True)]
            
            for plan in display_plans:
                st.markdown(f"""
                <div class="plan-card {'active-plan' if plan.get('active', True) else ''}">
                    <div class="plan-header">
                        <h3 class="plan-name">{plan["name"]}</h3><br>
                        <div>
                            <h3 class="plan-price">${plan["price"]}/mo</h3>
                            <span class="plan-status status-{'active' if plan.get('active', True) else 'inactive'}">
                                {'Active' if plan.get('active', True) else 'Inactive'}
                            </span>
                        </div>
                        
                """, unsafe_allow_html=True)
                
                col1, col2, col3 = st.columns([1,1,1])
                with col1:
                    if st.button(f"Edit {plan['name']}", key=f"edit_{plan['_id']}"):
                        st.session_state.edit_plan_id = str(plan['_id'])
                        st.rerun()
                
                with col2:
                    toggle_text = "Deactivate" if plan.get('active', True) else "Activate"
                    if st.button(f"{toggle_text} {plan['name']}", key=f"toggle_{plan['_id']}"):
                        db.plans.update_one(
                            {"_id": plan['_id']},
                            {"$set": {"active": not plan.get('active', True)}}
                        )
                        st.success(f"Plan {toggle_text.lower()}d")
                        st.rerun()
                
                with col3:
                    if st.button(f"Delete {plan['name']}", key=f"delete_{plan['_id']}", type="secondary"):
                        if st.session_state.get(f'confirm_delete_{plan["_id"]}'):
                            db.plans.delete_one({"_id": plan['_id']})
                            st.success(f"{plan['name']} deleted")
                            st.rerun()
                        else:
                            st.session_state[f'confirm_delete_{plan["_id"]}'] = True
                            st.warning("Click again to confirm deletion")
        else:
            st.info("No plans found")
    
    # Add Plan Tab
    with tab2:
        with st.form("add_plan_form"):
            st.markdown("### Add New Plan")
            
            col1, col2 = st.columns(2)
            with col1:
                name = st.text_input("Plan Name", placeholder="Enter plan name")
                speed = st.number_input("Speed (Mbps)", min_value=1, value=50)
                data_limit = st.text_input("Data Limit", placeholder="e.g., 100 GB or Unlimited")
            
            with col2:
                price = st.number_input("Price ($)", min_value=0.0, value=29.99, step=0.01)
                active = st.checkbox("Active", value=True)
            
            description = st.text_area("Description", placeholder="Enter plan description")
            features = st.text_area("Features", placeholder="Enter features (one per line)", help="Enter each feature on a new line")
            
            submit = st.form_submit_button("Add Plan", type="primary")
            
            if submit:
                if not all([name, description, data_limit]):
                    st.error("Please fill in all required fields")
                else:
                    feature_list = [f.strip() for f in features.split('\n') if f.strip()]
                    
                    plan_data = {
                        "name": name,
                        "description": description,
                        "speed": speed,
                        "data_limit": data_limit,
                        "price": price,
                        "features": feature_list,
                        "active": active,
                        "created_at": datetime.utcnow()
                    }
                    
                    db.plans.insert_one(plan_data)
                    st.success(f"{name} has been added successfully")
                    st.rerun()
    
    # Edit Plan Tab
    with tab3:
        if 'edit_plan_id' in st.session_state and st.session_state.edit_plan_id:
            plan = db.plans.find_one({"_id": ObjectId(st.session_state.edit_plan_id)})
            
            if plan:
                with st.form("edit_plan_form"):
                    st.markdown(f"### Edit {plan['name']}")
                    
                    col1, col2 = st.columns(2)
                    with col1:
                        name = st.text_input("Plan Name", value=plan["name"])
                        speed = st.number_input("Speed (Mbps)", min_value=1, value=plan["speed"])
                        data_limit = st.text_input("Data Limit", value=plan["data_limit"])
                    
                    with col2:
                        price = st.number_input("Price ($)", min_value=0.0, value=plan["price"], step=0.01)
                        active = st.checkbox("Active", value=plan.get("active", True))
                    
                    description = st.text_area("Description", value=plan["description"])
                    features = st.text_area("Features", value='\n'.join(plan.get("features", [])), help="Enter each feature on a new line")
                    
                    col1, col2 = st.columns(2)
                    with col1:
                        submit = st.form_submit_button("Update Plan", type="primary")
                    with col2:
                        cancel = st.form_submit_button("Cancel")
                    
                    if submit:
                        if not all([name, description, data_limit]):
                            st.error("Please fill in all required fields")
                        else:
                            feature_list = [f.strip() for f in features.split('\n') if f.strip()]
                            
                            update_data = {
                                "name": name,
                                "description": description,
                                "speed": speed,
                                "data_limit": data_limit,
                                "price": price,
                                "features": feature_list,
                                "active": active,
                                "updated_at": datetime.utcnow()
                            }
                            
                            db.plans.update_one(
                                {"_id": plan["_id"]},
                                {"$set": update_data}
                            )
                            
                            st.success(f"{name} has been updated successfully")
                            del st.session_state.edit_plan_id
                            st.rerun()
                    
                    if cancel:
                        del st.session_state.edit_plan_id
                        st.rerun()
            else:
                st.error("Plan not found")
                if st.button("Back to Plans"):
                    del st.session_state.edit_plan_id
                    st.rerun()
        else:
            st.info("Select a plan to edit from the 'View Plans' tab")
    
    render_chatbot()

def show_ticket_management():
    if 'user' not in st.session_state or not st.session_state.user or st.session_state.user['role'] != 'admin':
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_admin_sidebar(user)
    
    st.title("Ticket Management")
    st.markdown('<div style="background: #fff3cd; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Manage support tickets raised by users.</div>', unsafe_allow_html=True)
    
    # Filters
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        status_filter = st.selectbox("Status", ["All", "Open", "In Progress", "Closed"])
    with col2:
        priority_filter = st.selectbox("Priority", ["All", "High", "Medium", "Low"])
    with col3:
        search_term = st.text_input("Search tickets", placeholder="Search by subject or description")
    with col4:
        sort_by = st.selectbox("Sort by", ["Created Date", "Updated Date", "Priority"])
    
    # Fetch tickets with filters
    query = {}
    if status_filter != "All":
        query["status"] = status_filter
    if priority_filter != "All":
        query["priority"] = priority_filter
    
    sort_field = "created_at" if sort_by == "Created Date" else "updated_at" if sort_by == "Updated Date" else "priority"
    tickets_cursor = db.tickets.find(query, sort=[(sort_field, -1)])
    tickets = list(tickets_cursor)  # Convert cursor to list
    
    # Filter by search term
    if search_term:
        tickets = [t for t in tickets if search_term.lower() in t['subject'].lower() or 
                  search_term.lower() in t['description'].lower()]
    
    st.markdown(f"**Total Tickets Found: {len(tickets)}**")
    
    # Ticket stats
    col1, col2, col3, col4 = st.columns(4)
    all_tickets = list(db.tickets.find({}))
    open_count = len([t for t in all_tickets if t['status'] == 'Open'])
    in_progress_count = len([t for t in all_tickets if t['status'] == 'In Progress'])
    closed_count = len([t for t in all_tickets if t['status'] == 'Closed'])
    high_priority = len([t for t in all_tickets if t['priority'] == 'High'])
    
    with col1:
        st.metric("Open", open_count)
    with col2:
        st.metric("In Progress", in_progress_count)
    with col3:
        st.metric("Closed", closed_count)
    with col4:
        st.metric("High Priority", high_priority)
    
    # Display tickets
    if tickets:
        for ticket in tickets:
            ticket_user = db.users.find_one({"_id": ticket["user_id"]})
            username = ticket_user["username"] if ticket_user else "Unknown User"
            
            with st.expander(f"🎫 {ticket['subject']} - {username}"):
                col1, col2 = st.columns([2,1])
                
                with col1:
                    st.markdown(f"""
                    **Description:** {ticket['description']}  
                    **User:** {username}  
                    **Created:** {ticket['created_at'].strftime('%Y-%m-%d %H:%M')}  
                    **Updated:** {ticket['updated_at'].strftime('%Y-%m-%d %H:%M')}
                    """)
                
                with col2:
                    st.markdown(f"""
                    <div style="text-align: right;">
                        <span class="status-badge status-{ticket['status'].lower().replace(' ', '-')}">{ticket['status']}</span><br>
                        <span class="status-badge priority-{ticket['priority'].lower()}">{ticket['priority']} Priority</span>
                    </div>
                    """, unsafe_allow_html=True)
                
                # Update ticket form
                with st.form(f"update_ticket_{ticket['_id']}"):
                    col1, col2, col3 = st.columns(3)
                    
                    with col1:
                        new_status = st.selectbox("Status", 
                                                ["Open", "In Progress", "Closed"], 
                                                index=["Open", "In Progress", "Closed"].index(ticket["status"]),
                                                key=f"status_{ticket['_id']}")
                    
                    with col2:
                        new_priority = st.selectbox("Priority", 
                                                  ["Low", "Medium", "High"], 
                                                  index=["Low", "Medium", "High"].index(ticket["priority"]),
                                                  key=f"priority_{ticket['_id']}")
                    
                    with col3:
                        pass  # Space for alignment
                    
                    response = st.text_area("Admin Response", 
                                          placeholder="Enter your response to the user",
                                          key=f"response_{ticket['_id']}")
                    
                    col1, col2 = st.columns(2)
                    with col1:
                        if st.form_submit_button("Update Ticket", type="primary"):
                            update_data = {
                                "status": new_status,
                                "priority": new_priority,
                                "updated_at": datetime.utcnow()
                            }
                            
                            if response.strip():
                                update_data["admin_response"] = response
                                update_data["response_at"] = datetime.utcnow()
                            
                            db.tickets.update_one(
                                {"_id": ticket["_id"]},
                                {"$set": update_data}
                            )
                            
                            st.success("Ticket updated successfully")
                            st.rerun()
                    
                    with col2:
                        if st.form_submit_button("Close Ticket"):
                            db.tickets.update_one(
                                {"_id": ticket["_id"]},
                                {"$set": {
                                    "status": "Closed",
                                    "updated_at": datetime.utcnow()
                                }}
                            )
                            st.success("Ticket closed")
                            st.rerun()
    else:
        st.info("No tickets found matching the criteria")
    
    render_chatbot()

def show_analytics():
    if 'user' not in st.session_state or not st.session_state.user or st.session_state.user['role'] != 'admin':
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_admin_sidebar(user)
    
    st.title("Analytics Dashboard")
    st.markdown('<div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Comprehensive analytics and insights about BroadConnect services.</div>', unsafe_allow_html=True)
    
    # Key Metrics
    col1, col2, col3, col4 = st.columns(4)
    
    total_users = db.users.count_documents({"role": "user"})
    total_revenue = db.plans.count_documents({"active": True}) * 49.99 * total_users * 0.3  # Simulated
    avg_tickets_per_user = db.tickets.count_documents({}) / max(total_users, 1)
    user_satisfaction = 4.2  # Simulated
    
    metrics = [
        (col1, "Total Revenue", f"${total_revenue:,.0f}", "💰"),
        (col2, "Active Users", total_users, "👥"),
        (col3, "Avg Tickets/User", f"{avg_tickets_per_user:.1f}", "🎫"),
        (col4, "Satisfaction", f"{user_satisfaction}/5.0", "⭐")
    ]
    
    for col, label, value, icon in metrics:
        with col:
            st.markdown(f"""
            <div class="stats-card fade-in" style="text-align: center;">
                <div class="stats-icon">{icon}</div>
                <h2 class="stats-number">{value}</h2>
                <p class="stats-label">{label}</p>
            </div>
            """, unsafe_allow_html=True)
    
    # Charts and Analytics
    tab1, tab2, tab3, tab4 = st.tabs(["User Analytics", "Revenue Analytics", "Support Analytics", "Performance Metrics"])
    
    with tab1:
        col1, col2 = st.columns(2)
        
        with col1:
            # User growth over time
            st.markdown("### User Growth Trend")
            users = list(db.users.find({"role": "user"}))
            user_months = {}
            
            for user_data in users:
                month = user_data["created_at"].strftime("%Y-%m")
                user_months[month] = user_months.get(month, 0) + 1
            
            if user_months:
                months = sorted(user_months.keys())
                cumulative = []
                total = 0
                
                for month in months:
                    total += user_months[month]
                    cumulative.append(total)
                
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=months,
                    y=cumulative,
                    mode='lines+markers',
                    name='Total Users',
                    line=dict(color='#667eea', width=3),
                    fill='tonexty'
                ))
                
                fig.update_layout(
                    title='Cumulative User Growth',
                    xaxis_title='Month',
                    yaxis_title='Total Users',
                    height=400
                )
                
                st.plotly_chart(fig, use_container_width=True)
        
        with col2:
            # User status distribution
            st.markdown("### User Status Distribution")
            all_users = list(db.users.find({"role": "user"}))
            active_users = len([u for u in all_users if u.get('active', True)])
            inactive_users = len(all_users) - active_users
            
            fig = go.Figure(data=[go.Pie(
                labels=['Active', 'Inactive'],
                values=[active_users, inactive_users],
                hole=0.4,
                marker_colors=['#667eea', '#764ba2']
            )])
            
            fig.update_layout(
                title='User Status',
                height=400
            )
            
            st.plotly_chart(fig, use_container_width=True)
    
    with tab2:
        col1, col2 = st.columns(2)
        
        with col1:
            # Plan popularity
            st.markdown("### Plan Popularity")
            plans = list(db.plans.find({"active": True}))
            plan_data = []
            
            for plan in plans:
                # Simulate subscription counts
                subscribers = random.randint(50, 500)
                plan_data.append({
                    'Plan': plan['name'],
                    'Subscribers': subscribers,
                    'Revenue': subscribers * plan['price']
                })
            
            if plan_data:
                df = pd.DataFrame(plan_data)
                
                fig = go.Figure(data=[
                    go.Bar(
                        x=df['Plan'],
                        y=df['Subscribers'],
                        name='Subscribers',
                        marker_color='#667eea'
                    )
                ])
                
                fig.update_layout(
                    title='Plan Subscribers',
                    xaxis_title='Plan',
                    yaxis_title='Subscribers',
                    height=400
                )
                
                st.plotly_chart(fig, use_container_width=True)
        
        with col2:
            # Revenue by plan
            st.markdown("### Revenue by Plan")
            
            if plan_data:
                fig = go.Figure(data=[
                    go.Bar(
                        x=df['Plan'],
                        y=df['Revenue'],
                        name='Revenue',
                        marker_color='#764ba2'
                    )
                ])
                
                fig.update_layout(
                    title='Plan Revenue',
                    xaxis_title='Plan',
                    yaxis_title='Revenue ($)',
                    height=400
                )
                
                st.plotly_chart(fig, use_container_width=True)
    
    with tab3:
        col1, col2 = st.columns(2)
        
        with col1:
            # Ticket trends
            st.markdown("### Support Ticket Trends")
            tickets = list(db.tickets.find({}))
            ticket_months = {}
            
            for ticket in tickets:
                month = ticket["created_at"].strftime("%Y-%m")
                ticket_months[month] = ticket_months.get(month, 0) + 1
            
            if ticket_months:
                months = sorted(ticket_months.keys())
                counts = [ticket_months[month] for month in months]
                
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=months,
                    y=counts,
                    mode='lines+markers',
                    name='Tickets',
                    line=dict(color='#f5576c', width=3)
                ))
                
                fig.update_layout(
                    title='Monthly Ticket Volume',
                    xaxis_title='Month',
                    yaxis_title='Tickets',
                    height=400
                )
                
                st.plotly_chart(fig, use_container_width=True)
        
        with col2:
            # Response time analysis
            st.markdown("### Support Performance")
            
            # Simulated response time data
            response_times = [
                {'Category': 'Avg Response Time', 'Hours': 2.5},
                {'Category': 'Avg Resolution Time', 'Hours': 24},
                {'Category': 'First Contact Resolution', 'Hours': 4}
            ]
            
            categories = [item['Category'] for item in response_times]
            times = [item['Hours'] for item in response_times]
            
            fig = go.Figure(data=[
                go.Bar(
                    x=categories,
                    y=times,
                    marker_color='#f093fb'
                )
            ])
            
            fig.update_layout(
                title='Support Response Times',
                xaxis_title='Metric',
                yaxis_title='Hours',
                height=400
            )
            
            st.plotly_chart(fig, use_container_width=True)
    
    with tab4:
        # System performance metrics
        st.markdown("### System Performance Metrics")
        
        col1, col2 = st.columns(2)
        
        with col1:
            # Uptime monitoring
            st.markdown("#### Network Uptime")
            uptime_data = [99.9, 99.8, 99.95, 99.7, 99.9]
            months = ['Jan', 'Feb', 'Mar', 'Apr', 'May']
            
            fig = go.Figure()
            fig.add_trace(go.Scatter(
                x=months,
                y=uptime_data,
                mode='lines+markers',
                name='Uptime %',
                line=dict(color='#28a745', width=3)
            ))
            
            fig.update_layout(
                title='Monthly Network Uptime',
                xaxis_title='Month',
                yaxis_title='Uptime %',
                yaxis=dict(range=[99, 100]),
                height=300
            )
            
            st.plotly_chart(fig, use_container_width=True)
        
        with col2:
            # Speed performance
            st.markdown("#### Average Speeds Delivered")
            speed_data = {
                'Plan': ['Basic', 'Standard', 'Premium', 'Ultra'],
                'Promised': [50, 200, 500, 1000],
                'Delivered': [48, 195, 485, 980]
            }
            
            fig = go.Figure()
            fig.add_trace(go.Bar(
                name='Promised Speed',
                x=speed_data['Plan'],
                y=speed_data['Promised'],
                marker_color='#667eea'
            ))
            fig.add_trace(go.Bar(
                name='Delivered Speed',
                x=speed_data['Plan'],
                y=speed_data['Delivered'],
                marker_color='#764ba2'
            ))
            
            fig.update_layout(
                title='Speed Performance by Plan',
                xaxis_title='Plan',
                yaxis_title='Speed (Mbps)',
                barmode='group',
                height=300
            )
            
            st.plotly_chart(fig, use_container_width=True)
    
    render_chatbot()

def show_system_config():
    if 'user' not in st.session_state or not st.session_state.user or st.session_state.user['role'] != 'admin':
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_admin_sidebar(user)
    
    st.title("System Configuration")
    st.markdown('<div style="background: #f8d7da; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Configure system-wide settings for BroadConnect.</div>', unsafe_allow_html=True)
    
    # Get current config
    config = db.system_config.find_one({})
    
    if not config:
        config = {
            "smtp_host": "smtp.gmail.com",
            "smtp_port": 587,
            "smtp_user": "",
            "company_name": "BroadConnect",
            "support_email": "support@broadconnect.com"
        }
    
    tab1, tab2, tab3 = st.tabs(["Email Settings", "Company Settings", "Security Settings"])
    
    with tab1:
        with st.form("email_settings"):
            st.markdown("### SMTP Configuration")
            
            col1, col2 = st.columns(2)
            with col1:
                smtp_host = st.text_input("SMTP Host", value=config.get("smtp_host", ""))
                smtp_port = st.number_input("SMTP Port", value=config.get("smtp_port", 587))
            
            with col2:
                smtp_user = st.text_input("SMTP User", value=config.get("smtp_user", ""))
                smtp_pass = st.text_input("SMTP Password", type="password", value="••••••••")
            
            from_email = st.text_input("From Email", value=config.get("from_email", ""))
            
            if st.form_submit_button("Save Email Settings", type="primary"):
                update_data = {
                    "smtp_host": smtp_host,
                    "smtp_port": smtp_port,
                    "smtp_user": smtp_user,
                    "from_email": from_email,
                    "updated_at": datetime.utcnow()
                }
                
                if smtp_pass != "••••••••":
                    update_data["smtp_pass"] = smtp_pass
                
                if config.get("_id"):
                    db.system_config.update_one(
                        {"_id": config["_id"]},
                        {"$set": update_data}
                    )
                else:
                    update_data["created_at"] = datetime.utcnow()
                    db.system_config.insert_one(update_data)
                
                st.success("Email settings updated successfully")
                st.rerun()
    
    with tab2:
        with st.form("company_settings"):
            st.markdown("### Company Information")
            
            col1, col2 = st.columns(2)
            with col1:
                company_name = st.text_input("Company Name", value=config.get("company_name", "BroadConnect"))
                support_email = st.text_input("Support Email", value=config.get("support_email", ""))
                support_phone = st.text_input("Support Phone", value=config.get("support_phone", ""))
            
            with col2:
                company_address = st.text_area("Company Address", value=config.get("company_address", ""))
                website_url = st.text_input("Website URL", value=config.get("website_url", ""))
                reset_base_url = st.text_input("Reset Base URL", value=config.get("reset_base_url", ""))
            
            if st.form_submit_button("Save Company Settings", type="primary"):
                update_data = {
                    "company_name": company_name,
                    "support_email": support_email,
                    "support_phone": support_phone,
                    "company_address": company_address,
                    "website_url": website_url,
                    "reset_base_url": reset_base_url,
                    "updated_at": datetime.utcnow()
                }
                
                if config.get("_id"):
                    db.system_config.update_one(
                        {"_id": config["_id"]},
                        {"$set": update_data}
                    )
                else:
                    update_data["created_at"] = datetime.utcnow()
                    db.system_config.insert_one(update_data)
                
                st.success("Company settings updated successfully")
                st.rerun()
    
    with tab3:
        with st.form("security_settings"):
            st.markdown("### Security Configuration")
            
            col1, col2 = st.columns(2)
            with col1:
                session_timeout = st.number_input("Session Timeout (hours)", 
                                                value=config.get("session_timeout", 24), 
                                                min_value=1, max_value=168)
                max_login_attempts = st.number_input("Max Login Attempts", 
                                                   value=config.get("max_login_attempts", 5),
                                                   min_value=3, max_value=10)
            
            with col2:
                password_min_length = st.number_input("Min Password Length", 
                                                    value=config.get("password_min_length", 6),
                                                    min_value=6, max_value=20)
                require_2fa = st.checkbox("Require 2FA for Admin", value=config.get("require_2fa", False))
            
            maintenance_mode = st.checkbox("Maintenance Mode", value=config.get("maintenance_mode", False))
            maintenance_message = st.text_area("Maintenance Message", 
                                             value=config.get("maintenance_message", "System under maintenance. Please try again later."))
            
            if st.form_submit_button("Save Security Settings", type="primary"):
                update_data = {
                    "session_timeout": session_timeout,
                    "max_login_attempts": max_login_attempts,
                    "password_min_length": password_min_length,
                    "require_2fa": require_2fa,
                    "maintenance_mode": maintenance_mode,
                    "maintenance_message": maintenance_message,
                    "updated_at": datetime.utcnow()
                }
                
                if config.get("_id"):
                    db.system_config.update_one(
                        {"_id": config["_id"]},
                        {"$set": update_data}
                    )
                else:
                    update_data["created_at"] = datetime.utcnow()
                    db.system_config.insert_one(update_data)
                
                st.success("Security settings updated successfully")
                st.rerun()
    
    # System Information
    st.markdown("---")
    st.markdown("### System Information")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.metric("Total Users", db.users.count_documents({}))
    with col2:
        st.metric("Total Plans", db.plans.count_documents({}))
    with col3:
        st.metric("Total Tickets", db.tickets.count_documents({}))
    
    render_chatbot()

# Enhanced User Dashboard Functions
def show_user_dashboard():
    if 'user' not in st.session_state or not st.session_state.user:
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_user_sidebar(user)
    
    st.title("Welcome to Your Dashboard")
    st.markdown(f'<div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); color: white; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Hello {user["full_name"]}! Manage your broadband services and account here.</div>', unsafe_allow_html=True)
    
    # Current Plan Section
    st.markdown("## Your Current Plan")
    current_plan = get_user_current_plan(user.get('_id'))
    
    if current_plan:
        col1, col2 = st.columns([2,1])
        
        with col1:
            display_plan_simple(current_plan, is_current=True)
        
        with col2:
            # Usage simulation
            usage_percent = random.randint(30, 80)
            st.markdown(f"""
            <div class="enhanced-card" style="text-align: center;">
                <h3 style="margin-top: 0;">This Month's Usage</h3>
                <div style="position: relative; width: 120px; height: 120px; margin: 0 auto;">
                    <div style="width: 100px; height: 100px; border-radius: 50%; background: conic-gradient(#667eea 0deg {usage_percent * 3.6}deg, #e9ecef {usage_percent * 3.6}deg 360deg); display: flex; align-items: center; justify-content: center; margin: 10px;">
                        <div style="width: 70px; height: 70px; border-radius: 50%; background: white; display: flex; align-items: center; justify-content: center; font-weight: bold; font-size: 1.2rem;">
                            {usage_percent}%
                        </div>
                    </div>
                </div>
                <p style="margin-bottom: 0; color: #666;">Data Used</p>
                <p style="margin: 0; font-size: 0.9rem;">{usage_percent * current_plan.get('speed', 0) / 100:.1f} GB used</p>
            </div>
            """, unsafe_allow_html=True)
    else:
        st.markdown("""
        <div class="enhanced-card" style="text-align: center; padding: 3rem;">
            <div style="font-size: 4rem; margin-bottom: 1rem;">📡</div>
            <h3>No Active Plan</h3>
            <p>You don't have an active broadband plan. Browse our plans to get started!</p>
        </div>
        """, unsafe_allow_html=True)
        
        if st.button("Browse Plans", type="primary", use_container_width=True):
            navigate_to("browse_plans")
    
    # AI Recommendations Section
    st.markdown("## AI Recommendations for You")
    
    recommendations = get_plan_recommendations(user)
    if recommendations:
        col1, col2 = st.columns(2)
        
        with col1:
            # Churn prediction
            churn_risk = predict_churn_risk(user)
            risk_level = "Low" if churn_risk < 0.3 else "Medium" if churn_risk < 0.7 else "High"
            risk_color = "#28a745" if churn_risk < 0.3 else "#ffc107" if churn_risk < 0.7 else "#dc3545"
            
            st.markdown(f"""
            <div class="enhanced-card">
                <h3 style="margin-top: 0;">📊 Satisfaction Analysis</h3>
                <div style="display: flex; align-items: center; margin-bottom: 1rem;">
                    <span>Satisfaction Level:</span>
                    <div style="flex: 1; margin: 0 1rem; height: 10px; background: #e9ecef; border-radius: 5px; overflow: hidden;">
                        <div style="width: {(1-churn_risk)*100}%; height: 100%; background: {risk_color};"></div>
                    </div>
                    <span style="font-weight: bold; color: {risk_color};">{risk_level}</span>
                </div>
                <p style="color: #666;">Based on your usage patterns and service interactions.</p>
            </div>
            """, unsafe_allow_html=True)
        
        with col2:
            # Recommended plan
            top_recommendation = recommendations[0]
            display_plan_simple(top_recommendation, is_recommended=True)
    
    # Recent Tickets
    st.markdown("## Your Recent Support Tickets")
    
    user_tickets = list(db.tickets.find({"user_id": user["_id"]}, sort=[("created_at", -1)], limit=3))
    
    if user_tickets:
        for ticket in user_tickets:
            st.markdown(f"""
            <div class="enhanced-card">
                <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.5rem;">
                    <h4 style="margin: 0; color: #333;">🎫 {ticket["subject"]}</h4>
                    <div>
                        <span class="status-badge status-{ticket['status'].lower().replace(' ', '-')}">{ticket["status"]}</span>
                        <span class="status-badge priority-{ticket['priority'].lower()}">{ticket["priority"]}</span>
                    </div>
                </div>
                <p style="margin: 0.5rem 0; color: #666;">{ticket["description"][:100]}...</p>
                <p style="margin: 0; font-size: 0.9rem; color: #888;">
                    Created: {ticket["created_at"].strftime("%Y-%m-%d %H:%M")}
                </p>
            </div>
            """, unsafe_allow_html=True)
        
        if st.button("View All Tickets", use_container_width=True):
            navigate_to("my_tickets")
    else:
        st.markdown("""
        <div class="enhanced-card" style="text-align: center;">
            <div style="font-size: 3rem; margin-bottom: 1rem;">🎫</div>
            <h4>No Support Tickets</h4>
            <p>You haven't raised any support tickets yet. If you need help, feel free to contact us!</p>
        </div>
        """, unsafe_allow_html=True)
        
        if st.button("Raise a Ticket", type="primary", use_container_width=True):
            navigate_to("my_tickets")
    
    # Quick Actions
    st.markdown("## Quick Actions")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        if st.button("📋 Browse Plans", use_container_width=True):
            navigate_to("browse_plans")
    with col2:
        if st.button("🔄 Manage Plan", use_container_width=True):
            navigate_to("manage_plans")
    with col3:
        if st.button("🎫 Support", use_container_width=True):
            navigate_to("my_tickets")
    with col4:
        if st.button("📊 Usage Stats", use_container_width=True):
            navigate_to("user_analytics")
    
    render_chatbot()

def show_browse_plans():
    if 'user' not in st.session_state or not st.session_state.user:
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_user_sidebar(user)
    
    st.title("Browse Our Plans")
    st.markdown('<div style="background: #e3f2fd; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Explore our broadband plans and find the perfect fit for your needs.</div>', unsafe_allow_html=True)
    
    # AI Recommendations
    st.markdown("## Recommended for You")
    recommendations = get_plan_recommendations(user)
    
    if recommendations:
        recommended_plan = recommendations[0]
        display_plan_simple(recommended_plan, is_recommended=True)
    
    # All Plans
    st.markdown("## All Available Plans")
    
    plans_cursor = db.plans.find({"active": True})
    plans = list(plans_cursor)  # Convert cursor to list to fix len() issue
    current_plan = get_user_current_plan(user.get('_id'))
    
    # Plan comparison table
    if len(plans) >= 2:
        with st.expander("📊 Compare All Plans"):
            # Create comparison dataframe
            comparison_data = []
            for plan in plans:
                comparison_data.append({
                    'Plan': plan['name'],
                    'Speed (Mbps)': plan['speed'],
                    'Data Limit': plan['data_limit'],
                    'Price/Month': f"${plan['price']}",
                    'Features': len(plan.get('features', [])),
                    'Best For': plan['description'][:50] + '...'
                })
            
            df = pd.DataFrame(comparison_data)
            st.dataframe(df, use_container_width=True)
    
    # Display all plans
    for plan in plans:
        is_current = current_plan and plan['_id'] == current_plan['_id']
        display_plan_simple(plan, is_current=is_current)
    
    render_chatbot()

def show_manage_plans():
    if 'user' not in st.session_state or not st.session_state.user:
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_user_sidebar(user)
    
    st.title("Manage Your Subscription")
    st.markdown('<div style="background: #f0f8ff; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Upgrade, downgrade, or modify your current broadband plan.</div>', unsafe_allow_html=True)
    
    current_plan = get_user_current_plan(user.get('_id'))
    all_plans_cursor = db.plans.find({"active": True})
    all_plans = list(all_plans_cursor)  # Convert cursor to list
    
    if not current_plan:
        st.warning("You don't have an active plan. Please select a plan from our available options.")
        if st.button("Browse Plans", type="primary"):
            navigate_to("browse_plans")
        return
    
    # Current Plan Overview
    st.markdown("## Your Current Plan")
    display_plan_simple(current_plan, is_current=True)
    
    # Plan Management Options
    tab1, tab2, tab3 = st.tabs(["Upgrade Options", "Downgrade Options", "Plan Comparison"])
    
    with tab1:
        st.markdown("### Available Upgrades")
        upgrade_plans = [p for p in all_plans if p['price'] > current_plan['price']]
        
        if upgrade_plans:
            for plan in upgrade_plans:
                price_diff = plan['price'] - current_plan['price']
                speed_increase = plan['speed'] - current_plan['speed']
                
                st.markdown(f"""
                <div class="plan-card" style="border-left: 4px solid #667eea;">
                    <div class="plan-header">
                        <h3 class="plan-name">Upgrade to {plan["name"]}</h3>
                        <div>
                            <h3 class="plan-price">${plan["price"]}/mo</h3>
                        </div>
                    </div>
                    
                """, unsafe_allow_html=True)
                
                col1, col2 = st.columns([1,3])
                with col1:
                    if st.button(f"Upgrade to {plan['name']}", key=f"upgrade_{plan['_id']}", type="primary"):
                        st.success(f"Upgrade request submitted! You'll be switched to {plan['name']} plan within 24 hours.")
                        st.info("Your next bill will be prorated for the remaining days of your current billing cycle.")
                        
                with col2:
                    st.markdown(f"<small style='color: #666;'>Upgrade takes effect immediately • No installation required</small>", unsafe_allow_html=True)
        else:
            st.info("You're already on our highest tier plan! No upgrades available.")
    
    with tab2:
        st.markdown("### Downgrade Options")
        downgrade_plans = [p for p in all_plans if p['price'] < current_plan['price']]
        
        if downgrade_plans:
            st.warning("Note: Downgrades take effect at the start of your next billing cycle to ensure you get full value from your current plan.")
            
            for plan in downgrade_plans:
                price_diff = current_plan['price'] - plan['price']
                speed_decrease = current_plan['speed'] - plan['speed']
                
                st.markdown(f"""
                <div class="plan-card" style="border-left: 4px solid #ffc107;">
                    <div class="plan-header">
                        <h3 class="plan-name">Downgrade to {plan["name"]}</h3>
                        <div>
                            <h3 class="plan-price">${plan["price"]}/mo</h3>
                        </div>
                    </div>
                    
                """, unsafe_allow_html=True)
                
                if st.button(f"Downgrade to {plan['name']}", key=f"downgrade_{plan['_id']}"):
                    st.success(f"Downgrade request submitted! You'll be switched to {plan['name']} plan at the start of your next billing cycle.")
                    st.info(f"You'll save ${price_diff:.2f} per month starting from your next bill.")
        else:
            st.info("You're already on our most basic plan. No downgrades available.")
    
    with tab3:
        st.markdown("### Plan Comparison")
        
        # Create detailed comparison
        comparison_plans = [current_plan] + [p for p in all_plans if p['_id'] != current_plan['_id']]
        
        st.markdown("""
        <div class="enhanced-table">
            <table>
                <thead>
                    <tr>
                        <th>Feature</th>
        """, unsafe_allow_html=True)
        
        for plan in comparison_plans:
            is_current = plan['_id'] == current_plan['_id']
            st.markdown(f'<th style="{"background: #28a745;" if is_current else ""}">{plan["name"]} {"(Current)" if is_current else ""}</th>', unsafe_allow_html=True)
        
        st.markdown("""
                    </tr>
                </thead>
                <tbody>
        """, unsafe_allow_html=True)
        
        # Comparison rows
        comparison_features = [
            ("Monthly Price", lambda p: f"${p['price']}"),
            ("Download Speed", lambda p: f"{p['speed']} Mbps"),
            ("Data Allowance", lambda p: p['data_limit']),
            ("Setup Fee", lambda p: "Free"),
            ("Contract", lambda p: "No Contract"),
            ("24/7 Support", lambda p: "✓"),
        ]
        
        for feature_name, feature_func in comparison_features:
            st.markdown(f'<tr><td style="font-weight: bold;">{feature_name}</td>', unsafe_allow_html=True)
            for plan in comparison_plans:
                value = feature_func(plan)
                st.markdown(f'<td>{value}</td>', unsafe_allow_html=True)
            st.markdown('</tr>', unsafe_allow_html=True)
        
        st.markdown("""
                </tbody>
            </table>
        </div>
        """, unsafe_allow_html=True)
    
    # Account Actions
    st.markdown("---")
    st.markdown("## Account Actions")
    
    col1, col2, col3 = st.columns(3)
    
    with col1:
        if st.button("Pause Service", use_container_width=True):
            st.info("Service can be paused for up to 3 months. Contact support to arrange this.")
    
    with col2:
        if st.button("Transfer Service", use_container_width=True):
            st.info("Moving? We can transfer your service to your new address. Contact support for assistance.")
    
    with col3:
        if st.button("Cancel Service", use_container_width=True, type="secondary"):
            st.warning("Sorry to see you go! Contact support to cancel your service. Note: Cancellation takes effect at the end of your current billing cycle.")
    
    render_chatbot()

def show_my_tickets():
    if 'user' not in st.session_state or not st.session_state.user:
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_user_sidebar(user)
    
    st.title("Support Center")
    st.markdown('<div style="background: #fff3cd; padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Get help with your broadband service or raise new support tickets.</div>', unsafe_allow_html=True)
    
    tab1, tab2 = st.tabs(["My Tickets", "Raise New Ticket"])
    
    with tab1:
        st.markdown("### Your Support Tickets")
        
        # Filter options
        col1, col2 = st.columns(2)
        with col1:
            status_filter = st.selectbox("Filter by Status", ["All", "Open", "In Progress", "Closed"])
        with col2:
            sort_order = st.selectbox("Sort by", ["Newest First", "Oldest First"])
        
        # Fetch user tickets
        query = {"user_id": user["_id"]}
        if status_filter != "All":
            query["status"] = status_filter
        
        sort_direction = -1 if sort_order == "Newest First" else 1
        tickets_cursor = db.tickets.find(query, sort=[("created_at", sort_direction)])
        tickets = list(tickets_cursor)  # Convert cursor to list
        
        if tickets:
            st.markdown(f"**Found {len(tickets)} ticket(s)**")
            
            for ticket in tickets:
                days_old = (datetime.utcnow() - ticket['created_at']).days
                
                st.markdown(f"""
                <div class="enhanced-card">
                    <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 1rem;">
                        <div style="flex: 1;">
                            <h4 style="margin: 0; color: #333;">🎫 {ticket["subject"]}</h4>
                            <p style="margin: 0; color: #666; font-size: 0.9rem;">
                                Ticket ID: {str(ticket["_id"])[:8]} • Created {days_old} day(s) ago
                            </p>
                        </div>
                        <div style="text-align: right;">
                            <span class="status-badge status-{ticket['status'].lower().replace(' ', '-')}">{ticket["status"]}</span>
                            <span class="status-badge priority-{ticket['priority'].lower()}">{ticket["priority"]}</span>
                        </div>
                    </div>
                    
                    <div style="background: #f8f9fa; padding: 1rem; border-radius: 8px; margin: 1rem 0;">
                        <strong>Description:</strong><br>
                        {ticket["description"]}
                    </div>
                    
                    <div style="display: flex; justify-content: between; align-items: center; font-size: 0.9rem; color: #666;">
                        <div>
                            <strong>Created:</strong> {ticket["created_at"].strftime("%Y-%m-%d %H:%M")}<br>
                            <strong>Last Updated:</strong> {ticket["updated_at"].strftime("%Y-%m-%d %H:%M")}
                        </div>
                    </div>
                    
                    {f'''<div style="background: #e8f5e8; padding: 1rem; border-radius: 8px; margin-top: 1rem;">
                        <strong>Admin Response:</strong><br>
                        {ticket.get("admin_response", "No response yet")}
                    </div>''' if ticket.get("admin_response") else ""}
                </div>
                """, unsafe_allow_html=True)
        else:
            st.markdown("""
            <div class="enhanced-card" style="text-align: center; padding: 3rem;">
                <div style="font-size: 4rem; margin-bottom: 1rem;">🎫</div>
                <h3>No Support Tickets</h3>
                <p>You haven't raised any support tickets yet. If you need help, feel free to create one!</p>
            </div>
            """, unsafe_allow_html=True)
    
    with tab2:
        st.markdown("### Raise New Support Ticket")
        
        with st.form("raise_ticket_form", clear_on_submit=True):
            col1, col2 = st.columns(2)
            
            with col1:
                category = st.selectbox("Category", [
                    "Technical Issue",
                    "Billing Question", 
                    "Service Installation",
                    "Speed/Performance",
                    "Equipment Problem",
                    "Account Management",
                    "General Inquiry"
                ])
                
                priority = st.selectbox("Priority", [
                    "Low - General question or minor issue",
                    "Medium - Moderate impact on service", 
                    "High - Service disruption or urgent issue"
                ])
            
            with col2:
                contact_method = st.selectbox("Preferred Contact", [
                    "Email",
                    "Phone", 
                    "SMS",
                    "No preference"
                ])
                
                urgency = st.selectbox("When do you need this resolved?", [
                    "Within 24 hours",
                    "Within 2-3 days",
                    "Within a week",
                    "No specific timeframe"
                ])
            
            subject = st.text_input("Subject", placeholder="Brief description of your issue")
            
            description = st.text_area(
                "Detailed Description", 
                placeholder="Please provide as much detail as possible about your issue...",
                help="Include error messages, when the issue started, what troubleshooting you've tried, etc."
            )
            
            # File attachment simulation
            uploaded_file = st.file_uploader("Attach File (optional)", 
                                           type=['jpg', 'jpeg', 'png', 'pdf', 'txt', 'doc', 'docx'])
            
            submit_ticket = st.form_submit_button("Submit Ticket", type="primary", use_container_width=True)
            
            if submit_ticket:
                if not subject or not description:
                    st.error("Please fill in both subject and description fields")
                else:
                    # Process priority
                    priority_level = priority.split(" - ")[0]
                    
                    ticket_data = {
                        "user_id": user["_id"],
                        "subject": subject,
                        "description": description,
                        "category": category,
                        "priority": priority_level,
                        "contact_method": contact_method,
                        "urgency": urgency,
                        "status": "Open",
                        "created_at": datetime.utcnow(),
                        "updated_at": datetime.utcnow()
                    }
                    
                    if uploaded_file:
                        ticket_data["attachment"] = uploaded_file.name
                    
                    result = db.tickets.insert_one(ticket_data)
                    
                    st.success("Ticket submitted successfully!")
                    st.info(f"Your ticket ID is: {str(result.inserted_id)[:8]}")
                    st.info("We'll respond to your ticket within 24 hours. You'll receive updates via your preferred contact method.")
                    st.balloons()
    
    # FAQ Section
    st.markdown("---")
    st.markdown("## Frequently Asked Questions")
    
    faqs = [
        ("My internet is slow. What should I do?", "Try restarting your modem and router. If the issue persists, run a speed test and contact us with the results."),
        ("How do I change my WiFi password?", "You can change your WiFi password by accessing your router's admin panel or contacting our support team."),
        ("What should I do if my internet is completely down?", "Check all cable connections, restart your equipment, and contact us immediately if the issue continues."),
        ("How can I upgrade my plan?", "Visit the 'Manage Subscription' section in your dashboard or contact our sales team."),
        ("How do I view my bill?", "Your monthly bills are sent via email. You can also request a copy through your account dashboard.")
    ]
    
    for i, (question, answer) in enumerate(faqs):
        with st.expander(f"❓ {question}"):
            st.markdown(f"**Answer:** {answer}")
    
    render_chatbot()

def show_user_analytics():
    if 'user' not in st.session_state or not st.session_state.user:
        navigate_to("home")
        return
    
    user = st.session_state.user
    render_user_sidebar(user)
    
    st.title("Usage Analytics")
    st.markdown('<div style="background: linear-gradient(135deg, rgba(102,126,234,0.1) 0%, rgba(118,75,162,0.1) 100%); padding: 1rem; border-radius: 10px; margin-bottom: 2rem;">Track your internet usage and performance metrics.</div>', unsafe_allow_html=True)
    
    # Generate simulated usage data
    current_plan = get_user_current_plan(user.get('_id'))
    if not current_plan:
        st.warning("No active plan found. Please subscribe to a plan to view analytics.")
        return
    
    # Usage Overview
    st.markdown("## This Month's Overview")
    
    col1, col2, col3, col4 = st.columns(4)
    
    # Simulated metrics
    data_used = random.randint(200, 800)  # GB
    avg_speed = current_plan['speed'] * random.uniform(0.85, 0.98)  # Mbps
    uptime = random.uniform(99.5, 99.9)  # %
    devices_connected = random.randint(5, 15)
    
    with col1:
        st.markdown(f"""
        <div class="stats-card fade-in" style="text-align: center;">
            <div style="font-size: 2rem; margin-bottom: 0.5rem;">📊</div>
            <h2 style="margin: 0; color: #333;">{data_used} GB</h2>
            <p style="margin: 0; color: #666;">Data Used</p>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        st.markdown(f"""
        <div class="stats-card fade-in" style="text-align: center;">
            <div style="font-size: 2rem; margin-bottom: 0.5rem;">⚡</div>
            <h2 style="margin: 0; color: #333;">{avg_speed:.1f} Mbps</h2>
            <p style="margin: 0; color: #666;">Avg Speed</p>
        </div>
        """, unsafe_allow_html=True)
    
    with col3:
        st.markdown(f"""
        <div class="stats-card fade-in" style="text-align: center;">
            <div style="font-size: 2rem; margin-bottom: 0.5rem;">🔄</div>
            <h2 style="margin: 0; color: #333;">{uptime:.1f}%</h2>
            <p style="margin: 0; color: #666;">Uptime</p>
        </div>
        """, unsafe_allow_html=True)
    
    with col4:
        st.markdown(f"""
        <div class="stats-card fade-in" style="text-align: center;">
            <div style="font-size: 2rem; margin-bottom: 0.5rem;">📱</div>
            <h2 style="margin: 0; color: #333;">{devices_connected}</h2>
            <p style="margin: 0; color: #666;">Devices</p>
        </div>
        """, unsafe_allow_html=True)
    
    # Charts
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("### Daily Usage Trend")
        
        # Generate 30 days of usage data
        days = list(range(1, 31))
        daily_usage = [random.randint(15, 40) for _ in days]
        
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=days,
            y=daily_usage,
            mode='lines+markers',
            name='Daily Usage (GB)',
            line=dict(color='#667eea', width=2),
            fill='tonexty'
        ))
        
        fig.update_layout(
            title='Daily Data Usage (GB)',
            xaxis_title='Day of Month',
            yaxis_title='Usage (GB)',
            height=400,
            showlegend=False
        )
        
        st.plotly_chart(fig, use_container_width=True)
    
    with col2:
        st.markdown("### Speed Performance")
        
        # Generate hourly speed data for today
        hours = list(range(24))
        speeds = [current_plan['speed'] * random.uniform(0.8, 0.98) for _ in hours]
        
        fig = go.Figure()
        fig.add_trace(go.Scatter(
            x=hours,
            y=speeds,
            mode='lines+markers',
            name='Speed (Mbps)',
            line=dict(color='#764ba2', width=2)
        ))
        
        # Add promised speed line
        fig.add_hline(
            y=current_plan['speed'],
            line_dash="dash",
            line_color="red",
            annotation_text=f"Promised: {current_plan['speed']} Mbps"
        )
        
        fig.update_layout(
            title='Today\'s Speed Performance',
            xaxis_title='Hour of Day',
            yaxis_title='Speed (Mbps)',
            height=400,
            showlegend=False
        )
        
        st.plotly_chart(fig, use_container_width=True)
    
    # Device Usage
    st.markdown("### Connected Devices")
    
    # Simulated device data
    device_data = [
        {"Device": "iPhone", "Data Used": f"{random.randint(50, 200)} GB", "Status": "Connected"},
        {"Device": "Laptop", "Data Used": f"{random.randint(100, 300)} GB", "Status": "Connected"},
        {"Device": "Smart TV", "Data Used": f"{random.randint(200, 500)} GB", "Status": "Connected"},
        {"Device": "iPad", "Data Used": f"{random.randint(30, 100)} GB", "Status": "Offline"},
        {"Device": "Gaming Console", "Data Used": f"{random.randint(150, 400)} GB", "Status": "Connected"},
    ]
    
    df = pd.DataFrame(device_data)
    
    col1, col2 = st.columns([2,1])
    
    with col1:
        st.dataframe(df, use_container_width=True)
    
    with col2:
        # Device status pie chart
        connected = len([d for d in device_data if d["Status"] == "Connected"])
        offline = len(device_data) - connected
        
        fig = go.Figure(data=[go.Pie(
            labels=['Connected', 'Offline'],
            values=[connected, offline],
            hole=0.4,
            marker_colors=['#667eea', '#ccc']
        )])
        
        fig.update_layout(
            title='Device Status',
            height=300
        )
        
        st.plotly_chart(fig, use_container_width=True)
    
    # Performance Insights
    st.markdown("### AI-Powered Insights")
    
    # Generate insights based on usage patterns
    insights = []
    
    if avg_speed < current_plan['speed'] * 0.9:
        insights.append(("⚠️", "Speed Alert", f"Your average speed ({avg_speed:.1f} Mbps) is below expected ({current_plan['speed']} Mbps). Consider checking your equipment or contacting support."))
    
    if data_used > 600:
        insights.append(("📈", "High Usage", f"You've used {data_used} GB this month, which is quite high. Consider upgrading to a plan with more data allowance."))
    
    if devices_connected > 10:
        insights.append(("📱", "Many Devices", f"You have {devices_connected} devices connected. This might impact your internet speed during peak usage times."))
    
    if uptime > 99.8:
        insights.append(("✅", "Excellent Reliability", f"Your connection uptime is {uptime:.1f}%, which is excellent! Keep up the good network maintenance."))
    
    if not insights:
        insights.append(("👍", "All Good", "Your internet usage patterns look healthy. No issues detected this month."))
    
    for icon, title, description in insights:
        st.markdown(f"""
        <div class="enhanced-card">
            <div style="display: flex; align-items: center; gap: 1rem;">
                <div style="font-size: 2rem;">{icon}</div>
                <div>
                    <h4 style="margin: 0; color: #667eea;">{title}</h4>
                    <p style="margin: 0.5rem 0 0 0; color: #666;">{description}</p>
                </div>
            </div>
        </div>
        """, unsafe_allow_html=True)
    
    render_chatbot()

# Main Application
def main():
    st.set_page_config(
        page_title="BroadConnect - Premium Broadband Services",
        page_icon="🌐",
        layout="wide",
        initial_sidebar_state="expanded"  # Ensure sidebar is expanded by default
    )
    
    # Initialize database
    init_database()
    
    # Inject CSS
    inject_css()
    
    # Initialize session state
    if 'page' not in st.session_state:
        st.session_state.page = 'home'
    if 'user' not in st.session_state:
        st.session_state.user = None
    if 'user_page' not in st.session_state:
        st.session_state.user_page = 1
    
    # Sync URL parameters with session state
    sync_url_with_session()
    
    # Get current page
    current_page = get_current_page()
    
    # Check authentication for protected pages
    protected_pages = ['dashboard', 'user_management', 'plan_management', 'ticket_management', 
                      'analytics', 'system_config', 'browse_plans', 'manage_plans', 'my_tickets', 'user_analytics']
    
    if current_page in protected_pages and not st.session_state.user:
        st.error("Please sign in to access this page")
        navigate_to("signin")
        return
    
    # Page routing
    try:
        if current_page == 'home':
            show_home_page()
        elif current_page == 'signin':
            show_signin_page()
        elif current_page == 'signup':
            show_signup_page()
        elif current_page == 'forgot_password':
            show_forgot_password_page()
        elif current_page == 'reset_password':
            show_reset_password_page()
        elif current_page == 'dashboard':
            if st.session_state.user['role'] == 'admin':
                show_admin_dashboard()
            else:
                show_user_dashboard()
        elif current_page == 'user_management' and st.session_state.user['role'] == 'admin':
            show_user_management()
        elif current_page == 'plan_management' and st.session_state.user['role'] == 'admin':
            show_plan_management()
        elif current_page == 'ticket_management' and st.session_state.user['role'] == 'admin':
            show_ticket_management()
        elif current_page == 'analytics' and st.session_state.user['role'] == 'admin':
            show_analytics()
        elif current_page == 'system_config' and st.session_state.user['role'] == 'admin':
            show_system_config()
        elif current_page == 'browse_plans' and st.session_state.user['role'] == 'user':
            show_browse_plans()
        elif current_page == 'manage_plans' and st.session_state.user['role'] == 'user':
            show_manage_plans()
        elif current_page == 'my_tickets' and st.session_state.user['role'] == 'user':
            show_my_tickets()
        elif current_page == 'user_analytics' and st.session_state.user['role'] == 'user':
            show_user_analytics()
        else:
            st.error("Page not found or access denied")
            if st.button("Go Home"):
                navigate_to("home")
    
    except Exception as e:
        st.error(f"An error occurred: {str(e)}")
        st.error("Please try refreshing the page or contact support if the problem persists.")
        if st.button("Go Home"):
            navigate_to("home")

if __name__ == "__main__":
    main()
