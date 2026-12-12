import logging
from typing import Dict, Any, List
from elasticsearch import Elasticsearch
from config import ELASTICSEARCH_HOST, ELASTICSEARCH_USER, ELASTICSEARCH_PASSWORD, ELASTICSEARCH_INDEX

logger = logging.getLogger(__name__)


class ElasticsearchClient:
    """Elasticsearch client for storing error logs"""
    
    def __init__(self):
        self.es_client = Elasticsearch(
            hosts=[ELASTICSEARCH_HOST],
            basic_auth=(ELASTICSEARCH_USER, ELASTICSEARCH_PASSWORD),
            verify_certs=False,
            ssl_show_warn=False
        )
        self.index_name = ELASTICSEARCH_INDEX
        self._create_index_if_not_exists()
    
    def _create_index_if_not_exists(self):
        """Create the index with proper mapping if it doesn't exist"""
        if not self.es_client.indices.exists(index=self.index_name):
            mapping = {
                "mappings": {
                    "properties": {
                        "timestamp": {
                            "type": "date",
                            "format": "strict_date_optional_time||epoch_second||epoch_millis"  # Explicitly specify format
                        },
                        "user_id": {"type": "keyword"},
                        "request_url": {"type": "keyword"},
                        "status_code": {"type": "keyword"},
                        "error_type": {"type": "keyword"},
                        "error_message": {"type": "text"},
                        "response_time": {"type": "float"},
                        "test_name": {"type": "keyword"},
                        "exception_traceback": {"type": "text"}
                    }
                }
            }
            
            self.es_client.indices.create(index=self.index_name, body=mapping)
            logger.info(f"Created Elasticsearch index: {self.index_name}")
        else:
            logger.info(f"Elasticsearch index '{self.index_name}' already exists")
    
    def bulk_insert_logs(self, logs: List[Dict[str, Any]]) -> bool:
        """
        Bulk insert error logs into Elasticsearch
        
        Args:
            logs: List of log dictionaries
            
        Returns:
            True if successful, False otherwise
        """
        if not logs:
            return True
        
        actions = []
        for log in logs:
            action = {
                "_index": self.index_name,
                "_source": log
            }
            actions.append(action)
        
        try:
            # Use bulk API for better performance
            from elasticsearch.helpers import bulk
            
            success, errors = bulk(
                self.es_client,
                actions,
                stats_only=False,
                raise_on_error=False
            )
            
            logger.info(f"Bulk inserted {success} logs to Elasticsearch")
            if errors:
                logger.warning(f"Errors during bulk insert: {errors}")
            
            return len(errors) == 0, errors
        except Exception as e:
            logger.error(f"Failed to bulk insert logs: {e}")
            return False
    
    def insert_single_log(self, log_data: Dict[str, Any]) -> bool:
        """
        Insert a single log entry
        
        Args:
            log_data: Log dictionary
            
        Returns:
            True if successful, False otherwise
        """
        try:
            self.es_client.index(index=self.index_name, body=log_data)
            logger.debug(f"Inserted single log to Elasticsearch")
            return True
        except Exception as e:
            logger.error(f"Failed to insert single log: {e}")
            return False
    
    def close(self):
        """Close Elasticsearch connection"""
        self.es_client.close()
        logger.info("Elasticsearch connection closed")