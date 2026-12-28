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


### Q1 — Storage layers

What is the difference between process memory, the OS page cache and synchronized persistent storage? Which can survive SIGKILL?

A: Process memory belongs to an individual running process and is lost when that process terminates. The OS page cache is managed by the kernel and can survive an individual application crash, although it is still volatile memory.

Synchronized persistent storage retains data outside volatile memory. Both the OS page cache and persistent storage can survive SIGKILL, but the page cache does not provide the same durability guarantees against host crashes or power loss.

### Q2 — File synchronization

What is the difference between write(), flush() and fsync()? Why might both flush() and fsync() appear equally reliable in a process-crash experiment?

A: In buffered Python file I/O, write may place data in an application-level buffer. Flush transfers that buffered data to the operating system, while fsync requests synchronization with persistent storage.

Both flush and fsync can appear equally reliable in a process-crash experiment because SIGKILL terminates the application but leaves the operating system and its page cache running.

A process-crash experiment therefore cannot establish that flush provides the same durability guarantee as fsync.

### Q3 — WAL

What is the purpose of Write-Ahead Logging? What happens if a database transaction is committed to the WAL but the process crashes before checkpointing?

A: Write-Ahead Logging records database changes in a recoverable log before those changes are incorporated into the main database.

If a transaction has been durably committed to the WAL but the process crashes before checkpointing, the committed changes remain recoverable.

During recovery, the database recognizes committed transactions and reconstructs the correct logical state. Incomplete transactions must not become visible as committed changes.


### Q4 — Atomic enqueue

A persistent queue stores request payloads and a write index. Why should updates to these two pieces of information be atomic?

A: A persistent queue may store request payloads and metadata indicating the next write position. These pieces of information must remain consistent.

If the payload is committed without advancing the write index, the request could become unreachable or be overwritten. If the index advances without storing the payload, the queue could reference nonexistent data.

Therefore, I would update both within a single atomic storage transaction.


### Q5 — Destructive dequeue

Why is the following implementation unsafe, even if the queue uses persistent disk storage?
request = persistent_queue.pop()send_to_backend(request)

How would you redesign it?

A: A destructive dequeue removes the durable copy before successful delivery. If the worker crashes after pop succeeds but before sending the request, the request is lost even though the queue uses persistent storage.

I would redesign the queue to claim requests non-destructively, retain their payloads while they are in flight, and acknowledge or remove them only after successful downstream acceptance.

### Q6 — Crash after claim

A worker marks a request IN_FLIGHT and then crashes. What information must survive? How can the system recover the request? Why might recovery become more complicated with multiple workers?

A: If the claim operation was durably committed, the request's identity, payload, execution state, and attempt information survive the worker crash.

A recovery process can identify unfinished in-flight requests and make them available for another worker.

With multiple workers, recovery must distinguish abandoned requests from requests still being processed by healthy workers. I would use worker ownership, leases, heartbeats, and fencing where appropriate, together with idempotency to handle duplicate execution attempts.


### Q7 — Crash after backend commit

The persistent queue stores Request A. The worker successfully delivers it, but crashes before recording the acknowledgement.

After restart, what does the queue know? What does it not know? Why is persistence alone insufficient to prevent duplicate effects?

A: After restarting, the queue knows that the request was claimed but was not locally acknowledged. It does not know whether the backend operation actually completed.

The request may therefore need to be reconciled or retried using its original identity.

Persistence preserves the data required for recovery, but it does not prevent duplicate effects. Idempotency must be enforced at the backend's authoritative execution boundary.


### Q8 — Durability boundary

A Collector uses a persistent sending queue, but its preceding Batch Processor buffers telemetry in memory.

Can the Collector still lose acknowledged Spans during SIGKILL? Explain the failure window.

A: Yes. If the Collector acknowledges an incoming request while its telemetry is still buffered in the preceding in-memory Batch Processor, the telemetry may be lost during SIGKILL.

The persistent sending queue can only recover requests that have reached its storage boundary. It cannot protect telemetry that was acknowledged earlier but never persisted.

Therefore, I would evaluate the entire acknowledgement path rather than assume that enabling persistence at one component makes the whole pipeline durable.


