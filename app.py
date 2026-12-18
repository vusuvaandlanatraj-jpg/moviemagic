import logging
import re
import uuid
from functools import wraps
from typing import Dict, List

from flask import (
    Flask,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash

from config import Config
from services.dynamodb_service import (
    SEAT_COLS,
    SEAT_ROWS,
    DatabaseService,
    SeatAlreadyBookedError,
)
from services.sns_service import SNSService

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config.from_object(Config)

db = DatabaseService()
sns = SNSService()

EMAIL_REGEX = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
POSTER_CHOICES = [
    ("Eclipse of Eternity", "images/posters/eclipse_of_eternity.png"),
    ("Crimson Shadow", "images/posters/crimson_shadow.png"),
    ("Midnight Resonance", "images/posters/midnight_resonance.png"),
    ("Golden Monsoon", "images/posters/golden_monsoon.png"),
    ("Cyber Horizon: 2099", "images/posters/cyber_horizon.png"),
    ("The Last Maestro", "images/posters/last_maestro.png"),
    ("Starlight Guardians", "images/posters/starlight_guardians.png"),
    ("Chaos at Grand Central", "images/posters/grand_central_chaos.png"),
    ("Vanguard: Zero Hour", "images/posters/vanguard_zero_hour.png"),
    ("Whispers of the Valley", "images/posters/whispers_of_valley.png"),
]


@app.context_processor
def inject_globals() -> Dict:
    return {
        "current_user": {
            "user_id": session.get("user_id"),
            "full_name": session.get("user_name"),
            "email": session.get("user_email"),
            "role": session.get("role"),
        }
        if session.get("user_id")
        else None,
        "ticket_price": Config.TICKET_PRICE,
        "storage_backend": db.backend_label,
        "sns_configured": sns.is_configured(),
    }


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Please log in to continue.", "warning")
            return redirect(url_for("login", next=request.full_path))
        return view(*args, **kwargs)

    return wrapped


def admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("user_id"):
            flash("Administrator login is required to access the Admin Dashboard.", "warning")
            return redirect(url_for("admin_login"))
        if session.get("role") != "admin":
            flash("Access denied: Administrator privileges required.", "danger")
            return redirect(url_for("index"))
        return view(*args, **kwargs)

    return wrapped


def _set_user_session(user: Dict) -> None:
    session.permanent = True
    session["user_id"] = user["user_id"]
    session["user_name"] = user["full_name"]
    session["user_email"] = user["email"]
    session["role"] = user.get("role", "user")


# =====================================================================
# PUBLIC PAGES
# =====================================================================


@app.route("/")
def index():
    all_movies = db.get_all_movies()
    featured_movie = db.get_featured_movie()
    trending_movies = [m for m in all_movies if m.get("category") == "trending"][:4]
    now_showing = [m for m in all_movies if m.get("category") != "upcoming"][:8]
    upcoming_movies = [m for m in all_movies if m.get("category") == "upcoming"]
    genres = db.get_genres()
    return render_template(
        "index.html",
        featured_movie=featured_movie,
        trending_movies=trending_movies,
        now_showing=now_showing,
        upcoming_movies=upcoming_movies,
        genres=genres,
    )


@app.route("/movies")
def movies():
    search_query = request.args.get("q", "").strip()
    selected_genre = request.args.get("genre", "All").strip()
    selected_category = request.args.get("category", "all").strip()

    filtered_movies = db.get_all_movies(
        search=search_query or None,
        genre=selected_genre if selected_genre.lower() != "all" else None,
        category=selected_category if selected_category.lower() != "all" else None,
    )
    genres = db.get_genres()

    return render_template(
        "movies.html",
        movies=filtered_movies,
        genres=genres,
        search_query=search_query,
        selected_genre=selected_genre,
        selected_category=selected_category,
    )


@app.route("/movie/<movie_id>")
def movie_details(movie_id: str):
    movie = db.get_movie_by_id(movie_id)
    if not movie:
        flash("The requested movie could not be found.", "danger")
        return redirect(url_for("movies"))

    shows = db.get_shows_for_movie(movie_id)

    # Group shows by date -> theatre for clean display
    theatres_map: Dict[str, Dict] = {}
    dates_set = set()
    for sh in shows:
        dates_set.add(sh["show_date"])
        tid = sh["theatre_id"]
        if tid not in theatres_map:
            theatres_map[tid] = {
                "theatre_id": tid,
                "theatre_name": sh["theatre_name"],
                "theatre_location": sh["theatre_location"],
                "shows": [],
            }
        theatres_map[tid]["shows"].append(sh)

    available_dates = sorted(dates_set)
    cast_list = [c.strip() for c in movie.get("cast", "").split(",") if c.strip()]

    return render_template(
        "movie_details.html",
        movie=movie,
        cast_list=cast_list,
        shows=shows,
        theatres=list(theatres_map.values()),
        available_dates=available_dates,
    )


@app.route("/about")
def about():
    stats = {
        "movies": db.count_movies(),
        "theatres": len(db.get_theatres()),
        "bookings": db.count_bookings(),
    }
    return render_template("about.html", stats=stats)


@app.route("/contact", methods=["GET", "POST"])
def contact():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip()
        subject = request.form.get("subject", "").strip()
        message = request.form.get("message", "").strip()

        errors = []
        if len(name) < 2:
            errors.append("Please enter your full name (at least 2 characters).")
        if not EMAIL_REGEX.match(email):
            errors.append("Please enter a valid email address.")
        if len(subject) < 3:
            errors.append("Please provide a subject.")
        if len(message) < 10:
            errors.append("Please enter a message of at least 10 characters.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "contact.html",
                form_data={"name": name, "email": email, "subject": subject, "message": message},
            )

        db.save_contact_message(name, email, subject, message)
        sent, _ = sns.send_contact_notification(name, email, subject, message)
        if sent:
            flash("Thank you for reaching out! Your message has been sent to our support team.", "success")
        else:
            flash("Thank you for contacting Movie Magic! Your inquiry has been received.", "success")
        return redirect(url_for("contact"))

    return render_template("contact.html", form_data={})


# =====================================================================
# AUTHENTICATION (USER & ADMIN)
# =====================================================================


@app.route("/register", methods=["GET", "POST"])
def register():
    if session.get("user_id"):
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        errors = []
        if len(full_name) < 2:
            errors.append("Full name must be at least 2 characters.")
        if not EMAIL_REGEX.match(email):
            errors.append("Please enter a valid email address.")
        if len(password) < 6:
            errors.append("Password must be at least 6 characters long.")
        if password != confirm_password:
            errors.append("Password and Confirm Password do not match.")

        if not errors and db.get_user_by_email(email):
            errors.append("An account with this email address already exists.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "register.html",
                form_data={"full_name": full_name, "email": email},
            )

        pw_hash = generate_password_hash(password)
        user = db.create_user(full_name=full_name, email=email, password_hash=pw_hash, role="user")
        _set_user_session(user)
        flash(f"Welcome to Movie Magic, {user['full_name']}! Your account is ready.", "success")
        return redirect(url_for("dashboard"))

    return render_template("register.html", form_data={})


@app.route("/login", methods=["GET", "POST"])
def login():
    if session.get("user_id"):
        return redirect(url_for("admin_dashboard") if session.get("role") == "admin" else url_for("dashboard"))

    next_url = request.args.get("next") or request.form.get("next") or ""

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter both email address and password.", "danger")
            return render_template("login.html", email=email, next_url=next_url)

        user = db.get_user_by_email(email)
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid email address or password.", "danger")
            return render_template("login.html", email=email, next_url=next_url)

        _set_user_session(user)
        flash(f"Welcome back, {user['full_name']}!", "success")

        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        if user.get("role") == "admin":
            return redirect(url_for("admin_dashboard"))
        return redirect(url_for("dashboard"))

    return render_template("login.html", email="", next_url=next_url)


@app.route("/logout")
def logout():
    session.clear()
    flash("You have been logged out securely.", "info")
    return redirect(url_for("index"))


@app.route("/admin/login", methods=["GET", "POST"])
def admin_login():
    if session.get("user_id") and session.get("role") == "admin":
        return redirect(url_for("admin_dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = db.get_user_by_email(email)
        if not user or not check_password_hash(user["password_hash"], password):
            flash("Invalid administrator credentials.", "danger")
            return render_template("admin_login.html", email=email)

        if user.get("role") != "admin":
            flash("This account does not have administrator privileges.", "danger")
            return render_template("admin_login.html", email=email)

        _set_user_session(user)
        flash("Signed in to Movie Magic Admin Control Center.", "success")
        return redirect(url_for("admin_dashboard"))

    return render_template("admin_login.html", email="")


# =====================================================================
# BOOKING FLOW (THEATRE, SHOWTIME, SEAT SELECTION, SUMMARY & CONFIRM)
# =====================================================================


@app.route("/booking/<movie_id>")
@login_required
def booking(movie_id: str):
    movie = db.get_movie_by_id(movie_id)
    if not movie:
        flash("Movie not found.", "danger")
        return redirect(url_for("movies"))

    shows = db.get_shows_for_movie(movie_id)
    if not shows:
        flash("No showtimes are currently scheduled for this movie.", "warning")
        return redirect(url_for("movie_details", movie_id=movie_id))

    requested_show_id = request.args.get("show_id", "").strip()
    active_show = next((s for s in shows if s["show_id"] == requested_show_id), shows[0])

    seat_map = db.get_seats_for_show(active_show["show_id"])

    # Unique theatres & dates for theatre/date/showtime cards
    theatres_list: List[Dict] = []
    seen_tids = set()
    for sh in shows:
        if sh["theatre_id"] not in seen_tids:
            seen_tids.add(sh["theatre_id"])
            theatres_list.append(
                {
                    "theatre_id": sh["theatre_id"],
                    "theatre_name": sh["theatre_name"],
                    "theatre_location": sh["theatre_location"],
                }
            )

    dates_list = sorted({sh["show_date"] for sh in shows})

    return render_template(
        "booking.html",
        movie=movie,
        shows=shows,
        theatres=theatres_list,
        dates=dates_list,
        active_show=active_show,
        seat_map=seat_map,
        seat_rows=SEAT_ROWS,
        seat_cols=SEAT_COLS,
    )


@app.route("/api/seats/<show_id>")
@login_required
def api_seats(show_id: str):
    show = db.get_show_by_id(show_id)
    if not show:
        return jsonify({"error": "Show not found"}), 404
    seat_map = db.get_seats_for_show(show_id)
    return jsonify({"show": show, "seats": seat_map})


@app.route("/booking/summary", methods=["POST"])
@login_required
def booking_summary():
    movie_id = request.form.get("movie_id", "").strip()
    show_id = request.form.get("show_id", "").strip()
    raw_seats = request.form.get("selected_seats", "").strip()

    movie = db.get_movie_by_id(movie_id)
    show = db.get_show_by_id(show_id)
    if not movie or not show:
        flash("Invalid movie or showtime selection.", "danger")
        return redirect(url_for("movies"))

    selected_seats = sorted({s.strip().upper() for s in raw_seats.split(",") if s.strip()})
    if not selected_seats:
        flash("Please select at least one available seat before proceeding.", "warning")
        return redirect(url_for("booking", movie_id=movie_id, show_id=show_id))

    seat_map = db.get_seats_for_show(show_id)
    unavailable = [s for s in selected_seats if seat_map.get(s) != "available"]
    if unavailable:
        flash(
            f"Seat(s) {', '.join(unavailable)} are already booked or invalid. Please choose available seats.",
            "danger",
        )
        return redirect(url_for("booking", movie_id=movie_id, show_id=show_id))

    price = int(show.get("price") or Config.TICKET_PRICE)
    preview_booking = {
        "booking_id": f"PREVIEW-{uuid.uuid4().hex[:6].upper()}",
        "movie_id": movie["movie_id"],
        "movie_title": movie["title"],
        "movie_poster": movie["poster"],
        "show_id": show["show_id"],
        "theatre_name": show["theatre_name"],
        "theatre_location": show["theatre_location"],
        "show_date": show["show_date"],
        "show_time": show["show_time"],
        "seats": selected_seats,
        "num_tickets": len(selected_seats),
        "price_per_ticket": price,
        "total_amount": len(selected_seats) * price,
        "status": "PENDING CONFIRMATION",
    }
    return render_template("confirmation.html", booking=preview_booking, is_preview=True)


@app.route("/booking/confirm", methods=["POST"])
@login_required
def confirm_booking():
    movie_id = request.form.get("movie_id", "").strip()
    show_id = request.form.get("show_id", "").strip()
    raw_seats = request.form.get("selected_seats", "").strip()

    movie = db.get_movie_by_id(movie_id)
    show = db.get_show_by_id(show_id)
    user = db.get_user_by_id(session["user_id"])

    if not movie or not show or not user:
        flash("Unable to process booking. Please try again.", "danger")
        return redirect(url_for("movies"))

    selected_seats = [s.strip().upper() for s in raw_seats.split(",") if s.strip()]
    if not selected_seats:
        flash("Please select at least one seat.", "warning")
        return redirect(url_for("booking", movie_id=movie_id, show_id=show_id))

    try:
        booking_record = db.book_seats_atomic(
            user=user,
            movie=movie,
            show=show,
            selected_seats=selected_seats,
        )
    except SeatAlreadyBookedError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("booking", movie_id=movie_id, show_id=show_id))
    except ValueError as exc:
        flash(str(exc), "danger")
        return redirect(url_for("booking", movie_id=movie_id, show_id=show_id))

    sent, sns_msg = sns.send_booking_confirmation(booking_record)
    if sent:
        db.mark_booking_notified(booking_record["booking_id"], True)
        booking_record["sns_notified"] = True

    flash(f"Booking Confirmed! Your Booking ID is {booking_record['booking_id']}. {sns_msg}", "success")
    return redirect(url_for("booking_confirmation", booking_id=booking_record["booking_id"]))


@app.route("/confirmation/<booking_id>")
@login_required
def booking_confirmation(booking_id: str):
    booking_record = db.get_booking_by_id(booking_id)
    if not booking_record:
        flash("Booking record not found.", "danger")
        return redirect(url_for("dashboard"))

    if booking_record["user_id"] != session["user_id"] and session.get("role") != "admin":
        flash("You are not authorized to view this booking.", "danger")
        return redirect(url_for("dashboard"))

    movie = db.get_movie_by_id(booking_record["movie_id"])
    booking_record["movie_poster"] = movie["poster"] if movie else "images/posters/eclipse_of_eternity.png"
    return render_template("confirmation.html", booking=booking_record, is_preview=False)


# =====================================================================
# USER DASHBOARD
# =====================================================================


@app.route("/dashboard")
@login_required
def dashboard():
    user = db.get_user_by_id(session["user_id"])
    if not user:
        session.clear()
        flash("Session expired. Please log in again.", "warning")
        return redirect(url_for("login"))

    bookings = db.get_bookings_for_user(user["user_id"])
    total_spent = sum(int(b.get("total_amount", 0)) for b in bookings)
    total_tickets = sum(int(b.get("num_tickets", 0)) for b in bookings)

    return render_template(
        "dashboard.html",
        user=user,
        bookings=bookings,
        total_spent=total_spent,
        total_tickets=total_tickets,
    )


# =====================================================================
# ADMIN DASHBOARD & MANAGEMENT ROUTES
# =====================================================================


@app.route("/admin")
@admin_required
def admin_dashboard():
    stats = {
        "total_users": db.count_users(),
        "total_movies": db.count_movies(),
        "total_bookings": db.count_bookings(),
        "total_revenue": sum(int(b.get("total_amount", 0)) for b in db.get_all_bookings()),
    }
    movies_list = db.get_all_movies()
    theatres_list = db.get_theatres()
    shows_list = db.get_all_shows()
    bookings_list = db.get_all_bookings()
    users_list = db.get_all_users()

    return render_template(
        "admin.html",
        stats=stats,
        movies=movies_list,
        theatres=theatres_list,
        shows=shows_list,
        bookings=bookings_list,
        users=users_list,
        poster_choices=POSTER_CHOICES,
    )


@app.route("/admin/movies/add", methods=["POST"])
@admin_required
def admin_add_movie():
    title = request.form.get("title", "").strip()
    genre = request.form.get("genre", "").strip()
    language = request.form.get("language", "").strip()
    duration = request.form.get("duration", "").strip()
    rating = request.form.get("rating", "").strip()
    description = request.form.get("description", "").strip()
    cast = request.form.get("cast", "").strip()
    poster = request.form.get("poster", "images/posters/eclipse_of_eternity.png").strip()
    category = request.form.get("category", "now_showing").strip()
    release_date = request.form.get("release_date", "").strip()
    is_featured = request.form.get("is_featured") == "on"

    if not all([title, genre, language, duration, rating, description, cast]):
        flash("All movie fields are required.", "danger")
        return redirect(url_for("admin_dashboard"))

    db.add_movie(
        {
            "title": title,
            "genre": genre,
            "language": language,
            "duration": duration,
            "rating": rating,
            "description": description,
            "cast": cast,
            "poster": poster,
            "category": category,
            "release_date": release_date,
            "is_featured": is_featured,
        }
    )
    flash(f"Movie '{title}' added successfully.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/movies/edit/<movie_id>", methods=["POST"])
@admin_required
def admin_edit_movie(movie_id: str):
    title = request.form.get("title", "").strip()
    genre = request.form.get("genre", "").strip()
    language = request.form.get("language", "").strip()
    duration = request.form.get("duration", "").strip()
    rating = request.form.get("rating", "").strip()
    description = request.form.get("description", "").strip()
    cast = request.form.get("cast", "").strip()
    poster = request.form.get("poster", "").strip()
    category = request.form.get("category", "now_showing").strip()
    release_date = request.form.get("release_date", "").strip()
    is_featured = request.form.get("is_featured") == "on"

    if not all([title, genre, language, duration, rating, description, cast]):
        flash("All movie fields are required to update.", "danger")
        return redirect(url_for("admin_dashboard"))

    payload = {
        "title": title,
        "genre": genre,
        "language": language,
        "duration": duration,
        "rating": rating,
        "description": description,
        "cast": cast,
        "category": category,
        "release_date": release_date,
        "is_featured": is_featured,
    }
    if poster:
        payload["poster"] = poster

    updated = db.update_movie(movie_id, payload)
    if updated:
        flash(f"Movie '{title}' updated successfully.", "success")
    else:
        flash("Movie not found.", "danger")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/movies/delete/<movie_id>", methods=["POST"])
@admin_required
def admin_delete_movie(movie_id: str):
    if db.delete_movie(movie_id):
        flash("Movie and its scheduled shows were deleted.", "info")
    else:
        flash("Movie not found.", "danger")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/theatres/add", methods=["POST"])
@admin_required
def admin_add_theatre():
    name = request.form.get("name", "").strip()
    location = request.form.get("location", "").strip()
    screens = request.form.get("screens", "Screen 1, Screen 2").strip()
    if not name or not location:
        flash("Theatre name and location are required.", "danger")
        return redirect(url_for("admin_dashboard"))
    db.add_theatre(name, location, screens)
    flash(f"Theatre '{name}' added.", "success")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/theatres/delete/<theatre_id>", methods=["POST"])
@admin_required
def admin_delete_theatre(theatre_id: str):
    db.delete_theatre(theatre_id)
    flash("Theatre and its associated showtimes removed.", "info")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/shows/add", methods=["POST"])
@admin_required
def admin_add_show():
    movie_id = request.form.get("movie_id", "").strip()
    theatre_id = request.form.get("theatre_id", "").strip()
    show_date = request.form.get("show_date", "").strip()
    show_time = request.form.get("show_time", "").strip()
    price_raw = request.form.get("price", str(Config.TICKET_PRICE)).strip()

    try:
        price = max(50, int(price_raw))
    except ValueError:
        price = Config.TICKET_PRICE

    if not all([movie_id, theatre_id, show_date, show_time]):
        flash("Movie, theatre, date, and showtime are required.", "danger")
        return redirect(url_for("admin_dashboard"))

    created = db.add_show(movie_id, theatre_id, show_date, show_time, price)
    if created:
        flash(f"Showtime {show_time} on {show_date} added.", "success")
    else:
        flash("Could not create showtime. Verify theatre selection.", "danger")
    return redirect(url_for("admin_dashboard"))


@app.route("/admin/shows/delete/<show_id>", methods=["POST"])
@admin_required
def admin_delete_show(show_id: str):
    db.delete_show(show_id)
    flash("Showtime removed.", "info")
    return redirect(url_for("admin_dashboard"))


@app.route("/health")
def health():
    return jsonify(
        {
            "status": "healthy",
            "service": "Movie Magic",
            "storage_backend": db.backend_mode,
            "sns_configured": sns.is_configured(),
        }
    )


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000, debug=Config.DEBUG)
