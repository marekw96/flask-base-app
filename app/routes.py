from datetime import datetime, timezone
from flask import Blueprint, render_template, redirect, url_for, flash, request, jsonify, session
from flask_login import login_user, logout_user, login_required, current_user
from app.extensions import db
from app.models import User, LoginLog, APIToken
from app.auth import admin_required, token_required

auth_bp = Blueprint('auth', __name__)
main_bp = Blueprint('main', __name__)
admin_bp = Blueprint('admin', __name__)
api_bp = Blueprint('api', __name__)

# --- Helper Functions ---
def get_client_ip():
    """Retrieves the client IP, accounting for reverse proxies."""
    forwarded_for = request.headers.get('X-Forwarded-For')
    if forwarded_for:
        return forwarded_for.split(',')[0].strip()
    return request.remote_addr


# --- AUTH BLUEPRINT ROUTES ---

@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.dashboard'))

    if request.method == 'POST':
        username = request.form.get('username', '').strip()
        password = request.form.get('password', '')
        remember = 'remember' in request.form

        user = User.query.filter_by(username=username).first()
        if user and user.check_password(password):
            # Log the successful login
            ip_addr = get_client_ip()
            log_entry = LoginLog(user_id=user.id, ip_address=ip_addr)
            db.session.add(log_entry)
            db.session.commit()

            # Perform Flask-Login session management
            login_user(user, remember=remember)
            flash(f"Welcome back, {user.username}!", "success")

            # Flask-Login next page redirect handling
            next_page = request.args.get('next')
            return redirect(next_page or url_for('main.dashboard'))

        flash("Invalid username or password.", "danger")

    return render_template('login.html')


@auth_bp.route('/logout')
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for('auth.login'))


