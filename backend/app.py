"""Campus Lost & Found Tracker Flask application.

This version keeps the project intentionally approachable:
- Flask handles all page routing and form submissions.
- Jinja templates render the UI with no frontend framework.
- MongoDB stores users, reports, claims, matches, and notifications.

Most functions include short docstrings and the important code blocks are
commented so the project is easier to extend later.
"""

import os
import re
from datetime import datetime
from functools import wraps

from bson import ObjectId
from bson.errors import InvalidId
from dotenv import load_dotenv
from flask import Flask, flash, redirect, render_template, request, session, url_for
from pymongo import ASCENDING, DESCENDING, MongoClient
from werkzeug.security import check_password_hash, generate_password_hash

# Load environment variables before building the app or database connection.
load_dotenv()

# Centralized choices keep the templates and backend validation in sync.
ITEM_CATEGORIES = [
    "electronics",
    "bags",
    "documents",
    "clothing",
    "accessories",
    "books",
    "id-cards",
    "keys",
    "sports",
    "other",
]
ITEM_STATUSES = [("open", "Open"), ("claimed", "Claimed"), ("resolved", "Returned")]
CLAIM_STATUSES = [("pending", "Pending"), ("approved", "Approved"), ("rejected", "Rejected"), ("withdrawn", "Withdrawn")]
SORT_OPTIONS = [
    ("newest", "Newest reports"),
    ("oldest", "Oldest reports"),
    ("event_recent", "Most recent incident"),
    ("event_oldest", "Oldest incident"),
]
MATCHABLE_STATUSES = {"open", "claimed"}
MATCH_THRESHOLD = 28
LIST_PAGE_LIMIT = 100

# Build the Flask application and the MongoDB client once at module import time.
app = Flask(__name__)
app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret")

client = MongoClient(
    os.getenv("MONGODB_URI", "mongodb://127.0.0.1:27017"),
    serverSelectionTimeoutMS=5000,
)
db = client[os.getenv("MONGODB_DB", "campus_lost_found")]

# Store frequently used collections in named variables for readable queries.
users = db.users
items = db.items
claims = db.claims
matches = db.matches
notifications = db.notifications

# Create indexes that help the most common authentication and search flows.
users.create_index([("email", ASCENDING)])
items.create_index([("title", "text"), ("description", "text"), ("category", "text"), ("location_text", "text")])
items.create_index([("created_by", ASCENDING), ("created_at", DESCENDING)])
items.create_index([("type", ASCENDING), ("status", ASCENDING), ("created_at", DESCENDING)])
claims.create_index([("item_id", ASCENDING), ("status", ASCENDING)])
claims.create_index([("claimant_id", ASCENDING), ("created_at", DESCENDING)])
claims.create_index([("item_id", ASCENDING), ("claimant_id", ASCENDING)], unique=True)
matches.create_index([("lost_item_id", ASCENDING), ("found_item_id", ASCENDING)], unique=True)
notifications.create_index([("recipient_id", ASCENDING), ("read", ASCENDING), ("created_at", DESCENDING)])


def now():
    """Return the current UTC timestamp without changing the stored schema."""
    return datetime.utcnow()


def parse_object_id(raw_id):
    """Safely convert a string into an ObjectId or return None when invalid."""
    try:
        return ObjectId(raw_id)
    except (InvalidId, TypeError):
        return None


def normalize_text(value):
    """Normalize free text so comparisons are case-insensitive and predictable."""
    return re.sub(r"\s+", " ", (value or "").strip())


def tokenize(value):
    """Split free text into lowercase alphanumeric tokens for simple matching."""
    cleaned = "".join(char.lower() if char.isalnum() else " " for char in (value or ""))
    return [word for word in cleaned.split() if word]


def overlap_ratio(left_tokens, right_tokens):
    """Return token overlap ratio between two token lists."""
    left_set = set(left_tokens)
    right_set = set(right_tokens)
    if not left_set or not right_set:
        return 0
    return len(left_set.intersection(right_set)) / max(len(left_set), len(right_set))


def format_datetime_label(value):
    """Convert a stored datetime into a human-friendly label for templates."""
    if not value:
        return "Not provided"
    return value.strftime("%d %b %Y, %I:%M %p")


def format_datetime_input(value):
    """Convert a stored datetime into an HTML datetime-local field value."""
    if not value:
        return ""
    return value.strftime("%Y-%m-%dT%H:%M")


def current_user():
    """Fetch the signed-in user document from the session."""
    user_id = parse_object_id(session.get("user_id"))
    if not user_id:
        return None
    return users.find_one({"_id": user_id})


def login_required(route_function):
    """Protect routes that should only be used by authenticated users."""

    @wraps(route_function)
    def wrapper(*args, **kwargs):
        if not current_user():
            flash("Please log in to continue.", "error")
            return redirect(url_for("login"))
        return route_function(*args, **kwargs)

    return wrapper


def admin_required(route_function):
    """Protect routes that should only be used by campus staff/admin users."""

    @wraps(route_function)
    def wrapper(*args, **kwargs):
        user = current_user()
        if not user or user.get("role") != "admin":
            flash("Admin access is required for that page.", "error")
            return redirect(url_for("dashboard"))
        return route_function(*args, **kwargs)

    return wrapper


def is_item_manager(user, item):
    """Return True when the viewer owns the report or is an admin."""
    return bool(user and item and (user["_id"] == item["created_by"] or user.get("role") == "admin"))


def can_claim_item(user, item):
    """Return True when the viewer is allowed to submit a claim for a found item."""
    return bool(
        user
        and item
        and item.get("type") == "found"
        and item.get("status") in MATCHABLE_STATUSES
        and user["_id"] != item["created_by"]
    )


