# Atlas learning log

## Phase 12 — making a defensible claim

**Experimental design.** Decide what counts as a success before ranking anything. A declaration task asks whether a particular byte is in a returned chunk. A localization task asks which file to open. Both are useful and can give different answers on the same query.

**Ablation.** Keep the query, labels, repository commit and encoder fixed. Change the chunker. Next, keep the chunks fixed and change the encoder. When you compare adaptive with hybrid, remember that several routing behaviors change together. To isolate traversal alone you would need another arm with identical routing and no graph.

**Validation and leakage.** Choose on validation. Evaluate once on different repositories. Reading final errors and redesigning the router for those examples turns them into development data. Model pretraining may already contain public code. A repository split cannot rule that out. Generated queries repeat templates and often expose identifiers. Report that bias and the semantic subset.

**Math exercise.** Suppose two files matter and the first relevant file ranks second, the other seventh. Recall@5 is 1/2, Recall@10 is 1 and reciprocal rank is 1/2. nDCG discounts lower ranks using 1/log₂(rank + 1) and divides by the gain of an ideal list. For an illustrative change from 60% to 75%, the absolute gain is 15 percentage points. The relative gain is (75 − 60) / 60 = 25%. Relative gain is undefined at a zero baseline.

**Confidence intervals.** Resample eight repositories with replacement. For each draw, include every query from each sampled repository and compute the paired mean change. Sort the 2,000 draws and take the 2.5th and 97.5th percentiles. This describes variability under this resampling design. It cannot correct biased labels, model contamination or unrepresentative languages.

**Observed failure.** Adaptive search found a relevant file within ten results on 21 of 23 semantic questions. The expected declaration appeared in the assembled evidence only 16 times. All 23 local outputs failed the JSON-line contract. File retrieval, evidence selection and generation each need their own tests.

**Resume writing.** State the outcome X, the measured evidence Y and the mechanism Z. Name the workload. If the result concerns a warm cache on one laptop, keep that qualifier. Avoid presenting a target as an achievement.

**Lab.** Complete the [hand calculation](INTERVIEW.md), reproduce the report in a separate directory and explain why a file can be validly cited yet irrelevant. Record one failure and propose a follow-up validation experiment before changing the algorithm.


## Phase 11 • Production engineering

A container packages a process and its dependencies. Compose gives related containers a network where service names work as hostnames. The API connects to postgres:5432. A browser uses the published loopback port 8011. Each container has its own localhost.

CI rebuilds and tests changes on a clean runner. CD would deliver a tested artifact to a deployment environment. This workflow has no deployment credentials. A passing local test does not establish that a hosted workflow passed.

Authentication determines which key was presented. Authorization determines which repository and operation it permits. Always check grants before accessing a cache. Rate limiting controls calls over time. Backpressure limits simultaneous work. A queue that is too short rejects useful work, while a queue that is too long increases waiting time and memory use.

A log describes an event. A metric summarizes many events. A distributed trace records linked spans across processes. Atlas propagates a request ID from HTTP into RQ for correlation. It has no distributed span collector. Prometheus scrapes time series. Grafana queries them.

With 100 sorted successful observations, the nearest-rank p50, p95 and p99 are the 50th, 95th and 99th values. The slow tail matters to an agent making multiple calls. A low p95 can coexist with an unusable failure rate when rejected calls are excluded. Inspect errors and throughput first. Simulated users pause between requests, so 50 users need not mean 50 simultaneous database queries.

A malicious source comment may try to instruct an LLM. Treat it as evidence only, validate citations and keep tool permission decisions outside generation. SSRF occurs when an attacker directs a server to an unintended network destination. Atlas constructs GitHub URLs, validates addresses and does not follow redirects. Path traversal uses a name to escape a source boundary. Reject unsafe names and links and use the committed manifest for source previews.

Exercise — Run a known search twice with caching enabled. Capture X-Request-ID and compare atlas_cache_total by outcome. Publish a new commit and repeat. Verify that a key without access receives 403 even when the result was cached.

Interview practice

