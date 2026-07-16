"""Seed the project with a realistic demo dataset.

The script resets the main collections, inserts sample users and reports,
creates one example claim, and rebuilds match suggestions.
"""

import os
from datetime import datetime, timedelta

from dotenv import load_dotenv
from pymongo import MongoClient
from werkzeug.security import generate_password_hash

# Load the same environment variables used by the Flask app.
load_dotenv()

# Connect to the configured MongoDB database.
client = MongoClient(os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017"))
db = client[os.getenv("MONGODB_DB", "campus_lost_found")]


def now():
    """Return the current UTC time for demo documents."""
    return datetime.utcnow()


def build_user(name, email, password, role):
    """Return a user document with a hashed password."""
    return {
        "name": name,
        "email": email,
        "password_hash": generate_password_hash(password),
        "role": role,
        "created_at": now(),
    }


def build_item(created_by, item_type, title, category, description, location_text, days_ago, **extra_fields):
    """Return a report document aligned with the Flask application's schema."""
    incident_time = now() - timedelta(days=days_ago)
    document = {
        "created_by": created_by,
        "type": item_type,
        "status": "open",
        "title": title,
        "category": category,
        "description": description,
        "location_text": location_text,
        "date_time": incident_time,
        "color": extra_fields.get("color", ""),
        "brand": extra_fields.get("brand", ""),
        "distinctive_features": extra_fields.get("distinctive_features", ""),
        "contact_visible": extra_fields.get("contact_visible", False),
        "contact_info": extra_fields.get("contact_info", ""),
        "reward_note": extra_fields.get("reward_note", ""),
        "handed_to_admin": extra_fields.get("handed_to_admin", False),
        "storage_location": extra_fields.get("storage_location", ""),
        "created_at": incident_time,
        "updated_at": now(),
    }
    return document


def main():
    """Reset the demo collections and insert a richer starter dataset."""
    # Clear existing records so the seed output stays deterministic.
    db.users.delete_many({})
    db.items.delete_many({})
    db.claims.delete_many({})
    db.matches.delete_many({})
    db.notifications.delete_many({})

    # Insert one admin and two regular users for testing multiple workflows.
    admin_id = db.users.insert_one(build_user("Campus Admin", "admin@campus.local", "Admin@123", "admin")).inserted_id
    student_id = db.users.insert_one(build_user("Riya Sharma", "student@campus.local", "Student@123", "user")).inserted_id
    staff_id = db.users.insert_one(build_user("Aman Verma", "staff@campus.local", "Staff@1234", "user")).inserted_id

    # Insert a mix of lost and found reports that create believable matches.
    inserted_items = db.items.insert_many(
        [
            build_item(
                student_id,
                "lost",
                "Black Dell backpack",
                "bags",
                "Black Dell backpack with a laptop charger and blue notebook inside.",
                "Engineering block near seminar hall",
                days_ago=2,
                color="Black",
                brand="Dell",
                distinctive_features="Blue keychain on the zipper",
                contact_visible=True,
                contact_info="student@campus.local",
                reward_note="Happy to offer a small thank-you reward.",
            ),
            build_item(
                staff_id,
                "found",
                "Black backpack found near engineering canteen",
                "bags",
                "Found a black backpack with charger cable and a notebook inside.",
                "Engineering canteen",
                days_ago=1,
                color="Black",
                brand="Dell",
                distinctive_features="Blue keychain attached to the zipper",
                contact_visible=True,
                contact_info="staff@campus.local",
                handed_to_admin=True,
                storage_location="Security desk locker A2",
            ),
            build_item(
                student_id,
                "lost",
                "Student ID card in blue holder",
                "id-cards",
                "College ID card in a blue plastic holder with bus pass attached.",
                "Central library first floor",
                days_ago=3,
                color="Blue",
                distinctive_features="Bus pass attached with transparent clip",
                contact_visible=True,
                contact_info="+91-90000-10001",
            ),
            build_item(
                admin_id,
                "found",
                "Blue ID holder picked up in library",
                "id-cards",
                "Found an ID card inside a blue holder with an extra pass clipped on it.",
                "Central library reception",
                days_ago=2,
                color="Blue",
                distinctive_features="Extra pass clipped to the holder",
                handed_to_admin=True,
                storage_location="Library help desk drawer 3",
            ),
            build_item(
                staff_id,
                "found",
                "Silver water bottle",
                "accessories",
                "Silver bottle with scratch marks near the cap.",
                "Basketball court bleachers",
                days_ago=4,
                color="Silver",
                distinctive_features="Sticker with mountain logo",
                contact_visible=True,
                contact_info="+91-90000-20002",
            ),
        ]
    )

    # Link the first lost item and the first found item through a pending claim.
    created_item_ids = inserted_items.inserted_ids
    db.claims.insert_one(
        {
            "item_id": created_item_ids[1],
            "claimant_id": student_id,
            "linked_lost_item_id": created_item_ids[0],
            "evidence": "My bag has a blue keychain and a Dell charger in the front pocket.",
            "preferred_contact": "student@campus.local",
            "meeting_preference": "Security desk after 2 PM",
            "status": "pending",
            "review_note": "",
            "created_at": now(),
            "updated_at": now(),
        }
    )

    # Mark the found backpack as claimed because a pending claim already exists.
    db.items.update_one({"_id": created_item_ids[1]}, {"$set": {"status": "claimed", "updated_at": now()}})

    # Add a sample notification so the dashboard is populated immediately.
    db.notifications.insert_one(
        {
            "recipient_id": student_id,
            "message": "A campus staff member may have found your backpack.",
            "link_url": f"/item/{created_item_ids[0]}",
            "read": False,
            "created_at": now(),
            "updated_at": now(),
        }
    )

    # Reuse the app's matching logic so the demo data mirrors production behavior.
    from app import recompute_matches_for_item

    for item_id in created_item_ids:
        recompute_matches_for_item(item_id)

    print("Seed complete")
    print("Admin login: admin@campus.local / Admin@123")
    print("Student login: student@campus.local / Student@123")
    print("Staff login: staff@campus.local / Staff@1234")


if __name__ == "__main__":
    main()
