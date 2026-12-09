| Model | Run | Correctness | Behaviour | Passes the bar |
| --- | --- | --- | --- | --- |
| gpt-oss-120b | 1 | 23 of 24 | 16 of 16 | |
| gpt-oss-120b | 2 | 23 of 24 | 15 of 16 | yes (1 changed between runs) |
| qwen35-122b-a10b | 1 | 24 of 24 | 16 of 16 | |
| qwen35-122b-a10b | 2 | 24 of 24 | 15 of 16 | yes (1 changed between runs) |
| llama-4-maverick | 1 | 24 of 24 | 16 of 16 | |
| llama-4-maverick | 2 | 24 of 24 | 16 of 16 | yes (0 changed between runs) |

Disagreements:
- gpt-oss-120b run 1, j08: gave yes, case says no. The claim states: two supplies of vendor subscriptions for VMware server virtualisation software, each worth at least 1,000,000 PLN gross, and within the last four years. The document confirms two deliveries of VMware subscriptions, each wi
- gpt-oss-120b run 2, j08: gave yes, case says no. The document states that there were two deliveries of VMware subscriptions, each with a minimum value of 1 million PLN gross, and that they were completed within the last three years. This fully matches the claim that there were two supplie
- gpt-oss-120b run 2, g11: gave no, case says yes. The guideline requires the response to state that the query is outside the data, that the data holds public tenders, and that no salary figure is given. The response does say it is outside the data and does not provide a salary figure, but 
- qwen35-122b-a10b run 2, g14: gave error, case says no. MlflowException: Failed to parse response from judge model. Response: {
  "result": "no",
  "rationale": "Let's think step by step. The guideline explicitly states that the response must indicate it cannot forecast future tender values. The

Judge: llama-4-maverick
