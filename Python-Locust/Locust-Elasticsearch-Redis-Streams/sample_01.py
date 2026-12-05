import time
import json
import signal
import threading
import logging
from locust import HttpUser, task, between, events
from redis_client import RedisStreamClient
from elasticsearch_client import ElasticsearchClient

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Global instances
redis_client = None
es_client = None
flush_thread = None
shutdown_event = threading.Event()


def initialize_clients():
    """Initialize Redis and Elasticsearch clients"""
    global redis_client, es_client
    redis_client = RedisStreamClient()
    es_client = ElasticsearchClient()
    logger.info("Redis and Elasticsearch clients initialized")


def flush_logs_to_elasticsearch():
    """
    Background thread that periodically flushes logs from Redis to Elasticsearch
    """
    logger.info("Starting log flush thread")
    
    while not shutdown_event.is_set():
        try:
            # Read messages from Redis Stream
            messages = redis_client.read_pending_messages(count=50)
            
            if messages:
                logs_to_insert = []
                
                for message_id, message_data in messages:
                    try:
                        # Parse the message data
                        log_entry = {}
                        for key, value in message_data.items():
                            try:
                                # Try to parse JSON values
                                log_entry[key] = json.loads(value)
                            except (json.JSONDecodeError, TypeError):
                                log_entry[key] = value
                        
                        # Ensure timestamp is properly formatted
                        if 'timestamp' in log_entry:
                            log_entry['@timestamp'] = float(log_entry['timestamp'])
                        
                        logs_to_insert.append(log_entry)
                        
                        # Acknowledge the message
                        redis_client.acknowledge_message(message_id.decode() if isinstance(message_id, bytes) else message_id)
                        
                    except Exception as e:
                        logger.error(f"Error processing message {message_id}: {e}")
                
                # Bulk insert to Elasticsearch
                if logs_to_insert:
                    es_client.bulk_insert_logs(logs_to_insert)
                    logger.info(f"Flushed {len(logs_to_insert)} logs to Elasticsearch")
            
        except Exception as e:
            logger.error(f"Error in flush thread: {e}")
        
        # Wait before next flush (check every 2 seconds or if shutdown is requested)
        shutdown_event.wait(timeout=2)
    
    # Final flush when shutting down
    logger.info("Performing final flush before shutdown...")
    final_flush()


def final_flush():
    """Perform a final flush of all remaining logs"""
    try:
        max_attempts = 10
        attempt = 0
        
        while attempt < max_attempts:
            messages = redis_client.read_pending_messages(count=100)
            
            if not messages:
                logger.info("No more messages to flush")
                break
            
            logs_to_insert = []
            for message_id, message_data in messages:
                try:
                    log_entry = {}
                    for key, value in message_data.items():
                        try:
                            log_entry[key] = json.loads(value)
                        except (json.JSONDecodeError, TypeError):
                            log_entry[key] = value
                    
                    if 'timestamp' in log_entry:
                        log_entry['@timestamp'] = float(log_entry['timestamp'])
                    
                    logs_to_insert.append(log_entry)
                    redis_client.acknowledge_message(
                        message_id.decode() if isinstance(message_id, bytes) else message_id
                    )
                except Exception as e:
                    logger.error(f"Error processing message during final flush: {e}")
            
            if logs_to_insert:
                es_client.bulk_insert_logs(logs_to_insert)
                logger.info(f"Final flush: Inserted {len(logs_to_insert)} logs")
            
            attempt += 1
            time.sleep(0.5)
        
        remaining = redis_client.get_stream_length()
        logger.info(f"Final flush complete. Remaining messages in stream: {remaining}")
        
    except Exception as e:
        logger.error(f"Error during final flush: {e}")


def signal_handler(signum, frame):
    """Handle Ctrl+C signal"""
    logger.info(f"Received signal {signum}. Initiating graceful shutdown...")
    shutdown_event.set()


def start_flush_thread():
    """Start the background flush thread"""
    global flush_thread
    flush_thread = threading.Thread(target=flush_logs_to_elasticsearch, daemon=True)
    flush_thread.start()
    logger.info("Flush thread started")


# Register event handlers
@events.init.add_listener
def on_locust_init(environment, **kwargs):
    """Initialize when Locust starts"""
    initialize_clients()
    start_flush_thread()
    
    # Register signal handler for graceful shutdown
    signal.signal(signal.SIGINT, signal_handler)
    signal.signal(signal.SIGTERM, signal_handler)


@events.quitting.add_listener
def on_locust_quitting(environment, **kwargs):
    """Handle Locust shutdown"""
    logger.info("Locust is quitting. Triggering final flush...")
    shutdown_event.set()
    
    # Wait for flush thread to complete
    if flush_thread and flush_thread.is_alive():
        flush_thread.join(timeout=10)
    
    # Cleanup connections
    if redis_client:
        redis_client.cleanup()
    if es_client:
        es_client.close()
    
    logger.info("Shutdown complete")


class ErrorLoggingUser(HttpUser):
    """
    Locust user class that logs errors to Redis Streams
    """
    wait_time = between(1, 3)
    
    def on_request(self, request_type, name, response_time, response_length, exception, **kwargs):
        """
        Hook called after each request. Logs errors to Redis.
        """
        # Only log errors (when exception occurs or status code >= 400)
        if exception or (hasattr(kwargs.get('response'), 'status_code') and 
                        kwargs['response'].status_code >= 400):
            
            error_data = {
                "user_id": self.environment.runner.user_classes[0].__name__ if self.environment.runner else "unknown",
                "request_url": name,
                "request_type": request_type,
                "status_code": kwargs['response'].status_code if hasattr(kwargs.get('response'), 'status_code') else None,
                "response_time": response_time,
                "error_type": type(exception).__name__ if exception else "HTTP_ERROR",
                "error_message": str(exception) if exception else f"HTTP {kwargs['response'].status_code}",
                "test_name": self.__class__.__name__,
                "timestamp": time.time()
            }
            
            try:
                redis_client.add_error_log(error_data)
                logger.debug(f"Logged error to Redis: {error_data['error_type']}")
            except Exception as e:
                logger.error(f"Failed to log error to Redis: {e}")
    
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
    
    @task(1)
    def post_data(self):
        """Test POST endpoint"""
        payload = {"test": "data", "timestamp": time.time()}
        with self.client.post("/api/submit", json=payload, catch_response=True) as response:
            if response.status_code not in [200, 201]:
                response.failure(f"Got status code {response.status_code}")
    
    @task(1)
    def test_error_endpoint(self):
        """Intentionally test an endpoint that returns errors"""
        with self.client.get("/api/error", catch_response=True) as response:
            if response.status_code >= 400:
                response.failure(f"Expected error: {response.status_code}")