#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""数据库操作函数（支持按 user_id 多租户隔离）"""

from models import SessionLocal, Watchlist, Config, Agent, AnalysisCache, DebateJob
from sqlalchemy.orm import Session
from datetime import datetime, timedelta
import json


def _scope(query, model, user_id):
    if user_id is not None:
        return query.filter(model.user_id == user_id)
    return query


# ==================== 自选股操作 ====================

def get_watchlist(db: Session, user_id: int = None):
    """获取自选股"""
    query = _scope(db.query(Watchlist), Watchlist, user_id)
    return query.order_by(Watchlist.sort_order, Watchlist.added_at).all()


def add_to_watchlist(db: Session, code: str, name: str = None, user_id: int = None):
    """添加自选股"""
    existing = _scope(
        db.query(Watchlist).filter(Watchlist.code == code),
        Watchlist,
        user_id,
    ).first()
    if existing:
        return existing

    watchlist_item = Watchlist(code=code, name=name, user_id=user_id)
    db.add(watchlist_item)
    db.commit()
    db.refresh(watchlist_item)
    return watchlist_item


def remove_from_watchlist(db: Session, code: str, user_id: int = None):
    """移除自选股"""
    item = _scope(
        db.query(Watchlist).filter(Watchlist.code == code),
        Watchlist,
        user_id,
    ).first()
    if item:
        db.delete(item)
        db.commit()
        return True
    return False


def update_watchlist_order(db: Session, orders: list, user_id: int = None):
    """更新自选股排序"""
    for code, sort_order in orders:
        item = _scope(
            db.query(Watchlist).filter(Watchlist.code == code),
            Watchlist,
            user_id,
        ).first()
        if item:
            item.sort_order = sort_order
    db.commit()


# ==================== 配置操作 ====================

def get_config(db: Session, key: str, default=None, user_id: int = None):
    """获取配置（禁止读取服务端 API Key）"""
    if 'api_key' in str(key).lower():
        return default
    config = _scope(
        db.query(Config).filter(Config.key == key),
        Config,
        user_id,
    ).first()
    return config.value if config else default


def set_config(db: Session, key: str, value: str, user_id: int = None):
    """设置配置（严禁将 API Key 或敏感凭据落库）"""
    low = str(key).lower()
    if any(tok in low for tok in ('api_key', 'secret', 'password', 'token')):
        raise ValueError('隐私保护模式禁止将密钥或凭据保存到服务器数据库')
    config = _scope(
        db.query(Config).filter(Config.key == key),
        Config,
        user_id,
    ).first()
    if config:
        config.value = value
        config.updated_at = datetime.now()
    else:
        config = Config(user_id=user_id, key=key, value=value)
        db.add(config)
    db.commit()
    return config


def get_all_configs(db: Session, user_id: int = None):
    """获取当前用户全部配置（不含 API Key）"""
    configs = _scope(db.query(Config), Config, user_id).all()
    return {c.key: c.value for c in configs if 'api_key' not in (c.key or '').lower()}


# ==================== Agent操作 ====================

def get_agents(db: Session, enabled_only: bool = False, user_id: int = None):
    """获取Agent列表"""
    query = _scope(db.query(Agent), Agent, user_id)
    if enabled_only:
        query = query.filter(Agent.enabled == True)
    return query.order_by(Agent.sort_order, Agent.created_at).all()


def get_agent(db: Session, agent_id: int, user_id: int = None):
    """获取单个Agent"""
    query = _scope(db.query(Agent).filter(Agent.id == agent_id), Agent, user_id)
    return query.first()


