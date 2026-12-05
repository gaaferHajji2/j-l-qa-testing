import os
from dotenv import load_dotenv

load_dotenv()

# Redis Configuration
REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", 6379))
REDIS_DB = int(os.getenv("REDIS_DB", 0))
REDIS_STREAM_NAME = os.getenv("REDIS_STREAM_NAME", "error_logs")
REDIS_CONSUMER_GROUP = os.getenv("REDIS_CONSUMER_GROUP", "log_consumer")
REDIS_CONSUMER_NAME = os.getenv("REDIS_CONSUMER_NAME", "consumer_1")

# Elasticsearch Configuration
ELASTICSEARCH_HOST = os.getenv("ELASTIC_HOST", "https://localhost:9200")
ELASTICSEARCH_USER = os.getenv("ELASTIC_USER", "elastic")
ELASTICSEARCH_PASSWORD = os.getenv("ELASTIC_PASSWORD", "")
ELASTICSEARCH_INDEX = os.getenv("ELASTICSEARCH_INDEX", "locust_error_logs")

# Locust Configuration
TARGET_URL = os.getenv("TARGET_URL", "http://example.com")