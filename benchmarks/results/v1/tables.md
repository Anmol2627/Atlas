# Atlas measured results

395 held-out questions on 8 repositories, 491 Python files and 148,688 physical lines including tests, comments and blanks.

## File localization

|Arm|R@5|R@10|MRR@10|nDCG@10|Top 1|Median ms|p95 ms|Mean tokens|95% paired R@10 change vs fixed (pp)|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|fixed|0.570|0.702|0.527|0.528|0.372|56.5|224.3|1823.1|+0.00 to +0.00|
|ast|0.589|0.694|0.603|0.580|0.494|119.4|354.0|1098.7|-3.49 to +1.62|
|hybrid|0.652|0.750|0.619|0.621|0.499|134.7|386.9|1243.0|+1.77 to +7.67|
|rerank|0.702|0.765|0.683|0.678|0.592|519.3|944.9|1330.7|+3.13 to +9.38|
|adaptive|0.823|0.902|0.788|0.789|0.678|187.7|613.2|1253.4|+15.76 to +24.43|

![File recall at ten](recall.svg)

## Recall at ten by task

|Task|N|fixed|ast|hybrid|rerank|adaptive|
|---|---:|---:|---:|---:|---:|---:|
|cross_file|96|0.786|0.731|0.919|0.936|0.892|
|dependencies|96|0.284|0.257|0.243|0.270|0.871|
|semantic|23|0.913|0.957|0.913|0.957|0.913|
|symbol|96|0.938|0.948|0.979|0.979|1.000|
|tests|84|0.759|0.788|0.829|0.838|0.832|

## Paired changes from hybrid

Worse and better count strict changes in file Recall@10. The final column lists the five largest drops, breaking ties by question ID.

|Arm|Better|Tied|Worse|Change (pp)|95% paired interval (pp)|Worst IDs|
|---|---:|---:|---:|---:|---:|---|
|rerank|23|362|10|+1.54|-0.13 to +3.32|64, 258, 274, 328, 117|
|adaptive|89|288|18|+15.19|+12.48 to +18.22|3, 258, 262, 6, 264|

## Repository sensitivity

Graph use counts questions with a graph contribution among adaptive candidates. Latency is p95 for adaptive retrieval.

|Repository|Questions|Fixed chunks|AST chunks|Hybrid R@10|Adaptive R@10|Graph use|p95 ms|
|---|---:|---:|---:|---:|---:|---:|---:|
|psf/requests|51|454|772|0.746|0.852|15|373.2|
|encode/httpx|50|879|1647|0.731|0.888|12|561.1|
|pypa/packaging|51|3124|5055|0.761|0.910|20|1345.3|
|pallets/flask|51|1105|2905|0.774|0.938|19|499.8|
|pallets/click|51|1806|3687|0.743|0.926|19|600.4|
|python-attrs/attrs|51|1069|3034|0.765|0.854|17|550.8|
|python-hyper/h11|51|392|618|0.751|0.894|21|150.0|
|tqdm/tqdm|39|588|1084|0.722|0.967|10|217.1|

## Extractive file answers

|Arm|Correct file / questions|Supported / answered|Valid spans / citations|
|---|---:|---:|---:|
|fixed|147/395|395/395|3891/3891|
|ast|195/395|395/395|3950/3950|
|hybrid|197/395|395/395|3950/3950|
|rerank|234/395|395/395|3950/3950|
|adaptive|268/395|395/395|3950/3950|

## Validation on 60 declaration queries

|Chunker|Encoder|Hit@5|MRR@5|p95 ms|Chunks/s|Process MiB|
|---|---|---:|---:|---:|---:|---:|
|fixed|mini|0.750|0.489|289.7|3.12|496.4|
|recursive|mini|0.950|0.722|91.6|3.83|498.8|
|ast|mini|0.967|0.738|62.1|6.54|500.3|
|ast|code|0.917|0.725|168.9|2.33|933.8|
|ast|bge|0.883|0.709|152.3|1.28|1909.3|

## Index equivalence

|Changed|Full s|Incremental s|Reuse|Speedup|Equivalent|
|---:|---:|---:|---:|---:|---|
|1%|6.31|6.35|99.7%|0.99x|True|
|5%|6.67|5.74|98.3%|1.16x|True|
|10%|6.74|6.47|96.7%|1.04x|True|

Maximum observed process memory 2548 MiB. Peak Torch device allocations 1284 MiB. See each run for hardware and exact model revisions.

## Loopback load test

|Users|Cache enabled|Requests|RPS|p50 ms|p95 ms|p99 ms|Error %|Server MiB|
|---:|---|---:|---:|---:|---:|---:|---:|---:|
|10|False|438|18.85|59.85|170.32|270.75|0.0|543.8|
|10|True|499|20.78|25.11|45.79|66.32|0.0|499.0|
|25|True|1118|50.91|24.75|59.94|132.77|0.0|500.6|
|50|True|2041|102.45|24.47|53.49|79.66|0.0|505.1|

## Local symbol answers

llama3.2:1b via Ollama 0.34.0, adaptive evidence, 23 semantic questions.

|Expected declaration available|Exact answers|Emitted answers|Declared in cited span|Valid spans on emitted answers|
|---:|---:|---:|---:|---:|
|16|0|0|0|0|
