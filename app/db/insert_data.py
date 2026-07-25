from app.db.base import Base
from app.db.session import engine, sessionLocal
from app.models.store import Store, StoreService
from app.models.user import User
from app.models.auth import RefreshToken
from app.models.outbox import OutboxEvent
from app.core.security import hash_password

Base.metadata.create_all(bind=engine)

db = sessionLocal()
users = [
    ("UADMIN01", "admin@test.com", "admin"),
    ("UMARK001", "marketer@test.com", "marketer"),
    ("UVIEW001", "viewer@test.com", "viewer"),
]
for user_id, email, role in users:
    exists = db.query(User).filter(User.email == email).first()
    if not exists:
        db.add(User(
            user_id=user_id,
            email=email,
            password_hash=hash_password("Password123!"),
            role=role,
            is_active=True,
        ))
db.commit()
db.close()
