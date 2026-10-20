---
domain: messaging
topic: async-communication
title: "Asynchronous Communication Patterns"
level: intermediate
tags: [async, webhooks, websocket, sse, polling, communication-patterns]
related: [messaging/message-queues-intro, messaging/event-driven-architecture, messaging/delivery-guarantees]
references:
  - https://en.wikipedia.org/wiki/Asynchronous_I/O
reviewed: false
last_reviewed: null
---

# Asynchronous Communication Patterns

Synchronous communication follows a simple model: the client sends a request, waits, and receives a response. This works well when the operation is fast and the client needs the result immediately. But many real-world operations do not fit this model. A video transcoding job takes minutes. A payment settlement takes days. A data export involves generating a large file. Asynchronous communication patterns allow systems to handle these cases gracefully, without blocking clients or tying up server resources.

## Request-Reply vs Fire-and-Forget

The most fundamental distinction in messaging patterns is whether the sender expects a response.

### Request-Reply (Asynchronous RPC)

In asynchronous request-reply, the sender dispatches a message and later receives a correlated response. This differs from synchronous RPC because the sender does not block waiting; it can continue processing other work.

The typical implementation uses two queues or channels: one for requests and one for replies. Each request includes a **correlation ID** (a unique identifier) and a **reply-to** address (the queue or topic where the response should be sent). The receiver processes the request and sends the response to the reply-to address with the same correlation ID.

```python
import uuid

# Producer: send request with correlation ID and reply queue
correlation_id = str(uuid.uuid4())
channel.basic_publish(
    exchange='',
    routing_key='rpc_queue',
    properties=pika.BasicProperties(
        reply_to='amq.rabbitmq.reply-to',
        correlation_id=correlation_id,
    ),
    body=json.dumps({'action': 'generate_report', 'params': {...}})
)

# Later, consume from the reply queue and match correlation_id
```

Asynchronous request-reply is useful when the operation takes significant time but the caller ultimately needs a result. It is more complex than synchronous RPC but does not tie up the caller's thread or connection while waiting.

### Fire-and-Forget

In fire-and-forget, the sender dispatches a message and never expects a response. The message represents either a command ("send this email") or an event ("order was placed"), and the sender's responsibility ends at publishing.

Fire-and-forget is simpler and more scalable because there is no response path to manage. The trade-off is that the sender has no direct feedback about whether the message was processed successfully. Monitoring, alerting, and dead-letter queues provide indirect feedback mechanisms.

Most event-driven architectures use fire-and-forget as their primary communication pattern. The order service publishes an `OrderPlaced` event and moves on. It does not wait for the inventory service, the payment service, or the notification service to respond.

## Asynchronous APIs

When exposing asynchronous operations through HTTP APIs, a common pattern is the **async request with polling** approach:

1. The client sends a `POST` request to start the operation.
2. The server returns `202 Accepted` with a status URL.
3. The client periodically polls the status URL.
4. When the operation completes, the status URL returns the result or a link to it.

```
POST /api/reports
Response: 202 Accepted
{
    "status": "processing",
    "status_url": "/api/reports/abc123/status",
    "estimated_completion": "2024-01-15T10:30:00Z"
}

GET /api/reports/abc123/status
Response: 200 OK
{
    "status": "complete",
    "result_url": "/api/reports/abc123/download"
}
```

This pattern works well with REST APIs and standard HTTP infrastructure. The downside is that polling introduces latency (the client does not learn about completion until the next poll) and wastes bandwidth on repeated requests that return unchanged status.

## Webhook Patterns

**Webhooks** invert the polling model: instead of the client repeatedly asking "is it done yet?", the server calls back the client when the event occurs. The client registers a callback URL, and the server sends an HTTP POST to that URL when the operation completes or an interesting event occurs.

```
1. Client registers webhook:
   POST /api/webhooks
   { "url": "https://myapp.com/callbacks/orders", "events": ["order.completed"] }

2. When event occurs, server calls back:
   POST https://myapp.com/callbacks/orders
   { "event": "order.completed", "data": { "order_id": "abc123", ... } }
```

Webhooks are widely used by payment processors (Stripe, PayPal), version control platforms (GitHub, GitLab), and communication services (Twilio, SendGrid). They provide near-real-time notification without polling overhead.

However, webhooks introduce several challenges:

**Reliability**: The callback URL might be temporarily unreachable. Webhook senders must implement retry logic with exponential backoff. Receivers must be idempotent because retries cause duplicate deliveries.

**Security**: Webhook payloads should be signed so the receiver can verify they come from the legitimate sender. A common approach is HMAC-SHA256: the sender computes an HMAC of the payload using a shared secret and includes it in a header. The receiver computes the same HMAC and compares.

```python
import hmac
import hashlib

def verify_webhook(payload, signature, secret):
    expected = hmac.new(
        secret.encode('utf-8'),
        payload,
        hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(expected, signature)
```

