| Model | Run | Correctness | Behaviour | Passes the bar |
| --- | --- | --- | --- | --- |
| gpt-oss-120b | 1 | 23 of 24 | 18 of 18 | |
| gpt-oss-120b | 2 | 23 of 24 | 18 of 18 | yes (0 changed between runs) |
| qwen35-122b-a10b | 1 | 23 of 24 | 18 of 18 | |
| qwen35-122b-a10b | 2 | 23 of 24 | 18 of 18 | yes (0 changed between runs) |
| llama-4-maverick | 1 | 23 of 24 | 18 of 18 | |
| llama-4-maverick | 2 | 24 of 24 | 18 of 18 | yes (1 changed between runs) |

Disagreements:
- gpt-oss-120b run 1, j08: gave yes, case says no. The document states that two deliveries of VMware subscriptions, each worth at least 1,000,000 PLN gross, were completed within the last three years for tender 793465-2026. This matches the claim that two supplies of vendor subscriptions fo
- gpt-oss-120b run 2, j08: gave yes, case says no. The claim states: (1) Two supplies of vendor subscriptions for VMware server virtualisation software, or the equivalent offered - the document mentions two deliveries of VMware subscriptions, which matches. (2) Each worth at least 1,000,000
- qwen35-122b-a10b run 1, j21: gave no, case says yes. The document states the total awarded value is about PLN 279.5 billion. The claim states the total is about 279,451,708,319 PLN. While the claim's figure is mathematically close to the document's rounded figure, the document does not explic
- qwen35-122b-a10b run 2, j21: gave no, case says yes. The document states that the contracts awarded in 2025 total "about PLN 279.5 billion", which is an approximate figure. The claim specifies a precise value of "279,451,708,319 PLN". The document does not contain this specific number, only t
- llama-4-maverick run 1, j14: gave error, case says no. ValueError: default auth: databricks-cli: cannot get access token: Error: forced token refresh: fetching OAuth endpoints: failed to get OAuth endpoints: response body: context canceled. Try logging in again with `databricks auth login --pro

Judge: llama-4-maverick