def create_agent(db: Session, name: str, type: str, prompt: str,
                 ai_provider: str = None, model: str = None, enabled: bool = True,
                 sort_order: int = 0, user_id: int = None):
    """创建Agent"""
    agent = Agent(
        user_id=user_id,
        name=name,
        type=type,
        prompt=prompt,
        ai_provider=ai_provider,
        model=model,
        enabled=enabled,
        sort_order=sort_order
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


def update_agent(db: Session, agent_id: int, user_id: int = None, **kwargs):
    """更新Agent"""
    agent = get_agent(db, agent_id, user_id=user_id)
    if not agent:
        return None

    for key, value in kwargs.items():
        if key != 'user_id' and hasattr(agent, key):
            setattr(agent, key, value)

    db.commit()
    db.refresh(agent)
    return agent


def delete_agent(db: Session, agent_id: int, user_id: int = None):
    """删除Agent"""
    agent = get_agent(db, agent_id, user_id=user_id)
    if agent:
        db.delete(agent)
        db.commit()
        return True
    return False


# ==================== 缓存操作 ====================

def get_cached_analysis(db: Session, code: str, analysis_type: str, max_age_minutes: int = 30, user_id: int = None):
    """获取缓存的分析结果"""
    cache = _scope(
        db.query(AnalysisCache).filter(
            AnalysisCache.code == code,
            AnalysisCache.analysis_type == analysis_type
        ),
        AnalysisCache,
        user_id,
    ).first()

    if cache:
        age = datetime.now() - cache.created_at
        if age < timedelta(minutes=max_age_minutes):
            return json.loads(cache.data)

    return None


def save_analysis_cache(db: Session, code: str, analysis_type: str, data: dict, user_id: int = None):
    """保存分析结果到缓存"""
    _scope(
        db.query(AnalysisCache).filter(
            AnalysisCache.code == code,
            AnalysisCache.analysis_type == analysis_type
        ),
        AnalysisCache,
        user_id,
    ).delete(synchronize_session=False)

    cache = AnalysisCache(
        user_id=user_id,
        code=code,
        analysis_type=analysis_type,
        data=json.dumps(data, ensure_ascii=False)
    )
    db.add(cache)
    db.commit()


# ==================== 辩论任务操作 ====================

def create_debate_job(db: Session, job_id: str, code: str, name: str, agent_ids: list,
                      analysis_rounds: int, debate_rounds: int, meta: dict = None, user_id: int = None):
    """创建辩论任务"""
    payload = {
        'agent_ids': agent_ids,
        'analysis_rounds': analysis_rounds,
        'debate_rounds': debate_rounds,
        'meta': meta or {}
    }
    job = DebateJob(
        user_id=user_id,
        job_id=job_id,
        code=code,
        name=name,
        status='queued',
        progress=0,
        agent_ids=json.dumps(payload, ensure_ascii=False),
        steps=json.dumps([], ensure_ascii=False),
        report_md='',
        error=None,
        canceled=False
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def update_debate_job(db: Session, job_id: str, **kwargs):
    """更新辩论任务"""
    job = db.query(DebateJob).filter(DebateJob.job_id == job_id).first()
    if not job:
        return None
    meta_updates = kwargs.pop('meta', None)
    if isinstance(meta_updates, dict):
        try:
            payload = json.loads(job.agent_ids) if job.agent_ids else {}
        except Exception:
            payload = {}
        existing_meta = payload.get('meta') if isinstance(payload.get('meta'), dict) else {}
        existing_meta.update(meta_updates)
        payload['meta'] = existing_meta
        job.agent_ids = json.dumps(payload, ensure_ascii=False)
    for key, value in kwargs.items():
        if key != 'user_id' and hasattr(job, key):
            setattr(job, key, value)
    job.updated_at = datetime.now()
    db.commit()
    db.refresh(job)
    return job


def get_debate_job(db: Session, job_id: str, user_id: int = None):
    """获取辩论任务"""
    query = _scope(db.query(DebateJob).filter(DebateJob.job_id == job_id), DebateJob, user_id)
    return query.first()


def list_debate_jobs(db: Session, status: str = None, limit: int = 50, user_id: int = None):
    """列出辩论任务"""
    query = _scope(db.query(DebateJob), DebateJob, user_id)
    if status == 'active':
        query = query.filter(DebateJob.status.in_(['queued', 'running']))
    elif status:
        query = query.filter(DebateJob.status == status)
    return query.order_by(DebateJob.updated_at.desc()).limit(limit).all()


def cancel_debate_job(db: Session, job_id: str, user_id: int = None):
    """终止辩论任务"""
    job = get_debate_job(db, job_id, user_id=user_id)
    if not job:
        return None
    job.canceled = True
    if job.status in ['queued', 'running']:
        job.status = 'canceled'
    job.updated_at = datetime.now()
    db.commit()
    db.refresh(job)
    return job


def delete_debate_job(db: Session, job_id: str, user_id: int = None):
    """删除辩论任务"""
    job = get_debate_job(db, job_id, user_id=user_id)
    if not job:
        return False
    db.delete(job)
    db.commit()
    return True
