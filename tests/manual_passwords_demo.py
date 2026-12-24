from backend.security.passwords import (
    hash_password,
    verify_password
)

password = "Admin123!"

hashed = hash_password(password)

print("Hash:")
print(hashed)

print("\nVerification:")
print(verify_password(password, hashed))