1. Why include both collection and SHA in a cache address?
2. How can successful-request p95 improve while overall reliability gets worse?
3. Which guarantees would be lost if this single-process deployment used four replicas?

## Phase 10 • Building a repository dashboard

React components are functions that describe what the page should look like for their current inputs. App chooses a page, Heading and Modal are reusable components, and Preview is shared by the assistant and graph. Props pass the active repository down. Selecting another SHA changes the component key and discards the old page state.

TypeScript describes contracts such as Repo and Result before the app runs. A missing commit is valid for a new repository. Search requires a published one. Pydantic still validates the requests on the server. Static types alone cannot validate network data.

| Page | Data flow |
|---|---|
| Overview | GET /v1/workspace returns authorized publication counts and recent stages. The status badge uses /health and /ready. |
| Repositories | Register a validated public URL. POST /sync accepts a branch or indexed SHA. Refresh the server cache until publication. |
| Code Search | The query key includes scope, SHA, filters and page. The browser times the round trip with performance.now. A score means something different in each retrieval mode. |
| AI Assistant | Fetch returns a byte stream. TextDecoderStream handles characters split across packets. A buffer keeps incomplete JSON lines until the next newline. |
| Knowledge Graph | React Flow maps each returned UID to a node and via to its predecessor. Incoming relationships reverse arrow direction. Dragging changes only screen coordinates. |
| Benchmarks | Vite reads recorded JSON summaries. Switching the chart metric changes local state without a network request. |
| MCP & API | A reference page shows all eight operations and links to the real OpenAPI document. |

The selected graph depth is local UI state. The actual dependency list is server state. TanStack Query caches server results, passes cancellation signals to fetch and invalidates workspace state after mutations. The assistant emits source evidence first and complete validated claims later. Splitting raw LLM tokens into the UI before checking citations could briefly display an unsupported answer.

Exercise — Open the browser Network panel, run the same query in sparse and hybrid modes and compare the payloads and elapsed times. Then choose a result, trace its symbol in the graph and verify the commit and lines against the preview.

Interview practice

1. What stale-data bug would appear if a query cache key omitted the commit?
2. Why can one network chunk contain half of one JSON event or multiple events?
3. Why should dragging a graph node never mutate a dependency in Neo4j?

## Phase 9 • Trace a tool call

REST gives a client a URL, HTTP method and a contract. For example, POST to /v1/repositories/demo/graph with {"mode":"lookup","target":"cost"} requests a graph lookup. Pydantic checks the fields and produces a versioned response. The schema also powers Swagger UI. HTTP 202 for ingestion means a job was accepted. Poll its status before assuming a commit is available.

MCP is a protocol for connecting AI applications to external capabilities. A host such as a future DevAgent manages permissions and decides when to act. Its client opens a session with the Atlas server. A tool is an operation with an input schema. A resource exposes data by URI. Atlas uses tools for scoped, parameterized reads and exposes no separate resources. Ordinary model function calling proposes a name and arguments for application code to dispatch. MCP standardizes how that application discovers, invokes and receives results from an independent server. Discovery works without an LLM.

### Manual walkthrough

Use the PowerShell demo in README. Inside the initialized session in examples/mcp_client.py, inspect a tool and invoke it with the official client.

```python
tools = (await session.list_tools()).tools
print(next(t.inputSchema for t in tools if t.name == "find_symbol"))
reply = await session.call_tool("find_symbol", {"repository": "demo", "symbol": "cost"})
if not reply.isError:
    print(reply.structuredContent)
```

1. initialize negotiates capabilities. tools/list returns schemas. tools/call carries the name and arguments. The key stays outside the model-visible arguments.
2. FastMCP validates the arguments and find_symbol builds GraphQuery with mode lookup. REST constructs the same model from its JSON body.
3. Service.read resolves the alias and checks the role. Service._read locks the published head, checks the SHA and loads the matching manifest.
4. graph_page calls Store.query in the repository and commit scope. It checks each returned path, scope and SHA. A declaration has a one-based inclusive range. A hybrid search result also has a ranking score. Graph inference is not a probability.
5. Result becomes structuredContent. The example sends the returned path, range and SHA to get_file_context. The service slices the stored source without opening a working-tree path.

