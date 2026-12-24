from flask import Blueprint, request, jsonify, g, current_app
from functools import wraps
from werkzeug.security import check_password_hash, generate_password_hash
import jwt
from datetime import datetime, timedelta

from app.models import User, SoundAsset
from app import db

main_bp = Blueprint('main', __name__)

@main_bp.route('/health')
def health():
    return {"status": "healthy"}, 200

@main_bp.route('/register', methods=["POST"])
def register():
    data = request.get_json(silent=True)

    if not data or not isinstance(data.get("username"), str) or not isinstance(data.get("password"), str):
        return jsonify({"code": "VALIDATION_ERROR", "message": "username and password must be strings"}), 400

    username = data["username"].strip()
    password = data["password"].strip()

    if len(username) < 3 or len(username) > 32:
        return jsonify({"code": "VALIDATION_ERROR", "message": "username must be 3–32 characters"}), 400

    if len(password) < 8 or len(password) > 64:
        return jsonify({"code": "VALIDATION_ERROR", "message": "password must be 8–64 characters"}), 400

    existing = User.query.filter_by(username=username).first()
    if existing:
        return jsonify({"code": "USERNAME_TAKEN", "message": "username already exists"}), 409

    password_hash = generate_password_hash(password)
    user = User(username=username, password_hash=password_hash)
    db.session.add(user)
    db.session.commit()

    return jsonify({
        "code": "USER_CREATED",
        "message": "user created",
        "user": {
            "id": user.id,
            "username": user.username,
            "created_at": user.created_at.isoformat()
        }
    }), 201

@main_bp.route('/login', methods=["POST"])
def login():
    data = request.get_json(silent=True)

    if not data or not isinstance(data.get("username"), str) or not isinstance(data.get("password"), str):
        return jsonify({"code": "AUTHENTICATION_ERROR", "message": "Invalid credentials"}), 401

    username = data["username"].strip()
    password = data["password"].strip()

    user = User.query.filter_by(username=username).first()
    if not user or not check_password_hash(user.password_hash, password):
        return jsonify({"code": "AUTHENTICATION_ERROR", "message": "Invalid credentials"}), 401

    # Build JWT payload
    lifetime = current_app.config["JWT_ACCESS_TOKEN_LIFETIME_SECONDS"]
    payload = {
        "sub": str(user.id),
        "role": "user",
        "exp": datetime.utcnow() + timedelta(seconds=lifetime)
    }

    token = jwt.encode(payload, current_app.config["JWT_SECRET_KEY"], algorithm="HS256")

    return jsonify({
        "code": "LOGIN_SUCCESS",
        "message": "login ok",
        "token": token
    }), 200

def jwt_required(f):
    """Decorator that protects a route with a Bearer JWT."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        auth_header = request.headers.get('Authorization', '')
        if not auth_header.startswith('Bearer '):
            return jsonify({'code': 'AUTHENTICATION_ERROR',
                           'message': 'Missing or invalid Authorization header'}), 401
        token = auth_header.split(' ', 1)[1]
        try:
            payload = jwt.decode(
                token,
                current_app.config['JWT_SECRET_KEY'],
                algorithms=['HS256']
            )
        except jwt.ExpiredSignatureError:
            return jsonify({'code': 'AUTHENTICATION_ERROR',
                           'message': 'Token expired'}), 401
        except jwt.InvalidTokenError:
            return jsonify({'code': 'AUTHENTICATION_ERROR',
                           'message': 'Invalid token'}), 401
        user_id = int(payload['sub'])
        g.user_id = user_id
        return f(*args, **kwargs)
    return decorated_function

@main_bp.route('/me/echo')
@jwt_required
def me_echo():
    """Returns the authenticated user's ID stored on flask.g."""
    return jsonify({'code': 'OK', 'user_id': g.user_id}), 200

PROFILE_UPDATABLE_FIELDS = ('username',)

def serialize_profile(user):
    """Safe public representation of a User."""
    return {
        "id": user.id,
        "username": user.username,
        "created_at": user.created_at.isoformat()
    }

@main_bp.route('/me')
@jwt_required
def me():
    """Returns the authenticated user's profile (id, username, created_at)."""
    user = User.query.get(g.user_id)
    if not user:
        return jsonify({"code": "NOT_FOUND", "message": "User not found"}), 404
    return jsonify({"code": "OK", "user": serialize_profile(user)}), 200

