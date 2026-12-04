from sqlalchemy import BigInteger, Integer

# BigInteger maps to BIGSERIAL on PostgreSQL and INTEGER PRIMARY KEY AUTOINCREMENT on SQLite
BigIntPK = BigInteger().with_variant(Integer(), "sqlite")