| Tool | Use |
|---|---|
| search_code | Find conceptual and identifier matches |
| find_symbol | Locate a declaration by name or UID |
| get_file_context | Inspect exact lines |
| find_references | Find owners of static references |
| get_call_graph | Follow callers or callees |
| analyze_impact | Trace potential dependents |
| get_related_tests | Identify likely tests |
| get_repo_structure | List files or members |

Exercise — In the disposable demo, edit core.py without committing. Repeat the lookup and compare its text with the working file. Then commit the edit, sync again and pass the old SHA explicitly. Record the result of each step.

Interview practice

1. Why check a repository grant even after the HTTP key is authenticated?
2. What could go wrong if a second tool call omitted the first result’s SHA?
3. When would an agent prefer MCP discovery over a fixed list of application functions?

## Phase 8 • Keeping a coding agent on one revision

A full index repeats every parse and embedding. An incremental index compares two snapshots and reuses matching content. Git tracks content, so rename detection uses similarity. Atlas hashes file bytes with language for parsing and hashes exact chunk text with configuration for embeddings. A model or chunking change invalidates the corresponding reuse. A pure rename changes the citation even if the vector is identical.

An idempotent job can run again without publishing duplicate results. A webhook may be delivered twice or a worker can fail after committing a write. A durable job ID and a commit/configuration check serve different purposes. The first deduplicates a delivery. The second handles repeated requests to index the same revision.

Eventual consistency means readers can see commit A while B is being prepared. Atomic publication means each managed read sees one complete version. This matters when DevAgent plans a change. A stale function signature could lead it to add a broken call or edit a line that now belongs to a different class. The agent should compare its working HEAD against the cited SHA before acting.

**Exercise** In a disposable Git project index three small files. Rename one, remove a second, change the third and commit. Predict the change list and cache counts, then compare sync output. Run it again without another commit. Find the failure injection in tests/test_sync.py and explain why the old head remains readable.

**Interview practice**

1. How can 99% embedding reuse produce less than 2× total speedup?
2. If an imported function is deleted, why reconsider an unchanged caller?
3. What should a worker do when it crashes after publication but before recording success?

## Phase 7 • Ask two separate questions

**Did retrieval find the right source?** Naive RAG embeds a question and finds nearby text. Advanced retrieval can route an identifier to a symbol index or follow incoming CALLS from parse. One hop finds a direct caller. A second can reach its caller. Multi-hop paths help when names differ, but inferred links introduce uncertainty and high fan-out can crowd out source evidence.

**Did the answer follow from the source?** Faithfulness asks whether the evidence supports each assertion. A model could quote a real retry loop and claim it retries forever even though the loop has a limit. That is an unsupported claim with a valid citation. Evaluate file recall and rank before generation. Then judge claim support, answer correctness, citation coverage and appropriate abstentions separately.

Rewriting restates a question while retaining its intent. Decomposition splits a compound question into smaller searches. Routing picks the strategy. Every extra list changes RRF votes. Two near-duplicate rewrites can overemphasize one part and suppress another.

**Exercise** Query “Who calls parse?” at depths one and two with --retries 0. Compare graph_link, final file paths and token counts. Repeat with --no-graph, then investigate the rank/assemble compound question in the saved benchmark. Check whether the correct files made it through the context budget.

**Interview practice**

1. Why could a second graph hop reduce precision while increasing recall?
2. How could an exact quote accompany a hallucinated claim?
3. How would you isolate graph expansion from a change in chunking or embedding model?

## Phase 6 • Reading a graph

A relational join connects rows by keys. A vector index ranks similar meanings. A property graph makes paths explicit. Starting with a semantically relevant function, follow incoming CALLS to find potential callers even if they share few words with the query. File dependencies and function calls differ because importing a module does not imply calling every exported routine.

### Manual Cypher lab

