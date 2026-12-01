#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""用户认证、90天长效签名会话与多租户数据绑定服务。"""

from __future__ import annotations

import os
import re
import secrets
from datetime import datetime, timedelta
from functools import wraps
from typing import Optional, Tuple

from flask import g, jsonify, request
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from models import (
    Agent,
    AnalysisCache,
    Config,
    DebateJob,
    Position,
    StrategySignal,
    TradingProfile,
    User,
    Watchlist,
)

# 默认 90 天长效登录，活跃用户超过 7 天自动续期
TOKEN_MAX_AGE_SECONDS = 90 * 24 * 3600
TOKEN_RENEW_AFTER_SECONDS = 7 * 24 * 3600
USERNAME_RE = re.compile(r'^[a-zA-Z0-9_-]{3,32}$')

_AUTH_SECRET_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), '.auth_secret')


def _get_auth_secret() -> str:
    env_secret = (os.environ.get('AUTH_SECRET_KEY') or '').strip()
    if env_secret:
        return env_secret
    if os.path.exists(_AUTH_SECRET_PATH):
        with open(_AUTH_SECRET_PATH, 'r', encoding='utf-8') as f:
            existing = f.read().strip()
            if existing:
                return existing
    new_secret = secrets.token_hex(32)
    with open(_AUTH_SECRET_PATH, 'w', encoding='utf-8') as f:
        f.write(new_secret)
    try:
        os.chmod(_AUTH_SECRET_PATH, 0o600)
    except Exception:
        pass
    return new_secret


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(_get_auth_secret(), salt='a-stock-session-v1')


def validate_username(username: str) -> str:
    clean = (username or '').strip()
    if not USERNAME_RE.match(clean):
        raise ValueError('用户名须为3-32位字母、数字、下划线或短横线')
    return clean


def validate_password(password: str) -> str:
    if not password or len(password) < 6:
        raise ValueError('密码长度至少为6位')
    if len(password) > 128:
        raise ValueError('密码长度不能超过128位')
    return password


def hash_password(password: str) -> str:
    return generate_password_hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    if not password or not password_hash:
        return False
    return check_password_hash(password_hash, password)


def create_access_token(user: User) -> dict:
    payload = {
        'uid': user.id,
        'u': user.username,
        'pv': (user.password_hash or '')[-12:],
    }
    token = _serializer().dumps(payload)
    expires_at = (datetime.now() + timedelta(seconds=TOKEN_MAX_AGE_SECONDS)).isoformat()
    return {
        'token': token,
        'expires_in': TOKEN_MAX_AGE_SECONDS,
        'expires_at': expires_at,
    }


def verify_access_token(db, token: str) -> Optional[Tuple[User, bool]]:
    if not token:
        return None
    try:
        data, issued_dt = _serializer().loads(
            token,
            max_age=TOKEN_MAX_AGE_SECONDS,
            return_timestamp=True,
        )
    except (BadSignature, SignatureExpired):
        return None

    uid = data.get('uid') if isinstance(data, dict) else None
    if not uid:
        return None
    user = db.query(User).filter(User.id == int(uid), User.is_active == True).first()
    if not user:
        return None
    if data.get('pv') != (user.password_hash or '')[-12:]:
        return None

    age_seconds = (datetime.utcnow() - issued_dt.replace(tzinfo=None)).total_seconds()
    return user, age_seconds >= TOKEN_RENEW_AFTER_SECONDS


def extract_bearer_token() -> Optional[str]:
    auth = request.headers.get('Authorization', '')
    if auth.lower().startswith('bearer '):
        return auth[7:].strip() or None
    return None


def serialize_user(user: User) -> dict:
    return {
        'id': user.id,
        'username': user.username,
        'display_name': user.display_name or user.username,
        'is_admin': bool(user.is_admin),
        'created_at': user.created_at.isoformat() if user.created_at else None,
        'last_login_at': user.last_login_at.isoformat() if user.last_login_at else None,
    }


def get_current_user() -> Optional[User]:
    return getattr(g, 'current_user', None)


def get_current_user_id() -> Optional[int]:
    user = get_current_user()
    return user.id if user else None


def require_auth(fn):
    """要求请求携带有效的90天签名会话Token。"""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        from models import SessionLocal
        token = extract_bearer_token()
        if not token:
            return jsonify({
                'success': False,
                'error': '未登录或会话已失效，请先登录',
                'code': 'UNAUTHORIZED',
            }), 401
        db = SessionLocal()
        try:
            verified = verify_access_token(db, token)
            if not verified:
                return jsonify({
                    'success': False,
                    'error': '登录凭证已过期，请重新登录',
                    'code': 'UNAUTHORIZED',
                }), 401
            user, _ = verified
            g.current_user = user
            g.current_user_id = user.id
        finally:
            db.close()
        return fn(*args, **kwargs)

    return wrapper


def has_unclaimed_legacy_data(db) -> bool:
    """检查是否存在升级前未归属用户的历史数据。"""
    for model in (Position, Watchlist, DebateJob, TradingProfile):
        if db.query(model).filter(model.user_id.is_(None)).first() is not None:
            return True
    return False


def claim_legacy_data_to_user(db, user_id: int) -> int:
    """将升级前未绑定 user_id 的历史记录归属到指定主账号（幂等）。"""
    total = 0
    for model in (Watchlist, Position, TradingProfile, DebateJob, Agent, Config, AnalysisCache, StrategySignal):
        updated = db.query(model).filter(model.user_id.is_(None)).update(
            {model.user_id: user_id},
            synchronize_session=False,
        )
        total += int(updated or 0)
    db.commit()
    return total


def seed_user_defaults(db, user_id: int) -> None:
    """为新用户初始化默认交易画像与12个默认AI Agent。"""
    from init_agents import init_default_agents

    if db.query(TradingProfile).filter(TradingProfile.user_id == user_id).first() is None:
        db.add(TradingProfile(user_id=user_id))
        db.commit()
    init_default_agents(db=db, user_id=user_id)
