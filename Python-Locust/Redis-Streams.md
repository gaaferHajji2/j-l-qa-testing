# Redis Streams: A Brief Overview

## What are Redis Streams?⁯

Redis Streams are a **persistent,‎ append-only data structure** introduced in Redis 5.‪0 that function like a message queue or log.⁪ They're designed for reliable message delivery and consumer group patterns.‬

## Core Concepts

### 1. **Stream Structure**
```
Stream: "error_logs"
├── Entry ID: 1797078465126-0
│   └── Data: {"error": "timeout", "url": "/api/data"}
├── Entry ID: 1797078465127-0
│   └── Data: {"error": "500", "url": "/api/submit"}
└── Entry ID: 1797078465128-0
    └── Data: {"error": "connection_refused"}
```

- Each entry has a **unique ID** (timestamp-sequence format)
- Entries are **immutable** once added
- Automatically ordered by time

### 2. **Key Operations**

```python
# Add message to stream
XADD mystream * field1 value1 field2 value2
# Returns: "1797078465126-0"

# Read messages
XREAD COUNT 10 STREAMS mystream 0
# Returns last 10 messages from position 0

# Read with blocking (wait for new messages)
XREAD BLOCK 5000 COUNT 10 STREAMS mystream $
# Waits up to 5 seconds for new messages
```

### 3. **Consumer Groups** (Most Important Feature)

Consumer groups allow **multiple consumers** to read from the same stream without duplicate processing:

```python
# Create consumer group
XGROUP CREATE mystream mygroup 0 MKSTREAM

# Consumer reads pending messages
XREADGROUP GROUP mygroup consumer1 COUNT 10 STREAMS mystream >
# ">" means: give me messages no other consumer has claimed

# Acknowledge successful processing
XACK mystream mygroup 1797078465126-0
```

**How it works:**
- Multiple consumers can join the same group
- Each message is delivered to **only one consumer** in the group
- Unacknowledged messages stay in the **Pending Entries List (PEL)**
- Failed consumers' messages can be reassigned

### 4. **Message Lifecycle**

```
Producer → XADD → Stream → Consumer Group → Consumer → Process → XACK → Done
                                    ↓
                              If not ACKed
                                    ↓
                              Stays in PEL
                                    ↓
                          Can be reclaimed later
```

## Why Use Redis Streams?

### ✅ Advantages:
- **Persistence**: Messages survive restarts (with AOF/RDB)
- **Reliability**: Consumer groups ensure at-least-once delivery
- **Scalability**: Multiple consumers can process in parallel
- **Backpressure**: Consumers control their own read rate
- **History**: Can replay old messages if needed

### ❌ Limitations:
- Not as feature-rich as dedicated message queues (Kafka, RabbitMQ)
- No built-in message routing/filtering
- Manual cleanup of old entries needed (`XTRIM`)

## Common Use Cases

1. **Event Logging** (like your project)
2. **Task Queues** for background jobs
3. **Real-time data pipelines**
4. **Chat/message history**
5. **Audit trails**

## Comparison with Other Redis Structures

| Feature | Lists | Pub/Sub | **Streams** |
|---------|-------|---------|-------------|
| Persistence | ✅ | ❌ | ✅ |
| Consumer Groups | ❌ | ❌ | ✅ |
| Message Acknowledgment | ❌ | ❌ | ✅ |
| Replay History | ❌ | ❌ | ✅ |
| At-least-once Delivery | ❌ | ❌ | ✅ |

## Quick Example

```python
import redis

r = redis.Redis()

# Producer
r.xadd("logs", {"message": "User logged in", "user_id": "123"})

# Setup consumer group (once)
try:
    r.xgroup_create("logs", "loggers", id="0", mkstream=True)
except:
    pass  # Group already exists

# Consumer
messages = r.xreadgroup(
    groupname="loggers",
    consumername="worker1",
    streams={"logs": ">"},
    count=10
)

for stream, msg_list in messages:
    for msg_id, data in msg_list:
        print(f"Processing {msg_id}: {data}")
        # Process the message...
        r.xack("logs", "loggers", msg_id)  # Acknowledge
```

## In Your Project

Redis Streams act as a **reliable buffer** between Locust (fast producer) and Elasticsearch (slower consumer):

```
Locust (produces errors quickly)
    ↓ XADD
Redis Stream (buffers & persists)
    ↓ XREADGROUP
Consumer (processes at its own pace)
    ↓ Bulk Insert
Elasticsearch (stores permanently)
```

This ensures **no error logs are lost** even if Elasticsearch is temporarily slow or unavailable! 🚀