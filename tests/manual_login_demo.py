from backend.database.db import SessionLocal
from backend.services.auth_service import authenticate_user

db = SessionLocal()

user = authenticate_user(
    db,
    "admin",
    "Admin123!"
)

if user:
    print("Login successful")
    print(user.username)
    print(user.role)
else:
    print("Login failed")

db.close()