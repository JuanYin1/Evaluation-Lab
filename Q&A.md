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



### Q1 — Timeout ambiguity

An HTTP request times out after three seconds. Can the client conclude that the backend did not execute the requested operation? Why?

A: No. A timeout only indicates that the client did not receive a response within the expected time.

The request might never have reached the backend, the backend might still be processing it, or the operation might have completed successfully but the acknowledgement was lost.

Therefore, I would treat a timeout as a potentially ambiguous outcome rather than definitive evidence of execution failure.


### Q2 — Exponential backoff

Why is exponential backoff generally preferable to immediate retry when a downstream dependency is overloaded?

A: When a downstream dependency is overloaded, immediate retries introduce additional traffic and compete with the resources needed to process existing requests.

Exponential backoff progressively increases the delay between attempts, reducing retry pressure and giving the dependency an opportunity to recover.

This helps prevent cascading failures, queue saturation, and unnecessary resource consumption.


### Q3 — Jitter

If 1,000 clients all use exponential backoff, why might they still overwhelm the backend? What does jitter solve that exponential backoff alone does not?

A: Exponential backoff alone can still produce synchronized retry bursts because clients experiencing the same failure may calculate identical retry intervals.

Jitter introduces randomness into those intervals, spreading retry traffic across time and reducing the thundering herd effect.

It does not necessarily reduce the total number of retries, but it reduces their concentration.


### Q4 — Retry budgets

What is the difference between a per-attempt timeout, maximum attempts, an overall deadline and a system-wide retry budget?

A: A per-attempt timeout limits the duration of one remote call. Maximum attempts limits the total number of attempts for a logical request.

An overall deadline limits the total time spent across attempts and backoff periods.

A system-wide retry budget controls aggregate retry traffic across many concurrent requests, preventing individually valid retry policies from collectively overwhelming a dependency.


### Q5 — Retry amplification

There are four synchronous service layers, each configured with three total attempts. What is the worst-case number of calls reaching the final dependency? How would you prevent this problem?

A: The worst-case number is 81 calls, because retries are nested across four synchronous service layers, resulting in three to the power of four.

I would prevent retry amplification by assigning retry responsibility deliberately, propagating end-to-end deadlines, and enforcing retry budgets.

I would avoid allowing every service layer to independently retry the entire downstream operation.


### Q6 — Idempotency

Why is this code insufficient for guaranteeing idempotency under concurrent requests?
if not database.exists(event_id):    database.insert(event_id, payload)

How would you fix it?

A: This implementation contains a check-then-act race condition. Two concurrent workers could both observe that the event does not exist and then insert it.

I would enforce uniqueness at the database level using a primary key or unique constraint on the idempotency key, combined with an atomic insert or upsert.

If the operation includes multiple related database changes, I would also execute them within an appropriate transaction.


### Q7 — Partial success

The Collector receives a batch of 100 Spans. It accepts 90 and returns HTTP 200 with rejectedSpans = 10.

Should the sender retry all 100 Spans? Why or why not?

A: No. An OTLP partial-success response means that some telemetry was already accepted, and the protocol prohibits automatically retrying the entire request.

Retrying all 100 spans could duplicate the 90 accepted spans. Moreover, the response may provide only the rejected count rather than the identities of the rejected spans.

I would record the partial failure and investigate the rejection reason instead of blindly replaying the batch.



### Q8 — Queue vs. retry

The Collector has a sending queue with a capacity of 1,000 requests, but retry_on_failure is disabled.

Jaeger becomes unavailable for ten seconds. Does the existence of the queue guarantee that all accepted requests will be delivered after Jaeger recovers?

A: No. A sending queue only buffers pending requests. If retries are disabled, a consumer may dequeue a request, attempt delivery, and discard it when the export fails.

Therefore, queue capacity alone does not guarantee recovery after a downstream outage.


### Q9 — Persistence vs. retry

The Collector has an excellent retry policy with exponential backoff, jitter and a 300-second retry budget. However, it receives SIGKILL before completing an export.

Can retry alone recover the pending data?

A: No. Retry alone cannot recover pending data after SIGKILL because the process responsible for executing the retry has terminated.

If the pending payloads and retry state are stored only in memory, they are lost.

I would use persistent queue storage or a durable replay mechanism so that a restarted process can recover pending requests. I would also use idempotency to handle operations whose remote outcome was uncertain at the time of the crash.


### Q10 — Agent reliability

An Agent calls a payment tool. The payment service successfully transfers $100, but the Agent receives a timeout.

How would you design the retry and idempotency mechanism to prevent the customer from being charged twice? What evidence would an independent evaluator need to verify the outcome?

A: First, I would assign a stable idempotency key to the logical payment intent and persist it before execution. Every retry would reuse that same key.

Since a timeout does not prove that the payment failed, I would transition the workflow into an unknown or reconciliation state rather than immediately creating another payment.

The payment service must enforce idempotency at the authoritative side-effect boundary, using atomic storage operations or an appropriate downstream payment-provider guarantee.

For distributed worker execution, I would also use durable workflow state, heartbeats, leases, and fencing tokens where appropriate. Heartbeats help detect potential worker failures, while fencing tokens prevent stale workers from modifying protected resources. These mechanisms complement idempotency rather than replace it.

Finally, an independent evaluator would compare the user-authorized payment intent against authoritative ledger records to verify that exactly one payment was committed with the correct amount, currency, and destination. I would not rely solely on the Agent's reported status or tracing data.