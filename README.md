# MOVIE MAGIC — Smart Movie Ticket Booking System Using AWS

> **"Your Movies, Your Moments, Your Magic."**

A full-stack, cloud-ready cinema ticket booking web application built with **HTML5, CSS3, JavaScript, Python Flask, Boto3, Amazon DynamoDB, and Amazon SNS**, designed for deployment on **AWS EC2 with Gunicorn and Nginx**.

---

## Features

- **Cinematic Dark UI**: Black, crimson red, and gold visual theme, responsive across desktop, tablet, and mobile.
- **Home Page**: Featured hero banner, search bar, Trending Movies, Now Showing, Upcoming Movies, Popular Genres, and footer.
- **Movie Discovery & Filtering**: 10 sample movies with live search (title, genre, language, cast) and genre/category filters.
- **Movie Details**: Large poster, synopsis, cast list, available theatres, show dates, and showtimes.
- **Interactive Theatre, Date & Seat Selection**:
  - Theatre cards, date pills, and showtime pills with dynamic live seat loading (`/api/seats/<show_id>`).
  - Cinema screen indicator and 60-seat auditorium grid (Rows `A`–`F`, Seats `1`–`10`).
  - Color-coded legend: **Green** (Available), **Grey** (Booked), **Red** (Selected).
  - Automatic ticket calculation (`₹200` per seat) and multi-seat selection.
- **Atomic Booking & Double-Booking Prevention**:
  - Two-step review summary (`Booking Summary` -> `Confirm Booking`).
  - Uses **Amazon DynamoDB `TransactWriteItems`** with conditional expressions (`attribute_not_exists(seat_id) OR status = :available`) in AWS mode, and `BEGIN IMMEDIATE` transactions in local SQLite mode.
- **Amazon SNS Email Notifications**: Sends formatted booking confirmations (Booking ID, Movie, Theatre, Date, Showtime, Seats, Total Amount) and Contact Us alerts when `SNS_TOPIC_ARN` is configured.
- **User Authentication & Dashboard**: Secure `Werkzeug` password hashing, Flask session authentication, User Profile, and `My Bookings` history.
- **Role-Protected Admin Dashboard (`/admin`)**:
  - Dedicated Admin Login (`/admin/login`) and `@admin_required` route protection.
  - KPI stats (Registered Users, Movies, Bookings, Revenue).
  - Add, Edit, Delete Movies; Manage Theatres; Schedule/Remove Showtimes; View All Bookings & Users.

---

## Project Structure

```text
MovieMagic/
├── app.py                     # Flask application, routes, auth, and booking flow
├── config.py                  # Environment-based configuration
├── requirements.txt           # Python dependencies
├── README.md                  # Setup & AWS deployment guide
├── .env.example               # Sample environment variables
├── services/
│   ├── __init__.py
│   ├── dynamodb_service.py    # Amazon DynamoDB (Boto3) + Local SQLite dev backend
│   └── sns_service.py         # Amazon SNS email notification integration
├── templates/
│   ├── base.html
│   ├── index.html
│   ├── movies.html
│   ├── movie_details.html
│   ├── booking.html
│   ├── confirmation.html
│   ├── login.html
│   ├── register.html
│   ├── dashboard.html
│   ├── admin_login.html
│   ├── admin.html
│   ├── about.html
│   └── contact.html
└── static/
    ├── css/
    │   └── style.css
    ├── js/
    │   ├── script.js
    │   └── booking.js
    └── images/
        ├── logo.png
        └── posters/
```

---

## Local Development Setup

By default (`USE_AWS_DYNAMODB=false`), Movie Magic runs in **Local Development Mode** using a built-in SQLite database (`instance/moviemagic.db`) seeded automatically with sample users, 10 movies, 4 theatres, and showtimes.

### 1. Create a Virtual Environment & Install Dependencies

```bash
python -m venv venv
# Windows:
venv\Scripts\activate
# Linux/macOS:
source venv/bin/activate

pip install -r requirements.txt
```

### 2. Configure Environment Variables

```bash
cp .env.example .env
```

Keep `USE_AWS_DYNAMODB=false` for local SQLite development.

### 3. Run the Application

