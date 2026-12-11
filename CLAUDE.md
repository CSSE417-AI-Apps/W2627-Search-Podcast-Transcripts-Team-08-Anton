# W2627-Search-Podcast-Transcripts-Team-08-Anton

This project embeds podcast transcripts so users can search for episodes that match what they're looking for. It also explains each episode and points to the sections that relate to the search query.

## Project overview

- **End goal:** a public website that finds the best episodes for a question and the moments in them where it comes up, with Gemini explaining where to listen.
- **Not an agent.** Our code retrieves the transcript chunks, then makes one Gemini call (RAG). The follow-up chat is one call per turn. The model never chooses tools; agents are Lab 3.
- **Four phases:** 0 command-line search → 1 local Flask app → 2 the same app on Google Cloud → 3 a pipeline that adds new episodes by itself.

### Our podcasts

| Folder | Podcast | Episodes | Transcripts |
|---|---|---|---|
| `conan` | Conan O'Brien Needs a Friend | ~756 | audio only: Whisper |
| `talk_python` | Talk Python To Me | ~570 | feed VTT |
| `dn_diaries` | Darknet Diaries | ~184 | feed VTT (a few need Whisper) |

The lab needs 3+ podcasts and 200+ episodes in total, with at least one audio-only show. Each teammate owns at least one podcast's Whisper run: only that person downloads its mp3s and runs Whisper, then commits the transcripts in a PR.

## Code layout

One folder per phase, one script per stage. Run every script from the repo root.

```
phase_0_command_line_search/   s1_discover.py ... s6_search.py (one script per stage)
phase_1_local_flask_app/       app.py (Flask, /api/* only), public/ (HTML, CSS, JS), prompts/
app/                           Phases 2 and 3: firebase.json, public/, functions/ (Cloud Functions),
                               backfill.py, set_prompts.py, refresh.py, add_podcast.py
chunk_and_rank_challenge/      the separate Chunk and Rank Challenge; never part of the Lab 1 pipeline
data/                          see "Data layout" under Phase 0
```

## Project phases

### Phase 0: Vector Database and Command Line Search

Phase 0 builds the database the rest of the application uses. It is a pipeline of six stages, each feeding the next:

1. **Discovery:** read each podcast's RSS feed: every episode, its mp3, and maybe a transcript.
2. **Audio/VTT Download:** download the feed's transcript (VTT) if it has one, otherwise the mp3.
3. **Transcripts:** always produce the same JSON format, either converted from the VTT or made by running Whisper on the mp3.
4. **Chunks:** split each transcript into short chunks (500 or 1000 characters, about 25 or 55 seconds of conversation).
5. **Embeddings:** turn each chunk into a vector of numbers.
6. **Vector Search:** turn the user's question into a vector too, and find the nearest chunks.

**Goal:** a query returns a ranked list of matching chunks with the similarity score, podcast name, episode name, and the time in the episode where the match happens:

```
$ python phase_0_command_line_search/s6_search.py "energy and water use of data centers"
   Similarity  Podcast            Episode                                           Time ▶
1  0.694       Tech Won't Save Us  Canada's Government is Rushing AI Adoption        40:49
2  0.688       Tech Won't Save Us  Time for a Butlerian Jihad?: A 'Dune' Chat        1:21:39
3  0.668       Tech Won't Save Us  Why Countries Must Fight For Digital Sovereignty  16:38
```

This finds the right episode and the right minute from hundreds of hours of audio, even though none of those titles mention energy, water, or data centers.

#### Stage 1: Discovery

Every podcast publishes a free RSS feed: one XML file listing every episode and its mp3. We list our podcasts in `data/podcasts.json`, then turn each feed into a clean `episodes.json`.

#### Stage 2: Audio/VTT Download

Download the feed's VTT transcript when it exists; download the mp3 only when there is no VTT.

#### Stage 3: Transcripts (the slow step)

