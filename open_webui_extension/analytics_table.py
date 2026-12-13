"""Read-only SQLAlchemy mapping; install the SQLite migration before startup."""
from sqlalchemy import BigInteger, Column, JSON, MetaData, Table, Text

AnalyticsMessage = Table(
    'tethys_analytics_message', MetaData(),
    Column('id', Text, primary_key=True),
    Column('chat_id', Text), Column('user_id', Text), Column('role', Text),
    Column('model_id', Text), Column('created_at', BigInteger),
    Column('usage', JSON), Column('meta', JSON), Column('output', JSON),
)
