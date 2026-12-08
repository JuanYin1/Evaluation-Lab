Q1. Why do we need a Collector when we already have the Python OTel SDK?
The Python OpenTelemetry SDK is responsible for generating telemetry within an individual application, including creating spans, propagating context, and exporting telemetry.

The Collector provides a centralized layer for receiving telemetry from multiple services, applying processing policies such as batching, filtering, sampling, and redaction, and exporting the data to observability backends.

This decouples applications from backend-specific processing and makes telemetry management more scalable and maintainable.

A Collector is not mandatory. For a small application or a system with a managed telemetry endpoint, directly exporting telemetry may be sufficient.


Q2. Why do both the Python SDK and Collector have Batch Processors?
The two Batch Processors optimize different network boundaries.

The Python SDK buffers completed spans and exports them in the background, reducing network calls and minimizing telemetry-related overhead on application execution.

The Collector performs another layer of batching across incoming telemetry streams, improving the efficiency of exporting data to downstream backends.

Batching does not necessarily increase application concurrency. It primarily amortizes processing and transmission overhead. The trade-offs are additional memory consumption, delivery latency, and potential loss of buffered data during crashes.

Q3 Why is provider.shutdown() important? What happens under SIGKILL?
The BatchSpanProcessor exports spans asynchronously, so completed spans may still be buffered when a short-lived application finishes.

Calling provider.shutdown() allows the processors and exporters to attempt to flush pending telemetry and release their resources before termination.

If the process receives SIGKILL, graceful shutdown handlers cannot run. Any telemetry that remains only in the application's memory may be lost.

Therefore, graceful shutdown improves delivery reliability but does not guarantee durability.