- **Feed has a transcript?** Convert the VTT to our JSON: seconds per episode.
- **Only audio?** Run Whisper (OpenAI's open speech-to-text model) locally, using `faster-whisper` with the `large-v3-turbo` model: about 17× realtime on a laptop GPU.
- About 430 hours of audio ≈ 26 hours of computing. Start early and run it overnight.

#### Stage 4: Chunks

Cut each transcript into short pieces, so search can find the moment, not just the episode. We build two chunk sizes:

- **500 characters** (~25 seconds of audio): best for specific questions.
- **1000 characters** (~55 seconds of audio): best for broad topics and reading in context.

#### Stage 5: Embeddings

- An embedding model turns each chunk into a vector: 384 numbers that capture its meaning.
- Model: `all-MiniLM-L6-v2`, which is small, free, and runs on a laptop CPU.
- ChromaDB stores each vector with its text and metadata (podcast, title, start time). There is one ChromaDB with one collection per chunk size.
- About 70,000 chunks embed in about 10 minutes.

#### Stage 6: Vector Search

- Embed the question with the **same** model used for the chunks.
- Find the chunk vectors pointing in the most similar direction, using cosine similarity. 1.0 means the same direction and 0 means unrelated.
- Chroma reports **distance**, not similarity: `similarity = 1 − distance`.

#### Design requirement: build it in stages you can rerun

- Each stage is its own script, run from the repo root: `python phase_0_command_line_search/s4_chunk.py`
- Each stage reads the previous stage's folder and writes its own.
- Each stage skips work that's already done, so a crash halfway through costs nothing.
- Every stage supports `--limit 10` (try it on 10 episodes first), `--force` (redo work even if it's already done), and `--podcast NAME` (one show only).
- When something looks wrong, open the JSON in the folder between stages.

#### Data layout

The number on each line is the stage that writes it. `{podcast}` is the `folder_name` from `podcasts.json`. `{file}` is the episode's `filename`: the first 16 hex characters of a SHA-256 hash of its RSS `guid`, which never changes. Each stage adds its own extension.

```
data/
  podcasts.json                        written by hand: folder_name, title, feed_url
  {podcast}/feed.xml                   1. the RSS feed, as downloaded
  {podcast}/show.json                  1. the show's info and image
  {podcast}/episodes.json              1. one dict per episode (slug, guid, filename, title, date, audio_url, vtt_url, ...)
  {podcast}/raw_transcripts/{file}.vtt 2. the feed's VTT transcript, as published
  {podcast}/audio/{file}.mp3           2. only if there's no VTT (or .m4a: the feed's format)
  {podcast}/transcripts/{file}.json    3. {slug, source, text, segments}
  {podcast}/chunks/{size}/{file}.json  4. {id, text, start, end, ...}
  chromadb/                            5. one ChromaDB, one collection per chunk size
```

#### What to commit

Commit what's small or slow to recreate; gitignore what's big or quick to rebuild.

- **Commit:** `podcasts.json`, `feed.xml`, `show.json`, `episodes.json`, and `transcripts/` (Whisper takes hours, so teammates share transcripts instead of rerunning it).
- **Gitignore:** `audio/` (too big for GitHub), `raw_transcripts/` (already converted), `chunks/` and `chromadb/` (quick to rebuild). Also `__pycache__/` and `.env`.

### Phase 1: Local Flask App

Phase 1 turns the Phase 0 database into a web app: a **search page** that finds episodes and an **episode page** where you listen, read the transcript, and ask Gemini where to listen.

#### Architecture: static pages + a JSON API

- `public/`: plain HTML, CSS and JavaScript. No server-side templates.
- Flask only answers `/api/*` with JSON, backed by ChromaDB, the `data/` folder, and Gemini.
- Run it: `cd phase_1_local_flask_app && python app.py` → http://localhost:8080
- Phase 2 moves `public/` to Firebase Hosting and `/api/*` to a Cloud Function, and the pages don't change. Keep the two sides separate.

#### The API

- `GET /api/podcasts`: the shows being searched
- `GET /api/search?q=...&skip=...`: 8 episode cards
- `GET /api/episodes/<podcast>?offset=0&limit=20`: episode list, newest first
- `GET /api/episode/<podcast>/<slug>`: episode details + every transcript line
- `GET /api/moments/<podcast>/<slug>?q=...`: where the question comes up in this episode
- `POST /api/summary`: the AI summary (cached)
- `POST /api/chat`: a follow-up answer

#### Gemini

- Gemini through Google AI Studio (free tier; the same SDK runs on Google Cloud in Phase 2). Model: `gemini-3.5-flash`.
- `GEMINI_API_KEY` lives in a gitignored `.env`; the app loads it with python-dotenv.
- **No AI on the search page.** 8 cards would mean 8 model calls per search (slow, rate-limited, mostly unread). Generate text only when the user opens an episode.

#### The search page

- Each card shows: art (episode image, else the show cover from `show.json`), show, title, date, the first ~250 characters of the show notes cut at a sentence end, the best matching line with its timestamp, and "· N moments" (how many of the top 80 chunks came from this episode). The whole card links to the episode page.
- **Best line: retrieve coarse, re-rank fine.** ChromaDB finds the winning 1000-character chunk. Then embed each transcript line in that chunk (same model, in memory, one batch) and pick the line closest to the query; its start is the timestamp. Individual lines are **not** stored in ChromaDB (too many, and short lines retrieve badly).
- **Grow to whole sentences:** Whisper splits sentences across lines, so add the previous line while the chosen one doesn't start a sentence and the next line while it doesn't end one (max ~300 characters). Move the timestamp back to the sentence start, and add "…" if it is still cut off.
- **Podcast filter:** clicking a show cover leaves it out. Filter inside the vector search (`where={"podcast": {"$in": [...]}}`) so the page still gets 8 results.
- **Episode list:** each show tile on the home page links to `?list=<podcast>`: newest first, 20 at a time, with "Load more". While a list is open, the search box searches only that show.
- **Cleanup:** drop rebroadcasts ("Redux", "[Replay]") whose title or best line duplicates another result; use the publisher's series art for BibleProject; request 240 px images (`?tr=w-240`); pluralize counts correctly.
- No model call on this page. A search takes about half a second.

#### The URL is the state

- `/index.html?q=...&skip=bibleproject`, `/index.html?list=bibleproject&n=40`, `/episode.html?podcast=...&slug=...&q=...&t=2455&e=2458`
- `t`/`e` are the clicked moment; `n` is how many list items are showing. Back, Reload and shared links all work with no server-side sessions.

#### The episode page

- **Player:** `<audio src="...mp3#t=...">`, streaming from the podcast's own host. We never serve an mp3.
- **Transcript:** each line is a `<span>`; click to play from there. While playing, highlight the current line and scroll along (binary search on start times), pausing auto-scroll for a few seconds when the reader scrolls. The title and description appear first as "Episode info", with no timestamp.
- **Moments:** a second vector search, only inside this episode (`where={"slug": ...}`). The 6 best chunks become ticks under the player and highlighted transcript lines, with "‹ Moment 3 of 6 ›" to step through them. No AI involved.
- **What Gemini reads (RAG):** for each moment, the chunk plus one neighbor on each side, merged where they touch, in time order. Build excerpts from transcript lines, not pasted chunks (chunks overlap by 150 characters). Add a `[mm:ss]` mark at each speaker change and at least every 30 s, and `[...]` for skipped parts. About 15,000 characters per summary.

#### The AI is a librarian, not an answer shop

The goal is discovery: send people to the right place to listen, not give them the answer.

- Don't give away the answer: describe the questions the episode explores, not its conclusions.
- Say whether to start from the beginning or jump to a moment.
- Point to at most 3 moments using timestamps exactly as written, and always end with one concrete next step.
- If asked for the answer directly, point to the moment where they'll hear it.

#### Prompts

- Prompts are files: `prompts/system.txt` (rules + podcast, episode, nearby episodes, excerpts) and `prompts/user.txt` (the question). They are read on every request, so editing a file and reloading is enough. (In Phase 2 they move to Firestore.)
- Send the prompt as a structure, not one string: `system_instruction` plus alternating `user`/`model` turns for follow-up chat.
- The summary cache key includes a hash of the prompt files, so there are no stale answers.
- **"View full prompt"** in every question bubble shows the system instruction, every turn, approximate tokens, and the model that answered.
- The page turns each `[mm:ss]` the model writes into a chip that plays that moment.

#### Chat and safety

- **A chat that can't run up the bill:** the server rebuilds the conversation itself and caps the question length, the number of follow-ups, and the output tokens. Never accept conversation history from the browser.
- **Model output is untrusted:** build DOM elements from it (`textContent`); never put it into `innerHTML`.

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
- **Ask before anything that spends money or creates cloud resources.** Tell me the estimated cost and wait for me to agree. We keep a **cost log**: every paid step, its estimate, and the real charge from Billing → Reports.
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

### Phase 3: Keep It Current

Phase 3 keeps the Phase 2 app up to date on its own: **new episodes are added automatically**, and **new podcasts can be added** without a redeploy. The pages and API don't change; the search page picks up new episodes and shows because it already reads everything from Firestore.

| Phase 2 (one-time) | Phase 3 (ongoing) |
|---|---|
| `backfill.py` run by hand from a laptop | a **`refresh`** Cloud Function, run on a schedule |
| Phase 0 transcripts (local Whisper) | feed VTT, or cloud transcription for audio-only episodes |
| podcast list fixed at backfill time | `add_podcast.py` adds a show to the `podcasts` collection |
| episodes are indexed or not | each episode has a `status` that moves through the pipeline |

#### Architecture

- **Cloud Scheduler** publishes to the Pub/Sub topic `refresh-feeds` once a day. The `refresh` function subscribes to it.
- `refresh`: `max_instances=1` (two runs must never process the same episode), 1 GB, 540 s timeout. Stop starting new episodes when less than 2 minutes remain.
- The pipeline code is shared, like `embeddings.py` in Phase 2: `pipeline.py` holds discover → transcribe → chunk → embed, and both `backfill.py` and `refresh` call it. There is one way to index an episode.
- Every step is **idempotent**: deterministic document IDs (`{podcast}__{slug}__017`), so rerunning a step overwrites instead of duplicating.

#### One run of `refresh`

1. **Discover:** for each podcast with `enabled: true`, fetch the RSS feed (send the saved `ETag`/`Last-Modified`; a `304` means nothing new). Any episode whose slug isn't in Firestore is written with `status: "new"`.
2. **Transcribe:** VTT in the feed → convert to our segments format. Audio only → cloud transcription (see below). Status becomes `transcribed`.
3. **Chunk:** 1000 characters, same splitter as Phase 0. Don't change chunk size or embedding model here.
4. **Embed:** `gemini-embedding-001`, 768 dimensions, `RETRIEVAL_DOCUMENT`, one batch per episode. Status becomes `indexed` with `chunk_count`.
5. **Record:** write `runs/{timestamp}` with what was found, processed, failed and the estimated cost.

- Oldest `new` episodes first, so a backlog drains in order.
- On an error: set `status: "failed"`, save `error`, add 1 to `attempts`, and move on to the next episode. Retry on later runs; give up after 3 attempts. One bad episode never stops the run.

#### Transcribing audio-only episodes

- Whisper on a laptop GPU doesn't fit in a Cloud Function. **This is a design decision to make together**: Gemini audio transcription (same SDK we already use) or Speech-to-Text v2 batch. Both bill by use.
- Before choosing, try each on 3 episodes we already have Phase 0 Whisper transcripts for, compare text and timestamps, and log the real cost per hour of audio.
- Whatever we choose must produce the same `{segments: [{start, end, text, speaker?}]}` format, or the episode page and moments break.
- The audio is streamed from the podcast's host for transcription and never stored (still no Cloud Storage).

#### Adding a podcast

- `python add_podcast.py --emulator|--cloud <feed_url>`: reads the feed, picks a slug, writes `podcasts/{podcast}` with `enabled: false`, then prints the episode count, how many need transcription, and the estimated cost to index them.
- New shows start with only the newest `--backlog N` episodes (default 20) marked `new`. Older ones can be added later.
- Set `enabled: true` (script flag or the console) to let `refresh` pick it up. Set it back to `false` to pause a show without deleting anything.
- Show art and description come from the feed, like `show.json` in Phase 0.

#### Scripts and commands (run from `app/`)

- `python refresh.py --emulator --limit 1 --dry-run`: runs one refresh locally and prints what it *would* do, with no writes and no paid calls. Always do this first.
- `python refresh.py --emulator --limit 1`: a real local run. Embedding and transcription calls are still **real and cost money**.
- `python add_podcast.py --emulator|--cloud <feed_url> [--backlog N]`: see above. Waits for `yes` before writing.
- `gcloud scheduler jobs run refresh-feeds --location=<region>`: start a run now instead of waiting for the schedule.
- `gcloud functions logs read refresh --region=<region>`: what the last run did. Also check the `runs` collection.
- Deploy order: service account → Pub/Sub topic → `refresh` function → one manual run → Scheduler job last.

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