Start the graph and build a snapshot as in the README. Open http://localhost:7474 in a trusted local browser. Connect to bolt://localhost:7687 as neo4j with your configured password. Paste each block separately in the editor and use the run button or Ctrl+Enter. Replace the placeholder with the scope printed by build. Use only a database you administer.

```cypher
:param scope => 'paste-the-scope-here'
```

```cypher
MATCH (n:Atlas {scope:$scope})
RETURN n.kind, count(*) AS total ORDER BY n.kind
```

```cypher
MATCH (caller:Atlas {scope:$scope})-[r:CALLS {scope:$scope}]->(f:Atlas {scope:$scope, name:'parse'})
RETURN caller.path, caller.name, r.inferred
ORDER BY caller.path, caller.name
LIMIT 10
```

Parentheses describe nodes, square brackets bind a relationship and the arrow gives its direction. MATCH finds the pattern, RETURN selects columns and LIMIT caps output. The dollar sign identifies a bound parameter. A caller points to a callee. Changing the named endpoint reverses the question.

**Exercise** Find a function UID with lookup. Modify the query to filter caller.uid instead of the callee name. Predict which results will disappear if you add WHERE r.inferred = false before RETURN. Compare against the CLI and verify one source span by hand.

**Interview practice**

1. Why include the exact commit in a graph key if a branch already has a name?
2. Why can a dependency graph be correct while a call graph misses an edge?
3. How would you stop a graph expansion from leaking another repository or revisiting a cycle?

## Phase 5 • Why score twice?

A bi-encoder computes a vector for each chunk once. A new query costs one encoding plus vector search. A cross-encoder reads the query and one candidate in a single sequence. Attention lets a word like “descending” interact directly with `reverse=True`. The classification head emits a relevance number called a logit. Larger ranks higher within this query. It is neither a calibrated probability nor comparable to an RRF score.

A query about reversing sort order might put a function named reverse ahead of a sort helper. The second pass can fix that ordering only if the helper reached the shortlist. Fifty pairs mean 2.5 times the pair count of twenty. Padding, batch sizes and device overhead determine elapsed time. The 512-token pair cap is independent of the generation evidence budget.

A context window is the model's total token allowance. For a hypothetical 4,096-token window with 600 prompt tokens and 1,000 reserved output tokens, at most 2,496 remain for evidence. Token boundaries can change where strings meet, so count the full rendered text including headers and separators. Leave margin for chat framing. [Lost in the Middle](https://arxiv.org/abs/2307.03172) found models can overlook evidence buried between distractors. We lead with the strongest evidence and avoid repeating it. These experiments measure evidence coverage, not generated answers.

**Exercise** Pick one query from the validation JSON whose rank changes. Locate its label in benchmarks/validation.txt. Compare the original rank, reranked rank and context_hit. Repeat a local search with budgets 1024 and 128. Match the byte ranges against the indexed commit and identify whether truncation, ranking or the budget caused a miss.

**Interview practice**

1. If the target is ranked 27th, what can reranking the first 20 change?
2. Why discard every rerank score if the last batch fails?
3. Can Recall@5 increase while fewer correct declarations reach the generator? Give an example.

## Phase 4 • Debugging one query by hand

Dense retrieval ranks by vector similarity. Sparse retrieval builds an inverted index mapping a token to the chunks containing it and their occurrence counts. A TF-IDF weight increases with term frequency and decreases with document frequency. BM25 saturates repeated terms and normalizes for document length. For a filtered corpus of N chunks, a term in df chunks, frequency f, length L and average length A, add the following score once per distinct query term.

    log(1 + (N - df + 0.5)/(df + 0.5)) * f * (k1 + 1) / (f + k1 * (1 - b + b * L/A))

Here k1 = 1.2 controls saturation and b = 0.75 controls length normalization. getHTTPResponse retains the compound identifier and adds get, http and response. Case-sensitive symbol lookup uses declaration keys, so a call site or a similarly named variable cannot substitute for the requested declaration.

