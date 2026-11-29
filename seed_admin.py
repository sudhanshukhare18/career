# seed_admin.py
# Creates (or resets) a mock admin account directly in the database.
# Run once from the cr folder:   python seed_admin.py
# Safe to run again: it just resets this account's password and role.

from database import users_collection, create_user, hash_password

ADMIN_NAME = "Admin"
ADMIN_EMAIL = "admin@careerready.com"
ADMIN_PASSWORD = "Admin@12345"      # mock password, change it for anything real


def main():
    if users_collection.find_one({"email": ADMIN_EMAIL}) is None:
        create_user(ADMIN_NAME, ADMIN_EMAIL, ADMIN_PASSWORD)
        print(f"Created user {ADMIN_EMAIL}")

    users_collection.update_one(
        {"email": ADMIN_EMAIL},
        {"$set": {"role": "admin", "name": ADMIN_NAME, "password_hash": hash_password(ADMIN_PASSWORD)}},
    )
    user = users_collection.find_one({"email": ADMIN_EMAIL}, {"_id": 0, "password_hash": 0})
    print("Admin ready:", user)
    print(f"Log in at /login with  {ADMIN_EMAIL}  /  {ADMIN_PASSWORD}")


if __name__ == "__main__":
    main()
