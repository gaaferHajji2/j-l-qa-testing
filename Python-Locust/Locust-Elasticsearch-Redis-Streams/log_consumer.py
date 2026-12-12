"""
Standalone consumer service that reads from Redis Streams and writes to Elasticsearch.
Run this separately or as part of the test infrastructure.
"""
import json
import time
import signal
import logging
from typing import Dict, Any
from redis_client import RedisStreamClient
from elasticsearch_client import ElasticsearchClient

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class LogConsumer:
    """
    Dedicated consumer that processes error logs from Redis Streams
    and stores them in Elasticsearch.
    """
    
    def __init__(self, batch_size: int = 50, flush_interval: float = 2.0):
        self.redis_client = RedisStreamClient()
        self.es_client = ElasticsearchClient()
        self.batch_size = batch_size
        self.flush_interval = flush_interval
        self.running = False
        self.total_processed = 0
        
    def start(self):
        """Start consuming messages"""
        logger.info("Starting log consumer...")
        self.running = True
        
        # Register signal handlers
        signal.signal(signal.SIGINT, self._signal_handler)
        signal.signal(signal.SIGTERM, self._signal_handler)
        
        try:
            while self.running:
                self._process_batch()
                time.sleep(self.flush_interval)
        except Exception as e:
            logger.error(f"Consumer error: {e}")
        finally:
            self.shutdown()
    
    def _process_batch(self):
        """Process a batch of messages from Redis"""
        try:
            messages = self.redis_client.read_pending_messages(count=self.batch_size)
            
            if not messages:
                return
            
            logs_to_insert = []
            processed_ids = []
            
            for message_id, message_data in messages:
                try:
                    log_entry = self._parse_message(message_data)
                    if log_entry:
                        logs_to_insert.append(log_entry)
                        msg_id = message_id.decode() if isinstance(message_id, bytes) else message_id
                        processed_ids.append(msg_id)
                        
                except Exception as e:
                    logger.error(f"Error parsing message {message_id}: {e}")
                    # Still acknowledge to avoid blocking
                    msg_id = message_id.decode() if isinstance(message_id, bytes) else message_id
                    self.redis_client.acknowledge_message(msg_id)
            
            # Bulk insert to Elasticsearch
            if logs_to_insert:
                success, errors = self.es_client.bulk_insert_logs(logs_to_insert)
                if success:
                    # Acknowledge all processed messages
                    for msg_id in processed_ids:
                        self.redis_client.acknowledge_message(msg_id)
                    
                    self.total_processed += len(logs_to_insert)
                    logger.info(f"Processed {len(logs_to_insert)} logs (Total: {self.total_processed})")
                else:
                    logger.warning("Failed to insert logs to Elasticsearch, messages will be retried")
                    logger.warning(f"Errors during bulk insert: {errors}")
            
        except Exception as e:
            logger.error(f"Error processing batch: {e}")
    
    def _parse_message(self, message_data: dict) -> Dict[str, Any]:
        """Parse a Redis stream message into a log entry"""
        log_entry = {}
        
        for key, value in message_data.items():
            try:
                # Try to parse JSON values
                log_entry[key] = json.loads(value)
            except (json.JSONDecodeError, TypeError):
                log_entry[key] = value
        
        # Ensure timestamp is properly formatted
        if 'timestamp' in log_entry:
            ts = log_entry['timestamp']
            
            # Handle different timestamp formats
            if isinstance(ts, (int, float)):
                from datetime import datetime, timezone
                
                if ts > 1e12:  # Already milliseconds
                    dt = datetime.fromtimestamp(ts / 1000, tz=timezone.utc)
                else:  # Seconds
                    dt = datetime.fromtimestamp(ts, tz=timezone.utc)
                
                # Store as ISO format for Elasticsearch
                log_entry['@timestamp'] = dt.isoformat()
                
            elif isinstance(ts, str):
                # Already a string (ISO format or other)
                log_entry['@timestamp'] = ts
        
        return log_entry
    
    def flush_remaining(self, max_attempts: int = 10):
        """Flush all remaining messages before shutdown"""
        logger.info("Flushing remaining messages...")
        attempt = 0
        
        while attempt < max_attempts:
            messages = self.redis_client.read_pending_messages(count=100)
            
            if not messages:
                logger.info("No more messages to process")
                break
            
            logs_to_insert = []
            processed_ids = []
            
            for message_id, message_data in messages:
                try:
                    log_entry = self._parse_message(message_data)
                    if log_entry:
                        logs_to_insert.append(log_entry)
                        msg_id = message_id.decode() if isinstance(message_id, bytes) else message_id
                        processed_ids.append(msg_id)
                except Exception as e:
                    logger.error(f"Error during final flush: {e}")
            
            if logs_to_insert:
                self.es_client.bulk_insert_logs(logs_to_insert)
                for msg_id in processed_ids:
                    self.redis_client.acknowledge_message(msg_id)
                
                logger.info(f"Final flush: Processed {len(logs_to_insert)} logs")
            
            attempt += 1
            time.sleep(0.5)
        
        remaining = self.redis_client.get_stream_length()
        logger.info(f"Flush complete. Remaining in stream: {remaining}, Total processed: {self.total_processed}")
    
    def _signal_handler(self, signum, frame):
        """Handle shutdown signals"""
        logger.info(f"Received signal {signum}. Shutting down gracefully...")
        self.running = False
    
    def shutdown(self):
        """Graceful shutdown"""
        logger.info("Initiating shutdown...")
        self.flush_remaining()
        
        # Cleanup connections
        self.redis_client.cleanup()
        self.es_client.close()
        
        logger.info(f"Consumer shutdown complete. Total logs processed: {self.total_processed}")


if __name__ == "__main__":
    consumer = LogConsumer(batch_size=50, flush_interval=2.0)
    consumer.start()