```bash
python app.py
```

Open `http://127.0.0.1:5000` in your browser.

### Demo Accounts (Seeded Automatically)

| Role  | Email                  | Password    | Login URL       |
|-------|------------------------|-------------|-----------------|
| User  | `demo@moviemagic.com`  | `Movie@123` | `/login`        |
| Admin | `admin@moviemagic.com` | `Admin@123` | `/admin/login`  |

---

## AWS Configuration & Deployment (EC2 + DynamoDB + SNS + Gunicorn + Nginx)

### 1. Create the 5 Amazon DynamoDB Tables

Create these tables in your AWS Region (e.g., `ap-south-1`):

| Table Name | Partition Key | Sort Key | Notes |
|------------|---------------|----------|-------|
| `Users`    | `user_id` (String) | — | Stores user profiles & password hashes |
| `Movies`   | `movie_id` (String) | — | Stores movie catalogue metadata |
| `Shows`    | `show_id` (String) | — | Stores theatres (`THEATRE#<id>`) & showtimes |
| `Seats`    | `show_id` (String) | `seat_id` (String) | Stores booked seats for atomic locking |
| `Bookings` | `booking_id` (String) | — | Stores confirmed reservations |

You can also auto-create all 5 tables using the built-in helper once AWS credentials/IAM role are active:

```bash
python -c "from services.dynamodb_service import create_dynamodb_tables; create_dynamodb_tables()"
```

### 2. Create an Amazon SNS Topic

1. Open **Amazon SNS** in the AWS Console and create a **Standard** topic (e.g., `MovieMagicBookings`).
2. Create an **Email** subscription with your target email address and confirm the subscription email.
3. Copy the Topic ARN (e.g., `arn:aws:sns:ap-south-1:123456789012:MovieMagicBookings`) into `SNS_TOPIC_ARN` in `.env`.

### 3. Configure IAM Role for EC2 (No Hardcoded Keys!)

Attach an **IAM Instance Profile** to your EC2 instance with permissions for DynamoDB and SNS:

- `dynamodb:GetItem`, `dynamodb:PutItem`, `dynamodb:UpdateItem`, `dynamodb:DeleteItem`, `dynamodb:Query`, `dynamodb:Scan`, `dynamodb:DescribeTable`, `dynamodb:CreateTable`, `dynamodb:ListTables` on the 5 tables
- `sns:Publish` on your SNS topic ARN

### 4. Deploy on Ubuntu EC2 with Gunicorn & Nginx

```bash
# Install dependencies on Ubuntu EC2
sudo apt update && sudo apt install -y python3-venv python3-pip nginx

# Clone / upload project to /var/www/moviemagic
cd /var/www/moviemagic
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

# Configure .env for AWS mode
cp .env.example .env
# Edit .env:
#   SECRET_KEY=<strong-random-hex>
#   FLASK_DEBUG=false
#   USE_AWS_DYNAMODB=true
#   AWS_REGION=ap-south-1
#   SNS_TOPIC_ARN=arn:aws:sns:ap-south-1:YOUR_ACCOUNT_ID:MovieMagicBookings
```

Create a systemd service `/etc/systemd/system/moviemagic.service`:

```ini
[Unit]
Description=Gunicorn instance to serve Movie Magic
After=network.target

[Service]
User=ubuntu
Group=www-data
WorkingDirectory=/var/www/moviemagic
EnvironmentFile=/var/www/moviemagic/.env
ExecStart=/var/www/moviemagic/venv/bin/gunicorn --workers 3 --bind unix:/var/www/moviemagic/moviemagic.sock app:app
Restart=always

[Install]
WantedBy=multi-user.target
```

Enable Gunicorn and configure Nginx (`/etc/nginx/sites-available/moviemagic`):

```nginx
server {
    listen 80;
    server_name _;

    location /static/ {
        alias /var/www/moviemagic/static/;
    }

    location / {
        include proxy_params;
        proxy_pass http://unix:/var/www/moviemagic/moviemagic.sock;
    }
}
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now moviemagic
sudo ln -s /etc/nginx/sites-available/moviemagic /etc/nginx/sites-enabled/
sudo nginx -t && sudo systemctl restart nginx
```