@main_bp.route('/me', methods=["PATCH"])
@jwt_required
def update_me():
    """Updates the authenticated user's profile (allowlisted fields only)."""
    user = User.query.get(g.user_id)
    if not user:
        return jsonify({"code": "NOT_FOUND", "message": "User not found"}), 404

    data = request.get_json(silent=True) or {}

    for field in PROFILE_UPDATABLE_FIELDS:
        if field not in data:
            continue
        value = data[field]
        if field == 'username':
            if not isinstance(value, str) or not (3 <= len(value.strip()) <= 32):
                return jsonify({"code": "VALIDATION_ERROR", "message": "username must be 3–32 characters"}), 400
            value = value.strip()
            existing = User.query.filter(User.username == value, User.id != user.id).first()
            if existing:
                return jsonify({"code": "USERNAME_TAKEN", "message": "username already exists"}), 409
        setattr(user, field, value)

    db.session.commit()

    return jsonify({"code": "OK", "user": serialize_profile(user)}), 200

@main_bp.route('/admin/ping')
@jwt_required
def admin_ping():
    """Admin-only ping: valid JWT required (401), then admin role from DB (403)."""
    user = db.session.get(User, g.user_id)
    if not user:
        return jsonify({"code": "NOT_FOUND", "message": "User not found"}), 404
    if user.role != 'admin':
        return jsonify({"code": "FORBIDDEN", "message": "admin role required"}), 403
    return jsonify({"code": "OK", "message": "pong", "admin": user.username}), 200

ASSET_REQUIRED_STRINGS = {
    'title': 200,
    'relative_path': 500,
    'file_hash': 64,
    'file_format': 16,
}

ASSET_OPTIONAL_STRINGS = {
    'pack_name': 120,
    'tags': 500,
    'license_note': 255,
}

ASSET_OPTIONAL_INTS = ('duration_ms', 'sample_rate')

ASSET_UPDATABLE_STRINGS = {
    'title': 200,
    'pack_name': 120,
    'tags': 500,
    'license_note': 255,
}

def serialize_asset(asset):
    """Safe public representation of a SoundAsset."""
    return {
        "id": asset.id,
        "owner_id": asset.owner_id,
        "title": asset.title,
        "pack_name": asset.pack_name,
        "relative_path": asset.relative_path,
        "file_hash": asset.file_hash,
        "file_format": asset.file_format,
        "duration_ms": asset.duration_ms,
        "sample_rate": asset.sample_rate,
        "tags": asset.tags,
        "origin_type": asset.origin_type,
        "license_note": asset.license_note,
        "status": asset.status,
        "locked_by": asset.locked_by,
        "locked_at": asset.locked_at.isoformat() if asset.locked_at else None,
        "created_at": asset.created_at.isoformat() if asset.created_at else None,
        "updated_at": asset.updated_at.isoformat() if asset.updated_at else None,
    }

def build_asset_fields(data):
    """Validates a create payload; returns (cleaned_fields, error_message)."""
    cleaned = {}
    for field, max_len in ASSET_REQUIRED_STRINGS.items():
        value = data.get(field)
        if not isinstance(value, str) or not value.strip():
            return None, f"{field} is required"
        value = value.strip()
        if len(value) > max_len:
            return None, f"{field} must be at most {max_len} characters"
        cleaned[field] = value

    for field, max_len in ASSET_OPTIONAL_STRINGS.items():
        if field in data and data[field] is not None:
            value = data[field]
            if not isinstance(value, str):
                return None, f"{field} must be a string"
            value = value.strip()
            if len(value) > max_len:
                return None, f"{field} must be at most {max_len} characters"
            cleaned[field] = value or None

    for field in ASSET_OPTIONAL_INTS:
        if field in data and data[field] is not None:
            value = data[field]
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                return None, f"{field} must be a non-negative integer"
            cleaned[field] = value

    return cleaned, None

def build_asset_updates(data):
    """Validates a partial update payload; returns (cleaned_fields, error_message)."""
    cleaned = {}
    for field, max_len in ASSET_UPDATABLE_STRINGS.items():
        if field not in data:
            continue
        value = data[field]
        if not isinstance(value, str):
            return None, f"{field} must be a string"
        value = value.strip()
        if field == 'title' and not value:
            return None, "title must not be empty"
        if len(value) > max_len:
            return None, f"{field} must be at most {max_len} characters"
        cleaned[field] = value
    return cleaned, None

