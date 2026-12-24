from datetime import datetime, timezone
from . import db


class User(db.Model):
    __tablename__ = 'user'

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(120), unique=True, nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    role = db.Column(db.String(32), nullable=False, default='user', server_default='user')
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    sound_assets = db.relationship('SoundAsset', back_populates='owner')

    def __repr__(self):
        return f'<User {self.username}>'


class SoundAsset(db.Model):
    __tablename__ = 'sound_asset'

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    owner = db.relationship('User', back_populates='sound_assets')
    title = db.Column(db.String(200), nullable=False)
    pack_name = db.Column(db.String(120), nullable=True)
    relative_path = db.Column(db.String(500), nullable=False)
    file_hash = db.Column(db.String(64), nullable=False)
    file_format = db.Column(db.String(16), nullable=False)
    duration_ms = db.Column(db.Integer, nullable=True)
    sample_rate = db.Column(db.Integer, nullable=True)
    tags = db.Column(db.String(500), nullable=True)
    origin_type = db.Column(db.String(32), nullable=False, default='human')
    license_note = db.Column(db.String(255), nullable=True)
    status = db.Column(db.String(32), nullable=False, default='draft')
    locked_by = db.Column(db.String(64), nullable=True)
    locked_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    updated_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc), onupdate=lambda: datetime.now(timezone.utc))

    def __repr__(self):
        return f'<SoundAsset {self.title}>'