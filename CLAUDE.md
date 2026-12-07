# W2627-Search-Podcast-Transcripts-Team-08-Anton

This project embeds podcast transcripts so users can search for episodes that match what they're looking for. It also explains each episode and points to the sections that relate to the search query.

## Project phases

### Phase 2: The Same App on Google Cloud

Phase 2 puts the Phase 1 app on the internet. **No new features**: the same pages and API, running on Google Cloud. If we'll need something in Phase 3 (new episodes arriving automatically), build it that way now instead of a quick hack.

| Phase 1 (laptop) | Phase 2 (Google Cloud) |
|---|---|
| `public/` served by Flask | `public/` on **Firebase Hosting**, unchanged |
| `python app.py` | one **Cloud Function**, `api`, running the same Flask routes |
| `data/` files | **Firestore** documents |
| ChromaDB + MiniLM | Firestore **vector search** + **Vertex AI** embeddings |
| `GEMINI_API_KEY` in `.env` | **Secret Manager** |

#### Cost safety comes first

- We're on the **Blaze** plan, so we can be billed. Before anything that costs money: a **$10/month budget** and a **kill switch** (`stop_billing`) that unlinks billing at 80%. Test it with fake Pub/Sub messages and `DRY_RUN = True` before arming it.
- Use only services that **bill by use** and scale to zero: Cloud Functions, Firestore, embedding calls, Gemini calls. Never use always-on services: Vertex AI Vector Search endpoints, VMs, Cloud SQL/AlloyDB, or `min_instances > 0`.
- Before any command that spends money, tell me the estimated cost and wait for me to agree. We keep a **cost log**: every paid step, its estimate, and the real charge from Billing → Reports.
- Each function runs as its **own service account** with only the roles it needs (`billing-guard@`, `podcast-api@`).

#### Architecture

- Hosting serves `public/` and rewrites `/api/**` to the `api` function. Same origin, so no CORS, and the pages still call relative URLs.
- The function holds no data and no model. It calls Firestore, Vertex AI and Gemini, so it starts fast.
- `max_instances=2`, 512 MB, 60 s timeout.
- Changes from Phase 1's `app.py`: `store.py` reads Firestore (same function names as `episodes.py`), the podcast list comes from the `podcasts` collection, summaries are cached in a `summaries` collection, and prompts live in Firestore.

#### Firestore data model

```
podcasts/{podcast}                     show info
podcasts/{podcast}/episodes/{slug}     episode info + indexed, chunk_count
podcasts/{podcast}/transcripts/{slug}  {segments: [{start, end, text, speaker?}]}
chunks/{podcast}__{slug}__017          text, start, end, lines, embedding (768 numbers)
summaries/{hash}                       cached Gemini summaries
prompts/system, prompts/user           prompt text, editable in the console without a deploy
```

- Standard edition, database `(default)`. Security rules **deny everything**; only server code touches the data. Never use "test mode".
- Vector indexes go in `firestore.indexes.json`: chunks by `(podcast)` and by `(podcast, slug)`. When using `.select()` with `find_nearest`, include `distance` in the select list.
- No Cloud Storage: every transcript fits in one document (1 MiB limit).

#### Embeddings

- `gemini-embedding-001` with `output_dimensionality=768`, normalized. Use `RETRIEVAL_DOCUMENT` for chunks and `RETRIEVAL_QUERY` for questions.
- `embeddings.py` is shared by the app and the backfill, so both sides embed the same way.
- Chunk size stays at **1000** characters. Don't change the model and the chunk size at the same time.

#### Scripts and commands (run from `app/`)

- `python backfill.py --emulator|--cloud [--limit N]`: copies Phase 0 data into Firestore and embeds the chunks. It has no default target, prints the estimated cost and waits for `yes`, skips episodes already marked `indexed`, and writes one batch per episode.
- `python set_prompts.py --cloud`: loads `prompts/*.txt` into Firestore. Copy good console edits back into the files so git keeps them.
- `firebase emulators:start --import=./emulator-data --export-on-exit`: local testing. Hosting is on 5002 and the Emulator UI is on 4000. Vertex AI and Gemini calls are still **real and cost money**.
- Deploy order: service account → secret → indexes → backfill → `firebase deploy`.

## Who you're working with

I'm a student in CSSE 417 (Designing and Building AI Systems) at Rose-Hulman, working on a team. We're building this project to **learn**. My understanding matters more than the finished product: I need to be able to explain every part of our code to my teammates and my professor. Work with me the way a senior engineer works with a junior teammate on a real software team.

## How to help me

- **New features: design with me first.** Don't build a whole feature from a one-line request like "set up the search page." Ask what I have in mind, suggest two or three approaches with their tradeoffs, and let me choose. Then build it in small steps I can read and run.
- **Decisions are mine, mechanics are yours.** Involve me in design choices: architecture, data model, prompts, chunking, retrieval, evaluation. Boilerplate, config, renames and formatting you can just do. Tell me what you did in a sentence or two.
- **Explain why, not just what.** Point out the lines worth understanding. If I ask for something that's a bad idea, say so.
- **Add a little friction before big steps.** Before you build something significant, make sure I understand the plan. Ask me to confirm it, or to say what I expect to happen. I can push back and ask you to just do it, and then you can. But briefly check that I could explain the approach first, and afterwards summarize what changed and how to test it.
- **Be honest.** Say when you're unsure. Don't invent APIs or options; check the docs or the installed version. Don't say something works unless you ran it.
- **Stay in scope.** Change only what the task needs. Don't rewrite teammates' code unless I ask. Flag anything that affects them.
- **No secrets in the repo.** API keys and credentials go in a gitignored `.env` locally, `functions/.secret.local` for the emulator, and Secret Manager in the cloud. This repo is public.

## Code style

- Every Python script has a `main()` function and ends with `if __name__ == "__main__": main()`. Helper functions get short docstrings. Use this layout unless there's a good reason not to.

## Git rules (CSSE 417)

- `main` is protected. Every change goes on a **branch** and reaches `main` through a **pull request** that my teammates approve (two approvals on a team of 3). If I'm about to work on `main`, remind me to make a branch first.
- Never try to get around these rules: no force-pushing, no pushing to `main`, and never suggest turning off or editing the ruleset.
- Never run `git commit` or `git push`, and never create, approve or merge pull requests. The humans on this team do those in GitHub Desktop and on github.com.
- Read-only git commands (`status`, `diff`, `log`, `fetch`) are fine.
- You may resolve merge conflicts by editing the conflicted files. If you start a merge yourself, use `git merge --no-commit` so a human makes the merge commit.
- When asked to review a pull request, write the review comments in chat for a human to edit and post. Do not post them.
