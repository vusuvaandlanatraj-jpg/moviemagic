import json
import logging
import os
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional

import boto3
from boto3.dynamodb.conditions import Attr, Key
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError
from werkzeug.security import generate_password_hash

from config import Config

logger = logging.getLogger(__name__)

SEAT_ROWS = ["A", "B", "C", "D", "E", "F"]
SEAT_COLS = list(range(1, 11))
ALL_SEAT_IDS = [f"{row}{col}" for row in SEAT_ROWS for col in SEAT_COLS]


class SeatAlreadyBookedError(Exception):
    """Raised when one or more selected seats have already been booked."""

    def __init__(self, seats: List[str], message: str = ""):
        self.seats = seats
        super().__init__(
            message or f"Seats already booked: {', '.join(seats)}. Please select different seats."
        )


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _from_decimal(obj: Any) -> Any:
    if isinstance(obj, list):
        return [_from_decimal(i) for i in obj]
    if isinstance(obj, dict):
        return {k: _from_decimal(v) for k, v in obj.items()}
    if isinstance(obj, Decimal):
        return int(obj) if obj % 1 == 0 else float(obj)
    return obj


def _sample_seed_payload() -> Dict[str, Any]:
    """Generate realistic initial dataset for Movie Magic."""
    today = datetime.now().date()
    dates = [(today + timedelta(days=i)).strftime("%Y-%m-%d") for i in range(4)]

    users = [
        {
            "user_id": "usr_admin_001",
            "full_name": "Movie Magic Admin",
            "email": "admin@moviemagic.com",
            "password_hash": generate_password_hash("Admin@123"),
            "role": "admin",
            "created_at": _utc_now_iso(),
        },
        {
            "user_id": "usr_demo_001",
            "full_name": "Aarav Sharma",
            "email": "demo@moviemagic.com",
            "password_hash": generate_password_hash("Movie@123"),
            "role": "user",
            "created_at": _utc_now_iso(),
        },
    ]

    movies = [
        {
            "movie_id": "mov_001",
            "title": "Eclipse of Eternity",
            "genre": "Sci-Fi",
            "language": "English",
            "duration": "2h 34m",
            "rating": "9.1",
            "description": (
                "When an artificial singularity threatens Earth's orbital shield, an estranged "
                "astrophysicist and a rogue pilot embark on a desperate voyage beyond Saturn."
            ),
            "cast": "Liam Vance, Aria Kapoor, Julian Brooks, Elena Rostova",
            "poster": "images/posters/eclipse_of_eternity.png",
            "category": "trending",
            "status_tag": "Now Showing",
            "release_date": dates[0],
            "is_featured": True,
        },
        {
            "movie_id": "mov_002",
            "title": "Crimson Shadow",
            "genre": "Action",
            "language": "Hindi",
            "duration": "2h 18m",
            "rating": "8.7",
            "description": (
                "A former intelligence operative returns to Mumbai's neon underworld after a "
                "high-stakes heist exposes a syndicate pulling the city's strings."
            ),
            "cast": "Kabir Malhotra, Meera Nair, Vikram Rathore, Zoya Khan",
            "poster": "images/posters/crimson_shadow.png",
            "category": "trending",
            "status_tag": "Now Showing",
            "release_date": dates[0],
            "is_featured": False,
        },
        {
            "movie_id": "mov_003",
            "title": "Midnight Resonance",
            "genre": "Thriller",
            "language": "English",
            "duration": "2h 06m",
            "rating": "8.5",
            "description": (
                "A forensic audio specialist uncovers a coded distress signal hidden inside a "
                "vinyl pressing from 1984—unlocking a cold case someone will kill to bury."
            ),
            "cast": "Clara Sterling, Marcus Cole, Devon Pierce",
            "poster": "images/posters/midnight_resonance.png",
            "category": "trending",
            "status_tag": "Now Showing",
            "release_date": dates[0],
            "is_featured": False,
        },
        {
            "movie_id": "mov_004",
            "title": "Golden Monsoon",
            "genre": "Romance",
            "language": "Hindi",
            "duration": "2h 22m",
            "rating": "8.4",
            "description": (
                "Two rival architectural restorers are forced to collaborate on a heritage palace "
                "in Udaipur during the monsoon rains, discovering forgotten letters and love."
            ),
            "cast": "Rohan Verma, Ananya Sen, Kabir Bedi",
            "poster": "images/posters/golden_monsoon.png",
            "category": "now_showing",
            "status_tag": "Now Showing",
            "release_date": dates[0],
            "is_featured": False,
        },
        {
            "movie_id": "mov_005",
            "title": "Cyber Horizon: 2099",
            "genre": "Sci-Fi",
            "language": "English",
            "duration": "2h 15m",
            "rating": "8.9",
            "description": (
                "In a hyper-connected megacity where memories are traded as currency, a courier "
                "accidentally downloads the blueprint for human consciousness."
            ),
            "cast": "Kenji Takahashi, Maya Lin, Victor Thorne",
            "poster": "images/posters/cyber_horizon.png",
            "category": "trending",
            "status_tag": "Now Showing",
            "release_date": dates[0],
            "is_featured": False,
        },
        {
            "movie_id": "mov_006",
            "title": "The Last Maestro",
            "genre": "Drama",
            "language": "English",
            "duration": "2h 11m",
            "rating": "8.6",
            "description": (
                "Facing progressive hearing loss, an acclaimed symphony conductor prepares for one "
                "final performance in Vienna alongside his fiercely talented protégée."
            ),
            "cast": "Arthur Pendelton, Sofia Alvarez, Henrik Lindqvist",
            "poster": "images/posters/last_maestro.png",
            "category": "now_showing",
            "status_tag": "Now Showing",
            "release_date": dates[0],
            "is_featured": False,
        },
        {
            "movie_id": "mov_007",
            "title": "Starlight Guardians",
            "genre": "Animation",
            "language": "English",
            "duration": "1h 48m",
            "rating": "8.8",
            "description": (
                "A curious young inventor and her clockwork fox embark on a sky-pirate adventure "
                "across floating cloud islands to relight the fallen constellations."
            ),
            "cast": "Chloe Bennet (Voice), Noah Reid (Voice), Idris Vance (Voice)",
            "poster": "images/posters/starlight_guardians.png",
            "category": "now_showing",
            "status_tag": "Now Showing",
            "release_date": dates[0],
            "is_featured": False,
        },
        {
            "movie_id": "mov_008",
            "title": "Chaos at Grand Central",
            "genre": "Comedy",
            "language": "Hindi",
            "duration": "2h 04m",
            "rating": "8.1",
            "description": (
                "Three estranged wedding planners swap luggage with a jewel-heist crew at a "
                "bustling railway terminal, sparking a night of nonstop comic mayhem."
            ),
            "cast": "Varun Kulkarni, Rhea Deshmukh, Paresh Kapoor",
            "poster": "images/posters/grand_central_chaos.png",
            "category": "now_showing",
            "status_tag": "Now Showing",
            "release_date": dates[0],
            "is_featured": False,
        },
        {
            "movie_id": "mov_009",
            "title": "Vanguard: Zero Hour",
            "genre": "Action",
            "language": "Tamil",
            "duration": "2h 29m",
            "rating": "9.0",
            "description": (
                "An elite coastal rescue squad races against a category-5 superstorm and rogue "
                "mercenaries to evacuate an offshore research rig."
            ),
            "cast": "Arjun Vijay, Keerthy Menon, Prakash Raj",
            "poster": "images/posters/vanguard_zero_hour.png",
            "category": "upcoming",
            "status_tag": "Upcoming",
            "release_date": (today + timedelta(days=12)).strftime("%Y-%m-%d"),
            "is_featured": False,
        },
        {
            "movie_id": "mov_010",
            "title": "Whispers of the Valley",
            "genre": "Fantasy",
            "language": "English",
            "duration": "2h 19m",
            "rating": "8.7",
            "description": (
                "Deep inside an ancient Himalayan sanctuary, a cartographer awakens a sleeping "
                "guardian spirit that holds the key to restoring balance to the seasons."
            ),
            "cast": "Freya Holloway, Dev Patel, Benedict Mercer",
            "poster": "images/posters/whispers_of_valley.png",
            "category": "upcoming",
            "status_tag": "Upcoming",
            "release_date": (today + timedelta(days=21)).strftime("%Y-%m-%d"),
            "is_featured": False,
        },
    ]

    theatres = [
        {
            "theatre_id": "th_001",
            "name": "Movie Magic IMAX",
            "location": "Phoenix Palladium, Lower Parel",
            "screens": "IMAX Laser, Screen 2, 4DX",
        },
        {
            "theatre_id": "th_002",
            "name": "Movie Magic Luxe",
            "location": "Orion Mall, Brigade Gateway",
            "screens": "Gold Class, Dolby Atmos",
        },
        {
            "theatre_id": "th_003",
            "name": "Movie Magic Gold",
            "location": "Select Citywalk, Saket",
            "screens": "Screen 1, Screen 2, VIP Lounge",
        },
        {
            "theatre_id": "th_004",
            "name": "Movie Magic Dolby",
            "location": "Express Avenue, Royapettah",
            "screens": "Dolby Cinema, Screen 3",
        },
    ]

    show_times = ["10:30 AM", "01:45 PM", "05:15 PM", "09:00 PM"]
    shows = []
    idx = 1
    # Create shows for all 10 movies so every movie can be inspected & booked
    for m in movies:
        active_theatres = theatres[:3] if m["category"] != "upcoming" else theatres[:2]
        active_dates = dates[:3] if m["category"] != "upcoming" else dates[1:3]
        for th in active_theatres:
            for d in active_dates:
                # 2-3 showtimes per theatre per date to keep schedule realistic & snappy
                times_subset = show_times if th["theatre_id"] == "th_001" else show_times[1:4]
                for st in times_subset:
                    shows.append(
                        {
                            "show_id": f"shw_{idx:04d}",
                            "movie_id": m["movie_id"],
                            "theatre_id": th["theatre_id"],
                            "theatre_name": th["name"],
                            "theatre_location": th["location"],
                            "show_date": d,
                            "show_time": st,
                            "price": Config.TICKET_PRICE,
                        }
                    )
                    idx += 1

    # Pre-book a few sample seats on early shows so users see booked (grey) vs available (green)
    sample_booked_seats = [
        ("shw_0001", ["C4", "C5", "C6", "D5", "D6"]),
        ("shw_0002", ["B3", "B4", "E7", "E8"]),
        ("shw_0003", ["A5", "A6", "D4", "D5", "D6"]),
    ]

    sample_booking = {
        "booking_id": "MM-2026-DEMO01",
        "user_id": "usr_demo_001",
        "user_email": "demo@moviemagic.com",
        "user_name": "Aarav Sharma",
        "movie_id": "mov_001",
        "movie_title": "Eclipse of Eternity",
        "show_id": "shw_0001",
        "theatre_name": "Movie Magic IMAX",
        "theatre_location": "Phoenix Palladium, Lower Parel",
        "show_date": dates[0],
        "show_time": "10:30 AM",
        "seats": ["C4", "C5", "C6"],
        "num_tickets": 3,
        "price_per_ticket": Config.TICKET_PRICE,
        "total_amount": 3 * Config.TICKET_PRICE,
        "status": "CONFIRMED",
        "created_at": _utc_now_iso(),
        "sns_notified": False,
    }

    return {
        "users": users,
        "movies": movies,
        "theatres": theatres,
        "shows": shows,
        "sample_booked_seats": sample_booked_seats,
        "sample_booking": sample_booking,
    }