### Q9 — Failure model

What is the difference between surviving a Collector process crash, a container replacement, a host crash and a physical disk failure? Would a local Docker volume protect against all four?

A: These failures affect different boundaries. A process crash destroys process memory, while container replacement also removes the old container's writable filesystem. A host crash affects multiple services and volatile operating-system state.

A retained local Docker volume can protect committed files across process crashes and container replacement, and potentially across host restarts. However, it cannot guarantee recovery from failure of the underlying physical storage device. That requires additional measures such as replication or backups.

### Q10 — Producer versus Collector persistence

If the Collector has a persistent queue but is unavailable for five minutes, where should newly generated telemetry wait? What architectural changes would protect that new telemetry?

A: Newly generated telemetry may temporarily accumulate in the application's SDK buffer while the Collector is unavailable.

However, that buffer is bounded and volatile. If the outage continues or the application crashes, data may be lost.

To improve reliability, I would introduce an upstream durable spool, an available local ingestion Collector, or an independent message broker, depending on the required failure tolerance and performance constraints.


### Q11 — Performance trade-off

Why might enabling fsync for every queue write reduce throughput? How could transaction batching improve performance, and what new acknowledgement constraints would it introduce?

A: Synchronizing every queue write can reduce throughput because each transaction may require an expensive storage synchronization operation.

Transaction batching groups several records into one commit, amortizing the synchronization cost across multiple requests.

However, if we promise durable acceptance, we must not acknowledge those requests until the batch transaction commits successfully. This introduces a trade-off between throughput and acknowledgement latency.


### Q12 — Agent execution recovery

An Agent successfully performs a payment operation but crashes before committing its workflow checkpoint.

Design a recovery protocol using durable workflow state, stable operation identity, idempotency and authoritative reconciliation. Explain what evidence an independent evaluator needs.

A: I would first assign a stable operation identity to the user-authorized payment intent and persist that identity, the original payload, and the workflow state before executing the external operation.

Every execution attempt, including attempts performed by replacement workers, would reuse the same idempotency key.

If the Agent crashes before committing its workflow checkpoint, the recovered workflow must treat the payment outcome as uncertain rather than assume that it failed. The replacement worker would query the authoritative payment service to reconcile the operation's actual state.

If the payment already committed, the worker would persist the successful result and resume the workflow without executing another payment. If replay is necessary, it would reuse the original idempotency key under the payment service's idempotency contract.

I would additionally use leases, heartbeats, and fencing tokens where appropriate to manage worker reassignment and prevent stale workers from modifying protected resources. However, those mechanisms do not replace payment idempotency.

Finally, an independent evaluator would compare the trusted authorized intent with authoritative ledger records to verify that exactly one permitted payment occurred, with the correct amount, currency, and destination. It would also verify workflow reconciliation and relevant execution evidence.


## 3. Where does the queue actually come from?
The sending queue is implemented by the OpenTelemetry Collector developers.

We did not create that particular queue ourselves.

When we configure:
```bash
exporters:
  otlp/jaeger:
    sending_queue:
      enabled: true
      num_consumers: 1
      queue_size: 100
```


We are instructing the Collector to instantiate its built-in exporter sending queue.

Conceptually, the Collector's internal code behaves something like this:
```python
# Conceptual Python representation of Collector logic.class Collector:   
 def __init__(self):       
      self.queue = MemoryQueue()    
 def receive(self, request):        
      self.queue.enqueue(request)    
 def consume(self):        
      request = self.queue.claim()        
      self.export_with_retry(request)
```



The actual Collector is written in Go, but this simplified Python representation shows the relationship.

Notice that the queue is part of the Collector's software.

It is managed by the Collector's code, runs within the Collector process, and is used by the Collector's exporter.

By default, this configured in-memory queue is destroyed when the Collector receives SIGKILL.
3.1 What changes when we enable persistence?
When we configure:
```bash
sending_queue:
  enabled: true
  queue_size: 100
  storage: file_storage
```


We are effectively changing the queue's storage implementation.

