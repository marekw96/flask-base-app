from datetime import datetime, timezone
import hashlib
import secrets
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db

class User(UserMixin, db.Model):
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(64), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(256), nullable=False)
    is_admin = db.Column(db.Boolean, default=False, nullable=False)
    can_use_tokens = db.Column(db.Boolean, default=False, nullable=False)

    # Relationships
    login_logs = db.relationship('LoginLog', backref='user', cascade='all, delete-orphan', lazy='dynamic')
    api_tokens = db.relationship('APIToken', backref='user', cascade='all, delete-orphan', lazy='dynamic')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def __repr__(self):
        return f'<User {self.username}>'


class LoginLog(db.Model):
    __tablename__ = 'login_logs'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    timestamp = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)
    ip_address = db.Column(db.String(45), nullable=False)  # Max length 45 to accommodate IPv6 addresses

    def __repr__(self):
        return f'<LoginLog user_id={self.user_id} ip={self.ip_address} time={self.timestamp}>'


class APIToken(db.Model):
    __tablename__ = 'api_tokens'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False)
    name = db.Column(db.String(64), nullable=False)
    token_hash = db.Column(db.String(64), unique=True, nullable=False, index=True)  # SHA-256 is 64 hex chars
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False)

    @staticmethod
    def generate_token_pair():
        """
        Generates a random high-entropy raw token and returns a tuple:
        (raw_token, hashed_token)
        """
        # Generate 32 bytes of secure random data, encoded as a URL-safe string
        raw_token = f"pat_{secrets.token_urlsafe(32)}"
        hashed_token = APIToken.hash_raw_token(raw_token)
        return raw_token, hashed_token

    @staticmethod
    def hash_raw_token(raw_token):
        """
        Hashes a raw token string using SHA-256.
        """
        return hashlib.sha256(raw_token.encode('utf-8')).hexdigest()

    def __repr__(self):
        return f'<APIToken id={self.id} name={self.name} user_id={self.user_id}>'