RRF adds 1/(60 + rank) for each contributing list. Dense [A,B] and BM25 [C,B] give B two second-place votes worth 2/62 = 0.03226. A and C each receive 1/61 = 0.01639. Duplicate entries in one channel count once. Missing entries contribute zero. Increasing candidate count can add votes, while increasing final K only exposes more fused results.

### Worked failure

1. Locate isTruthy using symbol mode. Verify repository, commit, path and definition byte anchor. If the target is missing, inspect filtering and indexed metadata before changing ranking.
2. Search "Use truthiness to narrow a value" in dense and BM25 separately with K=30. Dense ranked the definition first. BM25 omitted it from its candidate list. Inspect identifiers and whether the human explanation was split from the function.
3. Inspect hybrid traces. The winning source/is-property-defined.ts chunk got dense rank 4 and BM25 rank 15, scoring 1/64 + 1/75 = 0.028958. isTruthy got only 1/61 = 0.016393 and finished eighth. Another chunk of the right file appeared fourth but did not contain the labeled declaration.
4. Compare dense --exact with approximate search. Identical target ranks indicate that raising ef alone cannot repair this fusion error. Log the failed case and test proposed changes on validation or fresh data.

Recall@K divides distinct relevant matches by all relevant items. Precision@K divides them by K. MRR averages the reciprocal of the first relevant rank, with zero for misses. Binary nDCG discounts each relevant rank r by 1/log2(r+1) and divides by the ideal discounted gain. One target at rank 2 yields Recall@5=1, Precision@5=0.2, reciprocal rank=0.5 and nDCG@5 about 0.631.

Exercise: on a validation query, reduce sparse candidates from 30 to 5 while holding K fixed. Recompute the winning score by hand. Interview prompts: Why avoid summing cosine and BM25 directly? How can MRR rise while recall falls? Why filter before choosing candidates?

## Phase 3 • What changes a retrieval result?

A chunk is the unit the model must compress into one vector. If the function name and explanation land in different chunks, a useful body can rank first while the declaration is absent. A broad chunk can also mix unrelated topics. Fixed windows are predictable and repeat boundary tokens. Recursive splitting tries language separators before falling back to smaller units. AST splitting uses the syntax tree to isolate declarations. It still needs a fallback for unsupported languages and oversized bodies.

Parent-child retrieval embeds small children and fetches the enclosing function or method after search. This can restore the signature, conditions and return paths needed to interpret one match. A nested method expands to its own declaration, not the whole file. Parent expansion cannot improve the rank of the child after search. Evaluate the evidence delivered separately from ranking.

A bi-encoder runs a network separately on each query and document. Documents can be processed once. A contrastive training loss such as InfoNCE for a positive pair (q,d+) is

    -log(exp(sim(q,d+)/T) / sum_j exp(sim(q,d_j)/T))

The denominator includes the positive and competing documents. Lower temperature T amplifies score differences. Training rewards a high positive score relative to the alternatives. Inference uses frozen weights. CodeRankEmbed also conditions queries with an instruction.

Normalize a vector by dividing by its L2 length. For unit vectors, cosine equals dot product and squared Euclidean distance equals 2 minus twice that dot product. The same dimensions alone do not make two models compatible. A raw float32 vector needs 4D bytes, so 384, 768 and 1024 dimensions cost 1536, 3072 and 4096 bytes respectively before any index overhead.

Batching amortizes model invocation costs. Padding to the longest example in a batch can waste compute. Standard attention work grows quadratically with token length. Larger batches and longer sequences also increase temporary memory. The local SQLite cache avoids repeat inference for identical input, model revision, role and formatting. A renamed file can reuse the vector but needs new citation metadata.

Going from 75% to 95% is +20 percentage points. Relative improvement is (95 - 75) / 75 = 26.67%. A zero baseline has no defined relative percentage improvement.

Exercise: compare ranks for 'Get the first N elements as a list' and 'Produce overlapping pairs of consecutive values' across validation JSON files. Explain why improving the aggregate can still lose an individual result. Then use a multi-window function to compare a child excerpt with its parent.

Interview practice: Why can a bi-encoder precompute code vectors? When can a larger parent harm the answer? Why separate repository splits from model selection?