class SQLiteBackend:
    """Local development SQLite backend mirroring DynamoDB table operations."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._init_schema()
        self._seed_if_empty()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=15, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS movies (
                    movie_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    genre TEXT NOT NULL,
                    language TEXT NOT NULL,
                    duration TEXT NOT NULL,
                    rating TEXT NOT NULL,
                    description TEXT NOT NULL,
                    cast TEXT NOT NULL,
                    poster TEXT NOT NULL,
                    category TEXT NOT NULL DEFAULT 'now_showing',
                    status_tag TEXT NOT NULL DEFAULT 'Now Showing',
                    release_date TEXT NOT NULL,
                    is_featured INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS theatres (
                    theatre_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    location TEXT NOT NULL,
                    screens TEXT NOT NULL DEFAULT 'Screen 1, Screen 2'
                );

                CREATE TABLE IF NOT EXISTS shows (
                    show_id TEXT PRIMARY KEY,
                    movie_id TEXT NOT NULL,
                    theatre_id TEXT NOT NULL,
                    theatre_name TEXT NOT NULL,
                    theatre_location TEXT NOT NULL,
                    show_date TEXT NOT NULL,
                    show_time TEXT NOT NULL,
                    price INTEGER NOT NULL DEFAULT 200
                );

                CREATE TABLE IF NOT EXISTS seats (
                    show_id TEXT NOT NULL,
                    seat_id TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'available',
                    booking_id TEXT,
                    PRIMARY KEY (show_id, seat_id)
                );

                CREATE TABLE IF NOT EXISTS bookings (
                    booking_id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    user_email TEXT NOT NULL,
                    user_name TEXT NOT NULL,
                    movie_id TEXT NOT NULL,
                    movie_title TEXT NOT NULL,
                    show_id TEXT NOT NULL,
                    theatre_name TEXT NOT NULL,
                    theatre_location TEXT NOT NULL,
                    show_date TEXT NOT NULL,
                    show_time TEXT NOT NULL,
                    seats_json TEXT NOT NULL,
                    num_tickets INTEGER NOT NULL,
                    price_per_ticket INTEGER NOT NULL,
                    total_amount INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'CONFIRMED',
                    created_at TEXT NOT NULL,
                    sns_notified INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS contact_messages (
                    message_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    email TEXT NOT NULL,
                    subject TEXT NOT NULL,
                    message TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def _seed_if_empty(self) -> None:
        with self._connect() as conn:
            count = conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
            if count > 0:
                return

            seed = _sample_seed_payload()
            conn.execute("BEGIN")
            try:
                for u in seed["users"]:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO users (user_id, full_name, email, password_hash, role, created_at)
                        VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            u["user_id"],
                            u["full_name"],
                            u["email"],
                            u["password_hash"],
                            u["role"],
                            u["created_at"],
                        ),
                    )

                for m in seed["movies"]:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO movies
                        (movie_id, title, genre, language, duration, rating, description, cast, poster, category, status_tag, release_date, is_featured)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            m["movie_id"],
                            m["title"],
                            m["genre"],
                            m["language"],
                            m["duration"],
                            m["rating"],
                            m["description"],
                            m["cast"],
                            m["poster"],
                            m["category"],
                            m["status_tag"],
                            m["release_date"],
                            1 if m["is_featured"] else 0,
                        ),
                    )

                for th in seed["theatres"]:
                    conn.execute(
                        "INSERT OR IGNORE INTO theatres (theatre_id, name, location, screens) VALUES (?, ?, ?, ?)",
                        (th["theatre_id"], th["name"], th["location"], th["screens"]),
                    )

                for sh in seed["shows"]:
                    conn.execute(
                        """
                        INSERT OR IGNORE INTO shows
                        (show_id, movie_id, theatre_id, theatre_name, theatre_location, show_date, show_time, price)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            sh["show_id"],
                            sh["movie_id"],
                            sh["theatre_id"],
                            sh["theatre_name"],
                            sh["theatre_location"],
                            sh["show_date"],
                            sh["show_time"],
                            sh["price"],
                        ),
                    )

                for show_id, seat_ids in seed["sample_booked_seats"]:
                    for seat_id in seat_ids:
                        conn.execute(
                            """
                            INSERT OR REPLACE INTO seats (show_id, seat_id, status, booking_id)
                            VALUES (?, ?, 'booked', ?)
                            """,
                            (show_id, seat_id, "MM-2026-DEMO01" if show_id == "shw_0001" else "MM-SEED"),
                        )

                sb = seed["sample_booking"]
                conn.execute(
                    """
                    INSERT OR IGNORE INTO bookings
                    (booking_id, user_id, user_email, user_name, movie_id, movie_title, show_id,
                     theatre_name, theatre_location, show_date, show_time, seats_json,
                     num_tickets, price_per_ticket, total_amount, status, created_at, sns_notified)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        sb["booking_id"],
                        sb["user_id"],
                        sb["user_email"],
                        sb["user_name"],
                        sb["movie_id"],
                        sb["movie_title"],
                        sb["show_id"],
                        sb["theatre_name"],
                        sb["theatre_location"],
                        sb["show_date"],
                        sb["show_time"],
                        json.dumps(sb["seats"]),
                        sb["num_tickets"],
                        sb["price_per_ticket"],
                        sb["total_amount"],
                        sb["status"],
                        sb["created_at"],
                        0,
                    ),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    # ---- Users ----
    def get_user_by_email(self, email: str) -> Optional[Dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE LOWER(email) = LOWER(?)", (email.strip(),)
            ).fetchone()
            return dict(row) if row else None

    def get_user_by_id(self, user_id: str) -> Optional[Dict]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE user_id = ?", (user_id,)).fetchone()
            return dict(row) if row else None

    def create_user(
        self, full_name: str, email: str, password_hash: str, role: str = "user"
    ) -> Dict:
        user = {
            "user_id": f"usr_{uuid.uuid4().hex[:10]}",
            "full_name": full_name.strip(),
            "email": email.strip().lower(),
            "password_hash": password_hash,
            "role": role,
            "created_at": _utc_now_iso(),
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO users (user_id, full_name, email, password_hash, role, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user["user_id"],
                    user["full_name"],
                    user["email"],
                    user["password_hash"],
                    user["role"],
                    user["created_at"],
                ),
            )
        return user

    def get_all_users(self) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM users ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def count_users(self) -> int:
        with self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]

    # ---- Movies ----
    @staticmethod
    def _row_to_movie(row: sqlite3.Row) -> Dict:
        d = dict(row)
        d["is_featured"] = bool(d.get("is_featured", 0))
        return d

    def get_all_movies(
        self,
        search: Optional[str] = None,
        genre: Optional[str] = None,
        category: Optional[str] = None,
    ) -> List[Dict]:
        query = "SELECT * FROM movies WHERE 1=1"
        params: List[Any] = []
        if genre and genre.lower() != "all":
            query += " AND LOWER(genre) = LOWER(?)"
            params.append(genre.strip())
        if category and category.lower() != "all":
            query += " AND LOWER(category) = LOWER(?)"
            params.append(category.strip())
        if search:
            like = f"%{search.strip()}%"
            query += ' AND (LOWER(title) LIKE LOWER(?) OR LOWER(genre) LIKE LOWER(?) OR LOWER("cast") LIKE LOWER(?) OR LOWER(language) LIKE LOWER(?))'
            params.extend([like, like, like, like])
        query += " ORDER BY is_featured DESC, movie_id ASC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_movie(r) for r in rows]

    def get_movie_by_id(self, movie_id: str) -> Optional[Dict]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM movies WHERE movie_id = ?", (movie_id,)).fetchone()
            return self._row_to_movie(row) if row else None

    def get_featured_movie(self) -> Optional[Dict]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM movies WHERE is_featured = 1 LIMIT 1").fetchone()
            if not row:
                row = conn.execute("SELECT * FROM movies LIMIT 1").fetchone()
            return self._row_to_movie(row) if row else None

    def add_movie(self, data: Dict) -> Dict:
        movie_id = f"mov_{uuid.uuid4().hex[:8]}"
        movie = {
            "movie_id": movie_id,
            "title": data["title"].strip(),
            "genre": data["genre"].strip(),
            "language": data["language"].strip(),
            "duration": data["duration"].strip(),
            "rating": str(data["rating"]).strip(),
            "description": data["description"].strip(),
            "cast": data["cast"].strip(),
            "poster": data.get("poster") or "images/posters/eclipse_of_eternity.png",
            "category": data.get("category", "now_showing"),
            "status_tag": "Upcoming" if data.get("category") == "upcoming" else "Now Showing",
            "release_date": data.get("release_date") or datetime.now().strftime("%Y-%m-%d"),
            "is_featured": bool(data.get("is_featured", False)),
        }
        with self._connect() as conn:
            if movie["is_featured"]:
                conn.execute("UPDATE movies SET is_featured = 0")
            conn.execute(
                """
                INSERT INTO movies
                (movie_id, title, genre, language, duration, rating, description, cast, poster, category, status_tag, release_date, is_featured)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    movie["movie_id"],
                    movie["title"],
                    movie["genre"],
                    movie["language"],
                    movie["duration"],
                    movie["rating"],
                    movie["description"],
                    movie["cast"],
                    movie["poster"],
                    movie["category"],
                    movie["status_tag"],
                    movie["release_date"],
                    1 if movie["is_featured"] else 0,
                ),
            )
        return movie

    def update_movie(self, movie_id: str, data: Dict) -> Optional[Dict]:
        existing = self.get_movie_by_id(movie_id)
        if not existing:
            return None
        updated = {**existing, **data}
        updated["status_tag"] = "Upcoming" if updated.get("category") == "upcoming" else "Now Showing"
        is_feat = bool(updated.get("is_featured", False))
        with self._connect() as conn:
            if is_feat:
                conn.execute("UPDATE movies SET is_featured = 0")
            conn.execute(
                """
                UPDATE movies
                SET title=?, genre=?, language=?, duration=?, rating=?, description=?, cast=?,
                    poster=?, category=?, status_tag=?, release_date=?, is_featured=?
                WHERE movie_id=?
                """,
                (
                    updated["title"],
                    updated["genre"],
                    updated["language"],
                    updated["duration"],
                    str(updated["rating"]),
                    updated["description"],
                    updated["cast"],
                    updated["poster"],
                    updated["category"],
                    updated["status_tag"],
                    updated["release_date"],
                    1 if is_feat else 0,
                    movie_id,
                ),
            )
        return self.get_movie_by_id(movie_id)

    def delete_movie(self, movie_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM movies WHERE movie_id = ?", (movie_id,))
            conn.execute("DELETE FROM shows WHERE movie_id = ?", (movie_id,))
            return cur.rowcount > 0

    def get_genres(self) -> List[str]:
        with self._connect() as conn:
            rows = conn.execute("SELECT DISTINCT genre FROM movies ORDER BY genre ASC").fetchall()
            return [r["genre"] for r in rows]

    def count_movies(self) -> int:
        with self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM movies").fetchone()[0]

    # ---- Theatres & Shows ----
    def get_theatres(self) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM theatres ORDER BY name ASC").fetchall()
            return [dict(r) for r in rows]

    def add_theatre(self, name: str, location: str, screens: str = "Screen 1, Screen 2") -> Dict:
        theatre = {
            "theatre_id": f"th_{uuid.uuid4().hex[:8]}",
            "name": name.strip(),
            "location": location.strip(),
            "screens": screens.strip() or "Screen 1, Screen 2",
        }
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO theatres (theatre_id, name, location, screens) VALUES (?, ?, ?, ?)",
                (theatre["theatre_id"], theatre["name"], theatre["location"], theatre["screens"]),
            )
        return theatre

    def delete_theatre(self, theatre_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM theatres WHERE theatre_id = ?", (theatre_id,))
            conn.execute("DELETE FROM shows WHERE theatre_id = ?", (theatre_id,))
            return cur.rowcount > 0

    def get_shows_for_movie(self, movie_id: str) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM shows WHERE movie_id = ? ORDER BY show_date ASC, theatre_name ASC, show_time ASC",
                (movie_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def get_all_shows(self) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT s.*, m.title AS movie_title
                FROM shows s
                LEFT JOIN movies m ON s.movie_id = m.movie_id
                ORDER BY s.show_date ASC, s.show_time ASC
                """
            ).fetchall()
            return [dict(r) for r in rows]

    def get_show_by_id(self, show_id: str) -> Optional[Dict]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM shows WHERE show_id = ?", (show_id,)).fetchone()
            return dict(row) if row else None

    def add_show(
        self, movie_id: str, theatre_id: str, show_date: str, show_time: str, price: int = 200
    ) -> Optional[Dict]:
        with self._connect() as conn:
            th = conn.execute("SELECT * FROM theatres WHERE theatre_id = ?", (theatre_id,)).fetchone()
            if not th:
                return None
            show = {
                "show_id": f"shw_{uuid.uuid4().hex[:8]}",
                "movie_id": movie_id,
                "theatre_id": th["theatre_id"],
                "theatre_name": th["name"],
                "theatre_location": th["location"],
                "show_date": show_date.strip(),
                "show_time": show_time.strip(),
                "price": int(price),
            }
            conn.execute(
                """
                INSERT INTO shows
                (show_id, movie_id, theatre_id, theatre_name, theatre_location, show_date, show_time, price)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    show["show_id"],
                    show["movie_id"],
                    show["theatre_id"],
                    show["theatre_name"],
                    show["theatre_location"],
                    show["show_date"],
                    show["show_time"],
                    show["price"],
                ),
            )
            return show

    def delete_show(self, show_id: str) -> bool:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM shows WHERE show_id = ?", (show_id,))
            conn.execute("DELETE FROM seats WHERE show_id = ?", (show_id,))
            return cur.rowcount > 0

    # ---- Seats & Atomic Booking ----
    def get_seats_for_show(self, show_id: str) -> Dict[str, str]:
        seat_map = {seat_id: "available" for seat_id in ALL_SEAT_IDS}
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT seat_id, status FROM seats WHERE show_id = ?", (show_id,)
            ).fetchall()
            for r in rows:
                if r["seat_id"] in seat_map:
                    seat_map[r["seat_id"]] = r["status"]
        return seat_map

    def book_seats_atomic(
        self, user: Dict, movie: Dict, show: Dict, selected_seats: List[str]
    ) -> Dict:
        cleaned_seats = sorted(set(s.strip().upper() for s in selected_seats if s.strip()))
        invalid = [s for s in cleaned_seats if s not in ALL_SEAT_IDS]
        if not cleaned_seats or invalid:
            raise ValueError(f"Invalid seat selection: {', '.join(invalid) or 'none selected'}")

        booking_id = f"MM-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        price_per_ticket = int(show.get("price") or Config.TICKET_PRICE)
        num_tickets = len(cleaned_seats)
        total_amount = num_tickets * price_per_ticket

        booking = {
            "booking_id": booking_id,
            "user_id": user["user_id"],
            "user_email": user["email"],
            "user_name": user["full_name"],
            "movie_id": movie["movie_id"],
            "movie_title": movie["title"],
            "show_id": show["show_id"],
            "theatre_name": show["theatre_name"],
            "theatre_location": show["theatre_location"],
            "show_date": show["show_date"],
            "show_time": show["show_time"],
            "seats": cleaned_seats,
            "num_tickets": num_tickets,
            "price_per_ticket": price_per_ticket,
            "total_amount": total_amount,
            "status": "CONFIRMED",
            "created_at": _utc_now_iso(),
            "sns_notified": False,
        }

        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                placeholders = ",".join("?" for _ in cleaned_seats)
                existing_rows = conn.execute(
                    f"""
                    SELECT seat_id FROM seats
                    WHERE show_id = ? AND seat_id IN ({placeholders}) AND status = 'booked'
                    """,
                    [show["show_id"], *cleaned_seats],
                ).fetchall()
                if existing_rows:
                    taken = [r["seat_id"] for r in existing_rows]
                    conn.execute("ROLLBACK")
                    raise SeatAlreadyBookedError(taken)

                for seat_id in cleaned_seats:
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO seats (show_id, seat_id, status, booking_id)
                        VALUES (?, ?, 'booked', ?)
                        """,
                        (show["show_id"], seat_id, booking_id),
                    )

                conn.execute(
                    """
                    INSERT INTO bookings
                    (booking_id, user_id, user_email, user_name, movie_id, movie_title, show_id,
                     theatre_name, theatre_location, show_date, show_time, seats_json,
                     num_tickets, price_per_ticket, total_amount, status, created_at, sns_notified)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                    """,
                    (
                        booking["booking_id"],
                        booking["user_id"],
                        booking["user_email"],
                        booking["user_name"],
                        booking["movie_id"],
                        booking["movie_title"],
                        booking["show_id"],
                        booking["theatre_name"],
                        booking["theatre_location"],
                        booking["show_date"],
                        booking["show_time"],
                        json.dumps(booking["seats"]),
                        booking["num_tickets"],
                        booking["price_per_ticket"],
                        booking["total_amount"],
                        booking["status"],
                        booking["created_at"],
                    ),
                )
                conn.execute("COMMIT")
            except SeatAlreadyBookedError:
                raise
            except Exception:
                conn.execute("ROLLBACK")
                raise

        return booking

    @staticmethod
    def _row_to_booking(row: sqlite3.Row) -> Dict:
        d = dict(row)
        d["seats"] = json.loads(d.pop("seats_json", "[]"))
        d["sns_notified"] = bool(d.get("sns_notified", 0))
        return d

    def get_bookings_for_user(self, user_id: str) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM bookings WHERE user_id = ? ORDER BY created_at DESC", (user_id,)
            ).fetchall()
            return [self._row_to_booking(r) for r in rows]

    def get_booking_by_id(self, booking_id: str) -> Optional[Dict]:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM bookings WHERE booking_id = ?", (booking_id,)
            ).fetchone()
            return self._row_to_booking(row) if row else None

    def get_all_bookings(self) -> List[Dict]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM bookings ORDER BY created_at DESC").fetchall()
            return [self._row_to_booking(r) for r in rows]

    def count_bookings(self) -> int:
        with self._connect() as conn:
            return conn.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]

    def mark_booking_notified(self, booking_id: str, notified: bool = True) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE bookings SET sns_notified = ? WHERE booking_id = ?",
                (1 if notified else 0, booking_id),
            )

    def save_contact_message(self, name: str, email: str, subject: str, message: str) -> Dict:
        record = {
            "message_id": f"msg_{uuid.uuid4().hex[:8]}",
            "name": name.strip(),
            "email": email.strip(),
            "subject": subject.strip(),
            "message": message.strip(),
            "created_at": _utc_now_iso(),
        }
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO contact_messages (message_id, name, email, subject, message, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    record["message_id"],
                    record["name"],
                    record["email"],
                    record["subject"],
                    record["message"],
                    record["created_at"],
                ),
            )
        return record


class DynamoDBBackend:
    """
    Production Amazon DynamoDB backend using Boto3 and EC2 IAM Roles.

    DynamoDB Tables:
    1. Users    (PK: user_id [S])
    2. Movies   (PK: movie_id [S])
    3. Shows    (PK: show_id [S]) -> stores both shows and theatre records (show_id='THEATRE#<id>')
    4. Seats    (PK: show_id [S], SK: seat_id [S])
    5. Bookings (PK: booking_id [S])
    """

    def __init__(self) -> None:
        kwargs: Dict[str, Any] = {"region_name": Config.AWS_REGION}
        if Config.DYNAMODB_ENDPOINT_URL:
            kwargs["endpoint_url"] = Config.DYNAMODB_ENDPOINT_URL

        self.resource = boto3.resource("dynamodb", **kwargs)
        self.client = boto3.client("dynamodb", **kwargs)

        self.users_table_name = Config.DYNAMODB_TABLE_USERS
        self.movies_table_name = Config.DYNAMODB_TABLE_MOVIES
        self.shows_table_name = Config.DYNAMODB_TABLE_SHOWS
        self.seats_table_name = Config.DYNAMODB_TABLE_SEATS
        self.bookings_table_name = Config.DYNAMODB_TABLE_BOOKINGS

        self.users_table = self.resource.Table(self.users_table_name)
        self.movies_table = self.resource.Table(self.movies_table_name)
        self.shows_table = self.resource.Table(self.shows_table_name)
        self.seats_table = self.resource.Table(self.seats_table_name)
        self.bookings_table = self.resource.Table(self.bookings_table_name)

        # Verify connectivity and tables exist
        self._verify_tables()
        self._seed_if_empty()

    def _verify_tables(self) -> None:
        for name in [
            self.users_table_name,
            self.movies_table_name,
            self.shows_table_name,
            self.seats_table_name,
            self.bookings_table_name,
        ]:
            self.client.describe_table(TableName=name)

    def _seed_if_empty(self) -> None:
        existing = self.movies_table.scan(Limit=1).get("Items", [])
        if existing:
            return

        seed = _sample_seed_payload()
        for u in seed["users"]:
            self.users_table.put_item(Item=u)
        for m in seed["movies"]:
            self.movies_table.put_item(Item=m)
        for th in seed["theatres"]:
            item = {
                **th,
                "show_id": f"THEATRE#{th['theatre_id']}",
                "record_type": "theatre",
            }
            self.shows_table.put_item(Item=item)
        for sh in seed["shows"]:
            item = {**sh, "record_type": "show"}
            self.shows_table.put_item(Item=item)
        for show_id, seat_ids in seed["sample_booked_seats"]:
            for seat_id in seat_ids:
                self.seats_table.put_item(
                    Item={
                        "show_id": show_id,
                        "seat_id": seat_id,
                        "status": "booked",
                        "booking_id": "MM-2026-DEMO01" if show_id == "shw_0001" else "MM-SEED",
                    }
                )
        self.bookings_table.put_item(Item=seed["sample_booking"])

    # ---- Users ----
    def get_user_by_email(self, email: str) -> Optional[Dict]:
        target = email.strip().lower()
        resp = self.users_table.scan(FilterExpression=Attr("email").eq(target))
        items = resp.get("Items", [])
        return _from_decimal(items[0]) if items else None

    def get_user_by_id(self, user_id: str) -> Optional[Dict]:
        resp = self.users_table.get_item(Key={"user_id": user_id})
        item = resp.get("Item")
        return _from_decimal(item) if item else None

    def create_user(
        self, full_name: str, email: str, password_hash: str, role: str = "user"
    ) -> Dict:
        user = {
            "user_id": f"usr_{uuid.uuid4().hex[:10]}",
            "full_name": full_name.strip(),
            "email": email.strip().lower(),
            "password_hash": password_hash,
            "role": role,
            "created_at": _utc_now_iso(),
        }
        self.users_table.put_item(
            Item=user,
            ConditionExpression="attribute_not_exists(user_id)",
        )
        return user

    def get_all_users(self) -> List[Dict]:
        items = self.users_table.scan().get("Items", [])
        users = [_from_decimal(i) for i in items]
        users.sort(key=lambda u: u.get("created_at", ""), reverse=True)
        return users

    def count_users(self) -> int:
        resp = self.users_table.scan(Select="COUNT")
        return int(resp.get("Count", 0))

    # ---- Movies ----
    def get_all_movies(
        self,
        search: Optional[str] = None,
        genre: Optional[str] = None,
        category: Optional[str] = None,
    ) -> List[Dict]:
        items = [_from_decimal(i) for i in self.movies_table.scan().get("Items", [])]
        if genre and genre.lower() != "all":
            items = [m for m in items if m.get("genre", "").lower() == genre.strip().lower()]
        if category and category.lower() != "all":
            items = [m for m in items if m.get("category", "").lower() == category.strip().lower()]
        if search:
            q = search.strip().lower()
            items = [
                m
                for m in items
                if q in m.get("title", "").lower()
                or q in m.get("genre", "").lower()
                or q in m.get("cast", "").lower()
                or q in m.get("language", "").lower()
            ]
        items.sort(key=lambda m: (not m.get("is_featured", False), m.get("movie_id", "")))
        return items

    def get_movie_by_id(self, movie_id: str) -> Optional[Dict]:
        item = self.movies_table.get_item(Key={"movie_id": movie_id}).get("Item")
        return _from_decimal(item) if item else None

    def get_featured_movie(self) -> Optional[Dict]:
        movies = self.get_all_movies()
        for m in movies:
            if m.get("is_featured"):
                return m
        return movies[0] if movies else None

    def add_movie(self, data: Dict) -> Dict:
        movie_id = f"mov_{uuid.uuid4().hex[:8]}"
        is_feat = bool(data.get("is_featured", False))
        if is_feat:
            for existing in self.get_all_movies():
                if existing.get("is_featured"):
                    self.movies_table.update_item(
                        Key={"movie_id": existing["movie_id"]},
                        UpdateExpression="SET is_featured = :f",
                        ExpressionAttributeValues={":f": False},
                    )
        movie = {
            "movie_id": movie_id,
            "title": data["title"].strip(),
            "genre": data["genre"].strip(),
            "language": data["language"].strip(),
            "duration": data["duration"].strip(),
            "rating": str(data["rating"]).strip(),
            "description": data["description"].strip(),
            "cast": data["cast"].strip(),
            "poster": data.get("poster") or "images/posters/eclipse_of_eternity.png",
            "category": data.get("category", "now_showing"),
            "status_tag": "Upcoming" if data.get("category") == "upcoming" else "Now Showing",
            "release_date": data.get("release_date") or datetime.now().strftime("%Y-%m-%d"),
            "is_featured": is_feat,
        }
        self.movies_table.put_item(Item=movie)
        return movie

    def update_movie(self, movie_id: str, data: Dict) -> Optional[Dict]:
        existing = self.get_movie_by_id(movie_id)
        if not existing:
            return None
        updated = {**existing, **data, "movie_id": movie_id}
        updated["status_tag"] = "Upcoming" if updated.get("category") == "upcoming" else "Now Showing"
        if updated.get("is_featured"):
            for m in self.get_all_movies():
                if m["movie_id"] != movie_id and m.get("is_featured"):
                    self.movies_table.update_item(
                        Key={"movie_id": m["movie_id"]},
                        UpdateExpression="SET is_featured = :f",
                        ExpressionAttributeValues={":f": False},
                    )
        self.movies_table.put_item(Item=updated)
        return updated

    def delete_movie(self, movie_id: str) -> bool:
        existing = self.get_movie_by_id(movie_id)
        if not existing:
            return False
        self.movies_table.delete_item(Key={"movie_id": movie_id})
        for sh in self.get_shows_for_movie(movie_id):
            self.shows_table.delete_item(Key={"show_id": sh["show_id"]})
        return True

    def get_genres(self) -> List[str]:
        return sorted({m["genre"] for m in self.get_all_movies() if m.get("genre")})

    def count_movies(self) -> int:
        return int(self.movies_table.scan(Select="COUNT").get("Count", 0))

    # ---- Theatres & Shows ----
    def get_theatres(self) -> List[Dict]:
        resp = self.shows_table.scan(FilterExpression=Attr("record_type").eq("theatre"))
        items = [_from_decimal(i) for i in resp.get("Items", [])]
        items.sort(key=lambda t: t.get("name", ""))
        return items

    def add_theatre(self, name: str, location: str, screens: str = "Screen 1, Screen 2") -> Dict:
        theatre_id = f"th_{uuid.uuid4().hex[:8]}"
        item = {
            "show_id": f"THEATRE#{theatre_id}",
            "record_type": "theatre",
            "theatre_id": theatre_id,
            "name": name.strip(),
            "location": location.strip(),
            "screens": screens.strip() or "Screen 1, Screen 2",
        }
        self.shows_table.put_item(Item=item)
        return item

    def delete_theatre(self, theatre_id: str) -> bool:
        self.shows_table.delete_item(Key={"show_id": f"THEATRE#{theatre_id}"})
        shows = self.shows_table.scan(
            FilterExpression=Attr("record_type").eq("show") & Attr("theatre_id").eq(theatre_id)
        ).get("Items", [])
        for sh in shows:
            self.shows_table.delete_item(Key={"show_id": sh["show_id"]})
        return True

    def get_shows_for_movie(self, movie_id: str) -> List[Dict]:
        resp = self.shows_table.scan(
            FilterExpression=Attr("record_type").eq("show") & Attr("movie_id").eq(movie_id)
        )
        items = [_from_decimal(i) for i in resp.get("Items", [])]
        items.sort(key=lambda s: (s.get("show_date", ""), s.get("theatre_name", ""), s.get("show_time", "")))
        return items

    def get_all_shows(self) -> List[Dict]:
        resp = self.shows_table.scan(FilterExpression=Attr("record_type").eq("show"))
        shows = [_from_decimal(i) for i in resp.get("Items", [])]
        movies_map = {m["movie_id"]: m["title"] for m in self.get_all_movies()}
        for sh in shows:
            sh["movie_title"] = movies_map.get(sh.get("movie_id", ""), "Unknown")
        shows.sort(key=lambda s: (s.get("show_date", ""), s.get("show_time", "")))
        return shows

    def get_show_by_id(self, show_id: str) -> Optional[Dict]:
        item = self.shows_table.get_item(Key={"show_id": show_id}).get("Item")
        if not item or item.get("record_type") == "theatre":
            return None
        return _from_decimal(item)

    def add_show(
        self, movie_id: str, theatre_id: str, show_date: str, show_time: str, price: int = 200
    ) -> Optional[Dict]:
        th = self.shows_table.get_item(Key={"show_id": f"THEATRE#{theatre_id}"}).get("Item")
        if not th:
            return None
        show = {
            "show_id": f"shw_{uuid.uuid4().hex[:8]}",
            "record_type": "show",
            "movie_id": movie_id,
            "theatre_id": theatre_id,
            "theatre_name": th["name"],
            "theatre_location": th["location"],
            "show_date": show_date.strip(),
            "show_time": show_time.strip(),
            "price": int(price),
        }
        self.shows_table.put_item(Item=show)
        return show

    def delete_show(self, show_id: str) -> bool:
        self.shows_table.delete_item(Key={"show_id": show_id})
        return True

    # ---- Seats & Atomic Transactional Booking ----
    def get_seats_for_show(self, show_id: str) -> Dict[str, str]:
        seat_map = {seat_id: "available" for seat_id in ALL_SEAT_IDS}
        resp = self.seats_table.query(KeyConditionExpression=Key("show_id").eq(show_id))
        for item in resp.get("Items", []):
            sid = item.get("seat_id")
            if sid in seat_map:
                seat_map[sid] = item.get("status", "available")
        return seat_map

    def book_seats_atomic(
        self, user: Dict, movie: Dict, show: Dict, selected_seats: List[str]
    ) -> Dict:
        cleaned_seats = sorted(set(s.strip().upper() for s in selected_seats if s.strip()))
        invalid = [s for s in cleaned_seats if s not in ALL_SEAT_IDS]
        if not cleaned_seats or invalid:
            raise ValueError(f"Invalid seat selection: {', '.join(invalid) or 'none selected'}")

        booking_id = f"MM-{datetime.now().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"
        price_per_ticket = int(show.get("price") or Config.TICKET_PRICE)
        num_tickets = len(cleaned_seats)
        total_amount = num_tickets * price_per_ticket

        booking = {
            "booking_id": booking_id,
            "user_id": user["user_id"],
            "user_email": user["email"],
            "user_name": user["full_name"],
            "movie_id": movie["movie_id"],
            "movie_title": movie["title"],
            "show_id": show["show_id"],
            "theatre_name": show["theatre_name"],
            "theatre_location": show["theatre_location"],
            "show_date": show["show_date"],
            "show_time": show["show_time"],
            "seats": cleaned_seats,
            "num_tickets": num_tickets,
            "price_per_ticket": price_per_ticket,
            "total_amount": total_amount,
            "status": "CONFIRMED",
            "created_at": _utc_now_iso(),
            "sns_notified": False,
        }

        transact_items = []
        for seat_id in cleaned_seats:
            transact_items.append(
                {
                    "Put": {
                        "TableName": self.seats_table_name,
                        "Item": {
                            "show_id": {"S": show["show_id"]},
                            "seat_id": {"S": seat_id},
                            "status": {"S": "booked"},
                            "booking_id": {"S": booking_id},
                        },
                        "ConditionExpression": "attribute_not_exists(seat_id) OR #st = :avail",
                        "ExpressionAttributeNames": {"#st": "status"},
                        "ExpressionAttributeValues": {":avail": {"S": "available"}},
                    }
                }
            )

        transact_items.append(
            {
                "Put": {
                    "TableName": self.bookings_table_name,
                    "Item": {
                        "booking_id": {"S": booking_id},
                        "user_id": {"S": booking["user_id"]},
                        "user_email": {"S": booking["user_email"]},
                        "user_name": {"S": booking["user_name"]},
                        "movie_id": {"S": booking["movie_id"]},
                        "movie_title": {"S": booking["movie_title"]},
                        "show_id": {"S": booking["show_id"]},
                        "theatre_name": {"S": booking["theatre_name"]},
                        "theatre_location": {"S": booking["theatre_location"]},
                        "show_date": {"S": booking["show_date"]},
                        "show_time": {"S": booking["show_time"]},
                        "seats": {"L": [{"S": s} for s in cleaned_seats]},
                        "num_tickets": {"N": str(num_tickets)},
                        "price_per_ticket": {"N": str(price_per_ticket)},
                        "total_amount": {"N": str(total_amount)},
                        "status": {"S": "CONFIRMED"},
                        "created_at": {"S": booking["created_at"]},
                        "sns_notified": {"BOOL": False},
                    },
                    "ConditionExpression": "attribute_not_exists(booking_id)",
                }
            }
        )

        try:
            self.client.transact_write_items(TransactItems=transact_items)
        except ClientError as exc:
            if exc.response["Error"]["Code"] == "TransactionCanceledException":
                raise SeatAlreadyBookedError(cleaned_seats) from exc
            raise

        return booking

    def get_bookings_for_user(self, user_id: str) -> List[Dict]:
        resp = self.bookings_table.scan(FilterExpression=Attr("user_id").eq(user_id))
        items = [_from_decimal(i) for i in resp.get("Items", [])]
        items.sort(key=lambda b: b.get("created_at", ""), reverse=True)
        return items

    def get_booking_by_id(self, booking_id: str) -> Optional[Dict]:
        item = self.bookings_table.get_item(Key={"booking_id": booking_id}).get("Item")
        return _from_decimal(item) if item else None

    def get_all_bookings(self) -> List[Dict]:
        items = [_from_decimal(i) for i in self.bookings_table.scan().get("Items", [])]
        items.sort(key=lambda b: b.get("created_at", ""), reverse=True)
        return items

    def count_bookings(self) -> int:
        return int(self.bookings_table.scan(Select="COUNT").get("Count", 0))

    def mark_booking_notified(self, booking_id: str, notified: bool = True) -> None:
        self.bookings_table.update_item(
            Key={"booking_id": booking_id},
            UpdateExpression="SET sns_notified = :n",
            ExpressionAttributeValues={":n": notified},
        )

    def save_contact_message(self, name: str, email: str, subject: str, message: str) -> Dict:
        record = {
            "message_id": f"msg_{uuid.uuid4().hex[:8]}",
            "name": name.strip(),
            "email": email.strip(),
            "subject": subject.strip(),
            "message": message.strip(),
            "created_at": _utc_now_iso(),
        }
        logger.info("Contact inquiry logged in DynamoDB mode: %s", record)
        return record


class DatabaseService:
    """Facade selecting Amazon DynamoDB in AWS mode or SQLite in local dev mode."""

    def __init__(self) -> None:
        self.backend_mode = "sqlite"
        self.backend_label = "Local SQLite (Dev Mode)"

        if Config.USE_AWS_DYNAMODB:
            try:
                self._backend: Any = DynamoDBBackend()
                self.backend_mode = "dynamodb"
                self.backend_label = f"Amazon DynamoDB ({Config.AWS_REGION})"
                logger.info("Connected to %s", self.backend_label)
                return
            except (NoCredentialsError, ClientError, BotoCoreError, Exception) as exc:
                logger.warning(
                    "USE_AWS_DYNAMODB=true but DynamoDB initialization failed (%s). "
                    "Falling back gracefully to local SQLite mode.",
                    exc,
                )

        self._backend = SQLiteBackend(Config.SQLITE_DB_PATH)
        logger.info("Using %s at %s", self.backend_label, Config.SQLITE_DB_PATH)

    def __getattr__(self, item: str) -> Any:
        return getattr(self._backend, item)


def create_dynamodb_tables() -> None:
    """
    Utility script helper to provision the 5 DynamoDB tables on AWS or DynamoDB Local.
    Run manually when setting up a fresh AWS environment with appropriate IAM permissions.
    """
    kwargs: Dict[str, Any] = {"region_name": Config.AWS_REGION}
    if Config.DYNAMODB_ENDPOINT_URL:
        kwargs["endpoint_url"] = Config.DYNAMODB_ENDPOINT_URL
    client = boto3.client("dynamodb", **kwargs)

    specs = [
        (
            Config.DYNAMODB_TABLE_USERS,
            [{"AttributeName": "user_id", "AttributeType": "S"}],
            [{"AttributeName": "user_id", "KeyType": "HASH"}],
        ),
        (
            Config.DYNAMODB_TABLE_MOVIES,
            [{"AttributeName": "movie_id", "AttributeType": "S"}],
            [{"AttributeName": "movie_id", "KeyType": "HASH"}],
        ),
        (
            Config.DYNAMODB_TABLE_SHOWS,
            [{"AttributeName": "show_id", "AttributeType": "S"}],
            [{"AttributeName": "show_id", "KeyType": "HASH"}],
        ),
        (
            Config.DYNAMODB_TABLE_SEATS,
            [
                {"AttributeName": "show_id", "AttributeType": "S"},
                {"AttributeName": "seat_id", "AttributeType": "S"},
            ],
            [
                {"AttributeName": "show_id", "KeyType": "HASH"},
                {"AttributeName": "seat_id", "KeyType": "RANGE"},
            ],
        ),
        (
            Config.DYNAMODB_TABLE_BOOKINGS,
            [{"AttributeName": "booking_id", "AttributeType": "S"}],
            [{"AttributeName": "booking_id", "KeyType": "HASH"}],
        ),
    ]

    existing = set(client.list_tables().get("TableNames", []))
    for table_name, attr_defs, key_schema in specs:
        if table_name in existing:
            print(f"[OK] Table '{table_name}' already exists.")
            continue
        client.create_table(
            TableName=table_name,
            AttributeDefinitions=attr_defs,
            KeySchema=key_schema,
            BillingMode="PAY_PER_REQUEST",
        )
        print(f"[CREATED] Table '{table_name}' provisioning initiated...")
