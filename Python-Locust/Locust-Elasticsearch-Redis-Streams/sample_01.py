"""
Locust performance test file with Redis error logging.
Does NOT include consumer logic - that's handled by log_consumer.py
"""
from datetime import datetime, timezone
import logging
from locust import HttpUser, task, between, events
from redis_client import RedisStreamClient

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Global Redis client (shared across all users)
redis_client = None


@events.init.add_listener
def on_locust_init(environment, **kwargs):
    """Initialize Redis client when Locust starts"""
    global redis_client
    redis_client = RedisStreamClient()
    logger.info("Redis client initialized for error logging")


@events.quitting.add_listener
def on_locust_quitting(environment, **kwargs):
    """Cleanup when Locust stops"""
    global redis_client
    if redis_client:
        stream_length = redis_client.get_stream_length()
        logger.info(f"Locust stopping. Messages remaining in Redis Stream: {stream_length}")
        logger.info("Note: Run log_consumer.py to flush remaining messages to Elasticsearch")
        redis_client.cleanup()

@events.request.add_listener
def on_request(request_type, name, response_time, response_length, exception, context, **kwargs):  
    """   Hook called after each request. Logs errors to Redis.  """   # Check if we should log this as an error  
    should_log = False    
    status_code = None  
    error_msg = None  
    error_type = None
    if exception:
        should_log = True
        error_type = type(exception).__name__
        error_msg = str(exception)  

    elif hasattr(kwargs.get('response'), 'status_code'):
        status_code = kwargs['response'].status_code
        if status_code >= 400:
            should_log = True
            error_type = "HTTP_ERROR"
            error_msg = f"HTTP {status_code}"

    if should_log and redis_client:
        error_data = {
            "user_class": "Jafar-001",
            "request_url": name,
            "request_type": request_type,
            "status_code": status_code,
            "response_time_ms": response_time,
            "error_type": error_type,
            "error_message": error_msg,
            "test_name": "Jafar-Test-001",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "locust_run_id": "Jafar-Test-001"
        }
            
        try:
            redis_client.add_error_log(error_data)
        except Exception as e:
            logger.error(f"Failed to log error to Redis: {e}")

class ErrorLoggingUser(HttpUser):
    """
    Locust user class that logs errors to Redis Streams.
    Errors are queued in Redis and consumed by a separate service.
    """
    wait_time = between(1, 3)
        
    @task(3)
    def get_homepage(self):
        """Test homepage endpoint"""
        self.client.get("/")
    
    @task(2)
    def get_api_endpoint(self):
        """Test API endpoint that might fail"""
        with self.client.get("/api/data", catch_response=True) as response:
            if response.status_code != 200:
                response.failure(f"Got status code {response.status_code}")