from flask import Blueprint, request, jsonify, g, current_app
from functools import wraps
from werkzeug.security import check_password_hash, generate_password_hash
import jwt
from datetime import datetime, timedelta

from app.models import User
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