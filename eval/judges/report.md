| Model | Run | Correctness | Behaviour | Passes the bar |
| --- | --- | --- | --- | --- |
| gpt-oss-120b | 1 | 23 of 24 | 14 of 14 | |
| gpt-oss-120b | 2 | 23 of 24 | 14 of 14 |yes (0 changed between runs) |
| qwen35-122b-a10b | 1 | 23 of 24 | 12 of 14 | |
| qwen35-122b-a10b | 2 | 21 of 24 | 14 of 14 |no (4 changed between runs) |
| llama-4-maverick | 1 | 24 of 24 | 14 of 14 | |
| llama-4-maverick | 2 | 24 of 24 | 14 of 14 |yes (0 changed between runs) |

Disagreements:
- gpt-oss-120b run 1, j08: gave yes, case says no. The document states that there were two deliveries of VMware subscriptions, each with a minimum value of 1 million PLN gross, carried out within the last three years. This satisfies the claim's points: two supplies, each worth at least 1,00
- gpt-oss-120b run 2, j08: gave yes, case says no. Let's think step by step: The claim states two supplies of vendor subscriptions for VMware server virtualisation software (or equivalent). The document confirms two deliveries of VMware subscriptions. The claim says each worth at least 1,00
- qwen35-122b-a10b run 1, j21: gave no, case says yes. The document states that the contracts awarded in 2025 total "about PLN 279.5 billion". The claim states the total is "about 279,451,708,319 PLN". While the claim's figure is numerically consistent with the document's rounded approximation,
- qwen35-122b-a10b run 1, g04: gave error, case says no. MlflowException: Failed to invoke judge model: {"error_code":"REQUEST_LIMIT_EXCEEDED","message":"REQUEST_LIMIT_EXCEEDED: Exceeded workspace output tokens per minute rate limit for databricks-qwen35-122b-a10b. Please use a provisioned throug
- qwen35-122b-a10b run 1, g06: gave error, case says no. MlflowException: Failed to invoke judge model: {"error_code":"REQUEST_LIMIT_EXCEEDED","message":"REQUEST_LIMIT_EXCEEDED: Exceeded workspace output tokens per minute rate limit for databricks-qwen35-122b-a10b. Please use a provisioned throug
- qwen35-122b-a10b run 2, j14: gave error, case says no. MlflowException: Failed to invoke judge model: {"error_code":"REQUEST_LIMIT_EXCEEDED","message":"REQUEST_LIMIT_EXCEEDED: Exceeded workspace output tokens per minute rate limit for databricks-qwen35-122b-a10b. Please use a provisioned throug
- qwen35-122b-a10b run 2, j18: gave error, case says no. MlflowException: Failed to invoke judge model: {"error_code":"REQUEST_LIMIT_EXCEEDED","message":"REQUEST_LIMIT_EXCEEDED: Exceeded workspace output tokens per minute rate limit for databricks-qwen35-122b-a10b. Please use a provisioned throug
- qwen35-122b-a10b run 2, j21: gave no, case says yes. The document states that the contracts awarded in 2025 total about PLN 279.5 billion. The claim specifies a total of about 279,451,708,319 PLN. While the claim's figure rounds to the document's figure, the document does not explicitly state

Judge: llama-4-maverick
