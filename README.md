# FlaskSecure Skeleton App

A secure, responsive skeleton of a Python web application built using the Flask framework. It provides complete user authentication, session persistence, IP address logging, administrative access controls, and hashed Personal Access Tokens (PAT) for external API integration.

## Key Features

1. **Robust Authentication**: Secure login, logout, and password modification. Includes "Remember Me" session persistence (via Flask-Login).
2. **Audit Logging**: Automatically logs the timestamp and IP address of every successful login attempt.
3. **Role-Based Access Control**: Standard users vs. Administrators. Admins can manage users, reset user passwords, delete accounts, and control API token privileges.
4. **Secure API Tokens (PAT)**: Users can generate multiple API keys which are displayed once and stored as SHA-256 hashes in the database.
5. **Token-Secured REST API**: Includes a Bearer-authenticated `/api/v1/logins` endpoint returning JSON logs.
6. **Premium UI/UX**: Designed with a custom dark glassmorphism aesthetic built on Bootstrap 5 and modern transitions.

---

## Getting Started

### 1. Setup Virtual Environment & Installation

1. Create a virtual environment:
   ```bash
   python3 -m venv venv
   ```
2. Activate the virtual environment:
   - **Linux/macOS:**
     ```bash
     source venv/bin/activate
     ```
   - **Windows:**
     ```cmd
     venv\Scripts\activate
     ```
3. Install dependencies:
   ```bash
   pip install -r requirements.txt
   ```
### 2. Database Initialization & Seeding

This app uses SQLite. Set the environment variable and run the custom initialization command to build the schemas and seed the default admin account:

```bash
export FLASK_APP=run.py
flask init-db
```

**Default Admin Credentials:**
- **Username:** `admin`
- **Password:** `AdminPass123!`

### 3. Running the Server

Start the local development server:
```bash
flask run
```
Or run the Python entrypoint directly:
```bash
python run.py
```
Open **[http://127.0.0.1:5000](http://127.0.0.1:5000)** in your browser.

---

## Custom Administration Commands

Admin status can **only** be granted via the CLI. It cannot be altered through any HTTP route:

```bash
flask make-admin <username>
```

---

## Accessing the API

Request the last 10 login logs in JSON format via Bearer Token header authentication:

```bash
curl -H "Authorization: Bearer <your_raw_token>" http://127.0.0.1:5000/api/v1/logins
```
