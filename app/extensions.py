from flask_cors import CORS
from flask_jwt_extended import JWTManager
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy

# Extensions are instantiated here WITHOUT binding to a specific app yet.
# This avoids circular imports when models and routes import `db` or `jwt`.
db = SQLAlchemy()
migrate = Migrate()
jwt = JWTManager()
cors = CORS()

