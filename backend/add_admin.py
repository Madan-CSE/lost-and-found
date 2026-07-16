#!/usr/bin/env python3
"""
CLI tool to add an admin user to the Campus Lost & Found database.

Usage:
    python add_admin.py --email admin@campus.edu --password secret123 --name "Admin Name"
"""

import os
import sys
import argparse
from getpass import getpass
from dotenv import load_dotenv
from pymongo import MongoClient
from werkzeug.security import generate_password_hash

# Load environment variables from .env file (same as Flask app)
load_dotenv()

# MongoDB configuration (mirrors your Flask setup)
MONGODB_URI = os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017")
MONGODB_DB = os.getenv("MONGODB_DB", "campus_lost_found")

def get_db():
    """Return the database connection."""
    client = MongoClient(MONGODB_URI, serverSelectionTimeoutMS=5000)
    # Test connection
    try:
        client.admin.command('ping')
    except Exception as e:
        print(f"❌ MongoDB connection failed: {e}", file=sys.stderr)
        sys.exit(1)
    return client[MONGODB_DB]

def user_exists(users_collection, email):
    """Check if a user with the given email already exists."""
    return users_collection.find_one({"email": email}) is not None

def create_admin(email, password, name):
    """Create an admin user in the database."""
    db = get_db()
    users = db.users

    if user_exists(users, email):
        print(f"❌ User with email '{email}' already exists.", file=sys.stderr)
        return False

    password_hash = generate_password_hash(password)
    from datetime import datetime
    now = datetime.utcnow()

    user_doc = {
        "name": name,
        "email": email,
        "password_hash": password_hash,
        "role": "admin",
        "created_at": now,
    }

    try:
        result = users.insert_one(user_doc)
        print(f"✅ Admin user '{email}' created successfully with ID: {result.inserted_id}")
        return True
    except Exception as e:
        print(f"❌ Failed to insert admin user: {e}", file=sys.stderr)
        return False

def main():
    parser = argparse.ArgumentParser(description="Add an admin user to the Campus Lost & Found database.")
    parser.add_argument("--email", required=True, help="Admin email address")
    parser.add_argument("--password", help="Admin password (if omitted, you'll be prompted securely)")
    parser.add_argument("--name", required=True, help="Admin full name")
    args = parser.parse_args()

    # Get password securely if not provided as argument
    password = args.password
    if not password:
        password = getpass("Enter admin password: ")
        confirm = getpass("Confirm password: ")
        if password != confirm:
            print("❌ Passwords do not match.", file=sys.stderr)
            sys.exit(1)
        if len(password) < 8:
            print("❌ Password must be at least 8 characters.", file=sys.stderr)
            sys.exit(1)

    success = create_admin(args.email, password, args.name)
    sys.exit(0 if success else 1)

if __name__ == "__main__":
    main()