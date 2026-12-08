# W2627-Search-Podcast-Transcripts-Team-08-Anton

This project embeds podcast transcripts so users can search for episodes that match what they're looking for. It also explains each episode and points to the sections that relate to the search query.

## Project phases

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
