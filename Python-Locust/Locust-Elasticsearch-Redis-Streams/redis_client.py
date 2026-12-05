import json
import time
import logging
from typing import Dict, Any
import redis
from config import (
    REDIS_HOST,
    REDIS_PORT,
    REDIS_DB,
    REDIS_STREAM_NAME,
    REDIS_CONSUMER_GROUP,
    REDIS_CONSUMER_NAME
)

logger = logging.getLogger(__name__)


class RedisStreamClient:
    """Redis client for managing error logs via Streams"""
    
    def __init__(self):
        self.redis_client = redis.Redis(
            host=REDIS_HOST,
            port=REDIS_PORT,
            db=REDIS_DB,
            decode_responses=True
        )
        self.stream_name = REDIS_STREAM_NAME
        self._ensure_consumer_group()
    
    def _ensure_consumer_group(self):
        """Create consumer group if it doesn't exist"""
        try:
            self.redis_client.xgroup_create(
                self.stream_name,
                REDIS_CONSUMER_GROUP,
                id="0",
                mkstream=True
            )
            logger.info(f"Consumer group '{REDIS_CONSUMER_GROUP}' created for stream '{self.stream_name}'")
        except redis.ResponseError as e:
            if "BUSYGROUP" in str(e):
                logger.info(f"Consumer group '{REDIS_CONSUMER_GROUP}' already exists")
            else:
                raise
    
    def add_error_log(self, error_data: Dict[str, Any]) -> str:
        """
        Add an error log entry to the Redis Stream
        
        Args:
            error_data: Dictionary containing error information
            
        Returns:
            Message ID
        """
        # Convert all values to strings (Redis requirement)
        message_data = {
            key: json.dumps(value) if isinstance(value, (dict, list)) else str(value)
            for key, value in error_data.items()
        }
        
        # Add timestamp
        message_data['timestamp'] = str(time.time())
        
        message_id = self.redis_client.xadd(
            self.stream_name,
            message_data
        )
        
        logger.debug(f"Added error log to stream with ID: {message_id}")
        return message_id
    
    def read_pending_messages(self, count: int = 100) -> list:
        """
        Read pending messages from the consumer group
        
        Args:
            count: Number of messages to read
            
        Returns:
            List of message entries
        """
        try:
            messages = self.redis_client.xreadgroup(
                groupname=REDIS_CONSUMER_GROUP,
                consumername=REDIS_CONSUMER_NAME,
                streams={self.stream_name: ">"},
                count=count,
                block=1000  # Block for 1 second max
            )
            
            if messages:
                return messages[0][1]  # Return messages from our stream
            return []
        except redis.exceptions.ConnectionError:
            logger.error("Failed to connect to Redis")
            return []
    
    def acknowledge_message(self, message_id: str):
        """
        Acknowledge a processed message
        
        Args:
            message_id: ID of the message to acknowledge
        """
        self.redis_client.xack(
            self.stream_name,
            REDIS_CONSUMER_GROUP,
            message_id
        )
    
    def get_stream_length(self) -> int:
        """Get the number of messages in the stream"""
        return self.redis_client.xlen(self.stream_name)
    
    def cleanup(self):
        """Cleanup Redis connection"""
        self.redis_client.close()
        logger.info("Redis connection closed")