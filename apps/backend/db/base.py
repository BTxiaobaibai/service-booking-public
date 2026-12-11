"""ORM基类：汇总模型的表结构映射，不在应用启动时执行建表。"""

from sqlalchemy.orm import DeclarativeBase


# 创建ORM基类，供模型类继承，并把已导入模型的表结构收集到Base.metadata。
class Base(DeclarativeBase):
    pass