## Phase 2 • Reading code without executing it

A repository stores history. A branch points to a commit and can move. A commit records a tree, parents and metadata. Its Git object ID identifies that commit. A SHA-256 digest of one file answers a different question about identical bytes. Two commits can share an unchanged file hash.

Raw source preserves spelling and layout. A concrete syntax tree includes punctuation and nodes for declarations. An abstract syntax tree emphasizes program structure. Tree-sitter builds a concrete syntax tree. We select named nodes to build a smaller symbol model. For example, (function_definition name: (identifier) @name) captures the identifier in a Python declaration. Each grammar has its own node names.

Static analysis inspects syntax without running the program. Runtime analysis observes actual values and behavior on particular inputs. A client.save() call might use different classes depending on configuration. A syntax capture alone cannot resolve that. Cross-file resolution requires imports, scopes and often types or runtime evidence.

Paths, declaration kinds, signatures and documentation can distinguish a definition from a mere mention or let retrieval filter by language. Phase 2 records these fields separately. We have not measured their effect on ranking.

Exercises: compare the Python decorator and method byte ranges in tests/fixtures/python.txt. In a disposable Git repository, change a committed file without committing and repeat ingestion. Predict the SHA and content digest, then commit and compare again.

Interview prompts: Why store both hashes? Why can syntax parsing succeed while a program fails at runtime? What would you need to resolve client.save() across files?

## Phase 1, milestone 1 — Foundations and environment

An index stores code chunks with their paths, line ranges and embeddings.
At query time, embed the question in the same space and rank chunks by
similarity. An optional generator reads the selected evidence. Inspect the
retrieved lines first to distinguish missing evidence from a bad answer.

For a query (1, 2) and chunk (2, 4), the dot product is 10 and the
product of lengths is 10. Cosine similarity is 1. Euclidean distance
is sqrt(5). Scaling a vector changes its length but preserves its direction
when the scale is positive. Cosine is undefined for a zero vector.

Exact search establishes a reference ranking. Approximate search can miss
neighbors. Even exact search can rank irrelevant code first. Human judgments
are needed to evaluate relevance.

### Local checks

Windows build 26300, Python 3.12.10, uv 0.13.6, Git 2.50.1.windows.1,
WSL 2.6.3.0 with default version 2. Docker CLI absent from PATH.
Git resolves to the user profile. Create a local project repository and
verify its root before staging any files. No application tests or retrieval
measurements yet.

### Checkpoint

For query (1, 2), compare (2, 4) and (1, 1) by cosine and Euclidean
distance. Explain the difference. Then describe how to diagnose a wrong
answer when the correct source was retrieved. Understanding check pending.

## Phase 1 implementation

1. The local Git root now isolates the project. uv.lock pins the environment. Ruff checks style, mypy checks application types and pytest exercises behavior.
2. Trace a file through sources(), Encoder.split() and windows(). Character offsets retain exact snippets while a stride of 160 tokens repeats 32 tokens across full windows.
3. Encoder.encode() projects both code and questions into the same vector space. index() stores chunks in batches. search() requests exact cosine ranking with source payloads.
4. ask prints evidence before optional generation. A retrieval failure is visible even without a chat model.
5. metrics() separates coverage, any success and ranking. The host extraction miss at rank one shows how a related function can outrank the correct operation.

Exercise: inspect email.py and domain.py. Predict how the ranking changes for "split an address at the last @". Ask the CLI and compare. Keep the baseline labels unchanged.

Interview prompts: Why must both encoders share a revision? How can hit rate exceed recall? Why does full Recall@3 allow MRR@3 below one? Answers pending the student's attempt.

## LangChain migration

Trace a Document from SourceLoader through SourceSplitter to QdrantVectorStore. Its page_content holds code and its metadata holds the citation. The model maps queries and documents into one space. The optional pipe operator connects prompt formatting, chat inference and text parsing.

Exercise: change the repeated-line test to four copies of the same line. Predict the three line ranges before running it. Why would searching for the first occurrence fail? Why can equal benchmark scores hide different retrieval behavior?