def should_show_contact(user, item):
    """Return True when contact details should be visible to the current viewer."""
    return bool(item and (item.get("contact_visible") or is_item_manager(user, item)))


def build_item_form_defaults(item_type, item=None):
    """Prepare default form values for create/edit report screens."""
    if item:
        return {
            "title": item.get("title", ""),
            "category": item.get("category", ""),
            "description": item.get("description", ""),
            "location_text": item.get("location_text", ""),
            "date_time": format_datetime_input(item.get("date_time")),
            "color": item.get("color", ""),
            "brand": item.get("brand", ""),
            "distinctive_features": item.get("distinctive_features", ""),
            "contact_visible": bool(item.get("contact_visible")),
            "contact_info": item.get("contact_info", ""),
            "reward_note": item.get("reward_note", ""),
            "handed_to_admin": bool(item.get("handed_to_admin")),
            "storage_location": item.get("storage_location", ""),
        }

    return {
        "title": "",
        "category": "",
        "description": "",
        "location_text": "",
        "date_time": "",
        "color": "",
        "brand": "",
        "distinctive_features": "",
        "contact_visible": False,
        "contact_info": "",
        "reward_note": "" if item_type == "lost" else "",
        "handed_to_admin": False,
        "storage_location": "",
    }


def validate_item_form(form_data, item_type):
    """Validate and normalize report form input before saving it."""
    cleaned = {
        "title": normalize_text(form_data.get("title")),
        "category": normalize_text(form_data.get("category")).lower(),
        "description": normalize_text(form_data.get("description")),
        "location_text": normalize_text(form_data.get("location_text")),
        "date_time": normalize_text(form_data.get("date_time")),
        "color": normalize_text(form_data.get("color")),
        "brand": normalize_text(form_data.get("brand")),
        "distinctive_features": normalize_text(form_data.get("distinctive_features")),
        "contact_visible": bool(form_data.get("contact_visible")),
        "contact_info": normalize_text(form_data.get("contact_info")),
        "reward_note": normalize_text(form_data.get("reward_note")),
        "handed_to_admin": bool(form_data.get("handed_to_admin")) if item_type == "found" else False,
        "storage_location": normalize_text(form_data.get("storage_location")) if item_type == "found" else "",
    }
    errors = []

    # Validate required text fields first so the user gets clear feedback.
    if len(cleaned["title"]) < 3:
        errors.append("Title must be at least 3 characters long.")
    if cleaned["category"] not in ITEM_CATEGORIES:
        errors.append("Please choose a valid category.")
    if len(cleaned["description"]) < 10:
        errors.append("Description should be at least 10 characters long.")
    if len(cleaned["location_text"]) < 3:
        errors.append("Please describe where the item was lost or found.")

    # Validate the incident date field separately because it has a different format.
    try:
        cleaned["date_time"] = datetime.fromisoformat(cleaned["date_time"])
    except ValueError:
        errors.append("Please provide a valid date and time.")

    # Validate contact preferences so public contact details are never incomplete.
    if cleaned["contact_visible"] and not cleaned["contact_info"]:
        errors.append("Add contact details if you want them visible on the report.")

    # Encourage admins or finders to record storage details for held items.
    if cleaned["handed_to_admin"] and not cleaned["storage_location"]:
        errors.append("Add a storage location when the found item is handed to admin.")

    return cleaned, errors


def score_pair(lost_item, found_item):
    """Score a lost/found report pair and explain why they seem related."""
    reasons = []
    total_score = 0.0

    # Compare titles and descriptions because they are usually the strongest clues.
    title_overlap = overlap_ratio(tokenize(lost_item.get("title")), tokenize(found_item.get("title")))
    description_overlap = overlap_ratio(tokenize(lost_item.get("description")), tokenize(found_item.get("description")))
    features_overlap = overlap_ratio(
        tokenize(lost_item.get("distinctive_features")),
        tokenize(found_item.get("distinctive_features")),
    )
    location_overlap = overlap_ratio(tokenize(lost_item.get("location_text")), tokenize(found_item.get("location_text")))

    total_score += title_overlap * 25
    total_score += description_overlap * 18
    total_score += features_overlap * 12
    total_score += location_overlap * 10

    if title_overlap >= 0.25:
        reasons.append("The report titles share several keywords.")
    if description_overlap >= 0.2:
        reasons.append("The item descriptions look similar.")
    if features_overlap >= 0.2:
        reasons.append("Distinctive features overlap between both reports.")
    if location_overlap >= 0.2:
        reasons.append("The locations sound related.")

    # Reward exact matches on structured fields because they are low-noise signals.
    if lost_item.get("category") and lost_item.get("category") == found_item.get("category"):
        total_score += 14
        reasons.append("Both reports use the same category.")
    if lost_item.get("color") and found_item.get("color") and lost_item.get("color").lower() == found_item.get("color").lower():
        total_score += 8
        reasons.append("The color matches.")
    if lost_item.get("brand") and found_item.get("brand") and lost_item.get("brand").lower() == found_item.get("brand").lower():
        total_score += 6
        reasons.append("The brand matches.")

    # Use report timing as a final confidence signal instead of the main signal.
    lost_date = lost_item.get("date_time")
    found_date = found_item.get("date_time")
    if lost_date and found_date:
        day_gap = abs((lost_date - found_date).days)
        date_score = max(0, 1 - (day_gap / 14)) * 7
        total_score += date_score
        if day_gap <= 7:
            reasons.append(f"The report dates are only {day_gap} day(s) apart.")

    return round(min(total_score, 100)), reasons[:4]


