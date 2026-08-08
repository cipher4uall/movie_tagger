# Movie Tagger — TODO

Outstanding items from the review of the full pipeline run (2026-08-08).
The core deliverable is complete; these are enhancements / gaps to close.

## 1. Critics' & Audience Reviews (movies) — NOT generated

ABOUT.md asks for "Critics' Reviews summary" and "Audience Reviews summary"
for every movie. Currently every movie shows "Details not available" for both,
and the consolidated file does not render these sections at all.

Neither TMDB (free tier) nor the Wikipedia augmentation populates these
fields. Options to close the gap:

- **Rotten Tomatoes scraping** — fragile, may hit CAPTCHAs / rate limits / bot
  blocking.
- **LLM-generated summary** — use `glm-5.2:cloud` to write a critics/audience
  reception summary from the plot + known reception. Not real scores, but a
  reasonable qualitative summary.
- **OMDb API** — exposes Rotten Tomatoes critic/audience scores in its free
  tier (needs a separate free API key).

## 2. Mr Robot S3 episode details — partial

The scene-style filenames `S03E3_0` … `S03E3_9` parse as episodes 30–39, but
Mr Robot Season 3 only has 10 episodes. Wikipedia lookup for "episode 31" etc.
fails, so those episodes get the show's main cast but no per-episode plot or
air date.

Affected: ~4 TV episodes missing cast, ~22 missing plot, ~10 missing air date
(mostly Mr Robot S3 + a few obscure titles Wikipedia covers poorly).

Possible fix: map scene-style episode numbers to the real season episode
numbering (S03E3_0 → S03E10, etc.) before the Wikipedia lookup.

## 3. Consolidated file — review sections

The consolidated `Movie_Collection.md` does not render the Critics'/Audience
review sections for movies (only the per-item files have the placeholders).
Once item 1 is solved, add the review fields to the consolidated movie
sections too.

## 4. (Optional) Full `--llm` pass over the collection

The Wikipedia-sourced plots can be polished into cleaner prose with the local
LLM. This is slow (Ollama over 174 items) and was not run end-to-end on the
whole set.

---

## RESOLVED (2026-08-08)

- **Movie cast bug** — fixed. The name parser was leaving junk tags in titles
  ("The Furious HDR10P", "Open Hearts DVDRip"), which broke TMDB matching and
  left cast empty. Added `HDR10P` and `DVDRip` to the release-tag list. All 38
  movies now have cast. Stale buggy .md files removed.
- **Placeholder text** — changed from "Not available" to "Details not
  available" throughout the generator (per-item and consolidated files).
- **Consolidated movie sections** — now render the Cast line (was missing).
