from datetime import datetime, timezone
import hashlib
import secrets
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from app.extensions import db

# ---------------------------------------------------------------------------
# Association Tables (many-to-many)
# ---------------------------------------------------------------------------

# Users that a private calendar has been shared with
calendar_shares = db.Table(
    'calendar_shares',
    db.Column(
        'calendar_id',
        db.Integer,
        db.ForeignKey('calendars.id', ondelete='CASCADE'),
        primary_key=True,
    ),
    db.Column(
        'user_id',
        db.Integer,
        db.ForeignKey('users.id', ondelete='CASCADE'),
        primary_key=True,
    ),
    db.Column(
        'can_edit',
        db.Boolean,
        default=False,
        nullable=False,
        server_default='0',
    ),
)

# Registered users that are participants of an event
event_participants = db.Table(
    'event_participants',
    db.Column(
        'event_id',
        db.Integer,
        db.ForeignKey('events.id', ondelete='CASCADE'),
        primary_key=True,
    ),
    db.Column(
        'user_id',
        db.Integer,
        db.ForeignKey('users.id', ondelete='CASCADE'),
        primary_key=True,
    ),
)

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
    owned_calendars = db.relationship(
        'Calendar', backref='owner', cascade='all, delete-orphan', lazy='dynamic'
    )
    shared_calendars = db.relationship(
        'Calendar',
        secondary=calendar_shares,
        back_populates='shared_with',
        lazy='dynamic',
    )
    participated_events = db.relationship(
        'Event',
        secondary=event_participants,
        back_populates='participants',
        lazy='dynamic',
    )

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


# ---------------------------------------------------------------------------
# Calendar Models
# ---------------------------------------------------------------------------

class Calendar(db.Model):
    """A calendar owned by a user, optionally shared with others."""

    __tablename__ = 'calendars'

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(
        db.Integer, db.ForeignKey('users.id', ondelete='CASCADE'), nullable=False
    )
    name = db.Column(db.String(128), nullable=False)
    description = db.Column(db.Text, nullable=True)
    is_public = db.Column(db.Boolean, default=False, nullable=False)
    color = db.Column(db.String(7), default='#6366f1', nullable=False)  # Hex colour
    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # Relationships
    events = db.relationship('Event', backref='calendar', cascade='all, delete-orphan', lazy='dynamic')
    shared_with = db.relationship(
        'User',
        secondary=calendar_shares,
        back_populates='shared_calendars',
        lazy='dynamic',
    )

    def is_accessible_by(self, user):
        """
        Return True when *user* may read this calendar.
        Public calendars are accessible by anyone (user may be None).
        Private calendars require the viewer to be the owner or an invited user.
        """
        if self.is_public:
            return True
        if user is None:
            return False
        if self.owner_id == user.id:
            return True
        return self.shared_with.filter_by(id=user.id).first() is not None

    def is_editable_by(self, user):
        """Only the owner and users with edit permissions may mutate the calendar or its events."""
        if user is None:
            return False
        if self.owner_id == user.id:
            return True
        
        share = db.session.query(calendar_shares).filter_by(
            calendar_id=self.id, user_id=user.id
        ).first()
        if share and share.can_edit:
            return True

        return False

    def __repr__(self):
        return f'<Calendar id={self.id} name={self.name!r} owner_id={self.owner_id}>'


class RecurrenceFrequency(db.Model):
    """
    Lookup table for supported recurrence frequencies.
    Values: daily, weekly, monthly, yearly.
    """

    __tablename__ = 'recurrence_frequencies'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(16), unique=True, nullable=False)  # e.g. 'daily'

    def __repr__(self):
        return f'<RecurrenceFrequency {self.name}>'


class Event(db.Model):
    """An event belonging to a calendar."""

    __tablename__ = 'events'

    # Supported recurrence frequency names (used for validation)
    RECURRENCE_CHOICES = ('daily', 'weekly', 'monthly', 'yearly')

    id = db.Column(db.Integer, primary_key=True)
    calendar_id = db.Column(
        db.Integer, db.ForeignKey('calendars.id', ondelete='CASCADE'), nullable=False
    )
    title = db.Column(db.String(256), nullable=False)
    description = db.Column(db.Text, nullable=True)
    start_datetime = db.Column(db.DateTime, nullable=False)
    end_datetime = db.Column(db.DateTime, nullable=False)

    # Recurrence — NULL means a one-off event
    recurrence = db.Column(
        db.String(16), nullable=True
    )  # 'daily' | 'weekly' | 'monthly' | 'yearly' | None

    color = db.Column(db.String(7), nullable=True)  # Hex colour, None to inherit from calendar

    created_at = db.Column(
        db.DateTime, default=lambda: datetime.now(timezone.utc), nullable=False
    )

    # Many-to-many: registered users that are participants of this event
    participants = db.relationship(
        'User',
        secondary=event_participants,
        back_populates='participated_events',
        lazy='select',
    )

    def to_dict(self):
        """Serialise to a JSON-friendly dictionary."""
        return {
            'id': self.id,
            'calendar_id': self.calendar_id,
            'title': self.title,
            'description': self.description,
            'start_datetime': self.start_datetime.isoformat(),
            'end_datetime': self.end_datetime.isoformat(),
            'recurrence': self.recurrence,
            'color': self.color,
            'participants': [
                {'id': u.id, 'username': u.username} for u in self.participants
            ],
        }

    def __repr__(self):
        return f'<Event id={self.id} title={self.title!r} calendar_id={self.calendar_id}>'
