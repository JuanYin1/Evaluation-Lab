### Q1. Why do we need a Collector when we already have the Python OTel SDK?
The Python OpenTelemetry SDK is responsible for generating telemetry within an individual application, including creating spans, propagating context, and exporting telemetry.

The Collector provides a centralized layer for receiving telemetry from multiple services, applying processing policies such as batching, filtering, sampling, and redaction, and exporting the data to observability backends.

This decouples applications from backend-specific processing and makes telemetry management more scalable and maintainable.

A Collector is not mandatory. For a small application or a system with a managed telemetry endpoint, directly exporting telemetry may be sufficient.


### Q2. Why do both the Python SDK and Collector have Batch Processors?
The two Batch Processors optimize different network boundaries.

The Python SDK buffers completed spans and exports them in the background, reducing network calls and minimizing telemetry-related overhead on application execution.

The Collector performs another layer of batching across incoming telemetry streams, improving the efficiency of exporting data to downstream backends.

Batching does not necessarily increase application concurrency. It primarily amortizes processing and transmission overhead. The trade-offs are additional memory consumption, delivery latency, and potential loss of buffered data during crashes.

### Q3 Why is provider.shutdown() important? What happens under SIGKILL?
The BatchSpanProcessor exports spans asynchronously, so completed spans may still be buffered when a short-lived application finishes.

Calling provider.shutdown() allows the processors and exporters to attempt to flush pending telemetry and release their resources before termination.

If the process receives SIGKILL, graceful shutdown handlers cannot run. Any telemetry that remains only in the application's memory may be lost.

Therefore, graceful shutdown improves delivery reliability but does not guarantee durability.



### Q1 — Batching vs. Queueing

Why did we remove the Collector's Batch Processor when testing the sending queue? What would happen if we enabled batching with a batch size of 100?

A: We removed the Batch Processor to isolate the behavior of the sending queue. With batching enabled, multiple spans could be grouped into a single export request, making it harder to observe queue growth and saturation.

Also, a queue size of zero does not necessarily mean there is no pending telemetry. Data could still be buffered in the Batch Processor or being processed by an exporter consumer.

### Q2 — Queue capacity

The queue capacity is ten, but the verifier finds eleven successfully delivered Spans after an outage. How is that possible?

A: The queue capacity limits the number of waiting export requests, but it does not necessarily include requests already being processed by consumers.

With a queue capacity of ten and one consumer, we could have ten waiting requests and one in-flight request. If the backend recovers successfully, all eleven requests could be delivered.

### Q3 — Consumer concurrency

If we increase num_consumers from one to ten, will this solve queue saturation when Jaeger is completely unavailable? What about when Jaeger is simply slow?

A: Increasing the number of consumers cannot solve a complete backend outage because successful outgoing throughput remains zero.

However, if the backend is simply slow and can handle concurrent requests, additional consumers may improve export throughput and help drain the queue.

I would first identify whether the bottleneck is exporter concurrency or downstream capacity, because increasing concurrency against an already saturated backend could make the problem worse.

### Q4 — Acknowledgement semantics

The load generator receives a successful HTTP response from the Collector, but the delivery verifier cannot find the Span. How can both observations be correct?

A:Both observations can be correct because the Collector's acknowledgement only confirms acceptance at that stage of the pipeline. It does not necessarily guarantee downstream delivery.

The span could still be queued, undergoing retries, or lost after acknowledgement. The verifier might also query the backend before the span becomes available.

Therefore, I would distinguish ingestion acknowledgement, downstream delivery, and successful verification.

### Q5 — Retry responsibility

If a request cannot enter the Collector's sending queue because it is full, which component should retry that request? Is the Collector's exporter retry mechanism sufficient?

A: If the Collector rejects a request because its sending queue is full, the upstream sender should retry the request when the error is retryable.

The Collector's exporter retry mechanism only handles downstream failures for requests that have already been admitted.

Therefore, retry responsibility depends on the failure boundary and which component currently owns the request.

### Q6 — Monitoring

Why do we need both queue size and enqueue failure metrics? Can queue size alone tell us how much telemetry was lost?

A: Queue size is a gauge that represents the current backlog, while enqueue failures are a counter that records failed queue admission.

An empty queue does not necessarily indicate a healthy system because requests might have been rejected earlier or lost during a restart.

I would monitor both metrics, along with successful exports and independent delivery verification, to distinguish temporary congestion from actual delivery failures.

### Q7 — Evaluation design

Why does our load generator create a manifest before sending the data? Why can't we simply count the Spans stored in Jaeger?

A: The manifest provides an independent reference containing the expected telemetry identities before transmission.

Counting spans in Jaeger alone cannot tell us how many spans were originally generated, and equal counts can hide missing or duplicated records.

By comparing expected and observed identities, we can measure delivery completeness and identify specific missing records. The manifest detects data loss, but it does not prevent it.

### Q8 — Crash consistency

Suppose the queue contains ten acknowledged requests. Before Jaeger recovers, the Collector receives SIGKILL. What happens to those requests? What architectural change would protect them?

A: If the Collector receives SIGKILL, its in-memory sending queue is destroyed. Since the requests have already been acknowledged, the upstream sender may not retry them.

An independent manifest can help us detect the missing requests, but it cannot recover their contents unless we also retain replayable payloads.

To improve crash recovery, I would introduce a persistent sending queue backed by durable storage and verify that queued requests survive process restarts. I would also examine the remaining acknowledgement and persistence boundaries.