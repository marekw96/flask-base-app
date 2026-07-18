from functools import wraps
from flask import request, jsonify, redirect, url_for, flash
from flask_login import current_user
from app.models import APIToken, User

def admin_required(f):
    """
    Decorator to restrict access to admin-only views.
    Expects flask_login.login_required to be applied or handles authentication check itself.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash("You must log in to access this page.", "danger")
            return redirect(url_for('auth.login'))
        if not current_user.is_admin:
            flash("Access denied. Admin permissions required.", "danger")
            return redirect(url_for('main.dashboard'))
        return f(*args, **kwargs)
    return decorated_function

def token_required(f):
    """
    Decorator for API endpoints to authenticate requests via Bearer Personal Access Token.
    Injects the authenticated user object as `user` into the function arguments.
    """
    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get('Authorization')
        if not auth_header:
            return jsonify({"error": "Authorization header is missing"}), 401
        
        parts = auth_header.split()
        if len(parts) != 2 or parts[0].lower() != 'bearer':
            return jsonify({"error": "Authorization header must be in format 'Bearer <token>'"}), 401
        
        raw_token = parts[1]
        token_hash = APIToken.hash_raw_token(raw_token)
        
        # Look up token
        api_token = APIToken.query.filter_by(token_hash=token_hash).first()
        if not api_token:
            return jsonify({"error": "Invalid or expired token"}), 401
        
        user = api_token.user
        # Check if the user is allowed to use tokens
        if not user or not user.can_use_tokens:
            return jsonify({"error": "Token access has been disabled by the admin for this user"}), 401
        
        return f(user, *args, **kwargs)
    return decorated_function
