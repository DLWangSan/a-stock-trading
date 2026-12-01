#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""数据库模型定义"""

from sqlalchemy import create_engine, Column, Integer, String, Boolean, Text, DateTime, Float, UniqueConstraint, inspect, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker
from datetime import datetime
import os

Base = declarative_base()


class User(Base):
    """系统用户表"""
    __tablename__ = 'users'

    id = Column(Integer, primary_key=True, autoincrement=True)
    username = Column(String(40), unique=True, nullable=False, index=True)
    display_name = Column(String(60))
    password_hash = Column(String(256), nullable=False)
    is_admin = Column(Boolean, default=False)
    is_active = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.now)
    last_login_at = Column(DateTime)


class Watchlist(Base):
    """自选股表（按用户隔离）"""
    __tablename__ = 'watchlist'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, index=True)
    code = Column(String(6), nullable=False, index=True)
    name = Column(String(50))
    added_at = Column(DateTime, default=datetime.now)
    sort_order = Column(Integer, default=0)

    __table_args__ = (
        UniqueConstraint('user_id', 'code', name='uq_watchlist_user_code'),
    )


class Config(Base):
    """用户轻量状态配置表（严禁保存 AI API Key）"""
    __tablename__ = 'config'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, index=True)
    key = Column(String(50), nullable=False, index=True)
    value = Column(Text)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    __table_args__ = (
        UniqueConstraint('user_id', 'key', name='uq_config_user_key'),
    )


class Agent(Base):
    """Agent配置表（按用户隔离）"""
    __tablename__ = 'agents'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, index=True)
    name = Column(String(50), nullable=False)
    type = Column(String(20), nullable=False)  # 'default', 'intraday_t', 'review'
    prompt = Column(Text)
    enabled = Column(Boolean, default=True)
    ai_provider = Column(String(20))  # 'openai', 'deepseek', 'qwen', 'gemini', 'grok'
    model = Column(String(50))
    sort_order = Column(Integer, default=0)
    created_at = Column(DateTime, default=datetime.now)


class AnalysisCache(Base):
    """分析结果缓存表（按用户隔离）"""
    __tablename__ = 'analysis_cache'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, index=True)
    code = Column(String(6), nullable=False, index=True)
    analysis_type = Column(String(20), nullable=False)  # 'intraday_t', 'review', 'comprehensive'
    data = Column(Text)  # JSON格式
    created_at = Column(DateTime, default=datetime.now)

    __table_args__ = (
        {'sqlite_autoincrement': True},
    )


class DebateJob(Base):
    """多Agent辩论任务表（按用户隔离）"""
    __tablename__ = 'debate_jobs'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, index=True)
    job_id = Column(String(64), unique=True, nullable=False, index=True)
    code = Column(String(255), nullable=False, index=True)
    name = Column(String(160), nullable=False)
    status = Column(String(20), default='queued')  # queued/running/completed/failed/canceled
    progress = Column(Integer, default=0)
    agent_ids = Column(Text)  # JSON
    steps = Column(Text)  # JSON
    report_md = Column(Text)
    error = Column(Text)
    canceled = Column(Boolean, default=False)
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class TradingProfile(Base):
    """用户交易画像（按用户隔离）。"""
    __tablename__ = 'trading_profiles'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, unique=True, index=True)
    style = Column(String(20), default='short')  # ultra_short/short/medium/long
    risk_level = Column(String(20), default='balanced')  # conservative/balanced/aggressive
    max_single_position_pct = Column(Float, default=30.0)
    max_total_position_pct = Column(Float, default=80.0)
    default_stop_loss_pct = Column(Float, default=5.0)
    default_take_profit_pct = Column(Float, default=10.0)
    available_cash = Column(Float, default=0.0)
    allow_intraday_t = Column(Boolean, default=True)
    notes = Column(Text, default='')
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)


class Position(Base):
    """用户当前持仓（按用户隔离）。A 股做 T 需要区分总数量与当日可卖数量。"""
    __tablename__ = 'positions'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, index=True)
    code = Column(String(6), nullable=False, index=True)
    name = Column(String(50))
    quantity = Column(Integer, nullable=False, default=0)
    available_quantity = Column(Integer, nullable=False, default=0)
    avg_cost = Column(Float, nullable=False, default=0)
    opened_at = Column(DateTime)
    target_price = Column(Float)
    stop_loss_price = Column(Float)
    thesis = Column(Text, default='')
    notes = Column(Text, default='')
    created_at = Column(DateTime, default=datetime.now)
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    __table_args__ = (
        UniqueConstraint('user_id', 'code', name='uq_positions_user_code'),
    )