def get_owned_asset(asset_id):
    """Loads an asset and checks ownership; returns (asset, error_response)."""
    asset = db.session.get(SoundAsset, asset_id)
    if not asset:
        return None, (jsonify({"code": "NOT_FOUND", "message": "Asset not found"}), 404)
    if asset.owner_id != g.user_id:
        return None, (jsonify({"code": "FORBIDDEN", "message": "not the owner of this asset"}), 403)
    return asset, None

DEFAULT_PAGE = 1
DEFAULT_PER_PAGE = 10
MAX_PER_PAGE = 50

def parse_int_query_arg(name, default, minimum, maximum, error_message):
    """Reads an optional integer query arg; returns (value, error_response)."""
    raw = request.args.get(name)
    if raw is None:
        return default, None
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None, (jsonify({"code": "VALIDATION_ERROR", "message": error_message}), 400)
    if value < minimum or (maximum is not None and value > maximum):
        return None, (jsonify({"code": "VALIDATION_ERROR", "message": error_message}), 400)
    return value, None

@main_bp.route('/assets', methods=["GET"])
@jwt_required
def list_assets():
    """Lists the authenticated user's own assets, paginated by page/per_page."""
    page, error = parse_int_query_arg(
        'page', DEFAULT_PAGE, 1, None, 'page must be a positive integer')
    if error:
        return error

    per_page, error = parse_int_query_arg(
        'per_page', DEFAULT_PER_PAGE, 1, MAX_PER_PAGE,
        f'per_page must be an integer between 1 and {MAX_PER_PAGE}')
    if error:
        return error

    query = SoundAsset.query.filter_by(owner_id=g.user_id)
    total = query.count()
    pages = 0 if total == 0 else (total + per_page - 1) // per_page
    assets = query.order_by(SoundAsset.id).offset((page - 1) * per_page).limit(per_page).all()

    return jsonify({
        "code": "OK",
        "assets": [serialize_asset(a) for a in assets],
        "page": page,
        "per_page": per_page,
        "total": total,
        "pages": pages,
    }), 200

@main_bp.route('/assets', methods=["POST"])
@jwt_required
def create_asset():
    """Creates an asset owned by the authenticated user (owner/status/origin ignored from body)."""
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"code": "VALIDATION_ERROR", "message": "JSON object required"}), 400

    cleaned, error = build_asset_fields(data)
    if error:
        return jsonify({"code": "VALIDATION_ERROR", "message": error}), 400

    asset = SoundAsset(owner_id=g.user_id, origin_type='human', status='draft', **cleaned)
    db.session.add(asset)
    db.session.commit()

    return jsonify({"code": "ASSET_CREATED", "message": "asset created", "asset": serialize_asset(asset)}), 201

@main_bp.route('/assets/<int:asset_id>', methods=["GET"])
@jwt_required
def get_asset(asset_id):
    """Returns one asset if it belongs to the authenticated user."""
    asset, error = get_owned_asset(asset_id)
    if error:
        return error
    return jsonify({"code": "OK", "asset": serialize_asset(asset)}), 200

@main_bp.route('/assets/<int:asset_id>', methods=["PATCH"])
@jwt_required
def update_asset(asset_id):
    """Updates allowlisted fields on an asset owned by the authenticated user."""
    asset, error = get_owned_asset(asset_id)
    if error:
        return error

    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        return jsonify({"code": "VALIDATION_ERROR", "message": "JSON object required"}), 400

    cleaned, error_message = build_asset_updates(data)
    if error_message:
        return jsonify({"code": "VALIDATION_ERROR", "message": error_message}), 400

    for field, value in cleaned.items():
        setattr(asset, field, value)
    db.session.commit()

    return jsonify({"code": "OK", "asset": serialize_asset(asset)}), 200

@main_bp.route('/assets/<int:asset_id>', methods=["DELETE"])
@jwt_required
def delete_asset(asset_id):
    """Deletes an asset owned by the authenticated user."""
    asset, error = get_owned_asset(asset_id)
    if error:
        return error

    db.session.delete(asset)
    db.session.commit()

    return '', 204