def create_notification(user_id, message, link_url=None, dedupe_key=None):
    """Create or refresh a notification for a user."""
    if not user_id:
        return

    payload = {
        "recipient_id": user_id,
        "message": message,
        "link_url": link_url,
        "read": False,
        "updated_at": now(),
    }

    # Use a dedupe key for match notifications so users are not spammed on every edit.
    if dedupe_key:
        notifications.update_one(
            {"recipient_id": user_id, "dedupe_key": dedupe_key},
            {"$set": payload, "$setOnInsert": {"created_at": now()}},
            upsert=True,
        )
        return

    notifications.insert_one({**payload, "created_at": now()})


def clear_matches_for_item(item_id):
    """Delete match records that reference a specific item."""
    matches.delete_many({"$or": [{"lost_item_id": item_id}, {"found_item_id": item_id}]})


def recompute_matches_for_item(item_id):
    """Rebuild candidate matches whenever a report is created, edited, or reopened."""
    source_item = items.find_one({"_id": item_id})
    if not source_item:
        return

    # Always clear old matches first so stale scores never survive edits or status changes.
    clear_matches_for_item(source_item["_id"])
    if source_item.get("status") not in MATCHABLE_STATUSES:
        return

    counterpart_type = "found" if source_item["type"] == "lost" else "lost"
    counterpart_cursor = items.find({"type": counterpart_type, "status": {"$in": list(MATCHABLE_STATUSES)}}).limit(300)

    for counterpart in counterpart_cursor:
        lost_item = source_item if source_item["type"] == "lost" else counterpart
        found_item = source_item if source_item["type"] == "found" else counterpart
        score, reasons = score_pair(lost_item, found_item)

        # Skip weak matches so the dashboard highlights only useful suggestions.
        if score < MATCH_THRESHOLD:
            continue

        matches.update_one(
            {"lost_item_id": lost_item["_id"], "found_item_id": found_item["_id"]},
            {
                "$set": {"score": score, "reasons": reasons, "updated_at": now()},
                "$setOnInsert": {"created_at": now()},
            },
            upsert=True,
        )

        # Notify both report owners because either side may need to take the next step.
        create_notification(
            lost_item["created_by"],
            f"Possible match found for '{lost_item['title']}' with {score}% confidence.",
            link_url=f"/item/{lost_item['_id']}",
            dedupe_key=f"match:{lost_item['_id']}:{found_item['_id']}:lost",
        )
        create_notification(
            found_item["created_by"],
            f"'{found_item['title']}' may belong to someone who reported it lost ({score}% confidence).",
            link_url=f"/item/{found_item['_id']}",
            dedupe_key=f"match:{lost_item['_id']}:{found_item['_id']}:found",
        )


def sync_found_item_status(item_id):
    """Set a found report to open or claimed based on its pending claims."""
    item = items.find_one({"_id": item_id})
    if not item or item.get("type") != "found" or item.get("status") == "resolved":
        return

    has_pending_claim = claims.count_documents({"item_id": item_id, "status": "pending"}) > 0
    next_status = "claimed" if has_pending_claim else "open"
    items.update_one({"_id": item_id}, {"$set": {"status": next_status, "updated_at": now()}})


def decorate_item(item, viewer=None, include_owner=False, include_counts=False):
    """Add display-friendly fields to an item document for templates."""
    if not item:
        return None

    owner = users.find_one({"_id": item["created_by"]}, {"name": 1, "email": 1}) if include_owner else None
    enriched = dict(item)
    enriched["id_str"] = str(item["_id"])
    enriched["type_label"] = item.get("type", "").title()
    enriched["status_label"] = dict(ITEM_STATUSES).get(item.get("status"), item.get("status", "").title())
    enriched["incident_label"] = format_datetime_label(item.get("date_time"))
    enriched["created_label"] = format_datetime_label(item.get("created_at"))
    enriched["updated_label"] = format_datetime_label(item.get("updated_at"))
    enriched["can_edit"] = is_item_manager(viewer, item)
    enriched["can_claim"] = can_claim_item(viewer, item)
    enriched["can_view_contact"] = should_show_contact(viewer, item)
    enriched["contact_for_viewer"] = item.get("contact_info") if enriched["can_view_contact"] else ""
    enriched["owner_name"] = owner.get("name") if owner else ""
    enriched["owner_email"] = owner.get("email") if owner else ""
    enriched["reward_note"] = item.get("reward_note", "")
    enriched["storage_location"] = item.get("storage_location", "")
    enriched["distinctive_features"] = item.get("distinctive_features", "")
    enriched["has_public_contact"] = bool(item.get("contact_visible") and item.get("contact_info"))
    enriched["is_mine"] = bool(viewer and viewer["_id"] == item["created_by"])

    # Count related activity only when a page really needs the extra data.
    if include_counts:
        match_query = {"lost_item_id": item["_id"]} if item["type"] == "lost" else {"found_item_id": item["_id"]}
        enriched["match_count"] = matches.count_documents(match_query)
        enriched["claim_count"] = claims.count_documents({"item_id": item["_id"]}) if item["type"] == "found" else 0

    return enriched


def decorate_claim(claim):
    """Add display-friendly fields to a claim document for templates."""
    if not claim:
        return None

    claimant = users.find_one({"_id": claim["claimant_id"]}, {"name": 1, "email": 1})
    found_item = items.find_one({"_id": claim["item_id"]})
    linked_lost_item = items.find_one({"_id": claim["linked_lost_item_id"]}) if claim.get("linked_lost_item_id") else None

    enriched = dict(claim)
    enriched["id_str"] = str(claim["_id"])
    enriched["claimant_name"] = claimant.get("name") if claimant else "Unknown user"
    enriched["claimant_email"] = claimant.get("email") if claimant else ""
    enriched["item"] = decorate_item(found_item, include_owner=True) if found_item else None
    enriched["linked_lost_item"] = decorate_item(linked_lost_item) if linked_lost_item else None
    enriched["created_label"] = format_datetime_label(claim.get("created_at"))
    enriched["reviewed_label"] = format_datetime_label(claim.get("reviewed_at"))
    enriched["status_label"] = dict(CLAIM_STATUSES).get(claim.get("status"), claim.get("status", "").title())
    return enriched