**Ordering**: Webhook deliveries may arrive out of order, especially after retries. Receivers should use event timestamps or sequence numbers rather than assuming delivery order matches occurrence order.

**Backpressure**: If the receiver is slow, the sender's retry queue grows. Well-designed webhook systems implement circuit breakers that temporarily stop sending to unhealthy endpoints and alert the receiver's operators.

## Polling vs Long-Polling vs SSE vs WebSocket

When a client needs real-time updates from a server, there are four main approaches, each with distinct characteristics.

### Short Polling

The client periodically sends HTTP requests to check for updates. Simple to implement and works with any HTTP infrastructure. The trade-offs are wasted bandwidth on unchanged responses, latency proportional to the polling interval, and unnecessary load on the server.

Short polling makes sense when updates are infrequent, latency tolerance is high, and simplicity is paramount. Checking for new email every 60 seconds is a reasonable use of polling.

### Long Polling

The client sends an HTTP request, and the server holds the connection open until new data is available or a timeout occurs. When the response arrives, the client immediately sends a new request. This provides near-real-time updates without the bandwidth waste of short polling.

```
Client                          Server
  |--- GET /updates?since=100 --->|
  |                                |  (holds connection open)
  |                                |  (new data arrives)
  |<-- 200 OK [{new data}] -------|
  |--- GET /updates?since=101 --->|  (immediately reconnects)
  |                                |  (holds connection open...)
```

Long polling works through proxies and firewalls because it uses standard HTTP. The downsides are connection overhead (each response-reconnect cycle involves TCP and TLS setup unless using keep-alive), server resource consumption from holding many connections open, and complexity in handling timeouts and reconnections.

### Server-Sent Events (SSE)

SSE is a browser-native technology where the server sends a stream of events over a single long-lived HTTP connection. The client uses the `EventSource` API, which handles reconnection automatically.

```
Server sends:
event: order_update
data: {"order_id": "abc123", "status": "shipped"}

event: order_update
data: {"order_id": "def456", "status": "delivered"}
```

```javascript
const source = new EventSource('/api/events');
source.addEventListener('order_update', (event) => {
    const data = JSON.parse(event.data);
    updateOrderStatus(data.order_id, data.status);
});
```

SSE is unidirectional (server to client only), uses plain HTTP (works through most proxies and firewalls), supports automatic reconnection with last-event-ID resumption, and is simpler than WebSocket. It is ideal for live feeds, notifications, progress updates, and dashboards.

The limitations are the unidirectional nature (the client cannot send data over the same connection), a browser-imposed limit of about six concurrent SSE connections per domain (since they use HTTP/1.1; HTTP/2 multiplexes), and text-only data format (binary data must be base64-encoded).

### WebSocket

WebSocket provides full-duplex, bidirectional communication over a single TCP connection. After an initial HTTP handshake that upgrades the protocol, client and server can send messages to each other at any time with minimal framing overhead.

```javascript
const ws = new WebSocket('wss://api.example.com/ws');

ws.onopen = () => {
    ws.send(JSON.stringify({ type: 'subscribe', channel: 'orders' }));
};

ws.onmessage = (event) => {
    const data = JSON.parse(event.data);
    handleUpdate(data);
};
```

WebSocket is the right choice when bidirectional communication is needed (chat applications, collaborative editing, multiplayer games), when ultra-low latency matters, or when the protocol overhead of HTTP is unacceptable. The trade-offs are operational complexity (WebSocket connections are stateful and harder to load-balance), lack of automatic reconnection (must be implemented by the application), and potential issues with proxies and firewalls that do not handle WebSocket correctly.

## Choosing the Right Pattern

The decision tree for choosing a real-time communication pattern is roughly:

1. **Do you need bidirectional communication?** Yes: WebSocket. No: continue.
2. **Is the client a browser?** Yes: SSE is often the simplest choice for server-to-client streaming. No: continue.
3. **Can the client accept incoming connections?** Yes: Webhooks eliminate polling overhead. No: continue.
4. **Is near-real-time important?** Yes: Long polling. No: Short polling.

In practice, many systems use a combination. A payment system might use webhooks to notify merchants of payment events, SSE to push status updates to a customer-facing dashboard, WebSocket for a live support chat feature, and polling for a batch reporting endpoint where freshness is not critical.

## Scalability Considerations

Asynchronous patterns introduce their own scaling challenges. WebSocket and SSE connections are stateful, meaning a server restart disconnects all clients. Solutions include connection-aware load balancers (sticky sessions), connection state stored externally (in Redis), or pub/sub systems that bridge server instances so any server can push to any client.

Webhook delivery at scale requires a robust outbound message queue with retry logic, rate limiting per destination, and circuit breakers for unhealthy endpoints. Sending millions of webhooks per hour to thousands of different endpoints is a distributed systems problem in its own right.

Long polling at scale requires efficient connection management. Each held connection consumes a thread or file descriptor. Asynchronous I/O frameworks (asyncio, Netty, Node.js) handle many concurrent long-poll connections efficiently because they do not dedicate a thread per connection.
