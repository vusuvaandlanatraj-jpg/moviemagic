import os
from datetime import timedelta
from dotenv import load_dotenv

load_dotenv()


class Config:
    """Application configuration loaded from environment variables."""

    BASE_DIR = os.path.abspath(os.path.dirname(__file__))

    # Flask Core
    SECRET_KEY = os.environ.get("SECRET_KEY", "movie-magic-dev-secret-change-in-production")
    DEBUG = os.environ.get("FLASK_DEBUG", "false").lower() in ("1", "true", "yes")
    PERMANENT_SESSION_LIFETIME = timedelta(hours=12)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"

    # Ticket Pricing (INR)
    TICKET_PRICE = int(os.environ.get("TICKET_PRICE", "200"))

    # Storage Mode: 'dynamodb' | 'sqlite' | 'auto'
    # In 'auto' mode, DynamoDB is used when USE_AWS_DYNAMODB=true or DYNAMODB_ENDPOINT_URL is set.
    USE_AWS_DYNAMODB = os.environ.get("USE_AWS_DYNAMODB", "false").lower() in ("1", "true", "yes")
    DYNAMODB_ENDPOINT_URL = os.environ.get("DYNAMODB_ENDPOINT_URL", "").strip() or None
    SQLITE_DB_PATH = os.environ.get(
        "SQLITE_DB_PATH",
        os.path.join(BASE_DIR, "instance", "moviemagic.db"),
    )

    # AWS Configuration (uses EC2 IAM Role or standard Boto3 credential chain — never hardcode keys)
    AWS_REGION = os.environ.get("AWS_REGION", "ap-south-1")

    # DynamoDB Table Names
    DYNAMODB_TABLE_USERS = os.environ.get("DYNAMODB_TABLE_USERS", "Users")
    DYNAMODB_TABLE_MOVIES = os.environ.get("DYNAMODB_TABLE_MOVIES", "Movies")
    DYNAMODB_TABLE_SHOWS = os.environ.get("DYNAMODB_TABLE_SHOWS", "Shows")
    DYNAMODB_TABLE_SEATS = os.environ.get("DYNAMODB_TABLE_SEATS", "Seats")
    DYNAMODB_TABLE_BOOKINGS = os.environ.get("DYNAMODB_TABLE_BOOKINGS", "Bookings")

    # Amazon SNS Configuration
    SNS_TOPIC_ARN = os.environ.get("SNS_TOPIC_ARN", "").strip()
    ENABLE_SNS = os.environ.get("ENABLE_SNS", "true").lower() in ("1", "true", "yes")