def decorate_match(match_document, viewer=None, anchor_item=None):
    """Add related item details to a stored match document."""
    if not match_document:
        return None

    lost_item = items.find_one({"_id": match_document["lost_item_id"]})
    found_item = items.find_one({"_id": match_document["found_item_id"]})
    if not lost_item or not found_item:
        return None

    enriched = dict(match_document)
    enriched["lost_item"] = decorate_item(lost_item, viewer=viewer, include_owner=True)
    enriched["found_item"] = decorate_item(found_item, viewer=viewer, include_owner=True)
    enriched["score_label"] = f"{match_document.get('score', 0)}%"
    enriched["updated_label"] = format_datetime_label(match_document.get("updated_at"))
    enriched["reasons"] = match_document.get("reasons", [])

    # If a page is focused on one item, expose the counterpart directly for cleaner templates.
    if anchor_item:
        anchor_id = anchor_item["_id"]
        enriched["counterpart"] = enriched["found_item"] if anchor_id == lost_item["_id"] else enriched["lost_item"]

    return enriched


def get_dashboard_matches(user):
    """Return the strongest active matches for the current user's reports."""
    my_item_ids = [item["_id"] for item in items.find({"created_by": user["_id"]}, {"_id": 1}).limit(50)]
    if not my_item_ids:
        return []

    dashboard_matches = []
    match_cursor = matches.find(
        {"$or": [{"lost_item_id": {"$in": my_item_ids}}, {"found_item_id": {"$in": my_item_ids}}]}
    ).sort("score", DESCENDING).limit(6)

    for match_document in match_cursor:
        match_view = decorate_match(match_document, viewer=user)
        if match_view:
            dashboard_matches.append(match_view)

    return dashboard_matches


def get_public_metrics():
    """Return small public stats for the landing page."""
    return {
        "lost_reports": items.count_documents({"type": "lost"}),
        "found_reports": items.count_documents({"type": "found"}),
        "returned_items": items.count_documents({"status": "resolved"}),
        "registered_users": users.count_documents({}),
    }


def get_user_dashboard_metrics(user):
    """Return quick stats shown on the signed-in dashboard."""
    my_report_query = {"created_by": user["_id"]}
    return {
        "my_reports": items.count_documents(my_report_query),
        "open_reports": items.count_documents({**my_report_query, "status": {"$in": list(MATCHABLE_STATUSES)}}),
        "resolved_reports": items.count_documents({**my_report_query, "status": "resolved"}),
        "pending_claims": claims.count_documents({"claimant_id": user["_id"], "status": "pending"}),
        "unread_notifications": notifications.count_documents({"recipient_id": user["_id"], "read": False}),
    }


def build_search_query(args, user):
    """Translate search query parameters into a MongoDB query document."""
    query = {}
    keyword = normalize_text(args.get("q"))
    category = normalize_text(args.get("category")).lower()
    item_type = normalize_text(args.get("type")).lower()
    status = normalize_text(args.get("status")).lower()
    location = normalize_text(args.get("location"))
    color = normalize_text(args.get("color"))
    handed_to_admin = normalize_text(args.get("handed_to_admin")).lower()

    if keyword:
        query["$text"] = {"$search": keyword}
    if category in ITEM_CATEGORIES:
        query["category"] = category
    if item_type in {"lost", "found"}:
        query["type"] = item_type
    if status in dict(ITEM_STATUSES):
        query["status"] = status
    if location:
        query["location_text"] = {"$regex": re.escape(location), "$options": "i"}
    if color:
        query["color"] = {"$regex": re.escape(color), "$options": "i"}
    if handed_to_admin == "yes":
        query["handed_to_admin"] = True
    if handed_to_admin == "no":
        query["handed_to_admin"] = False
    if args.get("mine") == "1":
        query["created_by"] = user["_id"]

    return query, keyword


@app.template_filter("datetime_label")
def datetime_label_filter(value):
    """Expose a datetime formatting helper to Jinja templates."""
    return format_datetime_label(value)


@app.template_filter("datetime_input")
def datetime_input_filter(value):
    """Expose a datetime-local formatting helper to Jinja templates."""
    return format_datetime_input(value)


@app.context_processor
def inject_shared_template_data():
    """Expose shared constants to every template."""
    return {
        "item_categories": ITEM_CATEGORIES,
        "item_statuses": ITEM_STATUSES,
        "claim_statuses": CLAIM_STATUSES,
        "sort_options": SORT_OPTIONS,
    }


@app.route("/")
def home():
    """Render a public landing page or redirect signed-in users to the dashboard."""
    if current_user():
        return redirect(url_for("dashboard"))
    return render_template("home.html", public_metrics=get_public_metrics())


