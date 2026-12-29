# Turn limits and observed spend

Each invocation allows 15 model turns by default. After a response, the loop records tokens and multiplies them by the configured model's input and output rates. At or above the $1 default threshold it stops before performing additional work. A request can overshoot. The provider's billing controls are independent.

Keep each tool result within 8,000 characters plus a truncation notice. The cap is per result, so several calls can still generate a large prompt. Prefer narrow queries. A future preflight check would estimate the next prompt and reserve completion space. Trace fields remain useful for measuring actual usage.
