import logging
from typing import Dict, Tuple

import boto3
from botocore.exceptions import BotoCoreError, ClientError, NoCredentialsError

from config import Config

logger = logging.getLogger(__name__)


class SNSService:
    """Handles email notifications via Amazon SNS using Boto3 and IAM Role / env config."""

    def __init__(self) -> None:
        self.topic_arn = Config.SNS_TOPIC_ARN
        self.region = Config.AWS_REGION
        self.enabled = Config.ENABLE_SNS and bool(self.topic_arn)
        self._client = None

    def _get_client(self):
        if self._client is None:
            self._client = boto3.client("sns", region_name=self.region)
        return self._client

    def is_configured(self) -> bool:
        return self.enabled

    def send_booking_confirmation(self, booking: Dict) -> Tuple[bool, str]:
        """
        Publish a formatted booking confirmation notification to Amazon SNS.
        Returns (sent_successfully, status_message).
        """
        seats_str = ", ".join(booking.get("seats", []))
        subject = f"Movie Magic Booking Confirmed - {booking['booking_id']}"
        message = (
            "====================================================\n"
            "          MOVIE MAGIC - BOOKING CONFIRMATION        \n"
            "      'Your Movies, Your Moments, Your Magic.'      \n"
            "====================================================\n\n"
            f"Hello {booking.get('user_name', 'Movie Lover')},\n\n"
            "Your movie tickets are confirmed! Here are your details:\n\n"
            f"  Booking ID     : {booking['booking_id']}\n"
            f"  Customer Email : {booking.get('user_email', '')}\n"
            f"  Movie          : {booking['movie_title']}\n"
            f"  Theatre        : {booking['theatre_name']}\n"
            f"  Location       : {booking.get('theatre_location', '')}\n"
            f"  Date           : {booking['show_date']}\n"
            f"  Showtime       : {booking['show_time']}\n"
            f"  Seats          : {seats_str}\n"
            f"  Tickets        : {booking['num_tickets']}\n"
            f"  Total Paid     : INR {booking['total_amount']}\n"
            f"  Status         : {booking.get('status', 'CONFIRMED')}\n\n"
            "Please arrive 15 minutes before showtime and present your Booking ID at the counter.\n\n"
            "Enjoy the show!\n"
            "Team Movie Magic\n"
        )

        if not self.is_configured():
            logger.info(
                "SNS_TOPIC_ARN not configured. Simulated booking email for %s:\n%s",
                booking["booking_id"],
                message,
            )
            return False, "SNS_TOPIC_ARN not configured (logged locally in dev mode)."

        try:
            client = self._get_client()
            response = client.publish(
                TopicArn=self.topic_arn,
                Subject=subject[:100],
                Message=message,
                MessageAttributes={
                    "booking_id": {
                        "DataType": "String",
                        "StringValue": str(booking["booking_id"]),
                    },
                    "recipient_email": {
                        "DataType": "String",
                        "StringValue": str(booking.get("user_email", "")),
                    },
                },
            )
            message_id = response.get("MessageId", "")
            logger.info("SNS notification sent for %s (MessageId=%s)", booking["booking_id"], message_id)
            return True, f"Confirmation dispatched via Amazon SNS (MessageId: {message_id})."
        except (NoCredentialsError, ClientError, BotoCoreError) as exc:
            logger.warning("Failed to publish SNS booking notification: %s", exc)
            return False, f"SNS notification skipped ({exc})."

    def send_contact_notification(
        self, name: str, email: str, subject_text: str, body_text: str
    ) -> Tuple[bool, str]:
        """Forward a Contact Us inquiry to Amazon SNS when configured."""
        if not self.is_configured():
            logger.info("Contact message received locally from %s <%s>: %s", name, email, subject_text)
            return False, "Logged locally (SNS_TOPIC_ARN not configured)."

        subject = f"Movie Magic Contact: {subject_text}"[:100]
        message = (
            "New Contact Us Inquiry on Movie Magic\n"
            "-------------------------------------\n"
            f"Name    : {name}\n"
            f"Email   : {email}\n"
            f"Subject : {subject_text}\n\n"
            f"Message:\n{body_text}\n"
        )
        try:
            client = self._get_client()
            client.publish(TopicArn=self.topic_arn, Subject=subject, Message=message)
            return True, "Contact inquiry delivered via Amazon SNS."
        except (NoCredentialsError, ClientError, BotoCoreError) as exc:
            logger.warning("SNS contact notification error: %s", exc)
            return False, f"SNS delivery failed ({exc})."
