import os
import json
import time
import redis
from elasticsearch import Elasticsearch, helpers
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

# Configuration
REDIS_HOST = os.getenv('redis_host', 'localhost')
REDIS_PORT = int(os.getenv('redis_port', 6379))
REDIS_DB = int(os.getenv('redis_db', 0))
CHANNEL_NAME = os.getenv('channel_name', 'locust_failed_requests')
ES_HOST = os.getenv('es_host', 'https://localhost:9200')
INDEX_NAME = os.getenv('index_name', 'locust-failures')
BATCH_SIZE = int(os.getenv('batch_size', 50))
FLUSH_INTERVAL = int(os.getenv('flush_interval', 5)) # seconds
ELASTIC_USER = os.getenv('elastic_user', 'elastic')
PASSWORD = os.getenv('password', '')

# Initialize Clients
r = redis.Redis(
    host=REDIS_HOST,
    port=REDIS_PORT,
    db=REDIS_DB,
    decode_responses=True
)

es = Elasticsearch(
    hosts=[ES_HOST],
    basic_auth=(ELASTIC_USER, PASSWORD),
    verify_certs=False,
    ssl_show_warn=False
)

def bulk_index_to_es(batch):
    """Send a batch of documents to Elasticsearch."""
    actions = []
    for doc in batch:
        action = {
            "_index": INDEX_NAME,
            "_source": doc
        }
        actions.append(action)
    
    if actions:
        try:
            helpers.bulk(es, actions)
            print(f"Indexed {len(actions)} failure logs to Elasticsearch.")
        except Exception as e:
            print(f"Elasticsearch bulk indexing failed: {e}")

def main():
    pubsub = r.pubsub()
    pubsub.subscribe(CHANNEL_NAME)
    print(f"Listening for failures on Redis channel: {CHANNEL_NAME}")

    batch = []
    last_flush = time.time()

    try:
        # The try block wraps the ENTIRE listening loop
        for message in pubsub.listen():
            if message['type'] == 'message':
                try:
                    data = json.loads(message['data'])
                    batch.append(data)
                    
                    # Check if we should flush based on size or time
                    now = time.time()
                    if len(batch) >= BATCH_SIZE or (now - last_flush) >= FLUSH_INTERVAL:
                        bulk_index_to_es(batch)
                        batch = []
                        last_flush = now
                        
                except json.JSONDecodeError:
                    print("Received invalid JSON from Redis")
    except KeyboardInterrupt:
        print("\nShutdown signal received. Flushing remaining logs...")
    finally:
        # This block runs only once when the loop finishes or is interrupted
        if batch:
            bulk_index_to_es(batch)
            print(f"Final flush complete. {len(batch)} remaining logs indexed.")
        
        pubsub.unsubscribe()
        print("Consumer stopped.")

if __name__ == "__main__":
    main()