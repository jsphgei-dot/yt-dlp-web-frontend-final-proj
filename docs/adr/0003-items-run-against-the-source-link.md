# Each Item runs against the Source Link with --playlist-items

An Item of a playlist could be downloaded from its own video URL, but then yt-dlp no longer knows the playlist, so `playlist_index`, `playlist` and anything derived from them come out empty and the track numbers and folders differ from what the same Argument Vector produces on the command line. Instead every Item runs yt-dlp on the Source Link with `--playlist-items N`, where N is the index the Probe reported.

## Consequences

The metadata of an Item matches the CLI exactly, which keeps the promise of ADR 0001 that a Batch is always explainable as a command a user could have run. The cost is that each Item re-reads the playlist page, and if the playlist changes between the Probe and the download an index can point at a different video.
