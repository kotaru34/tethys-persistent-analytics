"""Content-free native analytics projections (SQLite v2 cutover required)."""
from sqlalchemy import BigInteger, Column, Integer, JSON, MetaData, Table, Text
UsageRecord=Table("tethys_usage_record",MetaData(),
    Column("id",Text,primary_key=True),Column("user_id",Text),Column("chat_id",Text),
    Column("model_id",Text),Column("created_at",BigInteger),Column("usage",JSON))
AnalyticsChat=Table("tethys_analytics_chat_record",MetaData(),
    Column("id",Text,primary_key=True),Column("user_id",Text),Column("internal",Integer))
