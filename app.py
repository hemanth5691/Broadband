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
import matplotlib.pyplot as plt
import seaborn as sns
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime, timedelta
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
        
        client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=500000)
        client.admin.command("ping")
        return client[MONGODB_DB]
    except Exception as e:
        st.error(f"Database connection failed: {e}")
        st.stop()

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
            "email": "hemanthnalla234@gmail.com",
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
        background-image: linear-gradient(rgba(0,0,0,0.4), rgba(0,0,0,0.6)),
                      url("https://img.freepik.com/premium-photo/wifi-network-digital-connection-modern-wireless-technology_1363766-474.jpg");
        height: 40vh;
        display: flex;
        align-items: center;
        justify-content: center;
        color: white;
        text-align: center;
        margin: 0 -1rem;
    }
    
    .hero-title {
        font-size: 4rem;
        font-weight: 700;
        margin-bottom: 1rem;
        text-shadow: 0 4px 20px rgba(0,0,0,0.3);
    }
    
    .hero-subtitle {
        font-size: 1.5rem;
        margin-bottom: 2rem;
        opacity: 0.9;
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
    
    /* Feature Cards */
    .feature-card {
        background: white;
        padding: 2rem;
        border-radius: 15px;
        box-shadow: 0 10px 30px rgba(0,0,0,0.1);
        text-align: center;
        margin: 1rem 0;
        border: 1px solid rgba(0,0,0,0.05);
        transition: transform 0.3s ease;
    }
    
    .feature-card:hover {
        transform: translateY(-5px);
    }
    
    .feature-icon {
        font-size: 3rem;
        margin-bottom: 1rem;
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
    
    /* Admin Dashboard Styles */
    body {background-color: #f0f8ff;}
    .main {background-color: #e6f2fa;}
    h1 {text-align: center; font-size: 36px; font-weight: bold; color: #014f86;}
    div.stButton > button {
        width: 100%;
        background-color: #007BFF;
        color: white;
        font-weight: bold;
        border-radius: 8px;
        margin-bottom: 5px;
    }
    div.stButton > button:hover {
        background-color: #0056b3;
        color: white;
    }
    
    /* User Dashboard Styles */
    :root {
        --primary: #2c3e50;
        --secondary: #3498db;
        --accent: #e74c3c;
        --success: #2ecc71;
        --warning: #f39c12;
        --light: #ecf0f1;
        --dark: #34495e;
    }
    
    /* Main button styling */
    div.stButton > button:first-child {
        background-color: var(--secondary);
        color: white;
        border: none;
        border-radius: 5px;
        padding: 10px 20px;
        font-weight: bold;
        transition: all 0.3s ease;
        box-shadow: 0 2px 5px rgba(0,0,0,0.2);
        width: 100%;
    }
    
    div.stButton > button:first-child:hover {
        background-color: #2980b9;
        color: white;
        transform: translateY(-2px);
        box-shadow: 0 4px 8px rgba(0,0,0,0.2);
    }
    
    /* Sidebar button styling */
    div[data-testid="stSidebar"] > div > div > button {
        background-color: var(--secondary);
        color: white;
        border: none;
        border-radius: 5px;
        padding: 10px 20px;
        font-weight: bold;
        transition: all 0.3s ease;
        box-shadow: 0 2px 5px rgba(0,0,0,0.2);
        width: 100%;
        margin-bottom: 10px;
    }
    
    div[data-testid="stSidebar"] > div > div > button:hover {
        background-color: #2980b9;
        color: white;
        transform: translateY(-2px);
        box-shadow: 0 4px 8px rgba(0,0,0,0.2);
    }
    
    /* Logout button styling */
    button[kind="secondary"] {
        background-color: var(--accent) !important;
        color: white !important;
    }
    
    button[kind="secondary"]:hover {
        background-color: #c0392b !important;
        color: white !important;
    }
    
    /* Success message styling */
    div.stAlert > div > div > div {
        background-color: var(--success) !important;
        color: white !important;
        border-radius: 5px;
        padding: 15px;
        box-shadow: 0 2px 5px rgba(0,0,0,0.2);
    }
    
    /* Metric card styling */
    div[data-testid="stMetric"] {
        background-color: var(--light);
        border-left: 5px solid var(--secondary);
        border-radius: 5px;
        padding: 15px;
        box-shadow: 0 2px 5px rgba(0,0,0,0.1);
    }
    
    /* Table styling */
    div[data-testid="stTable"] {
        border-radius: 5px;
        overflow: hidden;
        box-shadow: 0 2px 5px rgba(0,0,0,0.1);
    }
    
    div[data-testid="stTable"] table {
        width: 100%;
        border-collapse: collapse;
    }
    
    div[data-testid="stTable"] th {
        background-color: var(--secondary);
        color: white;
        padding: 12px 15px;
        text-align: left;
    }
    
    div[data-testid="stTable"] td {
        padding: 12px 15px;
        border-bottom: 1px solid #ddd;
    }
    
    div[data-testid="stTable"] tr:nth-child(even) {
        background-color: #f2f2f2;
    }
    
    div[data-testid="stTable"] tr:hover {
        background-color: #e2f0fb;
    }
    
    /* Form submit button styling */
    div[data-testid="stForm"] > div > div > div > button {
        background-color: var(--success);
        color: white;
        border: none;
        border-radius: 5px;
        padding: 10px 20px;
        font-weight: bold;
        transition: all 0.3s ease;
        box-shadow: 0 2px 5px rgba(0,0,0,0.2);
    }
    
    div[data-testid="stForm"] > div > div > div > button:hover {
        background-color: #27ae60;
        color: white;
        transform: translateY(-2px);
        box-shadow: 0 4px 8px rgba(0,0,0,0.2);
    }
    
    /* Text area styling */
    div[data-testid="stTextArea"] > div > div > textarea {
        border-radius: 5px;
        border: 1px solid #ddd;
        padding: 10px;
    }
    
    /* Header styling */
    .header-container {
        display: flex;
        align-items: center;
        justify-content: space-between;
        padding: 10px 0;
        border-bottom: 1px solid #e6e6e6;
        margin-bottom: 20px;
    }
    
    .header-title {
        color: var(--primary);
        text-align: center;
        font-size: 2rem;
        font-weight: bold;
    }
    
    /* Footer styling */
    .footer-container {
        text-align: center;
        padding: 10px;
        color: #666;
        background-color: var(--light);
        border-radius: 5px;
        margin-top: 30px;
    }
    
    .footer-container a {
        color: var(--secondary);
        text-decoration: none;
    }
    
    .footer-container a:hover {
        text-decoration: underline;
    }
    
    /* Sidebar styling */
    .sidebar-logo {
        text-align: center;
        margin-bottom: 20px;
    }
    
    .sidebar-welcome {
        color: var(--primary);
        text-align: center;
        font-size: 1.2rem;
        font-weight: bold;
        margin-bottom: 20px;
    }
    
    .sidebar-divider {
        border-top: 1px solid #e6e6e6;
        margin: 20px 0;
    }
    
    .sidebar-title {
        color: var(--primary);
        font-size: 1.1rem;
        font-weight: bold;
        margin-bottom: 15px;
    }
    
    /* Chart container styling */
    .chart-container {
        background-color: var(--light);
        border-radius: 5px;
        padding: 15px;
        box-shadow: 0 2px 5px rgba(0,0,0,0.1);
        margin-bottom: 20px;
    }
    
    .chart-title {
        color: var(--primary);
        font-size: 1.2rem;
        font-weight: bold;
        text-align: center;
        margin-bottom: 10px;
    }
    
    /* Notification badge */
    .notification-badge {
        position: absolute;
        top: 10px;
        right: 10px;
        background-color: var(--accent);
        color: white;
        border-radius: 50%;
        width: 24px;
        height: 24px;
        text-align: center;
        line-height: 24px;
        font-weight: bold;
    }
    
    /* Tab styling */
    .stTabs [data-baseweb="tab-list"] {
        background-color: var(--light);
        border-radius: 5px 5px 0 0;
    }
    
    .stTabs [data-baseweb="tab"] {
        background-color: var(--light);
        border-radius: 5px 5px 0 0;
        padding: 10px 20px;
        font-weight: bold;
    }
    
    .stTabs [data-baseweb="tab"][aria-selected="true"] {
        background-color: var(--secondary);
        color: white;
    }
    
    /* Search box styling */
    .stTextInput > div > div > input {
        border-radius: 5px;
        border: 1px solid #ddd;
        padding: 10px;
    }
    
    /* Dark mode styles */
    .dark-mode {
        background-color: #1e1e1e;
        color: white;
    }
    
    .dark-mode .stApp {
        background-color: #1e1e1e;
    }
    
    .dark-mode .stSidebar {
        background-color: #2d2d2d;
    }
    
    .dark-mode .stTextInput>div>div>input {
        color: white;
    }
    
    .dark-mode .stTextArea>div>div>textarea {
        color: white;
    }
    
    .dark-mode .stSelectbox>div>div>select {
        color: white;
    }
    
    .dark-mode .stMetric {
        background-color: #2d2d2d;
        color: white;
    }
    
    .dark-mode .stTable {
        background-color: #2d2d2d;
        color: white;
    }
    
    .dark-mode .stTable table {
        background-color: #2d2d2d;
        color: white;
    }
    
    .dark-mode .stTable th {
        background-color: var(--primary);
        color: white;
    }
    
    .dark-mode .stTable td {
        border-bottom: 1px solid #444;
    }
    
    .dark-mode .stTable tr:nth-child(even) {
        background-color: #333;
    }
    
    .dark-mode .stTable tr:hover {
        background-color: #444;
    }
    </style>
    """, unsafe_allow_html=True)

# Authentication Page Functions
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
            st.info("Sign up or sign in to view our premium plans!")
    
    # Features section
    st.markdown("<br><br>", unsafe_allow_html=True)
    st.markdown("## Why Choose BroadConnect?")
    
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.markdown("""
        <div class="feature-card">
            <div class="feature-icon">⚡</div>
            <h3>Ultra-Fast Speeds</h3>
            <p>Up to 1 Gbps download speeds for seamless streaming and gaming.</p>
        </div>
        """, unsafe_allow_html=True)
    
    with col2:
        st.markdown("""
        <div class="feature-card">
            <div class="feature-icon">🌐</div>
            <h3>Unlimited Data</h3>
            <p>No data caps, no throttling. Use as much internet as you need.</p>
        </div>
        """, unsafe_allow_html=True)
    
    with col3:
        st.markdown("""
        <div class="feature-card">
            <div class="feature-icon">🛡️</div>
            <h3>Reliable Connection</h3>
            <p>99.9% uptime guarantee with redundant network infrastructure.</p>
        </div>
        """, unsafe_allow_html=True)
    
    with col4:
        st.markdown("""
        <div class="feature-card">
            <div class="feature-icon">🎧</div>
            <h3>24/7 Support</h3>
            <p>Round-the-clock technical support from our expert team.</p>
        </div>
        """, unsafe_allow_html=True)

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
            st.markdown("### Sign In")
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
                        
                        # Initialize dashboard data based on role
                        if user["role"] == "admin":
                            init_admin_data()
                        else:
                            init_user_data()
                            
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
            st.markdown("### Create Your Account")
            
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
            st.markdown("### Reset Your Password")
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
                            st.markdown(f'<div class="info-alert"><strong>Demo Link:</strong><br><a href="{reset_link}" target="_blank">{reset_link}</a></div>', unsafe_allow_html=True)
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
            st.stop()
    
    reset_token = st.session_state.get("reset_token", "")
    
    if not reset_token:
        st.error("No reset token found. Please use the link from your email.")
        col1, col2, col3 = st.columns([1,2,1])
        with col2:
            if st.button("Request New Reset", use_container_width=True):
                navigate_to("forgot_password")
                st.stop()
    else:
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
                st.markdown("### Enter New Password")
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
                                st.stop()
                        
                        except jwt.ExpiredSignatureError:
                            st.markdown('<div class="error-alert">Reset link has expired. Please request a new one.</div>', unsafe_allow_html=True)
                        except jwt.InvalidTokenError:
                            st.markdown('<div class="error-alert">Invalid reset link</div>', unsafe_allow_html=True)
                        except Exception as e:
                            st.markdown('<div class="error-alert">Password reset failed. Please try again.</div>', unsafe_allow_html=True)
            
            st.markdown("---")
            if st.button("Cancel Reset", use_container_width=True):
                st.session_state.reset_token = None
                navigate_to("signin")
                st.stop()

# Admin Dashboard Functions
def init_admin_data():
    if "plans" not in st.session_state:
        st.session_state.plans = [
            {"Plan": "Basic", "Price": "₹499", "Validity": "30 days", "Speed": 50, "Data": 100, "Calls": 500},
            {"Plan": "Premium", "Price": "₹999", "Validity": "30 days", "Speed": 100, "Data": 500, "Calls": 1000},
            {"Plan": "Ultra", "Price": "₹1499", "Validity": "30 days", "Speed": 300, "Data": 1000, "Calls": 2000},
        ]
    
    if "customers" not in st.session_state:
        st.session_state.customers = [
            {"Customer ID": "C001", "Name": "John Doe", "Email": "john@example.com", "Status": "Active"},
            {"Customer ID": "C002", "Name": "Alice Smith", "Email": "alice@example.com", "Status": "Inactive"},
            {"Customer ID": "C003", "Name": "Ravi Kumar", "Email": "ravi@example.com", "Status": "Active"},
        ]
    
    if "subscriptions" not in st.session_state:
        st.session_state.subscriptions = [
            {"Subscription ID": "S001", "Customer": "John Doe", "Plan": "Premium", "Status": "Active"},
            {"Subscription ID": "S002", "Customer": "Alice Smith", "Plan": "Basic", "Status": "Expired"},
            {"Subscription ID": "S003", "Customer": "Ravi Kumar", "Plan": "Ultra", "Status": "Active"},
        ]

def show_admin_dashboard():
    st.sidebar.title("📡 Broadband Admin Portal")
    
    # Admin Navigation
    if st.sidebar.button("Dashboard"):
        navigate_to("dashboard")
    if st.sidebar.button("Plans"):
        navigate_to("admin_plans")
    if st.sidebar.button("Customers"):
        navigate_to("admin_customers")
    if st.sidebar.button("Subscriptions"):
        navigate_to("admin_subscriptions")
    if st.sidebar.button("Analytics"):
        navigate_to("admin_analytics")
    if st.sidebar.button("Profile"):
        navigate_to("admin_profile")
    if st.sidebar.button("Tickets"):
        navigate_to("admin_tickets")
    
    # Logout button at the bottom
    st.sidebar.markdown("<br><br>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    st.header("📊 Admin Dashboard")
    
    col1, col2, col3, col4 = st.columns(4)
    col1.metric("Total Plans", len(st.session_state.plans))
    col2.metric("Active Subscriptions", sum(1 for s in st.session_state.subscriptions if s["Status"]=="Active"))
    col3.metric("Monthly Revenue", "₹1.2M")
    col4.metric("Total Users", len(st.session_state.customers))
    
    # Grouped Bar chart Plans vs Subscriptions, Speed, Data, Calls
    st.subheader("📊 Plan Comparison Overview")
    df_plans = pd.DataFrame(st.session_state.plans)
    df_counts = pd.Series([s["Plan"] for s in st.session_state.subscriptions]).value_counts().rename_axis("Plan").reset_index(name="Subscriptions")
    df_merged = pd.merge(df_plans, df_counts, on="Plan", how="left").fillna(0)
    
    fig, ax = plt.subplots(figsize=(8,6))
    bar_width = 0.2
    x = range(len(df_merged))
    ax.bar([i - 1.5*bar_width for i in x], df_merged["Subscriptions"], width=bar_width, label="Subscriptions")
    ax.bar([i - 0.5*bar_width for i in x], df_merged["Speed"], width=bar_width, label="Speed (Mbps)")
    ax.bar([i + 0.5*bar_width for i in x], df_merged["Data"], width=bar_width, label="Data (GB)")
    ax.bar([i + 1.5*bar_width for i in x], df_merged["Calls"], width=bar_width, label="Calls (min)")
    ax.set_xticks(x)
    ax.set_xticklabels(df_merged["Plan"])
    ax.set_ylabel("Values")
    ax.set_title("Plans vs Subscriptions, Speed, Data, Calls")
    ax.legend()
    st.pyplot(fig)

def show_admin_plans():
    st.sidebar.title("📡 Broadband Admin Portal")
    
    # Admin Navigation
    if st.sidebar.button("Dashboard"):
        navigate_to("dashboard")
    if st.sidebar.button("Plans"):
        navigate_to("admin_plans")
    if st.sidebar.button("Customers"):
        navigate_to("admin_customers")
    if st.sidebar.button("Subscriptions"):
        navigate_to("admin_subscriptions")
    if st.sidebar.button("Analytics"):
        navigate_to("admin_analytics")
    if st.sidebar.button("Profile"):
        navigate_to("admin_profile")
    if st.sidebar.button("Tickets"):
        navigate_to("admin_tickets")
    
    # Logout button at the bottom
    st.sidebar.markdown("<br><br>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    st.header("📦 Plans Management")
    st.subheader("All Available Plans")
    st.dataframe(pd.DataFrame(st.session_state.plans))
    st.write("---")
    
    col1, col2, col3 = st.columns(3)
    
    # Add Plan
    with col1:
        st.subheader("➕ Add Plan")
        with st.form("add_plan_form"):
            name = st.text_input("Plan Name")
            price = st.text_input("Price")
            validity = st.text_input("Validity")
            speed = st.number_input("Speed (Mbps)", min_value=1, value=50)
            data = st.number_input("Data (GB)", min_value=1, value=100)
            calls = st.number_input("Calls (min)", min_value=1, value=500)
            add_btn = st.form_submit_button("Add")
            if add_btn and name and price and validity:
                st.session_state.plans.append({"Plan": name, "Price": price, "Validity": validity, "Speed": speed, "Data": data, "Calls": calls})
                st.success(f"✅ Added: {name}")
    
    # Update Plan
    with col2:
        st.subheader("✏ Update Plan")
        if st.session_state.plans:
            plan_names = [p["Plan"] for p in st.session_state.plans]
            selected_plan = st.selectbox("Select Plan", plan_names, key="update_select")
            plan_data = next((p for p in st.session_state.plans if p["Plan"] == selected_plan), None)
            if plan_data:
                with st.form("update_plan_form"):
                    new_name = st.text_input("New Plan Name", plan_data["Plan"])
                    new_price = st.text_input("New Price", plan_data["Price"])
                    new_validity = st.text_input("New Validity", plan_data["Validity"])
                    new_speed = st.number_input("New Speed", min_value=1, value=int(plan_data.get("Speed", 50)))
                    new_data = st.number_input("New Data (GB)", min_value=1, value=int(plan_data.get("Data", 100)))
                    new_calls = st.number_input("New Calls (min)", min_value=1, value=int(plan_data.get("Calls", 500)))
                    update_btn = st.form_submit_button("Update")
                    if update_btn:
                        plan_data.update({"Plan": new_name, "Price": new_price, "Validity": new_validity, "Speed": new_speed, "Data": new_data, "Calls": new_calls})
                        st.success(f"✅ Updated: {new_name}")
    
    # Delete Plan
    with col3:
        st.subheader("🗑 Delete Plan")
        if st.session_state.plans:
            plan_names = [p["Plan"] for p in st.session_state.plans]
            delete_plan = st.selectbox("Select Plan", plan_names, key="delete_select")
            if st.button("Delete Plan"):
                st.session_state.plans = [p for p in st.session_state.plans if p["Plan"] != delete_plan]
                st.warning(f"❌ Deleted: {delete_plan}")

def show_admin_customers():
    st.sidebar.title("📡 Broadband Admin Portal")
    
    # Admin Navigation
    if st.sidebar.button("Dashboard"):
        navigate_to("dashboard")
    if st.sidebar.button("Plans"):
        navigate_to("admin_plans")
    if st.sidebar.button("Customers"):
        navigate_to("admin_customers")
    if st.sidebar.button("Subscriptions"):
        navigate_to("admin_subscriptions")
    if st.sidebar.button("Analytics"):
        navigate_to("admin_analytics")
    if st.sidebar.button("Profile"):
        navigate_to("admin_profile")
    if st.sidebar.button("Tickets"):
        navigate_to("admin_tickets")
    
    # Logout button at the bottom
    st.sidebar.markdown("<br><br>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    st.header("👥 Customers")
    st.subheader("All Customers")
    st.dataframe(pd.DataFrame(st.session_state.customers))
    st.write("---")
    
    col1, col2, col3 = st.columns(3)
    
    # Add Customer
    with col1:
        st.subheader("➕ Add Customer")
        with st.form("add_customer_form"):
            cust_id = st.text_input("Customer ID")
            name = st.text_input("Name")
            email = st.text_input("Email")
            status = st.selectbox("Status", ["Active", "Inactive"])
            add_btn = st.form_submit_button("Add")
            if add_btn and cust_id and name and email:
                st.session_state.customers.append({"Customer ID": cust_id, "Name": name, "Email": email, "Status": status})
                st.success(f"✅ Added: {name}")
    
    # Update Customer
    with col2:
        st.subheader("✏ Update Customer")
        if st.session_state.customers:
            cust_names = [c["Name"] for c in st.session_state.customers]
            selected_cust = st.selectbox("Select Customer", cust_names, key="update_customer_select")
            cust_data = next((c for c in st.session_state.customers if c["Name"] == selected_cust), None)
            if cust_data:
                with st.form("update_customer_form"):
                    new_name = st.text_input("New Name", cust_data["Name"])
                    new_email = st.text_input("New Email", cust_data["Email"])
                    new_status = st.selectbox("New Status", ["Active", "Inactive"], index=0 if cust_data["Status"]=="Active" else 1)
                    update_btn = st.form_submit_button("Update")
                    if update_btn:
                        cust_data.update({"Name": new_name, "Email": new_email, "Status": new_status})
                        st.success(f"✅ Updated: {new_name}")
    
    # Delete Customer
    with col3:
        st.subheader("🗑 Delete Customer")
        if st.session_state.customers:
            cust_names = [c["Name"] for c in st.session_state.customers]
            delete_cust = st.selectbox("Select Customer", cust_names, key="delete_customer_select")
            if st.button("Delete Customer"):
                st.session_state.customers = [c for c in st.session_state.customers if c["Name"] != delete_cust]
                st.warning(f"❌ Deleted: {delete_cust}")

def show_admin_subscriptions():
    st.sidebar.title("📡 Broadband Admin Portal")
    
    # Admin Navigation
    if st.sidebar.button("Dashboard"):
        navigate_to("dashboard")
    if st.sidebar.button("Plans"):
        navigate_to("admin_plans")
    if st.sidebar.button("Customers"):
        navigate_to("admin_customers")
    if st.sidebar.button("Subscriptions"):
        navigate_to("admin_subscriptions")
    if st.sidebar.button("Analytics"):
        navigate_to("admin_analytics")
    if st.sidebar.button("Profile"):
        navigate_to("admin_profile")
    if st.sidebar.button("Tickets"):
        navigate_to("admin_tickets")
    
    # Logout button at the bottom
    st.sidebar.markdown("<br><br>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    st.header("🔑 Subscriptions")
    
    # Summary Cards
    total_subs = len(st.session_state.subscriptions)
    active_subs = sum(1 for s in st.session_state.subscriptions if s["Status"]=="Active")
    expired_subs = total_subs - active_subs
    
    col1, col2, col3 = st.columns(3)
    col1.metric("Total Subscriptions", total_subs)
    col2.metric("Active Subscriptions", active_subs)
    col3.metric("Expired Subscriptions", expired_subs)
    
    # Bar Chart
    st.subheader("📊 Active vs Expired Subscriptions")
    fig, ax = plt.subplots()
    categories = ["Active", "Expired"]
    values = [active_subs, expired_subs]
    colors = ["#61a5c2", "#89c2d9"]
    ax.bar(categories, values, color=colors)
    ax.set_ylabel("Count")
    ax.set_title("Subscriptions Status Overview")
    st.pyplot(fig)
    
    st.write("---")
    st.subheader("All Subscriptions")
    st.dataframe(pd.DataFrame(st.session_state.subscriptions))
    st.write("---")
    
    col1, col2, col3 = st.columns(3)
    
    # Add Subscription
    with col1:
        st.subheader("➕ Add Subscription")
        with st.form("add_subscription_form"):
            sub_id = st.text_input("Subscription ID")
            cust_names = [c["Name"] for c in st.session_state.customers]
            selected_cust = st.selectbox("Customer", cust_names)
            plan_names = [p["Plan"] for p in st.session_state.plans]
            selected_plan = st.selectbox("Plan", plan_names)
            status = st.selectbox("Status", ["Active", "Expired"])
            add_btn = st.form_submit_button("Add")
            if add_btn and sub_id and selected_cust and selected_plan:
                st.session_state.subscriptions.append({"Subscription ID": sub_id, "Customer": selected_cust, "Plan": selected_plan, "Status": status})
                st.success(f"✅ Added subscription {sub_id} for {selected_cust}")
    
    # Update Subscription
    with col2:
        st.subheader("✏ Update Subscription")
        if st.session_state.subscriptions:
            sub_ids = [s["Subscription ID"] for s in st.session_state.subscriptions]
            selected_sub = st.selectbox("Select Subscription", sub_ids, key="update_sub_select")
            sub_data = next((s for s in st.session_state.subscriptions if s["Subscription ID"] == selected_sub), None)
            if sub_data:
                with st.form("update_subscription_form"):
                    new_cust = st.selectbox("Customer", [c["Name"] for c in st.session_state.customers], index=[c["Name"] for c in st.session_state.customers].index(sub_data["Customer"]))
                    new_plan = st.selectbox("Plan", [p["Plan"] for p in st.session_state.plans], index=[p["Plan"] for p in st.session_state.plans].index(sub_data["Plan"]))
                    new_status = st.selectbox("Status", ["Active", "Expired"], index=0 if sub_data["Status"]=="Active" else 1)
                    update_btn = st.form_submit_button("Update")
                    if update_btn:
                        sub_data.update({"Customer": new_cust, "Plan": new_plan, "Status": new_status})
                        st.success(f"✅ Updated subscription {selected_sub}")
    
    # Delete Subscription
    with col3:
        st.subheader("🗑 Delete Subscription")
        if st.session_state.subscriptions:
            sub_ids = [s["Subscription ID"] for s in st.session_state.subscriptions]
            delete_sub = st.selectbox("Select Subscription", sub_ids, key="delete_sub_select")
            if st.button("Delete Subscription"):
                st.session_state.subscriptions = [s for s in st.session_state.subscriptions if s["Subscription ID"] != delete_sub]
                st.warning(f"❌ Deleted subscription {delete_sub}")

def show_admin_analytics():
    st.sidebar.title("📡 Broadband Admin Portal")
    
    # Admin Navigation
    if st.sidebar.button("Dashboard"):
        navigate_to("dashboard")
    if st.sidebar.button("Plans"):
        navigate_to("admin_plans")
    if st.sidebar.button("Customers"):
        navigate_to("admin_customers")
    if st.sidebar.button("Subscriptions"):
        navigate_to("admin_subscriptions")
    if st.sidebar.button("Analytics"):
        navigate_to("admin_analytics")
    if st.sidebar.button("Profile"):
        navigate_to("admin_profile")
    if st.sidebar.button("Tickets"):
        navigate_to("admin_tickets")
    
    # Logout button at the bottom
    st.sidebar.markdown("<br><br>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    st.header("📈 Analytics")
    
    # Bar Chart Distribution
    st.subheader("User Distribution by Plan")
    plan_counts = pd.Series([s["Plan"] for s in st.session_state.subscriptions]).value_counts()
    fig, ax = plt.subplots()
    ax.bar(plan_counts.index, plan_counts.values, color="#61a5c2")
    ax.set_ylabel("Number of Users")
    ax.set_title("User Distribution by Plan")
    st.pyplot(fig)
    
    # Monthly Revenue Visualization (Dynamic)
    st.subheader("Monthly Revenue Generated")
    # Convert price string like '₹499' to int 499
    plan_prices = {p["Plan"]: int(p["Price"].replace("₹", "")) for p in st.session_state.plans}
    # Calculate revenue = sum of active subscriptions' plan price
    current_revenue = sum(plan_prices[s["Plan"]] for s in st.session_state.subscriptions if s["Status"] == "Active")
    # Dummy monthly growth pattern (you can replace with actual dates later)
    revenue_data = pd.DataFrame({
        "Month": ["Jan", "Feb", "Mar", "Apr", "May"],
        "Revenue": [current_revenue * 0.8, current_revenue * 0.9,
                    current_revenue, current_revenue * 1.1, current_revenue * 1.2]
    })
    fig2, ax2 = plt.subplots()
    ax2.plot(revenue_data["Month"], revenue_data["Revenue"], marker="o", color="#007BFF")
    ax2.set_ylabel("Revenue (₹)")
    ax2.set_title("Monthly Revenue Generated")
    st.pyplot(fig2)
    
    # Subscriptions Usage Trend
    st.subheader("Subscriptions Usage Trend")
    trend = pd.DataFrame({
        "Month": ["Jan", "Feb", "Mar", "Apr", "May"],
        "Active": [5, 7, 8, 6, 9],
        "Expired": [2, 1, 3, 2, 1]
    })
    fig3, ax3 = plt.subplots()
    ax3.plot(trend["Month"], trend["Active"], marker="o", label="Active", color="#61a5c2")
    ax3.plot(trend["Month"], trend["Expired"], marker="o", label="Expired", color="#89c2d9")
    ax3.set_ylabel("Subscriptions")
    ax3.set_title("Monthly Subscription Trend")
    ax3.legend()
    st.pyplot(fig3)

def show_admin_profile():
    st.sidebar.title("📡 Broadband Admin Portal")
    
    # Admin Navigation
    if st.sidebar.button("Dashboard"):
        navigate_to("dashboard")
    if st.sidebar.button("Plans"):
        navigate_to("admin_plans")
    if st.sidebar.button("Customers"):
        navigate_to("admin_customers")
    if st.sidebar.button("Subscriptions"):
        navigate_to("admin_subscriptions")
    if st.sidebar.button("Analytics"):
        navigate_to("admin_analytics")
    if st.sidebar.button("Profile"):
        navigate_to("admin_profile")
    if st.sidebar.button("Tickets"):
        navigate_to("admin_tickets")
    
    # Logout button at the bottom
    st.sidebar.markdown("<br><br>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    st.header("👤 Admin Profile")
    st.subheader("Admin Details")
    st.write("Name: Bhavana Balla")
    st.write("Email: admin@broadband.com")
    st.write("Role: Super Admin")

def show_admin_tickets():
    st.sidebar.title("📡 Broadband Admin Portal")
    
    # Admin Navigation
    if st.sidebar.button("Dashboard"):
        navigate_to("dashboard")
    if st.sidebar.button("Plans"):
        navigate_to("admin_plans")
    if st.sidebar.button("Customers"):
        navigate_to("admin_customers")
    if st.sidebar.button("Subscriptions"):
        navigate_to("admin_subscriptions")
    if st.sidebar.button("Analytics"):
        navigate_to("admin_analytics")
    if st.sidebar.button("Profile"):
        navigate_to("admin_profile")
    if st.sidebar.button("Tickets"):
        navigate_to("admin_tickets")
    
    # Logout button at the bottom
    st.sidebar.markdown("<br><br>", unsafe_allow_html=True)
    if st.sidebar.button("🚪 Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    st.header("🎫 User Tickets")
    st.subheader("Raised Issues by Users")
    st.info("This section will display all tickets raised by users once the backend is connected.")
    
    # Placeholder table
    tickets_placeholder = pd.DataFrame({
        "Ticket ID": [],
        "User": [],
        "Issue": [],
        "Status": []
    })
    st.dataframe(tickets_placeholder)

# User Dashboard Functions
def init_user_data():
    if "page" not in st.session_state:
        st.session_state.page = "user_dashboard"
    if "logged_in" not in st.session_state:
        st.session_state.logged_in = True
    if "dark_mode" not in st.session_state:
        st.session_state.dark_mode = False
    if "notifications" not in st.session_state:
        st.session_state.notifications = [
            {"id": 1, "message": "Your bill is due in 3 days", "read": False, "type": "warning"},
            {"id": 2, "message": "New plan available", "read": False, "type": "info"},
            {"id": 3, "message": "Network maintenance scheduled", "read": True, "type": "info"}
        ]

def show_user_dashboard():
    # Apply dark mode if enabled
    if st.session_state.dark_mode:
        dark_mode_css = """
        <style>
            body {
                background-color: #1e1e1e;
                color: white;
            }
            .stApp {
                background-color: #1e1e1e;
            }
            .stSidebar {
                background-color: #2d2d2d;
            }
            .stTextInput>div>div>input {
                color: white;
            }
            .stTextArea>div>div>textarea {
                color: white;
            }
            .stSelectbox>div>div>select {
                color: white;
            }
            .stMetric {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable table {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable th {
                background-color: #2c3e50;
                color: white;
            }
            .stTable td {
                border-bottom: 1px solid #444;
            }
            .stTable tr:nth-child(even) {
                background-color: #333;
            }
            .stTable tr:hover {
                background-color: #444;
            }
        </style>
        """
        st.markdown(dark_mode_css, unsafe_allow_html=True)
    
    # User Sidebar
    st.sidebar.markdown("<div class='sidebar-logo'><img src='https://via.placeholder.com/150' width='150'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-welcome'>👤 Welcome, User!</div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-title'>Navigation</div>", unsafe_allow_html=True)
    
    if st.sidebar.button("Dashboard"):
        navigate_to("user_dashboard")
    if st.sidebar.button("User Info & Plan"):
        navigate_to("user_info")
    if st.sidebar.button("Data Analytics"):
        navigate_to("user_analytics")
    if st.sidebar.button("Recommended Plans (ML)"):
        navigate_to("user_recommendations")
    if st.sidebar.button("Support"):
        navigate_to("user_support")
    if st.sidebar.button("Payments & History"):
        navigate_to("user_payments")
    if st.sidebar.button("Speed Test"):
        navigate_to("user_speed_test")
    if st.sidebar.button("Notifications"):
        navigate_to("user_notifications")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    
    # Dark mode toggle
    dark_mode = st.sidebar.checkbox("Dark Mode", value=st.session_state.dark_mode)
    st.session_state.dark_mode = dark_mode
    
    # Search feature
    st.sidebar.markdown("<div class='sidebar-title'>Search</div>", unsafe_allow_html=True)
    search_query = st.sidebar.text_input("Search", placeholder="Search for features...")
    if search_query:
        st.sidebar.write("Search Results:")
        if "dashboard" in search_query.lower():
            if st.sidebar.button("Go to Dashboard", key="search_dashboard"):
                navigate_to("user_dashboard")
        if "plan" in search_query.lower():
            if st.sidebar.button("View Plans", key="search_plan"):
                navigate_to("user_info")
        if "analytics" in search_query.lower():
            if st.sidebar.button("View Analytics", key="search_analytics"):
                navigate_to("user_analytics")
        if "speed" in search_query.lower():
            if st.sidebar.button("Run Speed Test", key="search_speed"):
                navigate_to("user_speed_test")
        if "notification" in search_query.lower():
            if st.sidebar.button("View Notifications", key="search_notif"):
                navigate_to("user_notifications")
        if "payment" in search_query.lower():
            if st.sidebar.button("View Payments", key="search_payment"):
                navigate_to("user_payments")
        if "support" in search_query.lower():
            if st.sidebar.button("Contact Support", key="search_support"):
                navigate_to("user_support")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    # User Header
    col1, col2, col3 = st.columns([1, 4, 1])
    with col1:
        st.image("https://via.placeholder.com/50", width=50)  # User icon placeholder
    with col2:
        st.markdown("<div class='header-title'>Broadband Portal</div>", unsafe_allow_html=True)
    with col3:
        # Notification badge
        notification_count = sum(1 for n in st.session_state.notifications if not n["read"])
        if notification_count > 0:
            st.markdown(f"""
            <div class="notification-badge">{notification_count}</div>
            """, unsafe_allow_html=True)
        if st.button("Logout", key="header_logout"):
            st.session_state.clear()
            navigate_to("home")
    
    # User Dashboard Content
    st.markdown("<h2 style='color: #2c3e50;'>User Dashboard</h2>", unsafe_allow_html=True)
    st.write("Welcome to your Broadband Subscription Dashboard!")
    st.write("Use the sidebar to navigate through different sections.")
    
    # Quick stats
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        st.metric("Current Plan", "Premium 100 Mbps")
    with col2:
        st.metric("Data Usage", "45/100 GB")
    with col3:
        st.metric("Days Left", "12 days")
    with col4:
        st.metric("Monthly Cost", "₹999")
    
    # Quick actions
    st.subheader("Quick Actions")
    col1, col2, col3, col4 = st.columns(4)
    with col1:
        if st.button("Recharge"):
            navigate_to("user_payments")
    with col2:
        if st.button("Upgrade Plan"):
            navigate_to("user_recommendations")
    with col3:
        if st.button("View Usage"):
            navigate_to("user_analytics")
    with col4:
        if st.button("Get Support"):
            navigate_to("user_support")
    
    # Recent activity
    st.subheader("Recent Activity")
    activity_data = {
        "Date": ["Today", "Yesterday", "2 days ago", "3 days ago"],
        "Activity": [
            "Logged in from new device",
            "Payment of ₹999 received",
            "Plan upgraded to Premium",
            "Support ticket resolved"
        ]
    }
    st.table(activity_data)
    
    # User Footer
    show_user_footer()

def show_user_info():
    # Apply dark mode if enabled
    if st.session_state.dark_mode:
        dark_mode_css = """
        <style>
            body {
                background-color: #1e1e1e;
                color: white;
            }
            .stApp {
                background-color: #1e1e1e;
            }
            .stSidebar {
                background-color: #2d2d2d;
            }
            .stTextInput>div>div>input {
                color: white;
            }
            .stTextArea>div>div>textarea {
                color: white;
            }
            .stSelectbox>div>div>select {
                color: white;
            }
            .stMetric {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable table {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable th {
                background-color: #2c3e50;
                color: white;
            }
            .stTable td {
                border-bottom: 1px solid #444;
            }
            .stTable tr:nth-child(even) {
                background-color: #333;
            }
            .stTable tr:hover {
                background-color: #444;
            }
        </style>
        """
        st.markdown(dark_mode_css, unsafe_allow_html=True)
    
    # User Sidebar
    st.sidebar.markdown("<div class='sidebar-logo'><img src='https://via.placeholder.com/150' width='150'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-welcome'>👤 Welcome, User!</div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-title'>Navigation</div>", unsafe_allow_html=True)
    
    if st.sidebar.button("Dashboard"):
        navigate_to("user_dashboard")
    if st.sidebar.button("User Info & Plan"):
        navigate_to("user_info")
    if st.sidebar.button("Data Analytics"):
        navigate_to("user_analytics")
    if st.sidebar.button("Recommended Plans (ML)"):
        navigate_to("user_recommendations")
    if st.sidebar.button("Support"):
        navigate_to("user_support")
    if st.sidebar.button("Payments & History"):
        navigate_to("user_payments")
    if st.sidebar.button("Speed Test"):
        navigate_to("user_speed_test")
    if st.sidebar.button("Notifications"):
        navigate_to("user_notifications")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    
    # Dark mode toggle
    dark_mode = st.sidebar.checkbox("Dark Mode", value=st.session_state.dark_mode)
    st.session_state.dark_mode = dark_mode
    
    # Search feature
    st.sidebar.markdown("<div class='sidebar-title'>Search</div>", unsafe_allow_html=True)
    search_query = st.sidebar.text_input("Search", placeholder="Search for features...")
    if search_query:
        st.sidebar.write("Search Results:")
        if "dashboard" in search_query.lower():
            if st.sidebar.button("Go to Dashboard", key="search_dashboard"):
                navigate_to("user_dashboard")
        if "plan" in search_query.lower():
            if st.sidebar.button("View Plans", key="search_plan"):
                navigate_to("user_info")
        if "analytics" in search_query.lower():
            if st.sidebar.button("View Analytics", key="search_analytics"):
                navigate_to("user_analytics")
        if "speed" in search_query.lower():
            if st.sidebar.button("Run Speed Test", key="search_speed"):
                navigate_to("user_speed_test")
        if "notification" in search_query.lower():
            if st.sidebar.button("View Notifications", key="search_notif"):
                navigate_to("user_notifications")
        if "payment" in search_query.lower():
            if st.sidebar.button("View Payments", key="search_payment"):
                navigate_to("user_payments")
        if "support" in search_query.lower():
            if st.sidebar.button("Contact Support", key="search_support"):
                navigate_to("user_support")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    # User Header
    col1, col2, col3 = st.columns([1, 4, 1])
    with col1:
        st.image("https://via.placeholder.com/50", width=50)  # User icon placeholder
    with col2:
        st.markdown("<div class='header-title'>Broadband Portal</div>", unsafe_allow_html=True)
    with col3:
        # Notification badge
        notification_count = sum(1 for n in st.session_state.notifications if not n["read"])
        if notification_count > 0:
            st.markdown(f"""
            <div class="notification-badge">{notification_count}</div>
            """, unsafe_allow_html=True)
        if st.button("Logout", key="header_logout"):
            st.session_state.clear()
            navigate_to("home")
    
    # User Info Content
    st.markdown("<h2 style='color: #2c3e50;'>User Information & Current Plan</h2>", unsafe_allow_html=True)
    
    # Create tabs for different sections
    tab1, tab2, tab3 = st.tabs(["Profile", "Plan Details", "Settings"])
    
    with tab1:
        col1, col2 = st.columns([1, 2])
        with col1:
            st.image("https://via.placeholder.com/150", width=150)
            st.file_uploader("Change Profile Picture", type=["jpg", "png"])
        with col2:
            st.subheader("Personal Information")
            st.text_input("Full Name", value="John Doe")
            st.text_input("Email", value="john.doe@example.com")
            st.text_input("Phone", value="+91 9876543210")
            st.text_area("Address", value="123 Main Street, City, State")
    
    with tab2:
        st.subheader("Current Plan Details")
        col1, col2, col3 = st.columns(3)
        with col1:
            st.metric("Current Plan", "Premium 100 Mbps")
        with col2:
            st.metric("Monthly Cost", "₹999")
        with col3:
            st.metric("Validity", "28 Days")
        
        st.subheader("Plan Features")
        st.write("✓ Unlimited Data")
        st.write("✓ 100 Mbps Download Speed")
        st.write("✓ 50 Mbps Upload Speed")
        st.write("✓ Free Router")
        st.write("✓ 24/7 Customer Support")
        
        if st.button("Upgrade Plan"):
            navigate_to("user_recommendations")
    
    with tab3:
        st.subheader("Account Settings")
        st.checkbox("Email Notifications", value=True)
        st.checkbox("SMS Alerts", value=True)
        st.checkbox("Auto-renew Subscription", value=True)
        if st.button("Change Password"):
            st.success("Password change link sent to your email!")
    
    # User Footer
    show_user_footer()

def show_user_analytics():
    # Apply dark mode if enabled
    if st.session_state.dark_mode:
        dark_mode_css = """
        <style>
            body {
                background-color: #1e1e1e;
                color: white;
            }
            .stApp {
                background-color: #1e1e1e;
            }
            .stSidebar {
                background-color: #2d2d2d;
            }
            .stTextInput>div>div>input {
                color: white;
            }
            .stTextArea>div>div>textarea {
                color: white;
            }
            .stSelectbox>div>div>select {
                color: white;
            }
            .stMetric {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable table {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable th {
                background-color: #2c3e50;
                color: white;
            }
            .stTable td {
                border-bottom: 1px solid #444;
            }
            .stTable tr:nth-child(even) {
                background-color: #333;
            }
            .stTable tr:hover {
                background-color: #444;
            }
        </style>
        """
        st.markdown(dark_mode_css, unsafe_allow_html=True)
    
    # User Sidebar
    st.sidebar.markdown("<div class='sidebar-logo'><img src='https://via.placeholder.com/150' width='150'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-welcome'>👤 Welcome, User!</div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-title'>Navigation</div>", unsafe_allow_html=True)
    
    if st.sidebar.button("Dashboard"):
        navigate_to("user_dashboard")
    if st.sidebar.button("User Info & Plan"):
        navigate_to("user_info")
    if st.sidebar.button("Data Analytics"):
        navigate_to("user_analytics")
    if st.sidebar.button("Recommended Plans (ML)"):
        navigate_to("user_recommendations")
    if st.sidebar.button("Support"):
        navigate_to("user_support")
    if st.sidebar.button("Payments & History"):
        navigate_to("user_payments")
    if st.sidebar.button("Speed Test"):
        navigate_to("user_speed_test")
    if st.sidebar.button("Notifications"):
        navigate_to("user_notifications")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    
    # Dark mode toggle
    dark_mode = st.sidebar.checkbox("Dark Mode", value=st.session_state.dark_mode)
    st.session_state.dark_mode = dark_mode
    
    # Search feature
    st.sidebar.markdown("<div class='sidebar-title'>Search</div>", unsafe_allow_html=True)
    search_query = st.sidebar.text_input("Search", placeholder="Search for features...")
    if search_query:
        st.sidebar.write("Search Results:")
        if "dashboard" in search_query.lower():
            if st.sidebar.button("Go to Dashboard", key="search_dashboard"):
                navigate_to("user_dashboard")
        if "plan" in search_query.lower():
            if st.sidebar.button("View Plans", key="search_plan"):
                navigate_to("user_info")
        if "analytics" in search_query.lower():
            if st.sidebar.button("View Analytics", key="search_analytics"):
                navigate_to("user_analytics")
        if "speed" in search_query.lower():
            if st.sidebar.button("Run Speed Test", key="search_speed"):
                navigate_to("user_speed_test")
        if "notification" in search_query.lower():
            if st.sidebar.button("View Notifications", key="search_notif"):
                navigate_to("user_notifications")
        if "payment" in search_query.lower():
            if st.sidebar.button("View Payments", key="search_payment"):
                navigate_to("user_payments")
        if "support" in search_query.lower():
            if st.sidebar.button("Contact Support", key="search_support"):
                navigate_to("user_support")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    # User Header
    col1, col2, col3 = st.columns([1, 4, 1])
    with col1:
        st.image("https://via.placeholder.com/50", width=50)  # User icon placeholder
    with col2:
        st.markdown("<div class='header-title'>Broadband Portal</div>", unsafe_allow_html=True)
    with col3:
        # Notification badge
        notification_count = sum(1 for n in st.session_state.notifications if not n["read"])
        if notification_count > 0:
            st.markdown(f"""
            <div class="notification-badge">{notification_count}</div>
            """, unsafe_allow_html=True)
        if st.button("Logout", key="header_logout"):
            st.session_state.clear()
            navigate_to("home")
    
    # User Analytics Content
    st.markdown("<h2 style='color: #2c3e50;'>Data Analytics</h2>", unsafe_allow_html=True)
    st.write("Your data usage trends and broadband analytics will be shown here.")
    
    # Real-time usage
    st.subheader("Real-time Usage")
    current_usage = st.slider("Current Usage (GB)", 0, 100, 45)
    st.progress(current_usage / 100)
    
    # Gauge chart
    fig_gauge = go.Figure(go.Indicator(
        mode = "gauge+number+delta",
        value = current_usage,
        domain = {'x': [0, 1], 'y': [0, 1]},
        title = {'text': "Data Usage (GB)"},
        delta = {'reference': 80},
        gauge = {
            'axis': {'range': [None, 100]},
            'bar': {'color': "#3498db"},
            'steps': [
                {'range': [0, 50], 'color': "lightgray"},
                {'range': [50, 80], 'color': "gray"}],
            'threshold': {
                'line': {'color': "red", 'width': 4},
                'thickness': 0.75,
                'value': 90}}))
    st.plotly_chart(fig_gauge, use_container_width=True)
    
    # Advanced analytics with filters
    st.subheader("Usage Analysis")
    col1, col2 = st.columns(2)
    with col1:
        date_range = st.selectbox("Select Time Range", ["Last 7 Days", "Last 30 Days", "Last 90 Days", "Last Year"])
    with col2:
        data_type = st.selectbox("Data Type", ["Total Usage", "Download", "Upload", "Peak Usage"])
    
    # Generate data based on selection
    if date_range == "Last 7 Days":
        days = 7
    elif date_range == "Last 30 Days":
        days = 30
    elif date_range == "Last 90 Days":
        days = 90
    else:
        days = 365
    
    dates = [(datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(days, 0, -1)]
    usage_data = np.random.randint(1, 15, days)
    
    # Create interactive chart
    df = pd.DataFrame({
        "Date": dates,
        "Usage": usage_data
    })
    fig = px.line(df, x="Date", y="Usage", title=f"{data_type} - {date_range}")
    fig.update_layout(
        hovermode='x unified',
        xaxis_rangeslider_visible=True
    )
    st.plotly_chart(fig, use_container_width=True)
    
    # Monthly and Yearly Data Usage - Side by Side
    st.subheader("Usage Comparison")
    col1, col2 = st.columns(2)
    
    with col1:
        st.markdown("<div class='chart-container'>", unsafe_allow_html=True)
        st.markdown("<div class='chart-title'>Monthly Data Usage</div>", unsafe_allow_html=True)
        # Generate monthly data (last 30 days)
        dates = [(datetime.now() - timedelta(days=i)).strftime("%d-%b") for i in range(30, 0, -1)]
        monthly_usage = np.random.randint(1, 15, 30)
        
        fig, ax = plt.subplots(figsize=(5, 3))
        ax.bar(dates, monthly_usage, color='#3498db', alpha=0.7)
        ax.set_ylabel("GB Used")
        ax.set_title("Last 30 Days")
        ax.set_xticks(dates[::5])  # Show every 5th date to avoid crowding
        plt.xticks(rotation=45)
        plt.tight_layout()
        st.pyplot(fig)
        st.markdown("</div>", unsafe_allow_html=True)
        
    with col2:
        st.markdown("<div class='chart-container'>", unsafe_allow_html=True)
        st.markdown("<div class='chart-title'>Yearly Data Usage</div>", unsafe_allow_html=True)
        # Generate yearly data (last 12 months)
        months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
        yearly_usage = np.random.randint(200, 500, 12)
        
        fig, ax = plt.subplots(figsize=(5, 3))
        ax.plot(months, yearly_usage, marker="o", color='#3498db', linewidth=2)
        ax.fill_between(months, yearly_usage, color='#3498db', alpha=0.1)
        ax.set_ylabel("GB Used")
        ax.set_title("Monthly Usage (GB)")
        ax.grid(True, linestyle='--', alpha=0.7)
        plt.tight_layout()
        st.pyplot(fig)
        st.markdown("</div>", unsafe_allow_html=True)
    
    # Data Usage Summary
    st.markdown("<div class='chart-container'>", unsafe_allow_html=True)
    st.markdown("<div class='chart-title'>Data Usage Summary</div>", unsafe_allow_html=True)
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Daily Average", f"{np.mean(monthly_usage):.1f} GB")
    with col2:
        st.metric("Monthly Total", f"{np.sum(monthly_usage)} GB")
    with col3:
        st.metric("Yearly Total", f"{np.sum(yearly_usage)} GB")
    st.markdown("</div>", unsafe_allow_html=True)
    
    # User Footer
    show_user_footer()

def show_user_recommendations():
    # Apply dark mode if enabled
    if st.session_state.dark_mode:
        dark_mode_css = """
        <style>
            body {
                background-color: #1e1e1e;
                color: white;
            }
            .stApp {
                background-color: #1e1e1e;
            }
            .stSidebar {
                background-color: #2d2d2d;
            }
            .stTextInput>div>div>input {
                color: white;
            }
            .stTextArea>div>div>textarea {
                color: white;
            }
            .stSelectbox>div>div>select {
                color: white;
            }
            .stMetric {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable table {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable th {
                background-color: #2c3e50;
                color: white;
            }
            .stTable td {
                border-bottom: 1px solid #444;
            }
            .stTable tr:nth-child(even) {
                background-color: #333;
            }
            .stTable tr:hover {
                background-color: #444;
            }
        </style>
        """
        st.markdown(dark_mode_css, unsafe_allow_html=True)
    
    # User Sidebar
    st.sidebar.markdown("<div class='sidebar-logo'><img src='https://via.placeholder.com/150' width='150'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-welcome'>👤 Welcome, User!</div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-title'>Navigation</div>", unsafe_allow_html=True)
    
    if st.sidebar.button("Dashboard"):
        navigate_to("user_dashboard")
    if st.sidebar.button("User Info & Plan"):
        navigate_to("user_info")
    if st.sidebar.button("Data Analytics"):
        navigate_to("user_analytics")
    if st.sidebar.button("Recommended Plans (ML)"):
        navigate_to("user_recommendations")
    if st.sidebar.button("Support"):
        navigate_to("user_support")
    if st.sidebar.button("Payments & History"):
        navigate_to("user_payments")
    if st.sidebar.button("Speed Test"):
        navigate_to("user_speed_test")
    if st.sidebar.button("Notifications"):
        navigate_to("user_notifications")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    
    # Dark mode toggle
    dark_mode = st.sidebar.checkbox("Dark Mode", value=st.session_state.dark_mode)
    st.session_state.dark_mode = dark_mode
    
    # Search feature
    st.sidebar.markdown("<div class='sidebar-title'>Search</div>", unsafe_allow_html=True)
    search_query = st.sidebar.text_input("Search", placeholder="Search for features...")
    if search_query:
        st.sidebar.write("Search Results:")
        if "dashboard" in search_query.lower():
            if st.sidebar.button("Go to Dashboard", key="search_dashboard"):
                navigate_to("user_dashboard")
        if "plan" in search_query.lower():
            if st.sidebar.button("View Plans", key="search_plan"):
                navigate_to("user_info")
        if "analytics" in search_query.lower():
            if st.sidebar.button("View Analytics", key="search_analytics"):
                navigate_to("user_analytics")
        if "speed" in search_query.lower():
            if st.sidebar.button("Run Speed Test", key="search_speed"):
                navigate_to("user_speed_test")
        if "notification" in search_query.lower():
            if st.sidebar.button("View Notifications", key="search_notif"):
                navigate_to("user_notifications")
        if "payment" in search_query.lower():
            if st.sidebar.button("View Payments", key="search_payment"):
                navigate_to("user_payments")
        if "support" in search_query.lower():
            if st.sidebar.button("Contact Support", key="search_support"):
                navigate_to("user_support")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    # User Header
    col1, col2, col3 = st.columns([1, 4, 1])
    with col1:
        st.image("https://via.placeholder.com/50", width=50)  # User icon placeholder
    with col2:
        st.markdown("<div class='header-title'>Broadband Portal</div>", unsafe_allow_html=True)
    with col3:
        # Notification badge
        notification_count = sum(1 for n in st.session_state.notifications if not n["read"])
        if notification_count > 0:
            st.markdown(f"""
            <div class="notification-badge">{notification_count}</div>
            """, unsafe_allow_html=True)
        if st.button("Logout", key="header_logout"):
            st.session_state.clear()
            navigate_to("home")
    
    # User Recommendations Content
    st.markdown("<h2 style='color: #2c3e50;'>Recommended Plans (ML)</h2>", unsafe_allow_html=True)
    st.write("Based on your usage, here are some suggested plans:")
    
    # Plan comparison table
    plan_data = {
        "Plan": ["Basic 50 Mbps", "Standard 100 Mbps", "Premium 200 Mbps"],
        "Price": ["₹499", "₹799", "₹1299"],
        "Data": ["Unlimited", "Unlimited", "Unlimited"],
        "Speed": ["50 Mbps", "100 Mbps", "200 Mbps"],
        "Best For": ["Light Users", "Streaming", "Heavy Usage"]
    }
    st.table(plan_data)
    
    # Detailed plan cards
    plans = [
        {
            "name": "Basic 50 Mbps", 
            "price": "₹499", 
            "features": ["Unlimited Data", "50 Mbps Download", "25 Mbps Upload", "Basic Router"],
            "best_for": "Light Users"
        },
        {
            "name": "Standard 100 Mbps", 
            "price": "₹799", 
            "features": ["Unlimited Data", "100 Mbps Download", "50 Mbps Upload", "Free Router", "24/7 Support"],
            "best_for": "Streaming"
        },
        {
            "name": "Premium 200 Mbps", 
            "price": "₹1299", 
            "features": ["Unlimited Data", "200 Mbps Download", "100 Mbps Upload", "Premium Router", "24/7 Priority Support", "Free Installation"],
            "best_for": "Heavy Usage"
        }
    ]
    
    for i, plan in enumerate(plans):
        with st.expander(f"{plan['name']} - {plan['price']}"):
            st.write(f"Best For: {plan['best_for']}")
            st.write("Features:")
            for feature in plan["features"]:
                st.write(f"- {feature}")
            if st.button(f"Select {plan['name']}", key=f"select_plan_{i}"):
                st.success(f"You have selected {plan['name']}!")
    
    # User Footer
    show_user_footer()

def show_user_support():
    # Apply dark mode if enabled
    if st.session_state.dark_mode:
        dark_mode_css = """
        <style>
            body {
                background-color: #1e1e1e;
                color: white;
            }
            .stApp {
                background-color: #1e1e1e;
            }
            .stSidebar {
                background-color: #2d2d2d;
            }
            .stTextInput>div>div>input {
                color: white;
            }
            .stTextArea>div>div>textarea {
                color: white;
            }
            .stSelectbox>div>div>select {
                color: white;
            }
            .stMetric {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable table {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable th {
                background-color: #2c3e50;
                color: white;
            }
            .stTable td {
                border-bottom: 1px solid #444;
            }
            .stTable tr:nth-child(even) {
                background-color: #333;
            }
            .stTable tr:hover {
                background-color: #444;
            }
        </style>
        """
        st.markdown(dark_mode_css, unsafe_allow_html=True)
    
    # User Sidebar
    st.sidebar.markdown("<div class='sidebar-logo'><img src='https://via.placeholder.com/150' width='150'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-welcome'>👤 Welcome, User!</div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-title'>Navigation</div>", unsafe_allow_html=True)
    
    if st.sidebar.button("Dashboard"):
        navigate_to("user_dashboard")
    if st.sidebar.button("User Info & Plan"):
        navigate_to("user_info")
    if st.sidebar.button("Data Analytics"):
        navigate_to("user_analytics")
    if st.sidebar.button("Recommended Plans (ML)"):
        navigate_to("user_recommendations")
    if st.sidebar.button("Support"):
        navigate_to("user_support")
    if st.sidebar.button("Payments & History"):
        navigate_to("user_payments")
    if st.sidebar.button("Speed Test"):
        navigate_to("user_speed_test")
    if st.sidebar.button("Notifications"):
        navigate_to("user_notifications")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    
    # Dark mode toggle
    dark_mode = st.sidebar.checkbox("Dark Mode", value=st.session_state.dark_mode)
    st.session_state.dark_mode = dark_mode
    
    # Search feature
    st.sidebar.markdown("<div class='sidebar-title'>Search</div>", unsafe_allow_html=True)
    search_query = st.sidebar.text_input("Search", placeholder="Search for features...")
    if search_query:
        st.sidebar.write("Search Results:")
        if "dashboard" in search_query.lower():
            if st.sidebar.button("Go to Dashboard", key="search_dashboard"):
                navigate_to("user_dashboard")
        if "plan" in search_query.lower():
            if st.sidebar.button("View Plans", key="search_plan"):
                navigate_to("user_info")
        if "analytics" in search_query.lower():
            if st.sidebar.button("View Analytics", key="search_analytics"):
                navigate_to("user_analytics")
        if "speed" in search_query.lower():
            if st.sidebar.button("Run Speed Test", key="search_speed"):
                navigate_to("user_speed_test")
        if "notification" in search_query.lower():
            if st.sidebar.button("View Notifications", key="search_notif"):
                navigate_to("user_notifications")
        if "payment" in search_query.lower():
            if st.sidebar.button("View Payments", key="search_payment"):
                navigate_to("user_payments")
        if "support" in search_query.lower():
            if st.sidebar.button("Contact Support", key="search_support"):
                navigate_to("user_support")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    # User Header
    col1, col2, col3 = st.columns([1, 4, 1])
    with col1:
        st.image("https://via.placeholder.com/50", width=50)  # User icon placeholder
    with col2:
        st.markdown("<div class='header-title'>Broadband Portal</div>", unsafe_allow_html=True)
    with col3:
        # Notification badge
        notification_count = sum(1 for n in st.session_state.notifications if not n["read"])
        if notification_count > 0:
            st.markdown(f"""
            <div class="notification-badge">{notification_count}</div>
            """, unsafe_allow_html=True)
        if st.button("Logout", key="header_logout"):
            st.session_state.clear()
            navigate_to("home")
    
    # User Support Content
    st.markdown("<h2 style='color: #2c3e50;'>Support</h2>", unsafe_allow_html=True)
    st.write("Contact our support team for help.")
    
    # Support options
    col1, col2 = st.columns(2)
    with col1:
        st.subheader("Contact Information")
        st.write("📧 support@broadbandportal.com")
        st.write("📞 1800-123-4567")
        st.write("⏰ Mon-Fri: 9AM-6PM, Sat: 10AM-4PM")
    
    with col2:
        st.subheader("Support Hours")
        st.write("Technical Support: 24/7")
        st.write("Billing Support: Mon-Fri 9AM-6PM")
        st.write("Sales Support: Mon-Sat 10AM-6PM")
    
    # Support form
    st.subheader("Submit a Support Ticket")
    with st.form("support_form"):
        issue_type = st.selectbox("Issue Type", ["Technical", "Billing", "Account", "Other"])
        priority = st.selectbox("Priority", ["Low", "Medium", "High", "Critical"])
        subject = st.text_input("Subject")
        issue = st.text_area("Describe your issue", "")
        submitted = st.form_submit_button("Submit Ticket")
        if submitted:
            st.success("Support ticket submitted successfully! Our team will contact you soon.")
    
    # FAQ section
    st.subheader("Frequently Asked Questions")
    faq_data = {
        "Question": [
            "How do I reset my router?",
            "What is my data usage limit?",
            "How do I upgrade my plan?",
            "How do I check my bill?"
        ],
        "Answer": [
            "Press the reset button on the back of your router for 10 seconds.",
            "Your current plan has unlimited data with no usage limit.",
            "Go to the 'Recommended Plans' section to see available upgrades.",
            "Check the 'Payments & History' section for your billing details."
        ]
    }
    st.table(faq_data)
    
    # User Footer
    show_user_footer()

def show_user_payments():
    # Apply dark mode if enabled
    if st.session_state.dark_mode:
        dark_mode_css = """
        <style>
            body {
                background-color: #1e1e1e;
                color: white;
            }
            .stApp {
                background-color: #1e1e1e;
            }
            .stSidebar {
                background-color: #2d2d2d;
            }
            .stTextInput>div>div>input {
                color: white;
            }
            .stTextArea>div>div>textarea {
                color: white;
            }
            .stSelectbox>div>div>select {
                color: white;
            }
            .stMetric {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable table {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable th {
                background-color: #2c3e50;
                color: white;
            }
            .stTable td {
                border-bottom: 1px solid #444;
            }
            .stTable tr:nth-child(even) {
                background-color: #333;
            }
            .stTable tr:hover {
                background-color: #444;
            }
        </style>
        """
        st.markdown(dark_mode_css, unsafe_allow_html=True)
    
    # User Sidebar
    st.sidebar.markdown("<div class='sidebar-logo'><img src='https://via.placeholder.com/150' width='150'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-welcome'>👤 Welcome, User!</div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-title'>Navigation</div>", unsafe_allow_html=True)
    
    if st.sidebar.button("Dashboard"):
        navigate_to("user_dashboard")
    if st.sidebar.button("User Info & Plan"):
        navigate_to("user_info")
    if st.sidebar.button("Data Analytics"):
        navigate_to("user_analytics")
    if st.sidebar.button("Recommended Plans (ML)"):
        navigate_to("user_recommendations")
    if st.sidebar.button("Support"):
        navigate_to("user_support")
    if st.sidebar.button("Payments & History"):
        navigate_to("user_payments")
    if st.sidebar.button("Speed Test"):
        navigate_to("user_speed_test")
    if st.sidebar.button("Notifications"):
        navigate_to("user_notifications")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    
    # Dark mode toggle
    dark_mode = st.sidebar.checkbox("Dark Mode", value=st.session_state.dark_mode)
    st.session_state.dark_mode = dark_mode
    
    # Search feature
    st.sidebar.markdown("<div class='sidebar-title'>Search</div>", unsafe_allow_html=True)
    search_query = st.sidebar.text_input("Search", placeholder="Search for features...")
    if search_query:
        st.sidebar.write("Search Results:")
        if "dashboard" in search_query.lower():
            if st.sidebar.button("Go to Dashboard", key="search_dashboard"):
                navigate_to("user_dashboard")
        if "plan" in search_query.lower():
            if st.sidebar.button("View Plans", key="search_plan"):
                navigate_to("user_info")
        if "analytics" in search_query.lower():
            if st.sidebar.button("View Analytics", key="search_analytics"):
                navigate_to("user_analytics")
        if "speed" in search_query.lower():
            if st.sidebar.button("Run Speed Test", key="search_speed"):
                navigate_to("user_speed_test")
        if "notification" in search_query.lower():
            if st.sidebar.button("View Notifications", key="search_notif"):
                navigate_to("user_notifications")
        if "payment" in search_query.lower():
            if st.sidebar.button("View Payments", key="search_payment"):
                navigate_to("user_payments")
        if "support" in search_query.lower():
            if st.sidebar.button("Contact Support", key="search_support"):
                navigate_to("user_support")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    # User Header
    col1, col2, col3 = st.columns([1, 4, 1])
    with col1:
        st.image("https://via.placeholder.com/50", width=50)  # User icon placeholder
    with col2:
        st.markdown("<div class='header-title'>Broadband Portal</div>", unsafe_allow_html=True)
    with col3:
        # Notification badge
        notification_count = sum(1 for n in st.session_state.notifications if not n["read"])
        if notification_count > 0:
            st.markdown(f"""
            <div class="notification-badge">{notification_count}</div>
            """, unsafe_allow_html=True)
        if st.button("Logout", key="header_logout"):
            st.session_state.clear()
            navigate_to("home")
    
    # User Payments Content
    st.markdown("<h2 style='color: #2c3e50;'>Payments & History</h2>", unsafe_allow_html=True)
    st.write("View and manage your past payments.")
    
    # Payment History Table
    st.subheader("Payment History")
    payment_data = {
        "Date": ["2025-08-01", "2025-07-01", "2025-06-01", "2025-05-01", "2025-04-01", "2025-03-01"],
        "Amount": ["₹999", "₹999", "₹999", "₹999", "₹999", "₹999"],
        "Status": ["Paid", "Paid", "Paid", "Paid", "Paid", "Paid"],
        "Invoice": ["View", "View", "View", "View", "View", "View"]
    }
    st.table(payment_data)
    
    # Payment History Graph
    st.markdown("<div class='chart-container'>", unsafe_allow_html=True)
    st.markdown("<div class='chart-title'>Payment History</div>", unsafe_allow_html=True)
    
    # Generate payment history data
    months = ["Mar", "Apr", "May", "Jun", "Jul", "Aug"]
    amounts = [999, 999, 999, 999, 999, 999]
    
    fig, ax = plt.subplots(figsize=(10, 4))
    bars = ax.bar(months, amounts, color='#2ecc71', alpha=0.7)
    
    # Add value labels on top of bars
    for bar in bars:
        height = bar.get_height()
        ax.text(bar.get_x() + bar.get_width()/2., height,
                f'₹{height}',
                ha='center', va='bottom')
    
    ax.set_ylabel("Amount (₹)")
    ax.set_title("Monthly Payments")
    ax.set_ylim(0, 1200)  # Set y-axis limit to make the chart look better
    ax.grid(True, linestyle='--', alpha=0.7, axis='y')
    plt.tight_layout()
    st.pyplot(fig)
    st.markdown("</div>", unsafe_allow_html=True)
    
    # Payment Summary
    st.markdown("<div class='chart-container'>", unsafe_allow_html=True)
    st.markdown("<div class='chart-title'>Payment Summary</div>", unsafe_allow_html=True)
    col1, col2 = st.columns(2)
    with col1:
        st.metric("Total Paid", "₹5,994")
    with col2:
        st.metric("Next Payment", "₹999 (Sep 1, 2025)")
    st.markdown("</div>", unsafe_allow_html=True)
    
    # Payment methods
    st.subheader("Payment Methods")
    col1, col2 = st.columns(2)
    with col1:
        st.write("Credit Card")
        st.write("Visa ending in 1234")
        st.write("Expires: 12/25")
        st.button("Remove", key="remove_cc")
    
    with col2:
        st.write("Net Banking")
        st.write("State Bank of India")
        st.write("Account: ****1234")
        st.button("Remove", key="remove_nb")
    
    # Add new payment method
    st.subheader("Add New Payment Method")
    payment_method = st.selectbox("Payment Method", ["Credit Card", "Debit Card", "Net Banking", "UPI"])
    if payment_method in ["Credit Card", "Debit Card"]:
        col1, col2 = st.columns(2)
        with col1:
            st.text_input("Card Number")
            st.text_input("Name on Card")
        with col2:
            st.text_input("Expiry Date")
            st.text_input("CVV")
    elif payment_method == "Net Banking":
        st.selectbox("Select Bank", ["State Bank of India", "HDFC Bank", "ICICI Bank", "Axis Bank"])
        st.text_input("Account Number")
    elif payment_method == "UPI":
        st.text_input("UPI ID")
    
    if st.button("Add Payment Method"):
        st.success("Payment method added successfully!")
    
    # User Footer
    show_user_footer()

def show_user_speed_test():
    # Apply dark mode if enabled
    if st.session_state.dark_mode:
        dark_mode_css = """
        <style>
            body {
                background-color: #1e1e1e;
                color: white;
            }
            .stApp {
                background-color: #1e1e1e;
            }
            .stSidebar {
                background-color: #2d2d2d;
            }
            .stTextInput>div>div>input {
                color: white;
            }
            .stTextArea>div>div>textarea {
                color: white;
            }
            .stSelectbox>div>div>select {
                color: white;
            }
            .stMetric {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable table {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable th {
                background-color: #2c3e50;
                color: white;
            }
            .stTable td {
                border-bottom: 1px solid #444;
            }
            .stTable tr:nth-child(even) {
                background-color: #333;
            }
            .stTable tr:hover {
                background-color: #444;
            }
        </style>
        """
        st.markdown(dark_mode_css, unsafe_allow_html=True)
    
    # User Sidebar
    st.sidebar.markdown("<div class='sidebar-logo'><img src='https://via.placeholder.com/150' width='150'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-welcome'>👤 Welcome, User!</div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-title'>Navigation</div>", unsafe_allow_html=True)
    
    if st.sidebar.button("Dashboard"):
        navigate_to("user_dashboard")
    if st.sidebar.button("User Info & Plan"):
        navigate_to("user_info")
    if st.sidebar.button("Data Analytics"):
        navigate_to("user_analytics")
    if st.sidebar.button("Recommended Plans (ML)"):
        navigate_to("user_recommendations")
    if st.sidebar.button("Support"):
        navigate_to("user_support")
    if st.sidebar.button("Payments & History"):
        navigate_to("user_payments")
    if st.sidebar.button("Speed Test"):
        navigate_to("user_speed_test")
    if st.sidebar.button("Notifications"):
        navigate_to("user_notifications")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    
    # Dark mode toggle
    dark_mode = st.sidebar.checkbox("Dark Mode", value=st.session_state.dark_mode)
    st.session_state.dark_mode = dark_mode
    
    # Search feature
    st.sidebar.markdown("<div class='sidebar-title'>Search</div>", unsafe_allow_html=True)
    search_query = st.sidebar.text_input("Search", placeholder="Search for features...")
    if search_query:
        st.sidebar.write("Search Results:")
        if "dashboard" in search_query.lower():
            if st.sidebar.button("Go to Dashboard", key="search_dashboard"):
                navigate_to("user_dashboard")
        if "plan" in search_query.lower():
            if st.sidebar.button("View Plans", key="search_plan"):
                navigate_to("user_info")
        if "analytics" in search_query.lower():
            if st.sidebar.button("View Analytics", key="search_analytics"):
                navigate_to("user_analytics")
        if "speed" in search_query.lower():
            if st.sidebar.button("Run Speed Test", key="search_speed"):
                navigate_to("user_speed_test")
        if "notification" in search_query.lower():
            if st.sidebar.button("View Notifications", key="search_notif"):
                navigate_to("user_notifications")
        if "payment" in search_query.lower():
            if st.sidebar.button("View Payments", key="search_payment"):
                navigate_to("user_payments")
        if "support" in search_query.lower():
            if st.sidebar.button("Contact Support", key="search_support"):
                navigate_to("user_support")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    # User Header
    col1, col2, col3 = st.columns([1, 4, 1])
    with col1:
        st.image("https://via.placeholder.com/50", width=50)  # User icon placeholder
    with col2:
        st.markdown("<div class='header-title'>Broadband Portal</div>", unsafe_allow_html=True)
    with col3:
        # Notification badge
        notification_count = sum(1 for n in st.session_state.notifications if not n["read"])
        if notification_count > 0:
            st.markdown(f"""
            <div class="notification-badge">{notification_count}</div>
            """, unsafe_allow_html=True)
        if st.button("Logout", key="header_logout"):
            st.session_state.clear()
            navigate_to("home")
    
    # User Speed Test Content
    st.markdown("<h2 style='color: #2c3e50;'>Network Speed Test</h2>", unsafe_allow_html=True)
    st.write("Test your internet connection speed.")
    
    # Speed test button
    if st.button("Run Speed Test"):
        with st.spinner("Testing your connection..."):
            # Simulate speed test
            time.sleep(2)
            download_speed = np.random.randint(50, 100)
            upload_speed = np.random.randint(20, 50)
            ping = np.random.randint(10, 50)
            
            col1, col2, col3 = st.columns(3)
            with col1:
                st.metric("Download Speed", f"{download_speed} Mbps")
            with col2:
                st.metric("Upload Speed", f"{upload_speed} Mbps")
            with col3:
                st.metric("Ping", f"{ping} ms")
            
            # Visual representation
            fig = go.Figure()
            fig.add_trace(go.Bar(
                name='Speed',
                x=['Download', 'Upload'],
                y=[download_speed, upload_speed],
                marker_color=['#3498db', '#2ecc71']
            ))
            fig.update_layout(
                title="Speed Test Results",
                yaxis_title="Mbps",
                showlegend=False
            )
            st.plotly_chart(fig, use_container_width=True)
            
            # Speed comparison
            st.subheader("Speed Comparison")
            col1, col2 = st.columns(2)
            with col1:
                st.write("Your Plan Speed")
                st.write("Download: 100 Mbps")
                st.write("Upload: 50 Mbps")
            with col2:
                st.write("Your Actual Speed")
                st.write(f"Download: {download_speed} Mbps")
                st.write(f"Upload: {upload_speed} Mbps")
            
            # Recommendation
            if download_speed < 80:
                st.warning("Your download speed is below expected. Try restarting your router or contact support.")
            else:
                st.success("Your internet speed is good!")
    
    # Speed test history
    st.subheader("Speed Test History")
    history_data = {
        "Date": ["2025-08-10", "2025-08-03", "2025-07-27", "2025-07-20"],
        "Download (Mbps)": [85, 92, 78, 88],
        "Upload (Mbps)": [42, 45, 38, 43],
        "Ping (ms)": [15, 12, 18, 14]
    }
    st.table(history_data)
    
    # User Footer
    show_user_footer()

def show_user_notifications():
    # Apply dark mode if enabled
    if st.session_state.dark_mode:
        dark_mode_css = """
        <style>
            body {
                background-color: #1e1e1e;
                color: white;
            }
            .stApp {
                background-color: #1e1e1e;
            }
            .stSidebar {
                background-color: #2d2d2d;
            }
            .stTextInput>div>div>input {
                color: white;
            }
            .stTextArea>div>div>textarea {
                color: white;
            }
            .stSelectbox>div>div>select {
                color: white;
            }
            .stMetric {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable table {
                background-color: #2d2d2d;
                color: white;
            }
            .stTable th {
                background-color: #2c3e50;
                color: white;
            }
            .stTable td {
                border-bottom: 1px solid #444;
            }
            .stTable tr:nth-child(even) {
                background-color: #333;
            }
            .stTable tr:hover {
                background-color: #444;
            }
        </style>
        """
        st.markdown(dark_mode_css, unsafe_allow_html=True)
    
    # User Sidebar
    st.sidebar.markdown("<div class='sidebar-logo'><img src='https://via.placeholder.com/150' width='150'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-welcome'>👤 Welcome, User!</div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    st.sidebar.markdown("<div class='sidebar-title'>Navigation</div>", unsafe_allow_html=True)
    
    if st.sidebar.button("Dashboard"):
        navigate_to("user_dashboard")
    if st.sidebar.button("User Info & Plan"):
        navigate_to("user_info")
    if st.sidebar.button("Data Analytics"):
        navigate_to("user_analytics")
    if st.sidebar.button("Recommended Plans (ML)"):
        navigate_to("user_recommendations")
    if st.sidebar.button("Support"):
        navigate_to("user_support")
    if st.sidebar.button("Payments & History"):
        navigate_to("user_payments")
    if st.sidebar.button("Speed Test"):
        navigate_to("user_speed_test")
    if st.sidebar.button("Notifications"):
        navigate_to("user_notifications")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    
    # Dark mode toggle
    dark_mode = st.sidebar.checkbox("Dark Mode", value=st.session_state.dark_mode)
    st.session_state.dark_mode = dark_mode
    
    # Search feature
    st.sidebar.markdown("<div class='sidebar-title'>Search</div>", unsafe_allow_html=True)
    search_query = st.sidebar.text_input("Search", placeholder="Search for features...")
    if search_query:
        st.sidebar.write("Search Results:")
        if "dashboard" in search_query.lower():
            if st.sidebar.button("Go to Dashboard", key="search_dashboard"):
                navigate_to("user_dashboard")
        if "plan" in search_query.lower():
            if st.sidebar.button("View Plans", key="search_plan"):
                navigate_to("user_info")
        if "analytics" in search_query.lower():
            if st.sidebar.button("View Analytics", key="search_analytics"):
                navigate_to("user_analytics")
        if "speed" in search_query.lower():
            if st.sidebar.button("Run Speed Test", key="search_speed"):
                navigate_to("user_speed_test")
        if "notification" in search_query.lower():
            if st.sidebar.button("View Notifications", key="search_notif"):
                navigate_to("user_notifications")
        if "payment" in search_query.lower():
            if st.sidebar.button("View Payments", key="search_payment"):
                navigate_to("user_payments")
        if "support" in search_query.lower():
            if st.sidebar.button("Contact Support", key="search_support"):
                navigate_to("user_support")
    
    st.sidebar.markdown("<div class='sidebar-divider'></div>", unsafe_allow_html=True)
    if st.sidebar.button("Logout"):
        st.session_state.clear()
        navigate_to("home")
    
    # User Header
    col1, col2, col3 = st.columns([1, 4, 1])
    with col1:
        st.image("https://via.placeholder.com/50", width=50)  # User icon placeholder
    with col2:
        st.markdown("<div class='header-title'>Broadband Portal</div>", unsafe_allow_html=True)
    with col3:
        # Notification badge
        notification_count = sum(1 for n in st.session_state.notifications if not n["read"])
        if notification_count > 0:
            st.markdown(f"""
            <div class="notification-badge">{notification_count}</div>
            """, unsafe_allow_html=True)
        if st.button("Logout", key="header_logout"):
            st.session_state.clear()
            navigate_to("home")
    
    # User Notifications Content
    st.markdown("<h2 style='color: #2c3e50;'>Notifications</h2>", unsafe_allow_html=True)
    st.write("View and manage your notifications.")
    
    # Notification settings
    st.subheader("Notification Settings")
    col1, col2 = st.columns(2)
    with col1:
        st.checkbox("Email Notifications", value=True)
        st.checkbox("SMS Alerts", value=True)
    with col2:
        st.checkbox("Push Notifications", value=True)
        st.checkbox("Promotional Offers", value=False)
    
    # Notification list
    st.subheader("Recent Notifications")
    for notification in st.session_state.notifications:
        if notification["read"]:
            st.info(notification["message"])
        else:
            st.warning(notification["message"])
        if st.button("Mark as Read", key=f"read_{notification['id']}"):
            notification["read"] = True
            st.rerun()
    
    # Clear all notifications
    if st.button("Clear All Notifications"):
        for notification in st.session_state.notifications:
            notification["read"] = True
        st.rerun()
    
    # User Footer
    show_user_footer()

def show_user_footer():
    st.markdown("---")
    col1, col2, col3, col4 = st.columns(4)
    
    with col1:
        st.markdown("#### About Us")
        st.write("Broadband Portal provides high-speed internet solutions for homes and businesses.")
    
    with col2:
        st.markdown("#### Quick Links")
        st.write("- [Home](#)")
        st.write("- [Services](#)")
        st.write("- [Coverage](#)")
        st.write("- [Contact](#)")
    
    with col3:
        st.markdown("#### Legal")
        st.write("- [Privacy Policy](#)")
        st.write("- [Terms of Service](#)")
        st.write("- [Refund Policy](#)")
    
    with col4:
        st.markdown("#### Connect With Us")
        st.write("📧 support@broadbandportal.com")
        st.write("📞 1800-123-4567")
        st.markdown("""
        <div style="font-size: 24px;">
            <a href="#" style="color: #3498db; margin-right: 10px;">📘</a>
            <a href="#" style="color: #3498db; margin-right: 10px;">🐦</a>
            <a href="#" style="color: #3498db; margin-right: 10px;">📷</a>
            <a href="#" style="color: #3498db;">🔗</a>
        </div>
        """, unsafe_allow_html=True)
    
    st.markdown("""
    <div style='text-align: center; padding: 10px; color: #666; margin-top: 20px;'>
        © 2023 Broadband Portal. All rights reserved.
    </div>
    """, unsafe_allow_html=True)

# Main Application
def main():
    st.set_page_config(
        page_title="BroadConnect - Premium Broadband Services",
        page_icon="🌐",
        layout="wide",
        initial_sidebar_state="collapsed"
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
    
    # Sync URL parameters with session state
    sync_url_with_session()
    
    # Get current page
    current_page = get_current_page()
    
    # Page routing based on URL and session state
    if not st.session_state.user:
        # Authentication pages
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
        else:
            show_home_page()
    else:
        # Dashboard pages based on user role
        if st.session_state.user['role'] == 'admin':
            if current_page == 'dashboard':
                show_admin_dashboard()
            elif current_page == 'admin_plans':
                show_admin_plans()
            elif current_page == 'admin_customers':
                show_admin_customers()
            elif current_page == 'admin_subscriptions':
                show_admin_subscriptions()
            elif current_page == 'admin_analytics':
                show_admin_analytics()
            elif current_page == 'admin_profile':
                show_admin_profile()
            elif current_page == 'admin_tickets':
                show_admin_tickets()
            else:
                show_admin_dashboard()
        else:
            # User dashboard pages
            if current_page == 'dashboard':
                show_user_dashboard()
            elif current_page == 'user_info':
                show_user_info()
            elif current_page == 'user_analytics':
                show_user_analytics()
            elif current_page == 'user_recommendations':
                show_user_recommendations()
            elif current_page == 'user_support':
                show_user_support()
            elif current_page == 'user_payments':
                show_user_payments()
            elif current_page == 'user_speed_test':
                show_user_speed_test()
            elif current_page == 'user_notifications':
                show_user_notifications()
            else:
                show_user_dashboard()

if __name__ == "__main__":
    main()