Conceptually:
```python
class Collector:    
    def __init__(self):        
        self.queue = PersistentQueue(storage="/var/lib/otelcol/storage")
```

The queue still belongs to the Collector.
The queue-management code still runs inside the Collector.
The difference is that its recoverable payloads and metadata are stored in a database file rather than exclusively in process memory.


### Q1 — Queue versus log

What is the difference between a traditional persistent sending queue and Kafka's partition log? Why can two independent consumer groups read the same Kafka records?

A: A traditional persistent sending queue retains pending requests until they are successfully processed, after which their storage can be reclaimed. Kafka uses a partitioned append-only log where consuming a record does not immediately remove it.

Each consumer group maintains independent offsets, allowing multiple applications to consume or replay the same retained records.

### Q2 — Partitions versus replicas

A Kafka topic has three partitions and a replication factor of one. Does that mean Kafka stores three copies of each record? Explain the difference.

A: No. Three partitions with a replication factor of one means the topic is divided into three logical logs, with only one copy of each partition.

Partitioning helps distribute workloads and enables consumer parallelism, while replication maintains additional copies of the same partition for fault tolerance. The number of consumers is independent of the replication factor.

### Q3 — Offset semantics

A consumer reads a record at offset 10 and successfully processes it. What offset should it commit? What does that committed offset represent?

A: No. If offset 11 has already been committed successfully, normal consumer-group recovery resumes from offset 11 and skips offset 10.

The record at offset 10 does not necessarily disappear from Kafka because consumer offset commitment is independent of record retention.

This is why I would commit offsets only after successful processing and use explicit reconciliation or replay when incorrect offset commitment has occurred.

### Q4 — Premature offset commitment

A consumer commits offset 11 and crashes before processing the record at offset 10. Will the normal recovery of that consumer group process offset 10? Does the record necessarily disappear from Kafka?

A: No. If offset 11 has already been committed successfully, normal consumer-group recovery resumes from offset 11 and skips offset 10.

The record at offset 10 does not necessarily disappear from Kafka because consumer offset commitment is independent of record retention.

This is why I would commit offsets only after successful processing and use explicit reconciliation or replay when incorrect offset commitment has occurred.


### Q5 — Lost processing acknowledgement

A consumer processes an external payment, but crashes before committing its Kafka offset. What will happen when another consumer takes over? Which identity must remain stable?

A: Because the consumer crashed before committing its Kafka offset, the replacement consumer may process the same record again.

I would preserve the original payment operation ID and idempotency key across both attempts. Before repeating the external payment, I would reconcile its status with the payment service or safely replay it under the service's idempotency contract.

Once the payment outcome is confirmed, I would commit the next Kafka offset.


### Q6 — Producer idempotency

If Kafka producer idempotency is enabled, does that prevent an external database consumer from inserting the same logical operation twice? Why?

A: No. Kafka producer idempotency protects against duplicate records caused by eligible producer retries. It does not prevent a consumer from replaying a record and repeating an external database operation.

The external database or payment service must enforce its own application-level idempotency.

### Q7 — Replication

A topic has replication factor three, min.insync.replicas=2 and acks=all.

Assuming a functioning controller quorum and an eligible leader, what happens when the ISR decreases from three replicas to two, and then from two replicas to one?

A: With a replication factor of three, minimum ISR of two, and acks set to all, writes can continue when the ISR decreases from three to two.

If it decreases to one, the minimum replication requirement is no longer satisfied, so qualifying writes cannot be acknowledged successfully. 

### Q8 — Physical durability

Does acks=all guarantee that every broker has performed fsync() for the record? How does this relate to our Lab 04-C storage experiment?

A: No. Acks set to all requires acknowledgement from the current in-sync replicas, but this does not necessarily mean that each replica has performed an fsync.

Kafka replication and local disk synchronization are separate durability mechanisms. The actual protection depends on replication, storage synchronization policies, and whether replicas are deployed across independent failure domains.

### Q9 — Consumer groups

A topic has four partitions and six consumers in the same group. How many consumers can receive partition assignments? What happens when an assigned consumer crashes?

A:At most four consumers can actively consume assigned partitions within the group. The remaining two may be idle.