class StrategySignal(Base):
    """策略扫描快照，用于跨时段验证信号表现（按用户隔离）。"""
    __tablename__ = 'strategy_signals'

    id = Column(Integer, primary_key=True, autoincrement=True)
    user_id = Column(Integer, index=True)
    run_id = Column(String(64), nullable=False, index=True)
    strategy = Column(String(30), nullable=False, index=True)
    scan_session = Column(String(20), nullable=False)
    code = Column(String(6), nullable=False, index=True)
    name = Column(String(50))
    signal_price = Column(Float, nullable=False)
    score = Column(Float)
    light_count = Column(Integer)
    lights = Column(Text)
    details = Column(Text)
    validation_status = Column(String(20), default='pending')
    validation_price = Column(Float)
    validation_return_pct = Column(Float)
    created_at = Column(DateTime, default=datetime.now)
    validated_at = Column(DateTime)


class CapitalFlowSnapshot(Base):
    """本地累计的个股日级主力资金，用作外部5日接口的稳定备份。"""
    __tablename__ = 'capital_flow_snapshots'

    id = Column(Integer, primary_key=True, autoincrement=True)
    code = Column(String(6), nullable=False, index=True)
    trade_date = Column(String(10), nullable=False, index=True)
    main_net_inflow = Column(Float)
    main_net_ratio = Column(Float)
    source = Column(String(30))
    updated_at = Column(DateTime, default=datetime.now, onupdate=datetime.now)

    __table_args__ = (
        UniqueConstraint('code', 'trade_date', name='uq_capital_flow_code_date'),
    )


# 数据库初始化
DB_PATH = os.path.join(os.path.dirname(__file__), 'database.db')
engine = create_engine(f'sqlite:///{DB_PATH}', echo=False)
Base.metadata.create_all(engine)


def _has_single_column_unique(connection, table_name: str, col_name: str) -> bool:
    indexes = connection.execute(text(f"PRAGMA index_list('{table_name}')")).fetchall()
    for idx in indexes:
        # idx = (seq, name, unique, origin, partial)
        if not idx[2]:
            continue
        idx_name = idx[1]
        cols = [r[2] for r in connection.execute(text(f"PRAGMA index_info('{idx_name}')")).fetchall()]
        if cols == [col_name]:
            return True
    return False