@auth_bp.route('/change-password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_password = request.form.get('current_password')
        new_password = request.form.get('new_password')
        confirm_password = request.form.get('confirm_password')

        if not current_user.check_password(current_password):
            flash("Current password is incorrect.", "danger")
            return redirect(url_for('auth.change_password'))

        if new_password != confirm_password:
            flash("New password confirmation does not match.", "danger")
            return redirect(url_for('auth.change_password'))

        if not new_password:
            flash("New password cannot be empty.", "danger")
            return redirect(url_for('auth.change_password'))

        current_user.set_password(new_password)
        db.session.commit()
        flash("Your password has been changed successfully.", "success")
        return redirect(url_for('main.dashboard'))

    return render_template('change_password.html')


# --- MAIN BLUEPRINT ROUTES ---

@main_bp.route('/')
def index():
    if current_user.is_authenticated:
        return redirect(url_for('calendar.list_calendars'))
    return redirect(url_for('auth.login'))


@main_bp.route('/dashboard')
@login_required
def dashboard():
    # Fetch count of active API tokens
    token_count = current_user.api_tokens.count()
    # Fetch count of calendars for user
    calendar_count = current_user.owned_calendars.count()
    shared_calendar_count = current_user.shared_calendars.count()
    return render_template('dashboard.html', token_count=token_count,
                                             calendar_count=calendar_count,
                                             shared_calendar_count=shared_calendar_count)


@main_bp.route('/dashboard/logins')
@login_required
def login_history():
    # Fetch 10 most recent login logs
    logs = LoginLog.query.filter_by(user_id=current_user.id)\
        .order_by(LoginLog.timestamp.desc())\
        .limit(10).all()
    return render_template('login_history.html', logs=logs)


@main_bp.route('/dashboard/tokens')
@login_required
def manage_tokens():
    if not current_user.can_use_tokens:
        flash("You do not have permission to access API tokens.", "danger")
        return redirect(url_for('main.dashboard'))

    # Fetch user's PAT tokens
    tokens = APIToken.query.filter_by(user_id=current_user.id)\
        .order_by(APIToken.created_at.desc()).all()

    # Fetch raw token if it was just generated (one-time display)
    new_token_raw = session.pop('new_token', None)

    return render_template('manage_tokens.html', tokens=tokens, new_token_raw=new_token_raw)


@main_bp.route('/tokens/generate', methods=['POST'])
@login_required
def generate_token():
    if not current_user.can_use_tokens:
        flash("You do not have permission to generate API tokens.", "danger")
        return redirect(url_for('main.dashboard'))

    token_name = request.form.get('token_name', '').strip()
    if not token_name:
        flash("Token name is required.", "danger")
        return redirect(url_for('main.manage_tokens'))

    raw_token, hashed_token = APIToken.generate_token_pair()

    new_token = APIToken(
        user_id=current_user.id,
        name=token_name,
        token_hash=hashed_token
    )
    db.session.add(new_token)
    db.session.commit()

    # Save to session to show exactly once on managing page reload
    session['new_token'] = raw_token
    flash(f"Token '{token_name}' generated successfully.", "success")
    return redirect(url_for('main.manage_tokens'))


@main_bp.route('/tokens/revoke/<int:token_id>', methods=['POST'])
@login_required
def revoke_token(token_id):
    token = APIToken.query.filter_by(id=token_id, user_id=current_user.id).first_or_404()
    db.session.delete(token)
    db.session.commit()
    flash(f"Token '{token.name}' revoked.", "info")
    return redirect(url_for('main.manage_tokens'))


# --- ADMIN BLUEPRINT ROUTES ---

@admin_bp.route('/admin')
@login_required
@admin_required
def panel():
    users = User.query.order_by(User.id.asc()).all()
    return render_template('admin.html', users=users)


@admin_bp.route('/admin/user/add', methods=['POST'])
@login_required
@admin_required
def add_user():
    username = request.form.get('username', '').strip()
    password = request.form.get('password', '')
    is_admin = 'is_admin' in request.form
    can_use_tokens = 'can_use_tokens' in request.form

    if not username or not password:
        flash("Username and password are required.", "danger")
        return redirect(url_for('admin.panel'))

    if User.query.filter_by(username=username).first():
        flash(f"Username '{username}' already exists.", "danger")
        return redirect(url_for('admin.panel'))

    new_user = User(username=username, is_admin=is_admin, can_use_tokens=can_use_tokens)
    new_user.set_password(password)
    db.session.add(new_user)
    db.session.commit()

    flash(f"User '{username}' created successfully.", "success")
    return redirect(url_for('admin.panel'))


@admin_bp.route('/admin/user/change-password/<int:user_id>', methods=['POST'])
@login_required
@admin_required
def force_change_password(user_id):
    user = User.query.get_or_404(user_id)
    new_password = request.form.get('new_password')

    if not new_password:
        flash("Password cannot be empty.", "danger")
        return redirect(url_for('admin.panel'))

    user.set_password(new_password)
    db.session.commit()
    flash(f"Password for user '{user.username}' updated successfully.", "success")
    return redirect(url_for('admin.panel'))


@admin_bp.route('/admin/user/toggle-tokens/<int:user_id>', methods=['POST'])
@login_required
@admin_required
def toggle_tokens(user_id):
    user = User.query.get_or_404(user_id)
    user.can_use_tokens = not user.can_use_tokens
    db.session.commit()
    status = "enabled" if user.can_use_tokens else "disabled"
    flash(f"API token generation {status} for '{user.username}'.", "success")
    return redirect(url_for('admin.panel'))


@admin_bp.route('/admin/user/delete/<int:user_id>', methods=['POST'])
@login_required
@admin_required
def delete_user(user_id):
    user = User.query.get_or_404(user_id)
    if user.id == current_user.id:
        flash("You cannot delete your own admin account.", "danger")
        return redirect(url_for('admin.panel'))

    db.session.delete(user)
    db.session.commit()
    flash(f"User '{user.username}' deleted successfully.", "success")
    return redirect(url_for('admin.panel'))


# --- API BLUEPRINT ROUTES ---

@api_bp.route('/api/v1/logins', methods=['GET'])
@token_required
def api_get_logins(user):
    """
    Returns the last 10 login logs of the token owner in JSON format.
    The `user` argument is injected by `@token_required` after verification.
    """
    logs = LoginLog.query.filter_by(user_id=user.id)\
        .order_by(LoginLog.timestamp.desc())\
        .limit(10).all()

    logs_data = []
    for log in logs:
        logs_data.append({
            "id": log.id,
            "ip_address": log.ip_address,
            "timestamp": log.timestamp.isoformat()
        })

    return jsonify({
        "username": user.username,
        "login_logs": logs_data
    }), 200