If an assigned consumer crashes, Kafka can detect its departure and rebalance partition assignments among surviving group members, which resume from committed offsets.

### Q10 — Architecture design

Our system is:
Agent → Collector A → Kafka → Collector B → Jaeger


For each of these failures, explain which component owns the data and how recovery could occur:
- Collector A crashes.
- Collector B crashes.
- Kafka temporarily becomes unavailable.
- Jaeger becomes unavailable.
- A Kafka broker loses its disk.

Failure	Where recoverable data may exist	Recovery mechanism
Collector A crashes before Kafka accepts	Upstream producer buffer or spool	Producer replay
Collector A crashes after Kafka accepts	Kafka partition log	Continue downstream consumption
Collector B crashes	Kafka partition log	Consumer reassignment and offset recovery
Kafka unavailable	Upstream producer or Collector A storage, if configured	Buffer and retry
Jaeger unavailable	Kafka, optionally Collector B durable queue	Retry or replay with safe offset management
Kafka broker disk failure	Surviving partition replicas	Replica recovery and leader failover
Entire Kafka cluster loses all copies	External archive or retained producer data, if available	Restore or replay

### Q11 — Independent evaluation

The tracing consumer has zero lag. Can you conclude that all Agent operations were correct and all expected evidence exists?

A: No. Zero consumer lag only indicates that the group's committed progress has caught up with the available log.

It does not prove that all expected events were originally produced, that offsets were committed correctly, or that external operations were executed successfully and without duplication.

I would independently compare expected event identities and authorized outcomes against observed telemetry and authoritative backend evidence.

### Q12 — Throughput

Kafka receives 2,000 records per second, but the consumer group processes only 1,500 records per second.

What happens to the backlog over 60 seconds? Would adding consumers necessarily solve this problem?

A: The backlog increases by 500 records per second, resulting in 30,000 outstanding records after 60 seconds.

Adding consumers may improve throughput if there are available partitions and sufficient downstream capacity. However, if all partitions are already assigned or the backend is saturated, adding consumers alone will not solve the problem.


# difference
- Monitoring: Is something going wrong?
- Observability: Why is it going wrong?
- Evaluation: Is the system doing the correct thing?
- Alerting: Does someone need to intervene?
- Control: What action should the system take?
- Recovery: How can the system safely resume?


# measurement system 
Tool Execution Success Rate	工具是否成功执行
Semantic Correctness Rate	结果是否满足任务语义
Task Completion Rate	最终任务是否正确完成
Failure Detection Recall	已知故障有多少被检测到
Root Cause Accuracy	根因分类是否正确
Recovery Success Rate	故障是否得到正确恢复
Mean Time to Detect	发现故障所需时间
Mean Time to Diagnose	定位故障所需时间
Telemetry Completeness	诊断所需证据是否完整

# Failure mode categorization
ID|	Layer	|Failure Mode
F01	Specification	Ambiguous Intent
F02	Specification	Missing Constraint
F03	Planning	Invalid Plan
F04	Planning	Premature Termination
F05	Planning	Unbounded Retry
F06	Orchestration	Invalid State Transition
F07	Orchestration	Duplicate Execution
F08	Orchestration	Inter-Agent Misalignment
F09	Orchestration	Stale Context
F10	Tool	Invalid Invocation
F11	Tool	Ambiguous Tool Contract
F12	Tool	Semantic Result Error
F13	Tool	Tool Output Misinterpretation
F14	Infrastructure	Timeout
F15	Infrastructure	Network Partition
F16	Infrastructure	Resource Exhaustion
F17	Infrastructure	Authentication Failure
F18	Infrastructure	Data Inconsistency
F19	Observability	Missing Span
F20	Observability	Duplicate Telemetry
F21	Observability	Out-of-Order Telemetry
F22	Observability	Broken Trace Correlation
F23	Observability	Delayed Telemetry
F24	Evaluation	False Positive
F25	Evaluation	False Negative
F26	Evaluation	Incorrect Root Cause
F27	Evaluation	Insufficient Evidence
F28	Evaluation	Oracle or Specification Error