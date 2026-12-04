from typing import TYPE_CHECKING, Any
from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase


class Base(DeclarativeBase):
    """Typed DeclarativeBase so static type checkers accept SQLAlchemy kwargs."""

    if TYPE_CHECKING:
        def __init__(self, **kwargs: Any) -> None: ...


db = SQLAlchemy(model_class=Base)
migrate = Migrate()
jwt = JWTManager()
cors = CORS()
limiter = Limiter(key_func=get_remote_address, storage_uri="memory://")