@app.route("/signup", methods=["GET", "POST"])
def signup():
    """Render the signup form and create a new regular user account."""
    if current_user():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = normalize_text(request.form.get("name"))
        email = normalize_text(request.form.get("email")).lower()
        password = request.form.get("password", "")

        # Keep validation simple and explicit so this form is easy to modify later.
        if len(name) < 2:
            flash("Please enter your full name.", "error")
            return render_template("signup.html")
        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "error")
            return render_template("signup.html")
        if users.find_one({"email": email}):
            flash("An account with that email already exists.", "error")
            return render_template("signup.html")

        inserted_user = users.insert_one(
            {
                "name": name,
                "email": email,
                "password_hash": generate_password_hash(password),
                "role": "user",
                "created_at": now(),
            }
        )
        session["user_id"] = str(inserted_user.inserted_id)
        session["role"] = "user"
        flash("Welcome! Your account is ready.", "success")
        return redirect(url_for("dashboard"))

    return render_template("signup.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    """Render the login form and authenticate an existing user."""
    if current_user():
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = normalize_text(request.form.get("email")).lower()
        password = request.form.get("password", "")
        user = users.find_one({"email": email})

        if not user or not check_password_hash(user.get("password_hash", ""), password):
            flash("Invalid email or password.", "error")
            return render_template("login.html")

        session["user_id"] = str(user["_id"])
        session["role"] = user.get("role", "user")
        flash("You are now logged in.", "success")
        return redirect(url_for("dashboard"))

    return render_template("login.html")


@app.route("/logout")
def logout():
    """Clear the current session and return the visitor to the landing page."""
    session.clear()
    flash("You have been logged out.", "success")
    return redirect(url_for("home"))


@app.route("/dashboard")
@login_required
def dashboard():
    """Show a personalized dashboard with activity, matches, and quick actions."""
    user = current_user()
    my_reports = [decorate_item(item, viewer=user, include_counts=True) for item in items.find({"created_by": user["_id"]}).sort("created_at", DESCENDING).limit(6)]
    community_finds = [
        decorate_item(item, viewer=user)
        for item in items.find({"type": "found", "status": {"$in": list(MATCHABLE_STATUSES)}, "created_by": {"$ne": user["_id"]}}).sort("created_at", DESCENDING).limit(6)
    ]
    latest_notifications = list(notifications.find({"recipient_id": user["_id"]}).sort("created_at", DESCENDING).limit(6))

    # Shape notification data in Python so the template stays presentation-focused.
    notification_cards = []
    for notification in latest_notifications:
        notification_cards.append(
            {
                "message": notification.get("message", ""),
                "link_url": notification.get("link_url"),
                "read": notification.get("read", False),
                "created_label": format_datetime_label(notification.get("created_at")),
            }
        )

    return render_template(
        "dashboard.html",
        user=user,
        metrics=get_user_dashboard_metrics(user),
        my_reports=my_reports,
        community_finds=community_finds,
        match_summaries=get_dashboard_matches(user),
        notification_cards=notification_cards,
    )


@app.route("/my-items")
@login_required
def my_items():
    """Show all reports created by the current user with simple filters."""
    user = current_user()
    query = {"created_by": user["_id"]}
    item_type = normalize_text(request.args.get("type")).lower()
    status = normalize_text(request.args.get("status")).lower()

    if item_type in {"lost", "found"}:
        query["type"] = item_type
    if status in dict(ITEM_STATUSES):
        query["status"] = status

    my_report_cards = [decorate_item(item, viewer=user, include_counts=True) for item in items.find(query).sort("created_at", DESCENDING).limit(LIST_PAGE_LIMIT)]
    return render_template("my_items.html", my_report_cards=my_report_cards, filters={"type": item_type, "status": status})


@app.route("/report/<item_type>", methods=["GET", "POST"])
@login_required
def report_item(item_type):
    """Create a new lost or found report."""
    user = current_user()
    if item_type not in {"lost", "found"}:
        flash("That report type does not exist.", "error")
        return redirect(url_for("dashboard"))

    form_values = build_item_form_defaults(item_type)
    if request.method == "POST":
        form_values = {
            "title": request.form.get("title", ""),
            "category": request.form.get("category", ""),
            "description": request.form.get("description", ""),
            "location_text": request.form.get("location_text", ""),
            "date_time": request.form.get("date_time", ""),
            "color": request.form.get("color", ""),
            "brand": request.form.get("brand", ""),
            "distinctive_features": request.form.get("distinctive_features", ""),
            "contact_visible": bool(request.form.get("contact_visible")),
            "contact_info": request.form.get("contact_info", ""),
            "reward_note": request.form.get("reward_note", ""),
            "handed_to_admin": bool(request.form.get("handed_to_admin")),
            "storage_location": request.form.get("storage_location", ""),
        }
        cleaned, errors = validate_item_form(request.form, item_type)

        if errors:
            for error in errors:
                flash(error, "error")
            return render_template(
                "report_item.html",
                item_type=item_type,
                mode="create",
                page_title=f"Report {item_type.title()} Item",
                form_values=form_values,
            )

        # Save the normalized report fields with workflow metadata used by the app.
        report_document = {
            "type": item_type,
            "status": "open",
            "title": cleaned["title"],
            "category": cleaned["category"],
            "description": cleaned["description"],
            "location_text": cleaned["location_text"],
            "date_time": cleaned["date_time"],
            "color": cleaned["color"],
            "brand": cleaned["brand"],
            "distinctive_features": cleaned["distinctive_features"],
            "contact_visible": cleaned["contact_visible"],
            "contact_info": cleaned["contact_info"],
            "reward_note": cleaned["reward_note"] if item_type == "lost" else "",
            "handed_to_admin": cleaned["handed_to_admin"],
            "storage_location": cleaned["storage_location"],
            "created_by": user["_id"],
            "created_at": now(),
            "updated_at": now(),
        }
        inserted_report = items.insert_one(report_document)
        recompute_matches_for_item(inserted_report.inserted_id)
        flash(f"Your {item_type} report has been published.", "success")
        return redirect(url_for("item_detail", item_id=inserted_report.inserted_id))

    return render_template(
        "report_item.html",
        item_type=item_type,
        mode="create",
        page_title=f"Report {item_type.title()} Item",
        form_values=form_values,
    )


@app.route("/item/<item_id>/edit", methods=["GET", "POST"])
@login_required
def edit_item(item_id):
    """Edit an existing report if the current user owns it or is an admin."""
    user = current_user()
    object_id = parse_object_id(item_id)
    item = items.find_one({"_id": object_id}) if object_id else None

    if not item:
        flash("Item not found.", "error")
        return redirect(url_for("search"))
    if not is_item_manager(user, item):
        flash("You are not allowed to edit that report.", "error")
        return redirect(url_for("item_detail", item_id=item_id))

    form_values = build_item_form_defaults(item["type"], item=item)
    if request.method == "POST":
        form_values = {
            "title": request.form.get("title", ""),
            "category": request.form.get("category", ""),
            "description": request.form.get("description", ""),
            "location_text": request.form.get("location_text", ""),
            "date_time": request.form.get("date_time", ""),
            "color": request.form.get("color", ""),
            "brand": request.form.get("brand", ""),
            "distinctive_features": request.form.get("distinctive_features", ""),
            "contact_visible": bool(request.form.get("contact_visible")),
            "contact_info": request.form.get("contact_info", ""),
            "reward_note": request.form.get("reward_note", ""),
            "handed_to_admin": bool(request.form.get("handed_to_admin")),
            "storage_location": request.form.get("storage_location", ""),
        }
        cleaned, errors = validate_item_form(request.form, item["type"])

        if errors:
            for error in errors:
                flash(error, "error")
            return render_template(
                "report_item.html",
                item_type=item["type"],
                mode="edit",
                page_title=f"Edit {item['type'].title()} Report",
                form_values=form_values,
                item=decorate_item(item, viewer=user),
            )

        # Only update editable fields and preserve ownership/workflow metadata.
        items.update_one(
            {"_id": item["_id"]},
            {
                "$set": {
                    "title": cleaned["title"],
                    "category": cleaned["category"],
                    "description": cleaned["description"],
                    "location_text": cleaned["location_text"],
                    "date_time": cleaned["date_time"],
                    "color": cleaned["color"],
                    "brand": cleaned["brand"],
                    "distinctive_features": cleaned["distinctive_features"],
                    "contact_visible": cleaned["contact_visible"],
                    "contact_info": cleaned["contact_info"],
                    "reward_note": cleaned["reward_note"] if item["type"] == "lost" else "",
                    "handed_to_admin": cleaned["handed_to_admin"],
                    "storage_location": cleaned["storage_location"],
                    "updated_at": now(),
                }
            },
        )
        recompute_matches_for_item(item["_id"])
        flash("Report updated successfully.", "success")
        return redirect(url_for("item_detail", item_id=item_id))

    return render_template(
        "report_item.html",
        item_type=item["type"],
        mode="edit",
        page_title=f"Edit {item['type'].title()} Report",
        form_values=form_values,
        item=decorate_item(item, viewer=user),
    )


@app.route("/item/<item_id>/status", methods=["POST"])
@login_required
def update_item_status(item_id):
    """Resolve or reopen a report from the detail page."""
    user = current_user()
    object_id = parse_object_id(item_id)
    item = items.find_one({"_id": object_id}) if object_id else None

    if not item:
        flash("Item not found.", "error")
        return redirect(url_for("search"))
    if not is_item_manager(user, item):
        flash("You are not allowed to change that report status.", "error")
        return redirect(url_for("item_detail", item_id=item_id))

    action = normalize_text(request.form.get("action")).lower()
    if action == "resolve":
        # Reject any pending claims if a found report is being closed manually.
        if item["type"] == "found":
            claims.update_many(
                {"item_id": item["_id"], "status": "pending"},
                {
                    "$set": {
                        "status": "rejected",
                        "review_note": "The report was manually closed before claim approval.",
                        "reviewed_at": now(),
                    }
                },
            )

        items.update_one(
            {"_id": item["_id"]},
            {"$set": {"status": "resolved", "resolved_at": now(), "resolved_by": user["_id"], "updated_at": now()}},
        )
        clear_matches_for_item(item["_id"])
        flash("Report marked as returned/resolved.", "success")

    elif action == "reopen":
        # Prevent reopening a found report that already has an approved claim history.
        if item["type"] == "found" and claims.count_documents({"item_id": item["_id"], "status": "approved"}) > 0:
            flash("This found item already has an approved claim and cannot be reopened.", "error")
            return redirect(url_for("item_detail", item_id=item_id))

        items.update_one(
            {"_id": item["_id"]},
            {"$set": {"status": "open", "updated_at": now()}, "$unset": {"resolved_at": "", "resolved_by": ""}},
        )
        sync_found_item_status(item["_id"])
        recompute_matches_for_item(item["_id"])
        flash("Report reopened.", "success")

    else:
        flash("Unknown status action.", "error")

    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/search")
@login_required
def search():
    """Search reports by keyword and field filters."""
    user = current_user()
    sort_by = normalize_text(request.args.get("sort")).lower() or "newest"
    query, keyword = build_search_query(request.args, user)

    # Use text score when keyword search is active, otherwise use the requested sort mode.
    if keyword:
        cursor = items.find(query, {"score": {"$meta": "textScore"}}).sort([("score", {"$meta": "textScore"})])
    elif sort_by == "oldest":
        cursor = items.find(query).sort("created_at", ASCENDING)
    elif sort_by == "event_recent":
        cursor = items.find(query).sort("date_time", DESCENDING)
    elif sort_by == "event_oldest":
        cursor = items.find(query).sort("date_time", ASCENDING)
    else:
        cursor = items.find(query).sort("created_at", DESCENDING)

    result_items = [decorate_item(item, viewer=user) for item in cursor.limit(LIST_PAGE_LIMIT)]
    filters = {
        "q": request.args.get("q", ""),
        "category": request.args.get("category", ""),
        "type": request.args.get("type", ""),
        "status": request.args.get("status", ""),
        "location": request.args.get("location", ""),
        "color": request.args.get("color", ""),
        "handed_to_admin": request.args.get("handed_to_admin", ""),
        "mine": request.args.get("mine", ""),
        "sort": sort_by,
    }
    return render_template("search.html", result_items=result_items, filters=filters)


@app.route("/item/<item_id>")
@login_required
def item_detail(item_id):
    """Show all available information for one report plus related workflow actions."""
    user = current_user()
    object_id = parse_object_id(item_id)
    item = items.find_one({"_id": object_id}) if object_id else None

    if not item:
        flash("Item not found.", "error")
        return redirect(url_for("search"))

    # Build match cards for either lost or found reports.
    match_query = {"lost_item_id": item["_id"]} if item["type"] == "lost" else {"found_item_id": item["_id"]}
    related_matches = []
    for match_document in matches.find(match_query).sort("score", DESCENDING).limit(8):
        match_view = decorate_match(match_document, viewer=user, anchor_item=item)
        if match_view:
            related_matches.append(match_view)

    # Found reports have claim workflows; lost reports focus on match discovery instead.
    claim_cards = []
    existing_claim = None
    my_lost_reports = []
    if item["type"] == "found":
        if is_item_manager(user, item):
            claim_cards = [decorate_claim(claim) for claim in claims.find({"item_id": item["_id"]}).sort("created_at", DESCENDING)]
        else:
            existing_claim = claims.find_one({"item_id": item["_id"], "claimant_id": user["_id"]})
            my_lost_reports = [
                decorate_item(report, viewer=user)
                for report in items.find({"created_by": user["_id"], "type": "lost", "status": {"$in": list(MATCHABLE_STATUSES)}}).sort("created_at", DESCENDING).limit(20)
            ]

    return render_template(
        "item_detail.html",
        item=decorate_item(item, viewer=user, include_owner=True, include_counts=True),
        related_matches=related_matches,
        claim_cards=claim_cards,
        existing_claim=decorate_claim(existing_claim) if existing_claim else None,
        my_lost_reports=my_lost_reports,
    )


@app.route("/claim/<item_id>", methods=["POST"])
@login_required
def create_claim(item_id):
    """Create or update a claim on a found item."""
    user = current_user()
    object_id = parse_object_id(item_id)
    found_item = items.find_one({"_id": object_id}) if object_id else None

    if not found_item:
        flash("Found item not found.", "error")
        return redirect(url_for("search"))
    if not can_claim_item(user, found_item):
        flash("You cannot submit a claim for that report.", "error")
        return redirect(url_for("item_detail", item_id=item_id))

    evidence = normalize_text(request.form.get("evidence"))
    preferred_contact = normalize_text(request.form.get("preferred_contact"))
    meeting_preference = normalize_text(request.form.get("meeting_preference"))
    linked_lost_item_id = parse_object_id(request.form.get("linked_lost_item_id"))

    # Validate the claim input before saving anything.
    if len(evidence) < 12:
        flash("Please give stronger proof of ownership.", "error")
        return redirect(url_for("item_detail", item_id=item_id))

    linked_lost_item = None
    if linked_lost_item_id:
        linked_lost_item = items.find_one(
            {"_id": linked_lost_item_id, "created_by": user["_id"], "type": "lost", "status": {"$in": list(MATCHABLE_STATUSES)}}
        )
        if not linked_lost_item:
            flash("Selected lost report is not available for linking.", "error")
            return redirect(url_for("item_detail", item_id=item_id))

    claims.update_one(
        {"item_id": found_item["_id"], "claimant_id": user["_id"]},
        {
            "$set": {
                "evidence": evidence,
                "preferred_contact": preferred_contact,
                "meeting_preference": meeting_preference,
                "linked_lost_item_id": linked_lost_item["_id"] if linked_lost_item else None,
                "status": "pending",
                "review_note": "",
                "updated_at": now(),
            },
            "$setOnInsert": {"created_at": now()},
        },
        upsert=True,
    )

    sync_found_item_status(found_item["_id"])
    recompute_matches_for_item(found_item["_id"])

    # Notify the person who reported the found item so they know a claimant arrived.
    create_notification(
        found_item["created_by"],
        f"A claim was submitted for '{found_item['title']}'.",
        link_url=f"/item/{found_item['_id']}",
    )
    flash("Claim submitted successfully.", "success")
    return redirect(url_for("item_detail", item_id=item_id))


@app.route("/claim/<claim_id>/withdraw", methods=["POST"])
@login_required
def withdraw_claim(claim_id):
    """Allow a claimant to withdraw their own pending claim."""
    user = current_user()
    object_id = parse_object_id(claim_id)
    claim = claims.find_one({"_id": object_id, "claimant_id": user["_id"]}) if object_id else None

    if not claim:
        flash("Claim not found.", "error")
        return redirect(url_for("my_claims"))
    if claim.get("status") != "pending":
        flash("Only pending claims can be withdrawn.", "error")
        return redirect(url_for("my_claims"))

    claims.update_one({"_id": claim["_id"]}, {"$set": {"status": "withdrawn", "updated_at": now()}})
    sync_found_item_status(claim["item_id"])
    recompute_matches_for_item(claim["item_id"])

    found_item = items.find_one({"_id": claim["item_id"]})
    if found_item:
        create_notification(
            found_item["created_by"],
            f"A claimant withdrew their request for '{found_item['title']}'.",
            link_url=f"/item/{found_item['_id']}",
        )

    flash("Claim withdrawn.", "success")
    return redirect(url_for("my_claims"))


@app.route("/my-claims")
@login_required
def my_claims():
    """Show all claims submitted by the current user."""
    user = current_user()
    claim_cards = [decorate_claim(claim) for claim in claims.find({"claimant_id": user["_id"]}).sort("created_at", DESCENDING)]
    return render_template("my_claims.html", claim_cards=claim_cards)


@app.route("/notifications/read-all", methods=["POST"])
@login_required
def mark_notifications_read():
    """Mark every notification for the current user as read."""
    user = current_user()
    notifications.update_many({"recipient_id": user["_id"], "read": False}, {"$set": {"read": True, "updated_at": now()}})
    flash("Notifications marked as read.", "success")
    return redirect(url_for("dashboard"))


@app.route("/admin")
@login_required
@admin_required
def admin_dashboard():
    """Show admin metrics, pending claims, top matches, and stored found items."""
    admin_user = current_user()
    metrics = {
        "users": users.count_documents({}),
        "lost": items.count_documents({"type": "lost"}),
        "found": items.count_documents({"type": "found"}),
        "open": items.count_documents({"status": "open"}),
        "claimed": items.count_documents({"status": "claimed"}),
        "resolved": items.count_documents({"status": "resolved"}),
    }
    pending_claims = [decorate_claim(claim) for claim in claims.find({"status": "pending"}).sort("created_at", DESCENDING).limit(12)]
    storage_items = [
        decorate_item(item, viewer=admin_user, include_owner=True, include_counts=True)
        for item in items.find({"type": "found", "handed_to_admin": True, "status": {"$ne": "resolved"}}).sort("created_at", DESCENDING).limit(12)
    ]
    recent_reports = [
        decorate_item(item, viewer=admin_user, include_owner=True, include_counts=True)
        for item in items.find().sort("created_at", DESCENDING).limit(12)
    ]

    top_match_cards = []
    for match_document in matches.find().sort("score", DESCENDING).limit(10):
        match_view = decorate_match(match_document, viewer=admin_user)
        if match_view:
            top_match_cards.append(match_view)

    return render_template(
        "admin.html",
        metrics=metrics,
        pending_claims=pending_claims,
        storage_items=storage_items,
        recent_reports=recent_reports,
        top_match_cards=top_match_cards,
    )


@app.route("/admin/claims/<claim_id>", methods=["POST"])
@login_required
@admin_required
def review_claim(claim_id):
    """Approve or reject a pending claim from the admin dashboard."""
    admin_user = current_user()
    object_id = parse_object_id(claim_id)
    claim = claims.find_one({"_id": object_id}) if object_id else None

    if not claim:
        flash("Claim not found.", "error")
        return redirect(url_for("admin_dashboard"))

    decision = normalize_text(request.form.get("decision")).lower()
    review_note = normalize_text(request.form.get("review_note"))
    if decision not in {"approved", "rejected"}:
        flash("Invalid review decision.", "error")
        return redirect(url_for("admin_dashboard"))

    found_item = items.find_one({"_id": claim["item_id"]})
    if not found_item:
        flash("The related found item no longer exists.", "error")
        return redirect(url_for("admin_dashboard"))

    # Save the admin decision on the selected claim first.
    claims.update_one(
        {"_id": claim["_id"]},
        {
            "$set": {
                "status": decision,
                "review_note": review_note,
                "reviewed_at": now(),
                "reviewed_by": admin_user["_id"],
                "updated_at": now(),
            }
        },
    )

    if decision == "approved":
        other_claimants = list(claims.find({"item_id": found_item["_id"], "_id": {"$ne": claim["_id"]}, "status": "pending"}))

        # Approving a claim resolves the found report and can also close the linked lost report.
        items.update_one(
            {"_id": found_item["_id"]},
            {"$set": {"status": "resolved", "resolved_at": now(), "resolved_by": admin_user["_id"], "updated_at": now()}},
        )
        clear_matches_for_item(found_item["_id"])

        if claim.get("linked_lost_item_id"):
            items.update_one(
                {"_id": claim["linked_lost_item_id"]},
                {"$set": {"status": "resolved", "resolved_at": now(), "resolved_by": admin_user["_id"], "updated_at": now()}},
            )
            clear_matches_for_item(claim["linked_lost_item_id"])

        # Close the remaining pending claims so the item has a single final outcome.
        claims.update_many(
            {"item_id": found_item["_id"], "_id": {"$ne": claim["_id"]}, "status": "pending"},
            {
                "$set": {
                    "status": "rejected",
                    "review_note": "Another claimant was approved for return.",
                    "reviewed_at": now(),
                    "reviewed_by": admin_user["_id"],
                    "updated_at": now(),
                }
            },
        )

        create_notification(
            claim["claimant_id"],
            f"Your claim for '{found_item['title']}' was approved.",
            link_url=f"/item/{found_item['_id']}",
        )
        create_notification(
            found_item["created_by"],
            f"The claim for '{found_item['title']}' was approved and the report is now resolved.",
            link_url=f"/item/{found_item['_id']}",
        )

        for other_claim in other_claimants:
            create_notification(
                other_claim["claimant_id"],
                f"Your claim for '{found_item['title']}' was not selected.",
                link_url=f"/item/{found_item['_id']}",
            )

        flash("Claim approved and item marked as returned.", "success")

    else:
        # Re-sync the found item status after a rejection so other claims still drive the workflow.
        sync_found_item_status(found_item["_id"])
        recompute_matches_for_item(found_item["_id"])
        create_notification(
            claim["claimant_id"],
            f"Your claim for '{found_item['title']}' was rejected.",
            link_url=f"/item/{found_item['_id']}",
        )
        flash("Claim rejected.", "success")

    return redirect(url_for("admin_dashboard"))


if __name__ == "__main__":
    # Read the port from the environment so local and hosted deployments can share the same file.
    port = int(os.getenv("PORT", "5000"))
    debug = os.getenv("FLASK_ENV", "development") == "development"
    app.run(host="0.0.0.0", port=port, debug=debug)