def ensure_sqlite_schema(target_engine=None):
    """为已有数据库安全升级多用户隔离字段与联合唯一约束，并清理历史明文API Key。"""
    eng = target_engine or engine
    Base.metadata.create_all(eng)
    insp = inspect(eng)

    with eng.begin() as connection:
        # 1) trading_profiles: 补充 available_cash 与 user_id
        tp_cols = {c['name'] for c in insp.get_columns('trading_profiles')}
        if 'available_cash' not in tp_cols:
            connection.execute(text('ALTER TABLE trading_profiles ADD COLUMN available_cash FLOAT DEFAULT 0.0'))
        if 'user_id' not in tp_cols:
            connection.execute(text('ALTER TABLE trading_profiles ADD COLUMN user_id INTEGER'))
            connection.execute(text('CREATE UNIQUE INDEX IF NOT EXISTS ix_trading_profiles_user_id ON trading_profiles (user_id)'))

        # 2) agents / analysis_cache / debate_jobs / strategy_signals: 补充 user_id
        for tbl in ('agents', 'analysis_cache', 'debate_jobs', 'strategy_signals'):
            cols = {c['name'] for c in insp.get_columns(tbl)}
            if 'user_id' not in cols:
                connection.execute(text(f'ALTER TABLE {tbl} ADD COLUMN user_id INTEGER'))
                connection.execute(text(f'CREATE INDEX IF NOT EXISTS ix_{tbl}_user_id ON {tbl} (user_id)'))

        # 3) watchlist: 重建为 (user_id, code) 联合唯一约束
        wl_cols = {c['name'] for c in insp.get_columns('watchlist')}
        if 'user_id' not in wl_cols or _has_single_column_unique(connection, 'watchlist', 'code'):
            uid_expr = 'user_id' if 'user_id' in wl_cols else 'NULL'
            connection.execute(text('DROP TABLE IF EXISTS watchlist_migrated'))
            connection.execute(text('''
                CREATE TABLE watchlist_migrated (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    code VARCHAR(6) NOT NULL,
                    name VARCHAR(50),
                    added_at DATETIME,
                    sort_order INTEGER DEFAULT 0,
                    CONSTRAINT uq_watchlist_user_code UNIQUE (user_id, code)
                )
            '''))
            connection.execute(text(f'''
                INSERT INTO watchlist_migrated (id, user_id, code, name, added_at, sort_order)
                SELECT id, {uid_expr}, code, name, added_at, sort_order FROM watchlist
            '''))
            connection.execute(text('DROP TABLE watchlist'))
            connection.execute(text('ALTER TABLE watchlist_migrated RENAME TO watchlist'))
            connection.execute(text('CREATE INDEX IF NOT EXISTS ix_watchlist_user_id ON watchlist (user_id)'))
            connection.execute(text('CREATE INDEX IF NOT EXISTS ix_watchlist_code ON watchlist (code)'))

        # 4) positions: 重建为 (user_id, code) 联合唯一约束
        pos_cols = {c['name'] for c in insp.get_columns('positions')}
        if 'user_id' not in pos_cols or _has_single_column_unique(connection, 'positions', 'code'):
            uid_expr = 'user_id' if 'user_id' in pos_cols else 'NULL'
            connection.execute(text('DROP TABLE IF EXISTS positions_migrated'))
            connection.execute(text('''
                CREATE TABLE positions_migrated (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    code VARCHAR(6) NOT NULL,
                    name VARCHAR(50),
                    quantity INTEGER NOT NULL DEFAULT 0,
                    available_quantity INTEGER NOT NULL DEFAULT 0,
                    avg_cost FLOAT NOT NULL DEFAULT 0,
                    opened_at DATETIME,
                    target_price FLOAT,
                    stop_loss_price FLOAT,
                    thesis TEXT DEFAULT '',
                    notes TEXT DEFAULT '',
                    created_at DATETIME,
                    updated_at DATETIME,
                    CONSTRAINT uq_positions_user_code UNIQUE (user_id, code)
                )
            '''))
            connection.execute(text(f'''
                INSERT INTO positions_migrated (
                    id, user_id, code, name, quantity, available_quantity, avg_cost,
                    opened_at, target_price, stop_loss_price, thesis, notes, created_at, updated_at
                )
                SELECT id, {uid_expr}, code, name, quantity, available_quantity, avg_cost,
                       opened_at, target_price, stop_loss_price, thesis, notes, created_at, updated_at
                FROM positions
            '''))
            connection.execute(text('DROP TABLE positions'))
            connection.execute(text('ALTER TABLE positions_migrated RENAME TO positions'))
            connection.execute(text('CREATE INDEX IF NOT EXISTS ix_positions_user_id ON positions (user_id)'))
            connection.execute(text('CREATE INDEX IF NOT EXISTS ix_positions_code ON positions (code)'))

        # 5) config: 重建为 (user_id, key) 联合唯一约束，并在迁移时清除所有 api_key 记录
        cfg_cols = {c['name'] for c in insp.get_columns('config')}
        if 'user_id' not in cfg_cols or 'id' not in cfg_cols:
            uid_expr = 'user_id' if 'user_id' in cfg_cols else 'NULL'
            connection.execute(text('DROP TABLE IF EXISTS config_migrated'))
            connection.execute(text('''
                CREATE TABLE config_migrated (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER,
                    "key" VARCHAR(50) NOT NULL,
                    value TEXT,
                    updated_at DATETIME,
                    CONSTRAINT uq_config_user_key UNIQUE (user_id, "key")
                )
            '''))
            connection.execute(text(f'''
                INSERT INTO config_migrated (user_id, "key", value, updated_at)
                SELECT {uid_expr}, "key", value, updated_at FROM config
                WHERE lower("key") NOT LIKE '%api_key%'
            '''))
            connection.execute(text('DROP TABLE config'))
            connection.execute(text('ALTER TABLE config_migrated RENAME TO config'))
            connection.execute(text('CREATE INDEX IF NOT EXISTS ix_config_user_id ON config (user_id)'))
            connection.execute(text('CREATE INDEX IF NOT EXISTS ix_config_key ON config ("key")'))
        else:
            connection.execute(text("DELETE FROM config WHERE lower(\"key\") LIKE '%api_key%'"))


ensure_sqlite_schema()
SessionLocal = sessionmaker(bind=engine)


def get_db():
    """获取数据库会话"""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

